"""The append-only experiment ledger, pre-registration for confirmatory runs, the green-selftest stamp, and the file-system guard.

Evidence levels (hx.stats): everything is EXPLORATORY unless it was produced by `confirm`, which
  1. requires a prior `register` event for the same id, pinning the CONTENT of both bots (every file, helper modules included),
     the field definition and its opponents' content, the engine sources (examples included), the timeout/emulation settings,
     the harness code, the seed window and alpha;
  2. requires a window in a block named confirm*, never used by any earlier run or registration on that field;
  3. re-verifies every pin, runs exactly the registered window, analyses it at the registered alpha, exactly once.
Exploratory runs, and `compare`/`report`, are refused on a confirm* block until its confirm_result exists, so the window cannot be
burned or peeked at by accident.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

from . import loader, memguard, paths, runner, stats
from .engine import diff_manifest, fingerprint, fs_manifest

ROOT = paths.ROOT
LEDGER = ROOT / "ledger.jsonl"
STAMP = ROOT / "selftest" / "last_green.json"


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def append(event: str, **fields) -> dict:
    rec = {"event": event, "ts": now(), **fields}
    paths.append_line(LEDGER, json.dumps(rec, sort_keys=True, default=str))
    return rec


def read() -> list[dict]:
    return paths.read_jsonl(LEDGER)


# ---------------------------------------------------------------- is the harness itself validated?

def code_sha256() -> str:
    """Hash of everything that decides what an experiment means: hx/*.py, bots/*.py, fixtures/*.py, run.py and config.json."""
    h = hashlib.sha256()
    files = list((ROOT / "hx").glob("*.py")) + list((ROOT / "bots").glob("*.py")) + list((ROOT / "fixtures").glob("*.py")) + [ROOT / "run.py", ROOT / "config.json"]
    for p in sorted(files):
        h.update(p.relative_to(ROOT).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def stamp_facts() -> dict:
    """What the selftest passed under besides the harness code: the engine (examples included), the interpreter, the hash seed."""
    cfg = runner.load_config()
    return {"code_sha256": code_sha256(), "engine_sha256": fingerprint(cfg["engine_repo"])["sha256"], "python": sys.version, "hash_randomization": sys.flags.hash_randomization}


def write_green_stamp(checks: int):
    paths.write_text(STAMP, json.dumps({**stamp_facts(), "checks": checks, "ts": now()}, indent=2) + "\n")


def green_status() -> tuple[bool, str]:
    if not STAMP.exists():
        return False, "the selftest has not passed since the last time it was started (run .\\run.ps1 selftest)"
    stamp = json.loads(STAMP.read_text(encoding="utf-8"))
    now_facts = stamp_facts()
    for key, label in (("code_sha256", "the harness code or config"), ("engine_sha256", "the engine sources (examples included)"), ("python", "the Python interpreter"), ("hash_randomization", "the hash-seed setting")):
        if stamp.get(key) != now_facts[key]:
            return False, f"{label} changed since the last green selftest ({stamp['ts']}); run .\\run.ps1 selftest"
    return True, f"last green selftest {stamp['ts']} ({stamp['checks']} checks)"


def require_green():
    ok, msg = green_status()
    if not ok:
        raise SystemExit(f"hx: refusing: {msg}")


# ---------------------------------------------------------------- runs

def overlaps(field: str, block: str, start: int, count: int) -> list[dict]:
    hits = []
    for e in read():
        if e["event"] not in ("run_start", "register") or e.get("field") != field or e.get("block") != block:
            continue
        s, c = (e["start"], e["count"]) if e["event"] == "run_start" else (e["window"][0], e["window"][1])
        if start < s + c and s < start + count:
            hits.append(e)
    return hits


def refuse_if_locked(field: str, block: str):
    """compare/report on a confirm* block is peeking unless EVERY window registered on it has been analysed: the block is sealed
    while any registration lacks its confirm_result (which also covers a confirm that is running or crashed), and a block with no
    registration at all is sealed too."""
    if not block.startswith("confirm"):
        return
    events = read()
    registered = [e["id"] for e in events if e["event"] == "register" and e["field"] == field and e["block"] == block]
    analysed = {e["id"] for e in events if e["event"] == "confirm_result"}
    pending = [i for i in registered if i not in analysed]
    if not registered or pending:
        raise SystemExit(f"hx: {field}/{block} is sealed" + (f" until {pending} have been analysed by `confirm`" if pending else " (nothing is registered on it)"))


def close_orphans(field: str, block: str):
    """A run_start with no run_end for this result file is a run that was killed or crashed. The ledger is append-only, so it is not
    edited: one `run_abandoned` note per such run says so (once). Skipped while a live process holds the file's lock."""
    if runner.lock_is_live(field, block):
        return
    events = read()
    ended = {e["run_id"] for e in events if e["event"] == "run_end"}
    noted = {e["run_id"] for e in events if e["event"] == "run_abandoned"}
    for e in events:
        if e["event"] == "run_start" and e.get("field") == field and e.get("block") == block and e["run_id"] not in ended | noted:
            append("run_abandoned", run_id=e["run_id"], results_file=runner.results_path(field, block).name,
                   note="no run_end was ever recorded for this run (killed or crashed); every row it wrote is re-verified before use and its unfinished batch is replayed")


def ledgered_run(cfg: dict, subject_spec: str, field: str, block: str, start: int, count: int, workers: int = 1, strict: bool = False, mode: str = "exploratory", log=print,
                 batch_size: int | None = None) -> dict:
    runner.check_block(block)
    if mode != "confirmatory" and block.startswith("confirm"):
        raise SystemExit(f"hx: block {block!r} is reserved for confirmatory runs (register + confirm)")
    subject = loader.resolve(subject_spec, cfg)
    if subject.kind == "snapshot":
        for finding in loader.lint(subject.path):
            log(f"[lint] {subject.id}: {finding}")
    fp = fingerprint(cfg["engine_repo"])
    env = runner.env_id(cfg, fp["sha256"], strict)
    with runner.RunLock(runner.lock_path(field, block), log):  # taken BEFORE any ledger line is written, so a refused second run leaves no dangling run_start
        memguard.check(cfg, f"before starting {subject.id} on {field}/{block}")  # likewise: a run refused for lack of memory never started, so it writes no run_start
        close_orphans(field, block)
        run_id = f"r{sum(e['event'] == 'run_start' for e in read()) + 1:04d}-p{os.getpid()}"
        append("run_start", run_id=run_id, mode=mode, bot=subject.id, bot_spec=subject_spec, bot_sha256=subject.sha256, field=field,
               field_hash=runner.field_hash_for(cfg, field), block=block, start=start, count=count, workers=workers, strict=strict, env=env,
               batch_size=batch_size or cfg.get("batch_size", 50), engine_sha256=fp["sha256"], engine_git=fp["git"], harness_sha256=code_sha256(),
               python=sys.version.split()[0], hash_randomization=sys.flags.hash_randomization, pythonhashseed=os.environ.get("PYTHONHASHSEED"),
               virtual_timeout_s=cfg["virtual_timeout_s"], sandbox_emulation=cfg["sandbox_emulation"])
        out = runner.run_many(cfg, subject_spec, field, block, list(range(start, start + count)), workers=workers, strict=strict, log=log, batch_size=batch_size)
        append("run_end", run_id=run_id, ran=out["ran"], skipped=out["skipped"], rejected=out["rejected"], replayed=out["replayed"], wall_s=out["wall_s"],
               results_file=runner.results_path(field, block).name)
    return out


# ---------------------------------------------------------------- confirmatory workflow

def register(cfg: dict, rid: str, subject_spec: str, baseline_spec: str, field: str, block: str, start: int, count: int, alpha: float, hypothesis: str,
             min_count: int = stats.MIN_PAIRS_FOR_INFERENCE, check_green: bool = True) -> dict:
    runner.check_block(block)
    if not block.startswith("confirm"):
        raise SystemExit("hx: confirmatory blocks must be named confirm*")
    if not 0 < alpha < 1:
        raise SystemExit(f"hx: alpha must be strictly between 0 and 1, got {alpha}")
    if count < min_count:
        raise SystemExit(f"hx: a confirmatory window needs at least {min_count} pairs, got {count}")
    if check_green:
        require_green()
    events = read()
    if any(e["event"] == "register" and e["id"] == rid for e in events):
        raise SystemExit(f"hx: registration {rid!r} already exists")
    clash = overlaps(field, block, start, count)
    if clash:
        raise SystemExit(f"hx: window {field}/{block}[{start}:{start + count}] overlaps earlier use: {clash[0]}")
    stored = [r for r in runner.load_rows(field, block) if start <= r["k"] < start + count]
    if stored:
        raise SystemExit(f"hx: {len(stored)} result rows already exist inside that window; it is not fresh")
    a, b = loader.resolve(subject_spec, cfg), loader.resolve(baseline_spec, cfg)
    fp = fingerprint(cfg["engine_repo"])
    # attempts are counted on the spec strings, not the content ids: a one-byte edit of the candidate must not reset the count
    attempt = 1 + sum(e["event"] == "register" and e["subject_spec"] == subject_spec and e["baseline_spec"] == baseline_spec and e["field"] == field for e in events)
    if attempt > 1:
        print(f"hx: WARNING: this is attempt {attempt} to confirm the same hypothesis; alpha {alpha} is NOT adjusted for earlier attempts", file=sys.stderr)
    return append("register", id=rid, attempt=attempt, subject=a.id, subject_spec=subject_spec, subject_sha256=a.sha256, baseline=b.id, baseline_spec=baseline_spec,
                  baseline_sha256=b.sha256, field=field, field_hash=runner.field_hash_for(cfg, field), block=block, window=[start, count],
                  alpha=alpha, hypothesis=hypothesis, engine_sha256=fp["sha256"], harness_sha256=code_sha256(),
                  virtual_timeout_s=cfg["virtual_timeout_s"], sandbox_emulation=cfg["sandbox_emulation"])


def verify_pins(cfg: dict, reg: dict):
    """Everything register pinned must still be exactly the same, or the result would not be about what was registered."""
    for spec, bot_id, sha in ((reg["subject_spec"], reg["subject"], reg["subject_sha256"]), (reg["baseline_spec"], reg["baseline"], reg["baseline_sha256"])):
        b = loader.resolve(spec, cfg)
        if b.id != bot_id or b.sha256 != sha:
            raise SystemExit(f"hx: {spec} no longer matches its registration (now {b.id}); a file of the bot, a helper module included, changed after register")
    if fingerprint(cfg["engine_repo"])["sha256"] != reg["engine_sha256"]:
        raise SystemExit("hx: the engine sources (examples included) changed since register")
    if runner.field_hash_for(cfg, reg["field"]) != reg["field_hash"]:
        raise SystemExit("hx: the field definition or one of its opponent bots changed since register")
    if cfg["virtual_timeout_s"] != reg["virtual_timeout_s"] or cfg["sandbox_emulation"] != reg["sandbox_emulation"]:
        raise SystemExit("hx: virtual_timeout_s or sandbox_emulation changed since register")
    if code_sha256() != reg["harness_sha256"]:
        raise SystemExit("hx: the harness code or config.json changed since register")


def confirm(cfg: dict, rid: str, workers: int = 1, log=print, check_green: bool = True) -> dict:
    events = read()
    reg = next((e for e in events if e["event"] == "register" and e["id"] == rid), None)
    if reg is None:
        raise SystemExit(f"hx: no registration {rid!r}; run `register` first")
    if any(e["event"] == "confirm_result" and e["id"] == rid for e in events):
        raise SystemExit(f"hx: {rid!r} was already analysed. A confirmatory window is analysed exactly once.")
    if check_green:
        require_green()
    verify_pins(cfg, reg)
    start, count = reg["window"]
    outs = [ledgered_run(cfg, spec, reg["field"], reg["block"], start, count, workers=workers, mode="confirmatory", log=log) for spec in (reg["subject_spec"], reg["baseline_spec"])]
    # analyse exactly the (environment, field) group that was just run, even if the block holds rows from other groups
    result = runner.compare(cfg, reg["subject_spec"], reg["baseline_spec"], reg["field"], reg["block"], ks=list(range(start, start + count)),
                            alpha=reg["alpha"], evidence=stats.CONFIRMATORY, env=outs[0]["env"], field_hash=outs[0]["field_hash"])
    h = result["health"]
    warnings = [f"{arm}: {k} = {h[arm][k]}" for arm in ("a", "b") for k in ("bad_actions", "load_errors", "virtual_timeouts", "fallbacks", "opponent_bad_actions", "opponent_load_errors") if h[arm][k]]
    return append("confirm_result", id=rid, attempt=reg["attempt"], summary=result, health_warnings=warnings)


# ---------------------------------------------------------------- file-system guard (proves nothing outside the harness was written)

def guard_roots(cfg: dict) -> list[str]:
    seen, out = set(), []
    for r in [cfg["engine_repo"], cfg["submission_repo"], *cfg["guard_roots"]]:
        key = str(Path(r).resolve()).lower()
        if key not in seen:
            seen.add(key)
            out.append(str(Path(r)))
    return out


def guard_snapshot(cfg: dict) -> dict:
    return {root: fs_manifest(root) for root in guard_roots(cfg)}


def guard_verify(before: dict) -> dict:
    return {root: diff_manifest(m, fs_manifest(root)) for root, m in before.items()}


def guard_clean(changed: dict) -> bool:
    return all(not (d["added"] or d["removed"] or d["changed"]) for d in changed.values())
