"""Fields, instrumentation, the tournament runner, the result store, and comparisons.

Design (see README.md):
  * A result row is ONE tournament for ONE bot in the subject seat. Any two bots run on the same (field, block, k) share the
    opponent roster, the subject's seat index and the tournament seed, so any two stored arms can be paired after the fact.
  * The tournament seed is a hash of "field/block/k", so fields and blocks never share card sequences.
  * The subject's seat index is k mod n (systematic rotation); opponents are ordered by a Random seeded from "field/block/k".
  * Score and placement are read from Tournament.standings() (engine tournament.py:166-180), never from `poker test` output.
  * Identity: a row belongs to an (environment, field identity) pair. The environment covers the engine sources INCLUDING the
    example bots, python, hash seed, timeout and emulation settings; the field identity covers the field definition and the content
    hash of every opponent bot. compare() refuses to pair arms from different ones, and verifies seed/order/n on every pair.
"""
from __future__ import annotations

import array
import collections
import concurrent.futures
import datetime
import hashlib
import json
import os
import random
import re
import sys
import time
from pathlib import Path

from . import loader, memguard, paths, stats
from .engine import fingerprint, load_engine, sha256_bytes

HARNESS = paths.ROOT
RESULTS = HARNESS / "results"
SUBJECT = "SUBJECT"
BLOCK_RE = re.compile(r"^[a-z0-9_]+$")
COUNT_KEYS = (
    "decisions", "exception", "system_exit", "base_exception", "dead_call", "non_action", "check_facing_bet", "fold_at_zero", "call_at_zero",
    "virtual_timeout", "json_reject", "raises", "raise_amount_not_plain_int", "raise_normalised_to_call", "raise_forced_allin",
    "raise_capped_to_allin", "raise_rounded_up",
)
# the counts that the engine records as a bad action (Seat.errors); system_exit / base_exception only for sandboxed bots
ERROR_KEYS = ("exception", "system_exit_sandboxed", "base_exception_sandboxed", "dead_call", "non_action", "check_facing_bet", "virtual_timeout", "json_reject")


# ---------------------------------------------------------------- config, identity and fields

def load_config(path=None) -> dict:
    path = Path(path) if path else HARNESS / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    cfg["_path"] = str(path)
    return cfg


def check_block(block: str) -> str:
    """Block names become file names on a case-insensitive file system and decide which windows are reserved: keep them canonical."""
    if not BLOCK_RE.match(block):
        raise SystemExit(f"hx: block name {block!r} must be lower-case letters, digits and underscores only")
    return block


def canonical_hash(obj) -> str:
    return sha256_bytes(json.dumps(obj, sort_keys=True, default=str).encode())[:12]


def env_id(cfg: dict, engine_sha: str, strict: bool) -> str:
    """Rows recorded under different environments must not be pooled. The engine sha covers poker/**, rules.yaml and examples/*."""
    return canonical_hash({
        "engine": engine_sha, "python": sys.version, "hash_randomization": sys.flags.hash_randomization,
        "virtual_timeout_s": cfg["virtual_timeout_s"], "sandbox_emulation": cfg["sandbox_emulation"], "strict": strict,
    })


def expand_pool(pool: list[str], engine_repo) -> list[str]:
    out = []
    for spec in pool:
        out += [f"ex:{n}" for n in loader.example_names(engine_repo)] if spec == "ex:*" else [spec]
    return out


def field_def(cfg: dict, name: str) -> dict:
    if name not in cfg["fields"]:
        raise SystemExit(f"hx: unknown field {name!r}; known: {', '.join(cfg['fields'])}")
    d = dict(cfg["fields"][name])
    d["name"] = name
    if "roster" in d:
        d["roster"] = expand_pool(d["roster"], cfg["engine_repo"])
        d["n"] = len(d["roster"]) + 1
    else:
        d["pool"] = expand_pool(d["pool"], cfg["engine_repo"])
    return d


def field_bots(cfg: dict, fd: dict) -> dict:
    return {s: loader.resolve(s, cfg) for s in sorted(set(fd.get("roster", fd.get("pool", []))))}


def field_identity(fd: dict, bots: dict) -> str:
    """Hash of the field definition AND the content of every opponent bot: editing an opponent changes it."""
    return canonical_hash({"field": fd, "opponents": {s: b.sha256 for s, b in sorted(bots.items())}})


def field_hash_for(cfg: dict, name: str) -> str:
    fd = field_def(cfg, name)
    return field_identity(fd, field_bots(cfg, fd))


def tournament_seed(field: str, block: str, k: int) -> int:
    return int.from_bytes(hashlib.sha256(f"{field}/{block}/{k}".encode()).digest()[:6], "big")


def derive_roster(fd: dict, block: str, k: int) -> dict:
    """Which bot spec sits where. Depends only on (field, block, k): never on the subject, so both arms see the same table."""
    name, n = fd["name"], fd["n"]
    if "roster" in fd:
        opponents = list(fd["roster"])
    else:
        pool = fd["pool"]
        whole, extra = divmod(n - 1, len(pool))
        opponents = pool * whole + random.Random(f"{name}/{block}/{k}/fill").sample(pool, extra)
    random.Random(f"{name}/{block}/{k}/order").shuffle(opponents)
    index = k % n
    return {"n": n, "subject_index": index, "opponents": opponents, "order_specs": opponents[:index] + [SUBJECT] + opponents[index:], "seed": tournament_seed(name, block, k)}


def entrant_names(order_specs: list[str], bots: dict) -> list[str]:
    used, names = set(), []
    for spec in order_specs:
        base = SUBJECT if spec == SUBJECT else bots[spec].short
        name, number = base, 2
        while name in used:
            name, number = f"{base} {number}", number + 1
        used.add(name)
        names.append(name)
    return names


# ---------------------------------------------------------------- instrumentation

class Diag:
    def __init__(self):
        self.n = collections.Counter()
        self.exc = collections.Counter()
        self.lat_us: list[int] = []
        self.lat_street: list[int] = []

    def summary(self, keep_raw: bool) -> dict:
        out = {"counts": {k: self.n[k] for k in COUNT_KEYS if self.n[k]}, "exceptions": dict(self.exc), "decisions": self.n["decisions"],
               "lat_n": len(self.lat_us), "lat_sum_us": sum(self.lat_us), "lat_max_us": max(self.lat_us, default=0)}
        if keep_raw:
            out["lat_us"] = self.lat_us
            out["lat_street"] = self.lat_street
        return out


def wrap(engine, loaded: "loader.Loaded", cfg: dict, diag: Diag):
    """Wrap a loaded bot so every decision is timed and classified, and (for sandboxed bots) passes through the same JSON
    round trips and the same SystemExit/timeout/BaseException handling as the weekly container: sandbox.py:60-119, 185-186, 199-201,
    369-384 and engine.py:392-411."""
    A, BP, sb, K = engine.Action, engine.BotProblem, engine.sandbox, engine.Action.Kind
    fn = loaded.fn
    emulate = bool(cfg["sandbox_emulation"] and loaded.spec.sandboxed)
    vt = float(cfg["virtual_timeout_s"] or 0)
    clock = time.perf_counter
    dead = [False]

    def ai(state):
        diag.n["decisions"] += 1
        if dead[0]:  # the container died on an earlier call: SandboxedBot.failed() makes every later call a problem (sandbox.py:139-140, 199-201)
            diag.n["dead_call"] += 1
            raise BP("its container stopped")
        arg = sb.state_from_json(json.loads(json.dumps(sb.state_to_json(state)))) if emulate else state
        t0 = clock()
        try:
            result = fn(arg)
        except SystemExit as e:
            diag.n["system_exit"] += 1
            if emulate:  # sandbox.py:377: the container turns SystemExit into a problem; in-process the engine would crash, as it really does
                raise BP(f"raised SystemExit: {e}"[:200])
            raise
        except Exception as e:
            diag.n["exception"] += 1
            diag.exc[type(e).__name__] += 1
            raise
        except KeyboardInterrupt:
            raise  # that is the user stopping the harness
        except BaseException as e:  # sandbox.py:377 does not catch these: the container process ends (GeneratorExit, custom BaseException ...)
            diag.n["base_exception"] += 1
            diag.exc[type(e).__name__] += 1
            if not emulate:
                raise
            dead[0] = True
            raise BP(f"its container stopped ({type(e).__name__})")
        finally:
            diag.lat_us.append(int((clock() - t0) * 1e6))
            diag.lat_street.append(len(state.community_cards))
        if vt and diag.lat_us[-1] / 1e6 > vt:  # after the fact: no setitimer on Windows, so the call cannot be interrupted
            diag.n["virtual_timeout"] += 1
            raise BP(f"took longer than {vt:g}s")
        if not isinstance(result, A):
            diag.n["non_action"] += 1
            return result  # the engine counts it as a bad action itself
        me = state.my_player
        to_call = max(p.chips_bet for p in state.players) - me.chips_bet
        kind = result.kind
        if kind is K.CHECK and to_call > 0:
            diag.n["check_facing_bet"] += 1  # engine.py:342-343 turns this into a fold and counts it
        elif kind is K.FOLD and to_call <= 0:
            diag.n["fold_at_zero"] += 1  # honoured silently by the engine (engine.py:362-364): a pure EV leak
        elif kind is K.CALL and to_call <= 0:
            diag.n["call_at_zero"] += 1
        elif kind is K.RAISE:
            diag.n["raises"] += 1
            if type(result.amount) is not int:
                diag.n["raise_amount_not_plain_int"] += 1
            most = me.chips_in_stack - to_call
            can_be_called = any(not p.has_folded and p.chips_in_stack > 0 for p in state.players if p is not me)  # engine.py:353-357
            if most <= 0 or not can_be_called:
                diag.n["raise_normalised_to_call"] += 1
            elif most < state.min_raise:
                diag.n["raise_forced_allin"] += 1
            elif result.amount > most:
                diag.n["raise_capped_to_allin"] += 1
            elif result.amount < state.min_raise:
                diag.n["raise_rounded_up"] += 1
        if emulate:
            try:
                result = sb.action_from_json(json.loads(json.dumps(sb.action_to_json(result))))  # sandbox.py:102-119
            except BP:
                diag.n["json_reject"] += 1
                raise
        return result

    return ai


def expected_errors(counts: dict) -> int:
    """What the engine's Seat.errors should equal, from the wrapper's own classification (a consistency check on both)."""
    return sum(counts.get(k, 0) for k in ERROR_KEYS)


def score_problems(results, n: int) -> list[str]:
    """Independent re-derivation of the objective for one finished tournament (tournament.py:16-22). `results` needs place/score/peak/name."""
    problems = []
    if len(results) != n or sorted(r.place for r in results) != list(range(1, n + 1)):
        problems.append("places are not 1..n")
    for r in results:
        if r.score != r.peak + 10 * (n + 1 - r.place):
            problems.append(f"{r.name}: score {r.score} != peak {r.peak} + 10*({n}+1-{r.place})")
    return problems


# ---------------------------------------------------------------- one tournament

def play_one(engine, cfg: dict, bots: dict, fd: dict, block: str, k: int, subject: "loader.BotSpec", strict: bool, env: str) -> dict:
    ros = derive_roster(fd, block, k)
    specs = ros["order_specs"]
    names = entrant_names(specs, {**bots, SUBJECT: subject})
    diags, loaded, ais = [], [], []
    for spec, name in zip(specs, names):
        bot = subject if spec == SUBJECT else bots[spec]
        ld = loader.load(engine, bot, strict=strict)
        d = Diag()
        diags.append(d)
        loaded.append(ld)
        ais.append((name, wrap(engine, ld, cfg, d)))
    random.seed(f"{fd['name']}/{block}/{k}")  # the global random module, as poker.py:408-409 reseeds it; candidates must not rely on it
    rules = engine.Rules()
    tournament = engine.Tournament(ais=ais, rules=rules, seed=ros["seed"])
    t0 = time.perf_counter()
    tournament.play()
    wall = time.perf_counter() - t0
    standings = tournament.standings()
    n = ros["n"]
    problems = score_problems(standings, n)
    by_name = {r.name: r for r in standings}
    rows_all = []
    for name, d, ld in zip(names, diags, loaded):
        r = by_name[name]
        counts = dict(d.n)
        sandboxed = bool(cfg["sandbox_emulation"] and ld.spec.sandboxed)
        counts["system_exit_sandboxed"] = counts.get("system_exit", 0) if sandboxed else 0
        counts["base_exception_sandboxed"] = counts.get("base_exception", 0) if sandboxed else 0
        if r.errors != expected_errors(counts):
            problems.append(f"{name}: engine counted {r.errors} bad actions but the wrapper classified {expected_errors(counts)} ({dict(d.n)})")
        entry = {"name": name, "bot": ld.spec.id, "place": r.place, "score": r.score, "peak": r.peak, "errors": r.errors, "load_error": ld.error}
        if name != SUBJECT:
            entry["lat_max_us"] = max(d.lat_us, default=0)
            entry["decisions"] = d.n["decisions"]
        rows_all.append(entry)
    if tournament.is_over() and standings[0].stack != n * rules.stack:
        problems.append(f"winner holds {standings[0].stack}, expected {n * rules.stack}")
    if problems:
        raise RuntimeError(f"integrity check failed for {fd['name']}/{block}/{k}: " + "; ".join(problems))

    si = ros["subject_index"]
    sub, sub_diag, sub_loaded = by_name[SUBJECT], diags[si], loaded[si]
    mod = sub_loaded.module
    return {
        "v": 2, "bot": subject.id, "bot_sha256": subject.sha256, "field": fd["name"], "block": block, "k": k, "seed": ros["seed"], "env": env, "strict": strict,
        "field_hash": field_identity(fd, bots), "n": n, "subject_index": si, "order": names,
        "subject": {"place": sub.place, "score": sub.score, "peak": sub.peak, "stack": sub.stack, "errors": sub.errors, "exit_hand": sub.hand, "load_error": sub_loaded.error,
                    "strict_hook": hasattr(mod, "_STRICT"), "strict_on": bool(getattr(mod, "_STRICT", False))},
        "hands": max(t.hands_played() for t in tournament.tables), "complete": tournament.is_over(), "wall_s": round(wall, 4),
        "diag": {**sub_diag.summary(keep_raw=True),
                 "module_fallbacks": getattr(mod, "_fallbacks", None), "module_guard_fired": getattr(mod, "_guard_fired", None),
                 "module_fallback_log": dict(getattr(mod, "_fallback_log", {}) or {})},
        "all": rows_all,
    }


# ---------------------------------------------------------------- worker plumbing and the result store

_W: dict = {}


def _init_worker(cfg: dict, bots: dict, strict: bool):
    sys.dont_write_bytecode = True
    engine = load_engine(cfg["engine_repo"])
    _W.update(engine=engine, cfg=cfg, bots=bots, strict=strict, env=env_id(cfg, fingerprint(cfg["engine_repo"])["sha256"], strict))


def _job(args):
    fd, block, k, subject = args
    return play_one(_W["engine"], _W["cfg"], _W["bots"], fd, block, k, subject, _W["strict"], _W["env"])


def results_path(field: str, block: str) -> Path:
    return RESULTS / f"{field}__{check_block(block)}.jsonl"


def batches_path(field: str, block: str) -> Path:
    """Sidecar of the result file: one batch_start / batch_commit record per batch (see run_many)."""
    return RESULTS / f"{field}__{check_block(block)}.batches.jsonl"


def lock_path(field: str, block: str) -> Path:
    return RESULTS / f"{field}__{check_block(block)}.lock"


def compact(row: dict) -> dict:
    """The part of a stored row that comparisons, reports, resume checks and the analysis scripts read, in a fraction of the memory:
    the 13-28 per-entrant dicts shrink to two opponent counters, the roster becomes a tuple of shared strings, and the per-decision
    latency list becomes a machine-int array. Measured on stored rows a full row costs 3.1-3.4x its JSON size as Python objects."""
    d = row.get("diag", {})
    lat = d.get("lat_us")
    others = [e for e in row["all"] if e["name"] != SUBJECT] if "all" in row else []
    out = {
        "v": row.get("v"), "bot": row["bot"], "k": row["k"], "env": row["env"], "field_hash": row["field_hash"], "seed": row["seed"], "n": row["n"],
        "field": row["field"], "block": row["block"], "subject_index": row["subject_index"], "order": tuple(map(sys.intern, row["order"])),
        "strict": row.get("strict"), "complete": row.get("complete"), "hands": row.get("hands"), "subject": row["subject"],
        "diag": {"counts": d.get("counts", {}), "decisions": d.get("decisions"), "module_fallbacks": d.get("module_fallbacks"),
                 "module_guard_fired": d.get("module_guard_fired")},
        "opp_bad": sum(e["errors"] for e in others), "opp_load": sum(bool(e.get("load_error")) for e in others),
    }
    if lat is not None:
        out["diag"]["lat_us"] = array.array("q", lat)
    return out


def iter_rows(field: str, block: str, bots=None, env: str | None = None, fh: str | None = None, full: bool = False):
    """Stream the stored rows of (field, block), keeping only the requested bot ids / environment / field identity. Rows are compacted
    as they are read (full=True for the raw dicts), so memory is proportional to what is kept, never to the size of the file."""
    needles = [f'"{b}"' for b in bots] if bots else None  # cheap text pre-filter: the bot id appears verbatim in its rows
    for r in paths.iter_jsonl(results_path(field, block), contains=needles):
        if (bots is not None and r["bot"] not in bots) or (env is not None and r["env"] != env) or (fh is not None and r["field_hash"] != fh):
            continue
        yield r if full else compact(r)


def load_rows(field: str, block: str, bots=None, env: str | None = None, fh: str | None = None, full: bool = False) -> list[dict]:
    return list(iter_rows(field, block, bots, env, fh, full))


def opp_counts(r: dict) -> tuple[int, int]:
    """(opponent bad actions, opponent load errors) of a stored row, whether compact or full (or a synthetic test row)."""
    if "opp_bad" in r:
        return r["opp_bad"], r["opp_load"]
    others = [e for e in r["all"] if e["name"] != SUBJECT]
    return sum(e["errors"] for e in others), sum(bool(e.get("load_error")) for e in others)


def row_problems(r: dict, ros: dict, names: list[str]) -> list[str]:
    """Is this stored row a complete, internally consistent tournament of exactly the (field, block, k) it claims? `ros` and `names`
    are re-derived from the field definition, so a row from another seed, roster, seat or an unfinished tournament is rejected."""
    problems = []
    if r.get("complete") is not True:
        problems.append("the tournament is not marked complete")
    if r["seed"] != ros["seed"]:
        problems.append(f"seed {r['seed']} != derived {ros['seed']}")
    if r["n"] != ros["n"] or r["subject_index"] != ros["subject_index"]:
        problems.append("field size or subject seat differs from the derived roster")
    if list(r["order"]) != names:
        problems.append("entrant order differs from the derived roster")
    s = r["subject"]
    if not 1 <= s["place"] <= r["n"] or s["score"] != s["peak"] + 10 * (r["n"] + 1 - s["place"]):
        problems.append("score is not peak + 10 x (entrants + 1 - place)")
    return problems


def replay_differences(old: dict, new: dict) -> list[str]:
    """A re-run of a seed must reproduce the earlier row exactly in everything deterministic (timings legitimately differ)."""
    diffs = [key for key in ("seed", "order", "hands", "complete") if old.get(key) != new.get(key)]
    diffs += [f"subject.{key}" for key in ("place", "score", "peak", "stack", "errors", "exit_hand") if old["subject"].get(key) != new["subject"].get(key)]
    diffs += [f"diag.{key}" for key in ("counts", "decisions", "module_fallbacks") if old["diag"].get(key) != new["diag"].get(key)]
    diffs += [key for key in ("opp_bad", "opp_load") if old.get(key) != new.get(key)]
    return diffs


def read_batches(field: str, block: str, bot_id: str, env: str, fh: str) -> tuple[dict, dict]:
    """(started, committed) for one bot in one environment/field identity: batch_id -> list of seeds, batch_id -> {seed: sha256 of the stored line}."""
    started, committed = {}, {}
    for rec in paths.iter_jsonl(batches_path(field, block), contains=[f'"{bot_id}"']):
        if rec.get("bot") != bot_id or rec.get("env") != env or rec.get("field_hash") != fh:
            continue
        if rec["type"] == "batch_start":
            started[rec["batch_id"]] = rec["ks"]
        elif rec["type"] == "batch_commit":
            committed[rec["batch_id"]] = {int(k): v for k, v in rec["lines"].items()}
    return started, committed


_HELD: set[str] = set()


class RunLock:
    """One writer per result file. A lock left behind by a process that no longer exists (a killed run) is taken over with a notice;
    a lock held by a LIVE process makes the second run refuse to start. Re-entrant within one process."""

    def __init__(self, path: Path, log=print):
        self.path, self.log, self.mine = paths.inside(path), log, False

    def __enter__(self):
        key = str(self.path)
        if key in _HELD:
            return self
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    owner = int(self.path.read_text(encoding="utf-8").split()[0])
                except (OSError, ValueError, IndexError):
                    owner = -1
                if owner > 0 and memguard.pid_alive(owner):
                    raise SystemExit(f"hx: {self.path.name} is locked by the running process {owner}; never run two writers on one result file")
                self.log(f"[run] taking over the stale lock {self.path.name} (its owner {owner} is no longer running)")
                self.path.unlink(missing_ok=True)
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(f"{os.getpid()} {datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}\n")
            _HELD.add(key)
            self.mine = True
            return self
        raise SystemExit(f"hx: could not take the lock {self.path.name}")

    def __exit__(self, *exc):
        if self.mine:
            _HELD.discard(str(self.path))
            self.path.unlink(missing_ok=True)
        return False


def lock_is_live(field: str, block: str) -> bool:
    """Is the result file's lock held by ANOTHER running process? (The caller's own lock does not count.)"""
    p = lock_path(field, block)
    try:
        owner = int(p.read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        return False
    return owner != os.getpid() and memguard.pid_alive(owner)


def dedupe(rows: list[dict]) -> list[dict]:
    """One row per (bot, k, env, field_hash): the last one wins. Two overlapping runs would otherwise double-count seeds."""
    out = {}
    for r in rows:
        out[(r["bot"], r["k"], r["env"], r["field_hash"])] = r
    return list(out.values())


def scan_stored(subject, bots: dict, fd: dict, field: str, block: str, ks, env: str, fh: str) -> dict:
    """Read-only. Classify every stored row of `subject` for the wanted seeds: accepted (re-verified as a complete tournament of exactly
    this seed and, if its batch is on record, matching the committed fingerprint), rejected (with reasons), or replay (written by a
    batch that never committed). Streams the file: memory is proportional to the number of wanted seeds, not to the file."""
    started, committed = read_batches(field, block, subject.id, env, fh)
    committed_lines = {k: sha for lines in committed.values() for k, sha in lines.items()}  # later commits override earlier ones
    started_ks = {k for batch in started.values() for k in batch}
    wanted = set(ks)
    names_for = {}
    status = {}  # k -> (problems, compact row): the LAST stored row of a seed decides, exactly as dedupe() does
    for r, text in paths.iter_jsonl(results_path(field, block), with_text=True, contains=[f'"{subject.id}"']):
        if r["bot"] != subject.id or r["env"] != env or r["field_hash"] != fh or r["k"] not in wanted:
            continue
        c = compact(r)
        ros = derive_roster(fd, block, c["k"])
        if c["k"] not in names_for:
            names_for[c["k"]] = entrant_names(ros["order_specs"], {**bots, SUBJECT: subject})
        problems = row_problems(c, ros, names_for[c["k"]])
        if c["k"] in committed_lines and hashlib.sha256(text.encode("utf-8")).hexdigest() != committed_lines[c["k"]]:
            problems.append("the stored line differs from the fingerprint recorded when its batch was committed")
        status[c["k"]] = (problems, c)
    accepted, rejected, replay = set(), {}, {}
    for k, (problems, c) in status.items():
        if problems:
            rejected[k] = problems
        elif k in started_ks and k not in committed_lines:
            replay[k] = c  # written by a batch that never committed: not trusted, to be replayed and compared
        else:
            accepted.add(k)
    return {"accepted": accepted, "rejected": rejected, "replay": replay, "started": started, "committed": committed,
            "legacy": len(accepted - {k for k in committed_lines})}


def run_many(cfg: dict, subject_spec: str, field: str, block: str, ks: list[int], workers: int = 1, strict: bool = False, log=print,
             batch_size: int | None = None) -> dict:
    """Run `subject_spec` on seeds ks of (field, block), appending rows to results/, in BATCHES of `batch_size` seeds.

    Safety design (all of it exists to make a kill, a crash or a full disk recoverable without trusting a damaged file):
      * one writer per result file (RunLock);
      * resume streams the file (constant memory) and accepts a stored row only if it re-verifies as a complete tournament of
        exactly this (field, block, seed): seed, roster, seat, completeness and the score formula are re-derived. A bad row is
        reported, kept in the file as evidence, and its seed is run again (the later row wins everywhere, as dedupe() always did);
      * every batch writes `batch_start`, then its rows, then (after an fsync) `batch_commit` with the SHA-256 of every stored line to
        results/<field>__<block>.batches.jsonl. Rows of a started-but-uncommitted batch are never trusted: those seeds are replayed and
        must reproduce the old rows exactly, or the run stops with an error. Rows that predate this mechanism (no batch records at
        all) are accepted on the row-level verification alone;
      * between batches the machine's free memory and this process's size are checked (memguard): below the limit the run stops
        after committing the batch it is in, raising MemoryLow, and no run_end is written for it."""
    check_block(block)
    fd = field_def(cfg, field)
    subject = loader.resolve(subject_spec, cfg)
    bots = field_bots(cfg, fd)
    fp = fingerprint(cfg["engine_repo"])
    env = env_id(cfg, fp["sha256"], strict)
    fh = field_identity(fd, bots)
    batch_size = max(1, int(batch_size or cfg.get("batch_size", 50)))
    path, bpath = results_path(field, block), batches_path(field, block)
    t0 = time.perf_counter()
    with RunLock(lock_path(field, block), log):
        memguard.check(cfg, f"before starting {subject.id} on {field}/{block}")
        scan = scan_stored(subject, bots, fd, field, block, ks, env, fh)
        started, accepted, rejected, replay = scan["started"], scan["accepted"], scan["rejected"], scan["replay"]
        todo = [k for k in ks if k not in accepted]
        log(f"[run] {subject.id} on {field}/{block}: {len(ks)} seeds requested, {len(ks) - len(todo)} already stored and verified, {len(todo)} to run "
            f"(workers={workers}, batch={batch_size}, env={env}, field={fh})")
        if rejected:
            log(f"[run] WARNING: {len(rejected)} stored rows failed verification and will be run again (kept in the file as evidence): "
                + "; ".join(f"k={k}: {', '.join(p)}" for k, p in list(rejected.items())[:3]))
        if replay:
            log(f"[run] {len(replay)} stored rows belong to a batch that never committed; they are not trusted and will be replayed and compared")
        done, replayed, pool, engine = 0, 0, None, None
        batches = [todo[i:i + batch_size] for i in range(0, len(todo), batch_size)]
        try:
            for number, batch in enumerate(batches, start=1):
                if number > 1:
                    memguard.check(cfg, f"after batch {number - 1}/{len(batches)} of {subject.id} on {field}/{block}")
                prefix = f"{subject.id}:{field}:{block}:k{batch[0]}-{batch[-1]}:n{len(batch)}"
                batch_id = f"{prefix}:a{sum(b.startswith(prefix) for b in started) + 1}"
                stamp = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
                paths.append_line(bpath, json.dumps({"type": "batch_start", "batch_id": batch_id, "bot": subject.id, "env": env, "field_hash": fh, "ks": batch, "ts": stamp()}, sort_keys=True))
                started[batch_id] = batch
                lines = {}

                def store(row):
                    nonlocal done, replayed
                    text = json.dumps(row, sort_keys=True)
                    old = replay.get(row["k"])
                    if old is not None:
                        diffs = replay_differences(old, compact(row))
                        if diffs:
                            raise RuntimeError(f"replay of {subject.id} on {field}/{block} seed {row['k']} differs from the row an interrupted batch left behind in: {diffs}")
                        replayed += 1
                    paths.append_line(path, text)
                    lines[row["k"]] = hashlib.sha256(text.encode("utf-8")).hexdigest()
                    done += 1

                if workers <= 1:
                    engine = engine or load_engine(cfg["engine_repo"])
                    for k in batch:
                        store(play_one(engine, cfg, bots, fd, block, k, subject, strict, env))
                else:
                    pool = pool or concurrent.futures.ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(cfg, bots, strict))
                    futures = [pool.submit(_job, (fd, block, k, subject)) for k in batch]  # at most one batch in flight
                    for f in concurrent.futures.as_completed(futures):
                        store(f.result())  # a failed integrity check re-raises here
                    del futures
                paths.sync_file(path)
                paths.append_line(bpath, json.dumps({"type": "batch_commit", "batch_id": batch_id, "bot": subject.id, "env": env, "field_hash": fh,
                                                     "lines": {str(k): v for k, v in sorted(lines.items())}, "ts": stamp()}, sort_keys=True))
                paths.sync_file(bpath)
                log(f"[run]   batch {number}/{len(batches)} committed (k {batch[0]}-{batch[-1]}): {done}/{len(todo)} done in {time.perf_counter() - t0:.1f}s; {memguard.snapshot()}")
        except BaseException:
            if pool is not None:
                pool.shutdown(wait=False, cancel_futures=True)  # do not sit through the other queued tournaments
            raise
        else:
            if pool is not None:
                pool.shutdown()
    return {"bot": subject.id, "bot_sha256": subject.sha256, "field": field, "block": block, "env": env, "field_hash": fh, "ran": len(todo), "skipped": len(ks) - len(todo),
            "rejected": len(rejected), "replayed": replayed, "batches": len(batches), "wall_s": round(time.perf_counter() - t0, 2)}


# ---------------------------------------------------------------- comparisons

def arms(rows: list[dict], bot_id: str) -> dict:
    groups = collections.defaultdict(dict)
    for r in dedupe(rows):
        if r["bot"] == bot_id:
            groups[(r["env"], r["field_hash"])][r["k"]] = r
    return groups


def select_arms(rows: list[dict], a_id: str, b_id: str, env: str | None = None, fh: str | None = None, ks: list[int] | None = None):
    """Both arms must come from ONE shared (environment, field identity) group. Anything else is refused, never pooled.
    Groups that do not contain every requested seed are not candidates; --env and --field-hash narrow the choice."""
    ga, gb = arms(rows, a_id), arms(rows, b_id)
    both = [key for key in ga if key in gb and (env is None or key[0] == env) and (fh is None or key[1] == fh)]
    shared = [key for key in both if ks is None or all(k in ga[key] and k in gb[key] for k in ks)]
    if not shared and both:
        raise SystemExit(f"hx: the requested seeds are missing from at least one arm in every shared group {sorted(both)}; refusing a partial comparison")
    if not shared:
        raise SystemExit(f"hx: {a_id} and {b_id} share no (environment, field) group. A has {sorted(ga)}, B has {sorted(gb)}. "
                         "Re-run one arm in the current environment (an engine, example-bot, timeout, emulation or --strict difference counts).")
    if len(shared) > 1:
        raise SystemExit(f"hx: several shared (environment, field) groups {sorted(shared)}; pass --env and/or --field-hash to choose one")
    return shared[0], ga[shared[0]], gb[shared[0]]


def health(rs: list[dict]) -> dict:
    fb = [r["diag"]["module_fallbacks"] for r in rs]
    return {
        "tournaments": len(rs), "bad_actions": sum(r["subject"]["errors"] for r in rs),
        "load_errors": sum(bool(r["subject"]["load_error"]) for r in rs), "virtual_timeouts": sum(r["diag"]["counts"].get("virtual_timeout", 0) for r in rs),
        "fallbacks": None if any(x is None for x in fb) else sum(fb),  # None = the bot exposes no counter, which is NOT the same as zero
        "opponent_bad_actions": sum(opp_counts(r)[0] for r in rs),
        "opponent_load_errors": sum(opp_counts(r)[1] for r in rs),
        "strict_requested_but_unsupported": sum(1 for r in rs if r.get("strict") and not r["subject"].get("strict_hook", False)),
    }


def compare_rows(rows: list[dict], a_id: str, b_id: str, ks: list[int] | None = None, env: str | None = None, alpha: float = 0.05, evidence: str = stats.EXPLORATORY,
                 field_hash: str | None = None) -> dict:
    (env_key, fh), ra, rb = select_arms(rows, a_id, b_id, env, field_hash, ks)
    if ks is not None:
        common = list(ks)  # select_arms guarantees every requested seed exists in both arms of the chosen group
    else:
        common = sorted(set(ra) & set(rb))
    if not common:
        raise SystemExit(f"hx: no common seeds for {a_id} and {b_id}")
    for k in common:  # the design's core invariant, verified instead of assumed
        for key in ("seed", "n", "subject_index", "order", "field", "block"):
            if ra[k][key] != rb[k][key]:
                raise SystemExit(f"hx: pairing is broken at seed {k}: {key} differs between {a_id} and {b_id} ({ra[k][key]!r} vs {rb[k][key]!r})")
    series = {key: ([ra[k]["subject"][key] for k in common], [rb[k]["subject"][key] for k in common]) for key in ("score", "peak", "place")}
    wins = ([float(ra[k]["subject"]["place"] == 1) for k in common], [float(rb[k]["subject"]["place"] == 1) for k in common])
    first = ra[common[0]]
    out = {"a": a_id, "b": b_id, "field": first["field"], "block": first["block"], "env": env_key, "field_hash": fh, "ks": [common[0], common[-1], len(common)],
           "dropped": {"only_in_a": len(set(ra) - set(common)), "only_in_b": len(set(rb) - set(common))},
           "health": {"a": health([ra[k] for k in common]), "b": health([rb[k] for k in common])},
           "score": stats.paired_summary(*series["score"], alpha=alpha, evidence=evidence)}
    for key, data in (("peak", series["peak"]), ("place", series["place"]), ("win", wins)):
        out[key] = stats.paired_summary(*data, alpha=alpha, evidence=evidence, boot_reps=500)
    if "mean_diff" in out["score"]:  # score = peak + 10*(n+1-place), so d(score) = d(peak) - 10*d(place) exactly
        out["decomposition_residual"] = abs(out["score"]["mean_diff"] - (out["peak"]["mean_diff"] - 10 * out["place"]["mean_diff"]))
    return out


def compare(cfg: dict, spec_a: str, spec_b: str, field: str, block: str, ks: list[int] | None = None, env: str | None = None, alpha: float = 0.05, evidence: str = stats.EXPLORATORY,
            field_hash: str | None = None) -> dict:
    a_id, b_id = loader.resolve(spec_a, cfg).id, loader.resolve(spec_b, cfg).id
    return compare_rows(load_rows(field, block, bots={a_id, b_id}), a_id, b_id, ks, env, alpha, evidence, field_hash)


def percentile(sorted_vals: list[int], q: float) -> int:
    return sorted_vals[min(len(sorted_vals) - 1, int(q * len(sorted_vals)))] if sorted_vals else 0


def statistics_mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def report(field: str, block: str, env: str | None = None) -> str:
    rows = dedupe(load_rows(field, block))
    if not rows:
        return f"(no rows for {field}/{block})"
    by_bot = collections.defaultdict(list)
    for r in rows:
        if env is None or r["env"] == env:
            by_bot[(r["bot"], r["env"], r["field_hash"])].append(r)  # never pool different environments or different opponent sets
    lines = [f"{field}/{block}  [EXPLORATORY unless produced by `confirm`; one line per bot/environment/field identity; n differs per line, so compare bots only on equal n]",
             f"{'bot':46} {'env':12} {'field':12} {'n':>5} {'score':>8} {'SE':>6} {'peak':>7} {'place':>6} {'P(win)':>7} {'badact':>6} {'load!':>5} {'fbk':>4} {'vto':>4} {'p50ms':>6} {'p99ms':>6} {'maxms':>6}"]
    for (bot, e, fhash), rs in sorted(by_bot.items(), key=lambda kv: -statistics_mean([r["subject"]["score"] for r in kv[1]])):
        sc = [r["subject"]["score"] for r in rs]
        m, sd, se = stats.mean_sd_se(sc)
        lat = sorted(x for r in rs for x in r["diag"].get("lat_us", []))
        h = health(rs)
        fbk = "n/a" if h["fallbacks"] is None else str(h["fallbacks"])
        lines.append(f"{bot[:46]:46} {e:12} {fhash:12} {len(rs):5d} {m:8.1f} {se:6.1f} {statistics_mean([r['subject']['peak'] for r in rs]):7.1f} "
                     f"{statistics_mean([r['subject']['place'] for r in rs]):6.2f} {statistics_mean([float(r['subject']['place'] == 1) for r in rs]):7.3f} "
                     f"{h['bad_actions']:6d} {h['load_errors']:5d} {fbk:>4} {h['virtual_timeouts']:4d} {percentile(lat, .5) / 1000:6.2f} {percentile(lat, .99) / 1000:6.2f} {(lat[-1] if lat else 0) / 1000:6.1f}")
    return "\n".join(lines)
