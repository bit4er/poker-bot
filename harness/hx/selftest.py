"""Validation suite. Run before trusting any experiment:  .\\run.ps1 selftest   (add --quick to skip the cross-process section).

It only writes inside the harness directory, and ends by proving that nothing in the guarded roots (the engine repo, the submission
repo, the home .git folder) changed. A full pass writes selftest/last_green.json, which `register` and `confirm` require and
`experiment` reports on. Each check prints PASS or FAIL with the evidence; any FAIL makes the exit code non-zero.

Every check here is meant to be able to fail: where a guard exists (pairing, pins, sealing, integrity), there is a negative test
that tampers with the thing being guarded and expects a refusal.
"""
from __future__ import annotations

import concurrent.futures
import dataclasses
import hashlib
import inspect
import json
import os
import random
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from . import ledger, loader, memguard, paths, runner, stats
from .engine import fingerprint, fs_manifest, load_engine, sha256_file

HERE = paths.ROOT
RESULTS = []


def check(name: str, ok: bool, detail: str = ""):
    RESULTS.append((name, bool(ok)))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""))
    return ok


def section(title: str):
    print(f"\n== {title}")


def raises(fn, exc=Exception):
    try:
        fn()
    except exc:
        return True
    except BaseException:
        return False
    return False


def adhoc(engine, cfg, entrants, seed, vt=None):
    """Play a tournament of (name, Loaded-or-callable) entrants through the harness wrapper. Returns (tournament, {name: Diag})."""
    cfg = {**cfg, **({"virtual_timeout_s": vt} if vt is not None else {})}
    ais, diags = [], {}
    for name, e in entrants:
        if callable(e):
            spec = loader.BotSpec(name, name, "example", "<inline>", "", False, name)
            e = loader.Loaded(spec, e, None, None)
        d = runner.Diag()
        diags[name] = d
        ais.append((name, runner.wrap(engine, e, cfg, d)))
    t = engine.Tournament(ais=ais, rules=engine.Rules(), seed=seed)
    t.play()
    return t, diags


def strip(row: dict) -> dict:
    """The parts of a result row that must be identical between repeat runs (wall time and latencies legitimately differ)."""
    d = {k: v for k, v in row.items() if k not in ("wall_s", "diag", "all")}
    d["diag"] = {k: v for k, v in row["diag"].items() if not k.startswith("lat")}
    d["all"] = [{k: v for k, v in e.items() if k != "lat_max_us"} for e in row["all"]]
    return d


def pyc_snapshot(cfg: dict) -> dict:
    """mtimes of every .pyc under the guarded roots, .venv included (fs_manifest skips __pycache__, so this covers what it cannot see)."""
    out = {}
    for root in ledger.guard_roots(cfg):
        for dirpath, _, filenames in os.walk(root):
            out.update({os.path.join(dirpath, f): os.stat(os.path.join(dirpath, f)).st_mtime_ns for f in filenames if f.endswith(".pyc")})
    return out


def digest(cfg: dict, spec: str, field: str, block: str, count: int) -> str:
    """One hash over the deterministic parts of `count` tournaments; compared across processes and PYTHONHASHSEED values."""
    engine = load_engine(cfg["engine_repo"])
    fd = runner.field_def(cfg, field)
    pool = runner.field_bots(cfg, fd)
    subject = loader.resolve(spec, cfg)
    env = runner.env_id(cfg, fingerprint(cfg["engine_repo"])["sha256"], False)
    rows = [{k2: v for k2, v in strip(runner.play_one(engine, cfg, pool, fd, block, k, subject, False, env)).items() if k2 != "env"} for k in range(count)]
    # the row's `env` label contains the hash-randomisation flag on purpose (so results are never pooled across settings): it is
    # excluded here because this digest asks whether the POKER OUTCOMES depend on the hash seed
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def synth_row(bot, k, score, env="E1", fh="F1", seed=None, load_error=None, errors=0, fallbacks=0):
    """A minimal result row, for testing the comparison logic on data whose right answer is known."""
    return {"bot": bot, "k": k, "env": env, "field_hash": fh, "seed": 1000 + k if seed is None else seed, "n": 13, "subject_index": k % 13, "order": ["x", "SUBJECT"],
            "field": "EX13", "block": "synthetic", "subject": {"score": score, "peak": score - 10, "place": 2 + k % 3, "errors": errors, "load_error": load_error, "strict_hook": True},
            "diag": {"counts": {}, "module_fallbacks": fallbacks}, "all": [{"name": "SUBJECT", "errors": errors, "load_error": load_error}, {"name": "x", "errors": 0, "load_error": None}]}


def main(cfg: dict, quick: bool = False) -> int:
    t_start = time.perf_counter()
    paths.inside(ledger.STAMP).unlink(missing_ok=True)  # a green stamp must come from a selftest that ran to the end, never from an earlier one
    engine = load_engine(cfg["engine_repo"])
    before = ledger.guard_snapshot(cfg)
    pyc_before = pyc_snapshot(cfg)
    bot_hashes_before = {p: sha256_file(p) for p in sorted((HERE / "bots").glob("*.py"))}
    sub_myai = Path(cfg["submission_repo"]) / "myAI.py"
    myai_before = sha256_file(sub_myai)

    # ------------------------------------------------------------------ 1
    section("1. Environment and engine")
    check("running with PYTHONHASHSEED=0 (hash randomisation off)", sys.flags.hash_randomization == 0, f"flag={sys.flags.hash_randomization}")
    check("Python 3.13 like the tournament image", sys.version_info[:2] == (3, 13), sys.version.split()[0])
    check("'myAI' and 'hxlib' are not registered in sys.modules before any bot is loaded", "myAI" not in sys.modules and "hxlib" not in sys.modules)
    sig = inspect.signature(engine.Tournament.__init__)
    check("Tournament(*, ais, rules, seed, table_size) signature (tournament.py:78)", [p for p in sig.parameters if p != "self"] == ["ais", "rules", "seed", "table_size"]
          and all(p.kind is inspect.Parameter.KEYWORD_ONLY for n, p in sig.parameters.items() if n != "self"))
    check("Result has place/name/stack/errors/peak/score (tournament.py:26-35)", {"place", "name", "stack", "errors", "peak", "score"} <= {f.name for f in dataclasses.fields(engine.tournament.Result)})
    check("score() = peak + 10*(entrants+1-place) (tournament.py:16-22)", engine.tournament.score(300, 2, 13) == 420 and engine.tournament.score(5600, 1, 28) == 5880)
    rules = engine.Rules()
    check("rules: stack 200, timeout 1 s, hands 0 = play to one winner (rules.yaml:6-8)", (rules.stack, rules.timeout, rules.hands) == (200, 1, 0))
    fp = fingerprint(cfg["engine_repo"])
    print(f"      engine sha256 {fp['sha256'][:16]}  git {fp['git']}")
    check("engine tracked files are identical to git HEAD", fp["git"]["tracked_files_differ_from_head"] is False)
    check("engine HEAD is the commit that SOURCE_NOTES.md line numbers were taken from (else re-read it)", fp["git"]["head"] == cfg["engine_pinned_head"], str(fp["git"]["head"])[:12])
    check("the engine fingerprint covers the 12 example bots (they are the opponents)", len([k for k in fp["files"] if k.startswith("examples/")]) == 12)
    import signal
    print("      note: signal.setitimer is " + ("present" if hasattr(signal, "setitimer") else "ABSENT on this OS, so the engine's 1 s limit is NOT enforced locally; the harness uses a post-hoc virtual timeout instead"))

    # ------------------------------------------------------------------ 2
    section("2. Write guard")
    check("writing into the engine repo is refused", raises(lambda: paths.write_text(Path(cfg["engine_repo"]) / "x.txt", "x"), PermissionError))
    check("path traversal out of the harness is refused", raises(lambda: paths.write_text(HERE / ".." / "escape.txt", "x"), PermissionError))
    check("a sibling folder with the same prefix is refused", raises(lambda: paths.write_text(HERE.parent / (HERE.name + "2") / "x.txt", "x"), PermissionError))
    probe_file = HERE / "selftest" / "append_probe.jsonl"
    paths.inside(probe_file).unlink(missing_ok=True)
    probe_file.parent.mkdir(parents=True, exist_ok=True)
    probe_file.write_bytes(b'{"a": 1}\n{"b": ')  # an interrupted write: no newline at the end
    paths.append_line(probe_file, '{"c": 3}')
    lines = probe_file.read_text(encoding="utf-8").splitlines()
    import contextlib
    import io
    with contextlib.redirect_stderr(io.StringIO()) as err:
        got = paths.read_jsonl(probe_file)
    check("append_line repairs an unterminated line, and read_jsonl then skips only that fragment, with a warning naming the line",
          len(lines) == 3 and lines[-1] == '{"c": 3}' and got == [{"a": 1}, {"c": 3}] and "line 2" in err.getvalue())

    # ------------------------------------------------------------------ 3
    section("3. Statistics (known answers)")
    ok = all(abs(stats.t_quantile(p, df) - ref) < 6e-4 for p, df, ref in [(0.975, 1, 12.7062), (0.975, 4, 2.7764), (0.975, 10, 2.2281), (0.975, 100, 1.9840), (0.995, 30, 2.7500)])
    check("Student-t quantiles match published tables", ok)
    check("two-sided p-value for t=2.2281, df=10 is 0.05", abs(2 * (1 - stats.t_cdf(2.2281, 10)) - 0.05) < 1e-3)
    check("pairs_needed(sd=1, delta=1) is ceil(7.849) = 8 (alpha .05, power .8)", stats.pairs_needed(1, 1) == 8)
    s = stats.paired_summary([11, 12, 13, 14, 15], [10, 10, 10, 10, 10])
    check("paired mean difference is A - B (sign convention)", s["mean_diff"] == 3.0 and stats.paired_summary([10] * 5, [11, 12, 13, 14, 15])["mean_diff"] == -3.0)
    check("SE and t interval for [1..5] are exact", abs(s["se"] - 0.7071068) < 1e-6 and abs(s["ci_t"][0] - 1.0367568) < 1e-5 and abs(s["ci_t"][1] - 4.9632432) < 1e-5)
    check("bootstrap interval is seeded (repeatable) and brackets the mean", stats.bootstrap_ci([1, 2, 3, 4, 5]) == stats.bootstrap_ci([1, 2, 3, 4, 5]) and stats.bootstrap_ci([1, 2, 3, 4, 5])[0] < 3 < stats.bootstrap_ci([1, 2, 3, 4, 5])[1])
    check("unequal lengths are rejected", raises(lambda: stats.paired_summary([1, 2], [1]), ValueError))
    check("evidence label defaults to EXPLORATORY", stats.paired_summary([1, 2, 3], [1, 2, 4])["evidence"].startswith("EXPLORATORY"))
    big_data = [random.Random(5).gauss(100, 20) + i for i in range(40)]
    s2 = stats.paired_summary([11, 12, 13, 14, 15], [10] * 5)
    check("paired_summary reports t = 4.243, df = 4, two-sided p = 0.0132 for [11..15] vs 10", abs(s2["t"] - 4.2426) < 1e-3 and s2["df"] == 4 and abs(s2["p_two_sided"] - 0.01324) < 5e-4)
    check("paired_summary counts which arm is better per pair", (s2["a_better"], s2["b_better"], s2["tied"]) == (5, 0, 0) and stats.paired_summary([1, 2, 2], [2, 2, 1])["tied"] == 1)
    pos = stats.format_summary("t", stats.paired_summary(big_data, [0] * 40))
    neg = stats.format_summary("t", stats.paired_summary([0] * 40, big_data))
    null = stats.format_summary("t", stats.paired_summary([1.0, -1.0] * 20, [0.0] * 40))
    conf = stats.format_summary("t", stats.paired_summary(big_data, [0] * 40, evidence=stats.CONFIRMATORY))
    check("verdict wording: positive and negative effects say 'excludes 0', a null effect says 'includes 0'", "t-interval excludes 0" in pos and "t-interval excludes 0" in neg and "t-interval includes 0" in null)
    check("a CONFIRMATORY summary is not labelled UNADJUSTED, an exploratory one is", "UNADJUSTED" not in conf and "CONFIRMATORY" in conf and "UNADJUSTED" in pos)
    small = stats.format_summary("t", stats.paired_summary(list(range(10)), [0] * 10))
    big_data = [random.Random(5).gauss(100, 20) + i for i in range(40)]
    big = stats.format_summary("t", stats.paired_summary(big_data, [0] * 40))
    check("fewer than 30 pairs prints NO INFERENCE; 40 pairs prints a verdict marked UNADJUSTED", "NO INFERENCE" in small and "NO INFERENCE" not in big and "UNADJUSTED" in big)
    wide = stats.paired_summary(big_data, [0] * 40, alpha=0.01)["ci_t"]
    narrow = stats.paired_summary(big_data, [0] * 40)["ci_t"]
    check("alpha is honoured (99% interval is wider than 95%)", wide[1] - wide[0] > narrow[1] - narrow[0])

    # ------------------------------------------------------------------ 4
    section("4. Fields, field sizes and seat rotation")
    examples = [f"ex:{n}" for n in loader.example_names(cfg["engine_repo"])]
    check("12 bundled example bots found", len(examples) == 12, ", ".join(e[3:] for e in examples))
    for fname, n in (("EX13", 13), ("DUP28", 28), ("DUP50", 50)):
        fd = runner.field_def(cfg, fname)
        rosters = [runner.derive_roster(fd, "selftest", k) for k in range(n)]
        check(f"{fname}: {n} entrants and the subject visits every list position 0..{n - 1} exactly once over {n} seeds",
              all(len(r["order_specs"]) == n for r in rosters) and sorted(r["subject_index"] for r in rosters) == list(range(n)))
        counts = {e: rosters[0]["opponents"].count(e) for e in examples}
        lo = (n - 1) // 12
        hi = lo + (1 if (n - 1) % 12 else 0)
        check(f"{fname}: opponents are {n - 1} examples, each between {lo} and {hi} times (balanced)", sum(counts.values()) == n - 1 and min(counts.values()) >= lo and max(counts.values()) <= hi, str(sorted(counts.values())))
        again = runner.derive_roster(fd, "selftest", 3)
        check(f"{fname}: roster and seed depend only on (field, block, k)", again == rosters[3] and rosters[3]["seed"] != rosters[4]["seed"])
        bots_f = runner.field_bots(cfg, fd)
        count_tables = -(-n // 8)
        seats_ok = True
        for k in list(range(0, n, 3)) + [n - 1]:  # the subject really lands where the engine's table dealing says it will (tournament.py:84-91)
            r = runner.derive_roster(fd, "selftest", k)
            names = runner.entrant_names(r["order_specs"], {**bots_f, runner.SUBJECT: bots_f[examples[0]]})
            t = engine.Tournament(ais=[(nm, lambda s: None) for nm in names], rules=engine.Rules(), seed=r["seed"])
            i = r["subject_index"]
            seats_ok &= t.tables[i % count_tables].match.seats[i // count_tables].name == runner.SUBJECT
        check(f"{fname}: the engine seats the subject at table (i mod tables), seat (i div tables), as the rotation assumes", seats_ok)
    seeds = {runner.tournament_seed(f, "b", 0) for f in ("EX13", "DUP28", "DUP50")} | {runner.tournament_seed("EX13", b, 0) for b in ("c", "d")}
    check("fields and blocks never share a tournament seed", len(seeds) == 5)
    bots = {s: loader.resolve(s, cfg) for s in examples}
    names = runner.entrant_names(runner.derive_roster(runner.field_def(cfg, "DUP28"), "selftest", 0)["order_specs"], {**bots, runner.SUBJECT: bots[examples[0]]})
    check("entrant names are unique and the subject is called SUBJECT", len(set(names)) == 28 and runner.SUBJECT in names)
    check("block names must be canonical lower-case (Windows file names are case-insensitive)", raises(lambda: runner.check_block("Confirm1"), SystemExit) and raises(lambda: runner.check_block("a-b"), SystemExit) and runner.check_block("m0dev") == "m0dev")

    # ------------------------------------------------------------------ 5
    section("5. Snapshots and overrides (originals are never altered)")
    p1, p2 = loader.resolve("cand:potodds", cfg), loader.resolve("cand:potodds", cfg)
    check("snapshotting is content-addressed and idempotent", p1.id == p2.id)
    snapdir = loader.SNAPSHOTS / p1.id
    manifest = json.loads((snapdir / "manifest.json").read_text(encoding="utf-8"))
    check("the snapshot carries its helper module hxlib.py", set(manifest["files"]) == {"potodds.py", "hxlib.py"}, str(sorted(manifest["files"])))
    check("snapshot files are byte-identical to the originals", all(sha256_file(snapdir / n) == sha256_file(HERE / "bots" / n) for n in manifest["files"]))
    check("the bot hash covers ALL files of the bot, helpers included (not just the main file)", p1.sha256 == loader.content_digest(manifest["files"]) and p1.sha256 != sha256_file(snapdir / "potodds.py") and p1.id.endswith(p1.sha256[:12]))
    v = loader.resolve("cand:potodds?MARGIN=0.1", cfg)
    check("an override makes a distinct snapshot with the new constant", v.id != p1.id and "MARGIN = 0.1" in Path(v.path).read_text(encoding="utf-8"))
    check("the original source still has its own value", "MARGIN = 0.05" in (HERE / "bots" / "potodds.py").read_text(encoding="utf-8"))
    check("an override of a non-existent constant is rejected", raises(lambda: loader.resolve("cand:potodds?NOPE=1", cfg), ValueError))
    check("an override of a constant that is assigned twice or augmented is rejected (a later binding would win silently)",
          raises(lambda: loader.apply_overrides("M = 1\nM = 2\n", {"M": "3"}), ValueError) and raises(lambda: loader.apply_overrides("M = 1\nM += 1\n", {"M": "3"}), ValueError)
          and loader.apply_overrides("M = 1\n", {"M": "3"}) == "M = 3\n")
    check("overrides are refused on an immutable snapshot spec", raises(lambda: loader.resolve(f"snap:{p1.id}?MARGIN=0.2", cfg), ValueError))
    ld_v = loader.load(engine, v)
    check("after loading, an override is verified to be in effect in the module", ld_v.module.MARGIN == 0.1)
    scratch = HERE / "selftest" / "tmpbot2"
    paths.write_text(scratch / "tmpbot2.py", "M = 1\nif True:\n    M = 2\n\n\ndef myAI(state):\n    return None\n")
    undone = loader.resolve(f"file:{scratch / 'tmpbot2.py'}?M=5", cfg)
    check("an override that the module undoes itself is caught at load time (not attributed to a variant that never ran)", raises(lambda: loader.load(engine, undone), RuntimeError))
    check("engine examples cannot be overridden", raises(lambda: loader.resolve("ex:call?X=1", cfg), ValueError))
    plain = loader.resolve(f"file:{scratch / 'tmpbot2.py'}", cfg)
    victim = Path(plain.path)
    original_bytes = victim.read_bytes()
    try:
        victim.write_bytes(original_bytes + b"# tampered after the snapshot was taken\n")
        check("a snapshot modified after it was taken is detected on the next resolve, by spec and by id",
              raises(lambda: loader.resolve(f"file:{scratch / 'tmpbot2.py'}", cfg), RuntimeError) and raises(lambda: loader.resolve(f"snap:{plain.id}", cfg), RuntimeError))
    finally:
        victim.write_bytes(original_bytes)
    sub = loader.resolve("submission", cfg)
    check("the submission bot is snapshotted from a read-only copy", sha256_file(sub_myai) == myai_before and Path(sub.path).read_bytes() == sub_myai.read_bytes(), sub.id)
    check("examples are loaded in place from the engine repo, never copied", Path(loader.resolve("ex:call", cfg).path).resolve() == (engine.repo / "examples" / "call.py").resolve())

    # ------------------------------------------------------------------ 6
    section("6. Loading under the competition's loader")
    trap = loader.load(engine, loader.resolve("fixture:trap_dataclass", cfg))
    check("dataclass + 'from __future__ import annotations' FAILS to load unregistered (the audit's load trap)", trap.error is not None and "AttributeError" in trap.error, str(trap.error))
    import importlib.util as iu
    spec = iu.spec_from_file_location("myAI_control", loader.resolve("fixture:trap_dataclass", cfg).path)
    mod = iu.module_from_spec(spec)
    sys.modules["myAI_control"] = mod
    try:
        spec.loader.exec_module(mod)
        control = True
    except Exception:
        control = False
    finally:
        sys.modules.pop("myAI_control", None)
    check("control: the same file loads fine when registered, so the failure is the loader's, not the file's", control)
    check("a bot that fails to load plays check/fold via BotProblem each call", raises(lambda: trap.fn(None), engine.BotProblem))
    a, b = loader.load(engine, loader.resolve("cand:potodds", cfg)), loader.load(engine, loader.resolve("cand:potodds", cfg))
    check("module name is 'myAI' and it is NOT in sys.modules after loading", a.module.__name__ == "myAI" and "myAI" not in sys.modules)
    check("helper modules are forgotten after loading (fresh state for the next seat)", "hxlib" not in sys.modules)
    check("two loads of one bot are independent module objects with independent helper state", a.module is not b.module and a.module.hxlib is not b.module.hxlib and a.module.hxlib._EQ is not b.module.hxlib._EQ)
    a.module._fallbacks = 99
    check("changing one instance does not affect another", b.module._fallbacks == 0)
    check("engine examples load and expose myAI", callable(loader.load(engine, loader.resolve("ex:call", cfg)).fn))

    # ------------------------------------------------------------------ 7
    section("7. Lint (static traps)")
    check("trap fixture is flagged by lint", any("dataclasses" in f for f in loader.lint(loader.resolve("fixture:trap_dataclass", cfg).path)))
    probe = paths.write_text(HERE / "selftest" / "lint_probe.py",
                             "import random\nimport numpy\nfrom random import choice\n\ndef myAI(state):\n    try:\n        print(1)\n        return random.random()\n    except:\n        pass\n    try:\n        pass\n    except BaseException:\n        pass\n")
    found = " | ".join(loader.lint(probe))
    check("lint finds bare except, except BaseException, numpy, global random (attribute and from-import) and print",
          all(w in found for w in ("bare except", "except BaseException", "numpy", "uses the global random", "imports functions from the global random", "print()")), f"{len(loader.lint(probe))} findings")
    check("all six candidates are lint-clean", all(not loader.lint(loader.resolve(f"cand:{n}", cfg).path) for n in ("rbb", "pushfold_static", "pushfold_depth", "potodds", "potodds_minraise", "m1_potodds")))
    lintbot = HERE / "selftest" / "lintbot"
    paths.write_text(lintbot / "lintbot.py", "import lh\n\n\ndef myAI(state):\n    return lh.f()\n")
    paths.write_text(lintbot / "lh.py", "def f():\n    try:\n        return 1\n    except:\n        return 2\n")
    paths.write_text(lintbot / "alias.py", "import random as r\n\n\ndef myAI(state):\n    return r.random()\n")
    check("lint inspects helper modules too, and flags random imported under another name",
          any("lh.py" in f and "bare except" in f for f in loader.lint(lintbot / "lintbot.py")) and any("another name" in f for f in loader.lint(lintbot / "alias.py")))

    # ------------------------------------------------------------------ 8
    section("8. Sandbox JSON compatibility and the 1000-state push test (in memory; poker score is never run)")
    rng = random.Random(7)
    sb = engine.sandbox
    states = [engine.score_mod.sample_state(rng) for _ in range(1000)]
    rt = [sb.state_from_json(json.loads(json.dumps(sb.state_to_json(s)))) for s in states]

    def me_index(s):
        flags = [p is s.my_player for p in s.players]
        return flags.index(True) if flags.count(True) == 1 else -1

    check("1000 push-test states survive the JSON round trip equal, with my_player at the same index", all(x == y and me_index(x) == me_index(y) >= 0 for x, y in zip(rt, states)))
    A = engine.Action
    acts = [A.check(), A.call(), A.fold(), A.raise_by(5)]
    check("all four action kinds survive the action round trip", all(sb.action_from_json(json.loads(json.dumps(sb.action_to_json(a)))) == a for a in acts))
    check("raise_by(True) is accepted in-process but rejected by the container's validator", A.raise_by(True).amount is True and raises(lambda: sb.action_from_json(json.loads(json.dumps(sb.action_to_json(A.raise_by(True))))), engine.BotProblem))
    for name in ("rbb", "pushfold_static", "pushfold_depth", "potodds", "potodds_minraise", "m1_potodds"):
        ld = loader.load(engine, loader.resolve(f"cand:{name}", cfg), strict=True)
        failures = engine.score_mod.check_states(ld.fn)
        check(f"{name}: check_states() passes with _STRICT really on and no fallback taken", failures == [] and ld.module._STRICT is True and ld.module._fallbacks == 0, f"{len(failures)} failures: {failures[:2]}")

    # ------------------------------------------------------------------ 9
    section("9. rbb clone equals the original (fuzz + real tournaments)")
    orig, clone = loader.load(engine, loader.resolve("ex:raise_by_big_blind_unless_raised", cfg)), loader.load(engine, loader.resolve("cand:rbb", cfg))

    def outcome(fn, s):
        try:
            return ("ok", fn(s))
        except Exception as e:
            return ("exc", type(e).__name__)

    rng = random.Random(11)
    mism = sum(outcome(orig.fn, s) != outcome(clone.fn, s) for s in (engine.score_mod.sample_state(rng) for _ in range(3000)))
    check("3000 fuzz states: identical action or identical exception", mism == 0, f"{mism} mismatches")
    seen = {"n": 0, "bad": 0}

    def probe_bot(state):
        seen["n"] += 1
        a, b2 = outcome(orig.fn, state), outcome(clone.fn, state)
        seen["bad"] += a != b2
        if a[0] == "exc":
            raise RuntimeError("original raised")
        return a[1]

    for k in range(6):
        entrants = [("SUBJECT", probe_bot)] + [(n[3:], loader.load(engine, loader.resolve(n, cfg))) for n in examples if n != "ex:raise_by_big_blind_unless_raised"]
        random.Random(k).shuffle(entrants)
        adhoc(engine, cfg, entrants, seed=1000 + k)
    check("real engine states from 6 tournaments: clone always agrees", seen["n"] > 200 and seen["bad"] == 0, f"{seen['n']} decisions, {seen['bad']} disagreements")

    def mutant(s):  # a clone that is wrong on purpose: it calls where the original raises (raises are common on these states)
        r = outcome(clone.fn, s)
        return ("ok", A.call()) if r[0] == "ok" and r[1].kind.value == "raise" else r

    check("negative control: the equivalence test notices a deliberately altered clone", sum(outcome(orig.fn, s) != outcome(mutant, s) for s in (engine.score_mod.sample_state(random.Random(3)) for _ in range(500))) > 0)

    # ------------------------------------------------------------------ 10
    section("10. Error handling, bad-action classification and latency logging (fixtures, heads-up vs call)")
    hu = {"name": "SELFTEST_HU", "n": 2, "roster": ["ex:call"]}
    bots_hu = {"ex:call": loader.resolve("ex:call", cfg)}

    def fx(mode, cfg2=None, **over):
        spec = loader.resolve(f"fixture:bad_bot?MODE={mode!r}" + "".join(f",{k}={v!r}" for k, v in over.items()), cfg)
        return runner.play_one(engine, cfg2 or cfg, bots_hu, hu, "selftest", 0, spec, False, "selftest")

    expectations = {
        "raise": ("exception", "bad action: exception"), "none": ("non_action", "bad action: None"), "string": ("non_action", "bad action: str"),
        "check_always": ("check_facing_bet", "bad action: check facing a bet"), "sys_exit": ("system_exit", "SystemExit becomes a bad action in the container"),
        "bool_raise": ("json_reject", "raise_by(True) rejected by the container's validator"),
    }
    for mode, (key, why) in expectations.items():
        row = fx(mode)
        c = row["diag"]["counts"]
        check(f"fixture {mode}: counted as '{key}' ({why}); engine errors == wrapper classification", c.get(key, 0) > 0 and row["subject"]["errors"] > 0 and row["complete"], f"errors={row['subject']['errors']} counts={c}")
    row = fx("base_exc")
    c = row["diag"]["counts"]
    check("fixture base_exc: a BaseException kills the 'container'; that call and every later call are bad actions (sandbox.py:185-201)",
          c.get("base_exception") == 1 and c.get("dead_call", 0) == c["decisions"] - 1 and row["subject"]["errors"] == c["decisions"] and row["complete"], f"counts={c}")
    row = fx("fold_always")
    check("fixture fold_always: folds at to_call==0 are counted as 'fold_at_zero' and are NOT bad actions", row["diag"]["counts"].get("fold_at_zero", 0) > 0 and row["subject"]["errors"] == 0)
    row = fx("bool_raise", {**cfg, "sandbox_emulation": False})
    check("same bool raise WITHOUT sandbox emulation passes locally (shows the local/tournament discrepancy)", row["subject"]["errors"] == 0 and row["diag"]["counts"].get("raise_amount_not_plain_int", 0) > 0)
    row = fx("slow", {**cfg, "virtual_timeout_s": 0.01}, SLEEP=0.03)
    check("fixture slow: virtual timeout flagged after the fact (no setitimer on Windows)", row["diag"]["counts"].get("virtual_timeout", 0) > 0 and row["subject"]["errors"] > 0)
    row = runner.play_one(engine, cfg, bots_hu, hu, "selftest", 0, loader.resolve("fixture:trap_dataclass", cfg), False, "selftest")
    check("load-failed bot plays on as check/fold and the row records why", row["subject"]["load_error"] and row["complete"] and row["subject"]["errors"] > 0, str(row["subject"]["load_error"]))
    lat = row["diag"]["lat_us"]
    check("latency log has one entry per decision, all non-negative", len(lat) == row["diag"]["decisions"] and min(lat) >= 0 and len(row["diag"]["lat_street"]) == len(lat))
    tampered = [SimpleNamespace(name="a", place=1, score=999, peak=300), SimpleNamespace(name="b", place=2, score=210, peak=200)]
    good = [SimpleNamespace(name="a", place=1, score=320, peak=300), SimpleNamespace(name="b", place=2, score=210, peak=200)]
    check("negative control: the score/placement integrity check catches a tampered score and a repeated place",
          runner.score_problems(good, 2) == [] and len(runner.score_problems(tampered, 2)) == 1 and runner.score_problems([good[0], good[0]], 2) != [])
    real_sp, real_ee = runner.score_problems, runner.expected_errors
    play = lambda: runner.play_one(engine, cfg, bots_hu, hu, "selftest", 0, loader.resolve("ex:default", cfg), False, "selftest")
    try:
        runner.score_problems = lambda results, n: ["injected"]
        caught_score = raises(play, RuntimeError)
        runner.score_problems = real_sp
        runner.expected_errors = lambda counts: real_ee(counts) + 1
        caught_errors = raises(play, RuntimeError)
    finally:
        runner.score_problems, runner.expected_errors = real_sp, real_ee
    check("play_one aborts the run when the score check, or the engine-vs-wrapper bad-action check, is made to fail", caught_score and caught_errors and not raises(play, RuntimeError))
    check("expected_errors counts system_exit and base_exception only for sandboxed bots",
          real_ee({"exception": 2, "check_facing_bet": 1, "system_exit": 5}) == 3 and real_ee({"exception": 2, "system_exit_sandboxed": 5, "dead_call": 1}) == 8)

    # ------------------------------------------------------------------ 11
    section("11. Real tournaments: integrity, determinism, common random numbers")
    fd13 = runner.field_def(cfg, "EX13")
    pool13 = runner.field_bots(cfg, fd13)
    env = runner.env_id(cfg, fp["sha256"], False)
    rows = {}
    for name in ("rbb", "pushfold_depth", "potodds", "potodds_minraise", "m1_potodds"):
        sp = loader.resolve(f"cand:{name}", cfg)
        rows[name] = [runner.play_one(engine, cfg, pool13, fd13, "selftest", k, sp, False, env) for k in range(3)]
        again = [runner.play_one(engine, cfg, pool13, fd13, "selftest", k, sp, False, env) for k in range(3)]
        check(f"{name}: three seeds repeat exactly in-process (place, score, peak, hands, counts)", [strip(r) for r in rows[name]] == [strip(r) for r in again])
        check(f"{name}: zero bad actions, zero fallbacks, no virtual timeouts", all(r["subject"]["errors"] == 0 and r["diag"]["module_fallbacks"] == 0 and not r["diag"]["counts"].get("virtual_timeout") for r in rows[name]),
              f"p99 {1e-3 * runner.percentile(sorted(x for r in rows[name] for x in r['diag']['lat_us']), .99):.2f} ms")
    r0, r1 = rows["rbb"][0], rows["potodds"][0]
    check("two bots on the same seed get the same table, seed, seat and opponents", r0["seed"] == r1["seed"] and r0["subject_index"] == r1["subject_index"] and r0["order"] == r1["order"] and r0["field_hash"] == r1["field_hash"])
    ta, _ = adhoc(engine, cfg, [("a", loader.load(engine, loader.resolve("ex:call", cfg))), ("b", loader.load(engine, loader.resolve("ex:default", cfg)))], seed=424242)
    tb, _ = adhoc(engine, cfg, [("a", loader.load(engine, loader.resolve("ex:go_all_in", cfg))), ("b", loader.load(engine, loader.resolve("ex:call", cfg)))], seed=424242)
    check("common random numbers: same seed => same first-hand hole cards whatever the bots do", ta.tables[0].match.hands[0]["hole_cards"] == tb.tables[0].match.hands[0]["hole_cards"], str(ta.tables[0].match.hands[0]["hole_cards"]))
    check("latency is logged for every decision of the MC candidate, and the numbers are plausible",
          all(r["diag"]["lat_n"] == r["diag"]["decisions"] for r in rows["potodds"]) and sum(r["diag"]["lat_n"] for r in rows["potodds"]) > 20
          and 0 < max(r["diag"]["lat_max_us"] for r in rows["potodds"]) < 2_000_000,
          f"{sum(r['diag']['lat_n'] for r in rows['potodds'])} decisions, max {max(r['diag']['lat_max_us'] for r in rows['potodds']) / 1000:.1f} ms")
    for fname in ("DUP28", "DUP50"):
        fd = runner.field_def(cfg, fname)
        row = runner.play_one(engine, cfg, runner.field_bots(cfg, fd), fd, "selftest", 5, loader.resolve("cand:rbb", cfg), False, env)
        check(f"{fname}: a full multi-table tournament completes with {fd['n']} entrants and exactly one winner holding {fd['n'] * 200} chips", row["n"] == fd["n"] and row["complete"] and len(row["all"]) == fd["n"], f"{row['hands']} hands, {row['wall_s']} s")

    # ------------------------------------------------------------------ 12
    section("12. Result store, resume, and the comparison logic (negative tests on synthetic rows)")
    paths.inside(runner.results_path("EX13", "selftest")).unlink(missing_ok=True)  # start from nothing so the resume test can fail
    out1 = runner.run_many(cfg, "cand:rbb", "EX13", "selftest", [0, 1, 2], log=lambda *a: None)
    out2 = runner.run_many(cfg, "cand:rbb", "EX13", "selftest", [0, 1, 2], log=lambda *a: None)
    check("first run executes 3 tournaments, an identical re-run executes none (resume)", out1["ran"] == 3 and out2["ran"] == 0 and out2["skipped"] == 3)
    out3 = runner.run_many(cfg, "cand:rbb", "EX13", "selftest", [0, 1, 2, 3], log=lambda *a: None)
    check("extending the window runs only the new seed", out3["ran"] == 1 and out3["skipped"] == 3)
    runner.run_many(cfg, "cand:potodds", "EX13", "selftest", [0, 1, 2], log=lambda *a: None)
    real = runner.compare(cfg, "cand:potodds", "cand:rbb", "EX13", "selftest", ks=[0, 1, 2])
    check("compare() on stored rows: exploratory label, health reported, decomposition exact", real["score"]["evidence"].startswith("EXPLORATORY") and real["decomposition_residual"] < 1e-9 and real["health"]["a"]["fallbacks"] == 0)
    # synthetic rows with a known answer, stored in a shuffled order
    ks = list(range(40))
    a_rows = [synth_row("A", k, 1000 + 7 * k * k % 97 + 100) for k in ks]
    b_rows = [synth_row("B", k, 500 + 13 * k % 89) for k in ks]
    shuffled = a_rows + b_rows
    random.Random(1).shuffle(shuffled)
    res = runner.compare_rows(shuffled, "A", "B")
    d_true = [x["subject"]["score"] - y["subject"]["score"] for x, y in zip(a_rows, b_rows)]
    d_wrong = [x["subject"]["score"] - y["subject"]["score"] for x, y in zip(a_rows, reversed(b_rows))]
    check("pairing is by seed, whatever the storage order: mean AND SE equal the true per-seed differences", abs(res["score"]["mean_diff"] - statistics.fmean(d_true)) < 1e-9
          and abs(res["score"]["se"] - statistics.stdev(d_true) / len(d_true) ** 0.5) < 1e-9 and abs(statistics.stdev(d_true) - statistics.stdev(d_wrong)) > 1)
    check("duplicate rows (two overlapping runs) are counted once", runner.compare_rows(shuffled + a_rows, "A", "B")["score"]["n"] == 40 and len(runner.dedupe(shuffled + a_rows)) == 80)
    other_env = [synth_row("B", k, 500, env="E2") for k in ks]
    check("arms from different environments are refused, not silently paired", raises(lambda: runner.compare_rows(a_rows + other_env, "A", "B"), SystemExit))
    other_field = [synth_row("B", k, 500, fh="F2") for k in ks]
    check("arms from different field identities (e.g. an edited opponent) are refused", raises(lambda: runner.compare_rows(a_rows + other_field, "A", "B"), SystemExit))
    bad_seed = [synth_row("B", k, 500, seed=(5 if k == 7 else None)) for k in ks]
    check("a seed mismatch on any single pair is refused", raises(lambda: runner.compare_rows(a_rows + bad_seed, "A", "B"), SystemExit))
    check("a partial window is refused when seeds are requested explicitly", raises(lambda: runner.compare_rows(a_rows + b_rows[:30], "A", "B", ks=ks), SystemExit))
    part = runner.compare_rows(a_rows + b_rows[:30], "A", "B")
    check("an implicit comparison reports how many seeds it dropped", part["ks"][2] == 30 and part["dropped"]["only_in_a"] == 10)
    sick = runner.compare_rows([synth_row("A", k, 900, load_error="boom" if k < 5 else None, errors=3 if k < 5 else 0) for k in ks] + b_rows, "A", "B")
    check("a bot that failed to load, or made bad actions, is flagged in the comparison health", sick["health"]["a"]["load_errors"] == 5 and sick["health"]["a"]["bad_actions"] == 15)
    nofb = runner.compare_rows([dict(r, diag={"counts": {}, "module_fallbacks": None}) for r in a_rows] + b_rows, "A", "B")
    check("a bot without a fallback counter reports n/a, not zero", nofb["health"]["a"]["fallbacks"] is None)
    for key, val in (("order", ["y", "SUBJECT"]), ("subject_index", 99), ("n", 14), ("field", "OTHER"), ("block", "other")):
        bad_pair = [dict(synth_row("B", k, 500), **{key: val}) if k == 7 else synth_row("B", k, 500) for k in ks]
        check(f"a mismatch of '{key}' on a single pair is refused", raises(lambda bad_pair=bad_pair: runner.compare_rows(a_rows + bad_pair, "A", "B"), SystemExit))
    two_env = a_rows + b_rows + [synth_row("A", k, 700, env="E2") for k in ks] + [synth_row("B", k, 400, env="E2") for k in ks]
    check("two shared environments: refused by default, and --env picks the right group (E2 differs by exactly 300)",
          raises(lambda: runner.compare_rows(two_env, "A", "B"), SystemExit) and runner.compare_rows(two_env, "A", "B", env="E2")["score"]["mean_diff"] == 300
          and runner.compare_rows(two_env, "A", "B", env="E1")["score"]["mean_diff"] != 300)
    two_field = a_rows + b_rows + [synth_row("A", k, 900, fh="F2") for k in ks] + [synth_row("B", k, 100, fh="F2") for k in ks]
    check("two shared field identities in ONE environment: refused by default, and field_hash picks the right group (F2 differs by exactly 800)",
          raises(lambda: runner.compare_rows(two_field, "A", "B", env="E1"), SystemExit) and runner.compare_rows(two_field, "A", "B", field_hash="F2")["score"]["mean_diff"] == 800)
    windows = ([synth_row("A", k, 1000) for k in range(40)] + [synth_row("B", k, 500) for k in range(40)]
               + [synth_row("A", k, 2000, env="E2") for k in range(40, 80)] + [synth_row("B", k, 500, env="E2") for k in range(40, 80)])
    check("the requested seeds decide between groups: seeds 40..79 resolve to the group that holds them, 0..39 to the other",
          runner.compare_rows(windows, "A", "B", ks=list(range(40, 80)))["score"]["mean_diff"] == 1500 and runner.compare_rows(windows, "A", "B", ks=list(range(40)))["score"]["mean_diff"] == 500
          and raises(lambda: runner.compare_rows(windows, "A", "B", ks=list(range(30, 50))), SystemExit))
    first, second = synth_row("A", 0, 111), synth_row("A", 0, 222)
    check("dedupe keeps the LAST row per (bot, k, env, field) and keeps other environments and fields apart",
          [r["subject"]["score"] for r in runner.dedupe([first, second])] == [222] and len(runner.dedupe([first, synth_row("A", 0, 1, env="E2"), synth_row("A", 0, 1, fh="F2")])) == 3)
    rp = runner.results_path("EX13", "selftest_report")
    paths.inside(rp).unlink(missing_ok=True)
    for r in [synth_row("A", k, 500) for k in range(5)] + [synth_row("A", k, 900, fh="F2") for k in range(3)]:
        paths.append_line(rp, json.dumps(r))
    report_text = runner.report("EX13", "selftest_report")
    paths.inside(rp).unlink(missing_ok=True)
    a_lines = [ln for ln in report_text.splitlines() if ln.startswith("A ")]
    check("report keeps different field identities on separate lines instead of pooling them", len(a_lines) == 2 and any(" 5 " in ln and "500.0" in ln for ln in a_lines) and any(" 3 " in ln and "900.0" in ln for ln in a_lines), str(a_lines))
    check("a block named confirm* is refused for exploratory runs", raises(lambda: ledger.ledgered_run(cfg, "cand:rbb", "EX13", "confirm_x", 0, 1), SystemExit))
    check("report and compare are sealed on a confirm* block with no confirm_result", raises(lambda: ledger.refuse_if_locked("EX13", "confirm_nothing_here"), SystemExit))

    # ------------------------------------------------------------------ 13
    section("13. Pre-registration and confirmatory analysis (private ledger, negative tests)")
    real_ledger, real_stamp = ledger.LEDGER, ledger.STAMP
    ledger.LEDGER = HERE / "selftest" / "ledger_test.jsonl"
    ledger.STAMP = HERE / "selftest" / "stamp_test.json"
    for p in (ledger.LEDGER, ledger.STAMP, runner.results_path("EX13", "confirm_selftest"), runner.results_path("EX13", "confirm_selftest2"), runner.results_path("EX13", "confirm_selftest3")):
        paths.inside(p).unlink(missing_ok=True)
    tmp = HERE / "selftest" / "tmpbot"
    paths.write_text(tmp / "tmphelper.py", "BONUS = 1\n")
    paths.write_text(tmp / "tmpbot.py", "import tmphelper\nfrom poker.action import Action\n\n\ndef myAI(state):\n    me = state.my_player\n    return Action.check() if me.chips_bet >= max(p.chips_bet for p in state.players) else Action.fold()\n")
    tmp_spec = f"file:{tmp / 'tmpbot.py'}"
    try:
        check("the harness refuses to register or confirm until a green selftest stamp matches the current code", not ledger.green_status()[0] and raises(lambda: ledger.register(cfg, "g0", "cand:rbb", "ex:default", "EX13", "confirm_selftest", 0, 40, 0.05, "h"), SystemExit))
        ledger.write_green_stamp(1)
        ok_before = ledger.green_status()[0]
        stamp = json.loads(ledger.STAMP.read_text(encoding="utf-8"))
        stamp["code_sha256"] = "0" * 64
        paths.write_text(ledger.STAMP, json.dumps(stamp))
        check("a green stamp is accepted for the current code and rejected for any other", ok_before and not ledger.green_status()[0])
        reg_args = dict(min_count=3, check_green=False)
        check("registration outside a confirm* block is refused", raises(lambda: ledger.register(cfg, "t0", "cand:rbb", "ex:default", "EX13", "dev", 0, 3, 0.05, "h", **reg_args), SystemExit))
        check("alpha outside (0,1) is refused", all(raises(lambda a_=a_: ledger.register(cfg, "ta", "cand:rbb", "ex:default", "EX13", "confirm_selftest", 0, 3, a_, "h", **reg_args), SystemExit) for a_ in (0, 1, 7, -0.1)))
        check("a window smaller than the minimum number of pairs is refused", raises(lambda: ledger.register(cfg, "tb", "cand:rbb", "ex:default", "EX13", "confirm_selftest", 0, 3, 0.05, "h", check_green=False), SystemExit))
        ledger.register(cfg, "t1", "cand:rbb", "ex:default", "EX13", "confirm_selftest", 0, 3, 0.01, "rbb beats default", **reg_args)
        check("an overlapping window cannot be registered twice", raises(lambda: ledger.register(cfg, "t2", "cand:rbb", "ex:default", "EX13", "confirm_selftest", 2, 3, 0.05, "h", **reg_args), SystemExit))
        check("results are sealed between register and confirm", raises(lambda: ledger.refuse_if_locked("EX13", "confirm_selftest"), SystemExit))
        check("confirm without registration is refused", raises(lambda: ledger.confirm(cfg, "nope", check_green=False), SystemExit))
        rec = ledger.confirm(cfg, "t1", log=lambda *a: None, check_green=False)
        check("confirm runs exactly the registered window, labels it CONFIRMATORY, and uses the REGISTERED alpha (0.01)",
              rec["summary"]["score"]["n"] == 3 and rec["summary"]["score"]["evidence"].startswith("CONFIRMATORY") and rec["summary"]["score"]["alpha"] == 0.01)
        ledger.refuse_if_locked("EX13", "confirm_selftest")  # must not raise any more
        check("after confirm_result exists the block is unsealed, and a second analysis is refused", raises(lambda: ledger.confirm(cfg, "t1", log=lambda *a: None, check_green=False), SystemExit))
        # tamper tests: change something that was pinned, after register
        ledger.register(cfg, "t3", tmp_spec, "ex:default", "EX13", "confirm_selftest2", 0, 3, 0.05, "tamper helper", **reg_args)
        paths.write_text(tmp / "tmphelper.py", "BONUS = 2\n")  # only the HELPER changes; the main file is identical
        check("editing a helper module after register makes confirm refuse (a main-file-only pin would have missed it)", raises(lambda: ledger.confirm(cfg, "t3", log=lambda *a: None, check_green=False), SystemExit)
              and not runner.results_path("EX13", "confirm_selftest2").exists())
        ledger.register(cfg, "t4", "cand:rbb", "ex:default", "EX13", "confirm_selftest3", 0, 3, 0.05, "tamper field", **reg_args)
        cfg2 = json.loads(json.dumps(cfg))
        cfg2["fields"]["EX13"]["description"] = "edited after registration"
        check("editing the field definition after register makes confirm refuse", raises(lambda: ledger.confirm(cfg2, "t4", log=lambda *a: None, check_green=False), SystemExit))
        cfg3 = json.loads(json.dumps(cfg))
        cfg3["virtual_timeout_s"] = 0.5
        check("changing the timeout setting after register makes confirm refuse", raises(lambda: ledger.confirm(cfg3, "t4", log=lambda *a: None, check_green=False), SystemExit))
        check("repeat attempts at the same (candidate, baseline, field) are counted: t1 and t4 came first, so t5 is attempt 3",
              ledger.register(cfg, "t5", "cand:rbb", "ex:default", "EX13", "confirm_selftest4", 0, 3, 0.05, "again", **reg_args)["attempt"] == 3)
        check("the attempt count survives an edit of the candidate (it is keyed on the spec, not the content id): t3's bot was edited, this is attempt 2",
              ledger.register(cfg, "t10", tmp_spec, "ex:default", "EX13", "confirm_selftest8", 0, 3, 0.05, "same bot after edits", **reg_args)["attempt"] == 2)
        ledger.register(cfg, "t6", "cand:rbb", "ex:default", "EX13", "confirm_selftest", 10, 3, 0.05, "a later window on an already analysed block", **reg_args)
        check("a block is sealed again while ANY registered window on it is unanalysed (sealing is per registration, not per block)", raises(lambda: ledger.refuse_if_locked("EX13", "confirm_selftest"), SystemExit))
        ledger.register(cfg, "t7", "cand:rbb", "ex:default", "EX13", "confirm_selftest5", 0, 3, 0.05, "pins", **reg_args)
        reg7 = next(e for e in ledger.read() if e["event"] == "register" and e["id"] == "t7")
        ledger.verify_pins(cfg, reg7)  # everything intact: must not raise
        real_fp, real_code = ledger.fingerprint, ledger.code_sha256
        try:
            ledger.fingerprint = lambda repo: {"sha256": "0" * 64, "files": {}, "git": {}}
            engine_pin = raises(lambda: ledger.verify_pins(cfg, reg7), SystemExit)
            ledger.fingerprint = real_fp
            ledger.code_sha256 = lambda: "0" * 64
            code_pin = raises(lambda: ledger.verify_pins(cfg, reg7), SystemExit)
        finally:
            ledger.fingerprint, ledger.code_sha256 = real_fp, real_code
        cfg4 = json.loads(json.dumps(cfg))
        cfg4["sandbox_emulation"] = False
        check("each remaining pin is enforced on its own: engine sources, harness code, emulation setting", engine_pin and code_pin and raises(lambda: ledger.verify_pins(cfg4, reg7), SystemExit))
        check("confirm itself (not only register) requires a green selftest for the current code", raises(lambda: ledger.confirm(cfg, "t7", log=lambda *a: None), SystemExit)
              and not runner.results_path("EX13", "confirm_selftest5").exists())
        ledger.register(cfg, "t8", "cand:rbb", tmp_spec, "EX13", "confirm_selftest6", 0, 3, 0.05, "baseline helper tamper", **reg_args)
        paths.write_text(tmp / "tmphelper.py", "BONUS = 3\n")
        check("editing a helper of the BASELINE after register also makes confirm refuse", raises(lambda: ledger.confirm(cfg, "t8", log=lambda *a: None, check_green=False), SystemExit)
              and not runner.results_path("EX13", "confirm_selftest6").exists())
        stray = runner.results_path("EX13", "confirm_selftest7")
        paths.inside(stray).unlink(missing_ok=True)
        paths.append_line(stray, json.dumps(synth_row("A", 1, 1)))
        stray_refused = raises(lambda: ledger.register(cfg, "t9", "cand:rbb", "ex:default", "EX13", "confirm_selftest7", 0, 3, 0.05, "h", **reg_args), SystemExit)
        paths.inside(stray).unlink(missing_ok=True)
        check("a window that already holds result rows is not fresh and cannot be registered", stray_refused)
    finally:
        ledger.LEDGER, ledger.STAMP = real_ledger, real_stamp

    # ------------------------------------------------------------------ 14
    if not quick:
        section("14. Cross-process determinism, hash-seed independence, parallel parity")
        digests = {}
        for hs in ("0", "1", "4242"):
            for spec in ("cand:potodds", "cand:pushfold_depth", "cand:rbb"):
                env_vars = {**os.environ, "PYTHONHASHSEED": hs, "PYTHONDONTWRITEBYTECODE": "1", "GIT_OPTIONAL_LOCKS": "0"}
                out = subprocess.run([sys.executable, "-B", "-s", "-P", str(HERE / "run.py"), "--allow-hashseed", "digest", "--subject", spec, "--field", "EX13", "--block", "selftest", "--count", "3"],
                                     capture_output=True, text=True, env=env_vars, cwd=str(HERE), timeout=600)
                digests[(hs, spec)] = out.stdout.strip().splitlines()[-1] if out.returncode == 0 and out.stdout.strip() else f"ERROR {out.stderr[-300:]}"
        for spec in ("cand:potodds", "cand:pushfold_depth", "cand:rbb"):
            ds = {digests[(hs, spec)] for hs in ("0", "1", "4242")}
            check(f"{spec}: identical results in three separate processes with PYTHONHASHSEED 0 / 1 / 4242", len(ds) == 1 and not next(iter(ds)).startswith("ERROR"), next(iter(ds))[:60])
        sp = loader.resolve("cand:pushfold_depth", cfg)
        serial = [strip(runner.play_one(engine, cfg, pool13, fd13, "selftest_par", k, sp, False, env)) for k in range(4)]
        with concurrent.futures.ProcessPoolExecutor(max_workers=2, initializer=runner._init_worker, initargs=(cfg, pool13, False)) as ex_pool:
            par = [strip(r) for r in ex_pool.map(runner._job, [(fd13, "selftest_par", k, sp) for k in range(4)])]
        check("2 worker processes give exactly the same rows as 1 process", serial == par)
        paths.inside(runner.results_path("EX13", "selftest_par")).unlink(missing_ok=True)
        run_serial = runner.run_many(cfg, "cand:pushfold_static", "EX13", "selftest_par", [0, 1, 2, 3], workers=1, log=lambda *a: None)
        stored_serial = sorted((r["k"], r["subject"]["score"]) for r in runner.load_rows("EX13", "selftest_par"))
        paths.inside(runner.results_path("EX13", "selftest_par")).unlink(missing_ok=True)
        run_par = runner.run_many(cfg, "cand:pushfold_static", "EX13", "selftest_par", [0, 1, 2, 3], workers=2, log=lambda *a: None)
        stored_par = sorted((r["k"], r["subject"]["score"]) for r in runner.load_rows("EX13", "selftest_par"))
        check("run_many with 2 workers stores the same rows as with 1 (the real code path, not only _job)", run_serial["ran"] == run_par["ran"] == 4 and stored_serial == stored_par)
        paths.inside(runner.results_path("EX13", "selftest_par")).unlink(missing_ok=True)
        cli_env = {**os.environ, "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1", "GIT_OPTIONAL_LOCKS": "0"}

        def cli(*args):
            return subprocess.run([sys.executable, "-B", "-s", "-P", str(HERE / "run.py"), *args], capture_output=True, text=True, env=cli_env, cwd=str(HERE), timeout=600)

        r_run = cli("run", "--subject", "cand:rbb", "--field", "EX13", "--block", "selftest", "--start", "0", "--count", "2")
        check("CLI: `run` exits 0 and reports a clean file-system guard (a command's summary must not become its exit status)", r_run.returncode == 0 and "filesystem guard: clean" in r_run.stdout, (r_run.stdout[-160:] + r_run.stderr[-160:]).strip())
        r_sealed = cli("report", "--field", "EX13", "--block", "confirm_nothing_here")
        check("CLI: `report` on a sealed confirm block exits non-zero and says it is sealed", r_sealed.returncode != 0 and "sealed" in r_sealed.stdout + r_sealed.stderr)
        r_cmp = cli("compare", "--a", "cand:rbb", "--b", "cand:potodds", "--field", "EX13", "--block", "selftest")
        check("CLI: `compare` of two arms run on the same seeds exits 0 and prints the health lines of both arms", r_cmp.returncode == 0 and "health A:" in r_cmp.stdout and "health B:" in r_cmp.stdout, (r_cmp.stdout[-160:] + r_cmp.stderr[-160:]).strip())
        ps = subprocess.run(["powershell", "-NoProfile", "-File", str(HERE / "run.ps1"), "selftest", "--quick"], capture_output=True, text=True,
                            env={**os.environ, "HX_PYTHON": str(HERE / "does_not_exist" / "python.exe")}, timeout=120)
        check("run.ps1 exits non-zero when the interpreter cannot be started (it used to exit 0)", ps.returncode != 0, f"exit {ps.returncode}")

    # ------------------------------------------------------------------ M1
    section("M1. Standalone candidate with its own evaluator (the full proofs are analysis/verify_evaluator.py and verify_parity.py)")
    m1 = loader.load(engine, loader.resolve("cand:m1_potodds", cfg), strict=True)
    M1 = m1.module
    deck52 = [engine.Card(r, s) for r in engine.Rank for s in engine.Suit]
    rng = random.Random(2026)
    mism = 0
    for _ in range(20000):
        cards = rng.sample(range(52), rng.choice((5, 6, 7, 7, 7)))
        mism += M1.unpack(M1.score(cards)) != engine.hand.evaluate([deck52[i] for i in cards])
    check("evaluator: 20,000 random 5-7 card hands decode to exactly the engine's tuple", mism == 0, f"{mism} mismatches")
    wheel = [12 * 4, 0 * 4 + 1, 1 * 4 + 2, 2 * 4 + 3, 3 * 4, 8 * 4 + 1, 11 * 4 + 2]  # A 2 3 4 5 + J K
    saved = list(M1._STRAIGHT)
    M1._STRAIGHT[:] = [0 if v == 5 else v for v in saved]  # negative control: an evaluator that forgets the wheel must be caught by this very comparison
    broken = M1.unpack(M1.score(wheel)) != engine.hand.evaluate([deck52[i] for i in wheel])
    M1._STRAIGHT[:] = saved
    check("negative control: an evaluator without the wheel is detected, and the real one agrees on the wheel", broken and M1.unpack(M1.score(wheel)) == engine.hand.evaluate([deck52[i] for i in wheel]) == (4, 5))
    check("score_checked rejects a duplicated card, too few cards and an out-of-range index", all(raises(lambda c=c: M1.score_checked(c), ValueError) for c in ([0, 0, 4, 8, 12], [0, 4, 8, 12], [0, 4, 8, 12, 52])))
    old = loader.load(engine, loader.resolve("cand:potodds_minraise", cfg), strict=True)
    rng = random.Random(5)
    states = [engine.score_mod.sample_state(rng) for _ in range(200)]
    check("200 push-test states: the same Action as the M0 potodds_minraise (engine evaluator) on every one", all(old.fn(s) == m1.fn(s) for s in states))
    twin = loader.load(engine, loader.resolve("cand:m1_potodds", cfg), strict=True)
    check("two fresh loads decide identically (no hidden state); no fallback, no guard firing", all(twin.fn(s) == m1.fn(s) for s in states) and M1._fallbacks == 0 and M1._guard_fired == 0)
    ov = loader.load(engine, loader.resolve("cand:m1_potodds?MARGIN=0.15,SHORT_BB=12.0,RANGE_PCT=40.0", cfg), strict=True)
    check("one-factor variants load through ?NAME=VALUE overrides and the override is in effect", ov.module.MARGIN == 0.15 and ov.module.SHORT_BB == 12.0 and ov.module.RANGE_PCT == 40.0 and M1.MARGIN == 0.05)
    tight = loader.load(engine, loader.resolve("cand:m1_potodds?BUDGET_S=-1.0,TRIALS_POST=400,TRIALS_PRE=400", cfg), strict=True)
    fired_state = next(s for s in (engine.score_mod.sample_state(random.Random(9 + i)) for i in range(400))
                       if len(s.community_cards) == 5 and max(p.chips_bet for p in s.players) > max(s.big_blind, s.my_player.chips_bet) and sum(not p.has_folded for p in s.players) > 1)
    action = tight.fn(fired_state)
    check("a decision past its compute deadline is counted, not hidden: a negative budget cuts the rollout short, increments _guard_fired, and still returns an Action",
          tight.module._guard_fired >= 1 and tight.module._fallbacks == 0 and isinstance(action, engine.Action) and M1._guard_fired == 0, f"guard {tight.module._guard_fired}")

    # ------------------------------------------------------------------ R
    section("R. Recovery design: streaming reads, verified batches, resume after a kill, one writer per file, safe memory stop")
    quiet = lambda *a: None
    rbb_id = loader.resolve("cand:rbb", cfg).id

    def purge(block):
        for p in (runner.results_path("EX13", block), runner.batches_path("EX13", block), runner.lock_path("EX13", block)):
            paths.inside(p).unlink(missing_ok=True)

    def stored_text(block):
        return [line for _, line in paths.iter_jsonl(runner.results_path("EX13", block), with_text=True)]

    # -- streaming reader and compact rows
    probe = HERE / "selftest" / "stream_probe.jsonl"
    paths.inside(probe).unlink(missing_ok=True)
    paths.write_text(probe, '{"a": 1, "tag": "keep"}\n{"a": 2, "tag": "skip"}\n{"a": 3, "tag": "keep"}\n{"a": 4, "tag"')  # the last line is torn
    import contextlib
    import io
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        streamed = list(paths.iter_jsonl(probe))
        filtered = list(paths.iter_jsonl(probe, contains=['"keep"']))
    check("iter_jsonl streams rows, skips a torn last line with a warning naming the line, and read_jsonl agrees", [r["a"] for r in streamed] == [1, 2, 3] and "line 4" in err.getvalue() and paths.read_jsonl(probe) == streamed)
    check("the `contains` pre-filter parses only matching lines", [r["a"] for r in filtered] == [1, 3])
    paths.inside(probe).unlink(missing_ok=True)
    full_rows = runner.load_rows("EX13", "selftest", full=True)
    compact_rows = runner.load_rows("EX13", "selftest")
    ids = sorted({r["bot"] for r in full_rows})
    if len(ids) >= 2:
        a_id, b_id = ids[0], ids[1]
        ks_common = sorted({r["k"] for r in full_rows if r["bot"] == a_id} & {r["k"] for r in full_rows if r["bot"] == b_id})[:3]
        dump = lambda rows: json.dumps(runner.compare_rows(rows, a_id, b_id, ks_common), sort_keys=True, default=str)  # serialised: an undefined statistic is NaN, and NaN != NaN as a float
        same = dump(full_rows) == dump(compact_rows) and len(ks_common) == 3
    else:
        same = False
    import tracemalloc
    tracemalloc.start()
    held_full = runner.load_rows("EX13", "selftest", full=True)
    size_full = tracemalloc.get_traced_memory()[0]
    del held_full
    tracemalloc.reset_peak()
    base = tracemalloc.get_traced_memory()[0]
    held_compact = runner.load_rows("EX13", "selftest")
    size_compact = tracemalloc.get_traced_memory()[0] - base
    tracemalloc.stop()
    check("compact rows give exactly the same paired comparison as full rows, in under 60% of the memory", same and size_compact < 0.6 * size_full, f"full {size_full // 1024} KiB -> compact {size_compact // 1024} KiB for {len(held_compact)} rows")

    # -- batches: commit records, fingerprints, resume
    purge("selftest_rec1")
    out = runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec1", list(range(6)), batch_size=2, log=quiet)
    recs = list(paths.iter_jsonl(runner.batches_path("EX13", "selftest_rec1")))
    commits = [r for r in recs if r["type"] == "batch_commit"]
    shas = {k: hashlib.sha256(t.encode()).hexdigest() for (r, t) in paths.iter_jsonl(runner.results_path("EX13", "selftest_rec1"), with_text=True) for k in [r["k"]]}
    check("6 seeds in batches of 2: 3 batch_start + 3 batch_commit records, and every committed fingerprint equals the SHA-256 of the stored line",
          out["ran"] == 6 and out["batches"] == 3 and sum(r["type"] == "batch_start" for r in recs) == 3 and len(commits) == 3
          and all(shas[int(k)] == v for c in commits for k, v in c["lines"].items()), str(out))
    again = runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec1", list(range(6)), batch_size=2, log=quiet)
    check("an identical re-run verifies the stored rows and runs nothing (no new batch records, no duplicate rows)",
          again["ran"] == 0 and again["skipped"] == 6 and again["batches"] == 0 and len(list(paths.iter_jsonl(runner.batches_path("EX13", "selftest_rec1")))) == len(recs) and len(stored_text("selftest_rec1")) == 6)

    # -- a kill in the middle of a batch
    real_play = runner.play_one
    state = {"killed": False}

    def killer(engine_, cfg_, bots_, fd_, block_, k, subject_, strict_, env_):
        if k == 3 and not state["killed"]:
            state["killed"] = True
            raise RuntimeError("simulated kill")
        return real_play(engine_, cfg_, bots_, fd_, block_, k, subject_, strict_, env_)

    purge("selftest_rec2")
    runner.play_one = killer
    try:
        died = raises(lambda: runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec2", list(range(6)), batch_size=4, log=quiet), RuntimeError)
    finally:
        runner.play_one = real_play
    recs2 = list(paths.iter_jsonl(runner.batches_path("EX13", "selftest_rec2")))
    check("a run that dies inside a batch leaves rows 0-2 stored, a batch_start and NO batch_commit, and releases its lock",
          died and len(stored_text("selftest_rec2")) == 3 and [r["type"] for r in recs2] == ["batch_start"] and not runner.lock_path("EX13", "selftest_rec2").exists())
    resumed = runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec2", list(range(6)), batch_size=4, log=quiet)
    sig = lambda block: sorted((r["k"], r["subject"]["score"], r["subject"]["place"], r["subject"]["peak"], r["hands"]) for r in runner.dedupe(runner.load_rows("EX13", block)))
    check("resume does not trust the uncommitted batch: its 3 rows are replayed, compared with the originals, and match; nothing is lost",
          resumed["replayed"] == 3 and resumed["ran"] == 6 and resumed["batches"] == 2, str(resumed))
    sig_resumed = sig("selftest_rec2")
    effective_once = len(runner.dedupe(runner.load_rows("EX13", "selftest_rec2"))) == 6 and len(stored_text("selftest_rec2")) == 9  # 3 replayed duplicates are kept as evidence
    nothing_left = runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec2", list(range(6)), batch_size=4, log=quiet)["ran"] == 0
    purge("selftest_rec2")  # the seeds depend on the block name, so the uninterrupted reference run must use the same block
    runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec2", list(range(6)), batch_size=4, log=quiet)
    check("after the resume every seed has exactly one effective observation (the replayed duplicates stay in the file) and the results equal an uninterrupted run of the same seeds",
          effective_once and nothing_left and sig_resumed == sig("selftest_rec2"))
    purge("selftest_rec4")
    state["killed"] = False
    runner.play_one = killer
    try:
        raises(lambda: runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec4", list(range(6)), batch_size=4, log=quiet), RuntimeError)
    finally:
        runner.play_one = real_play

    def liar(engine_, cfg_, bots_, fd_, block_, k, subject_, strict_, env_):
        row = real_play(engine_, cfg_, bots_, fd_, block_, k, subject_, strict_, env_)
        if k == 1:
            row["subject"]["score"] += 1
        return row

    runner.play_one = liar
    try:
        caught = raises(lambda: runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec4", list(range(6)), batch_size=4, log=quiet), RuntimeError)
    finally:
        runner.play_one = real_play
    check("negative control: a replay that does not reproduce the interrupted batch's row is an error, not a success", caught)

    # -- damaged and forged rows
    with open(runner.results_path("EX13", "selftest_rec2"), "ab") as handle:
        handle.write(b'{"bot": "torn')  # a half-written line, no newline
    grown = runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec2", list(range(8)), batch_size=4, log=quiet)
    rows_now = runner.load_rows("EX13", "selftest_rec2")
    check("a torn last line is ignored, the next write starts on a fresh line, and only the 2 missing seeds run",
          grown["ran"] == 2 and len(runner.dedupe(rows_now)) == 8 and all(text.startswith("{") for text in stored_text("selftest_rec2")))
    good = next(r for r in runner.iter_rows("EX13", "selftest_rec2", bots={rbb_id}, full=True) if r["k"] == 0)
    wrong_seed = {**good, "k": 8}
    unfinished = {**good, "k": 9, "complete": False}
    wrong_order = {**good, "k": 10, "seed": runner.derive_roster(runner.field_def(cfg, "EX13"), "selftest_rec2", 10)["seed"]}
    for forged in (wrong_seed, unfinished, wrong_order):
        paths.append_line(runner.results_path("EX13", "selftest_rec2"), json.dumps(forged, sort_keys=True))
    logs = []
    fixed = runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec2", list(range(11)), batch_size=4, log=logs.append)
    effective = {r["k"]: r for r in runner.dedupe(runner.load_rows("EX13", "selftest_rec2"))}
    check("forged rows (wrong seed, unfinished tournament, wrong roster) are rejected, reported, kept in the file as evidence, and their seeds are run again",
          fixed["rejected"] == 3 and fixed["ran"] == 3 and any("failed verification" in line for line in logs) and len(stored_text("selftest_rec2")) > 11
          and all(effective[k]["complete"] is True and effective[k]["seed"] == runner.derive_roster(runner.field_def(cfg, "EX13"), "selftest_rec2", k)["seed"] for k in (8, 9, 10)))

    # -- one writer per file
    purge("selftest_rec5")
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        lock_file = runner.lock_path("EX13", "selftest_rec5")
        paths.write_text(lock_file, f"{sleeper.pid} test\n")
        refused = raises(lambda: runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec5", [0, 1], log=quiet), SystemExit)
        check("a second writer is refused while a live process holds the file's lock, and the lock is left alone", refused and lock_file.exists() and not runner.results_path("EX13", "selftest_rec5").exists())
    finally:
        sleeper.kill()
        sleeper.wait()
    notes = []
    took = runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec5", [0, 1], log=notes.append)
    check("a lock whose owner has died is taken over with a notice, and the run proceeds", took["ran"] == 2 and any("stale lock" in n for n in notes) and not lock_file.exists())

    # -- memory stop, ledger honesty
    real_avail = memguard.available_mb
    private = HERE / "selftest" / "ledger_recovery.jsonl"
    paths.inside(private).unlink(missing_ok=True)
    real_ledger_path = ledger.LEDGER
    ledger.LEDGER = private
    purge("selftest_rec6")
    try:
        memguard.available_mb = lambda: 50.0
        refused_low = raises(lambda: ledger.ledgered_run(cfg, "cand:rbb", "EX13", "selftest_rec6", 0, 6, batch_size=2, log=quiet), memguard.MemoryLow)
        check("with too little free memory a run refuses to start: nothing is stored and NO run_start is written", refused_low and not runner.results_path("EX13", "selftest_rec6").exists() and ledger.read() == [])
        calls = {"n": 0}

        def draining():
            calls["n"] += 1
            return 8000.0 if calls["n"] <= 2 else 50.0  # fine at the start, critical after the first batch

        memguard.available_mb = draining
        stopped = raises(lambda: ledger.ledgered_run(cfg, "cand:rbb", "EX13", "selftest_rec6", 0, 6, batch_size=2, log=quiet), memguard.MemoryLow)
        recs6 = list(paths.iter_jsonl(runner.batches_path("EX13", "selftest_rec6")))
        events = ledger.read()
        check("memory dropping mid-run stops it AFTER committing the batch it was in: 2 rows stored, 1 commit, no half batch, no run_end, lock released",
              stopped and len(stored_text("selftest_rec6")) == 2 and [r["type"] for r in recs6] == ["batch_start", "batch_commit"]
              and [e["event"] for e in events] == ["run_start"] and not runner.lock_path("EX13", "selftest_rec6").exists())
        memguard.available_mb = real_avail
        finished = ledger.ledgered_run(cfg, "cand:rbb", "EX13", "selftest_rec6", 0, 6, batch_size=2, log=quiet)
        ledger.ledgered_run(cfg, "cand:rbb", "EX13", "selftest_rec6", 0, 6, batch_size=2, log=quiet)
        names = [e["event"] for e in ledger.read()]
        check("the unfinished run is noted exactly once as abandoned, the resumed run completes only the 4 missing seeds, and a further run adds no duplicate note or rows",
              finished["ran"] == 4 and finished["skipped"] == 2 and names.count("run_abandoned") == 1 and names.count("run_start") == 3 and names.count("run_end") == 2
              and len(runner.dedupe(runner.load_rows("EX13", "selftest_rec6"))) == 6 and len(stored_text("selftest_rec6")) == 6)
    finally:
        memguard.available_mb = real_avail
        ledger.LEDGER = real_ledger_path
        paths.inside(private).unlink(missing_ok=True)
    env_low = {**os.environ, "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1", "GIT_OPTIONAL_LOCKS": "0", "HX_MIN_FREE_MB": "999999999"}
    cli_low = subprocess.run([sys.executable, "-B", "-s", "-P", str(HERE / "run.py"), "run", "--subject", "cand:rbb", "--field", "EX13", "--block", "selftest_rec7", "--count", "2"],
                             capture_output=True, text=True, env=env_low, cwd=str(HERE), timeout=300)
    check("CLI: a memory stop exits with code 3 (not 0) and says it stopped safely", cli_low.returncode == 3 and "STOPPED SAFELY" in cli_low.stdout and not runner.results_path("EX13", "selftest_rec7").exists(), f"exit {cli_low.returncode}: {cli_low.stdout[-200:]}")
    cli_bad = subprocess.run([sys.executable, "-B", "-s", "-P", str(HERE / "run.py"), "run", "--subject", "cand:no_such_bot", "--field", "EX13", "--block", "selftest_rec7", "--count", "2"],
                             capture_output=True, text=True, env={**env_low, "HX_MIN_FREE_MB": "0"}, cwd=str(HERE), timeout=300)
    check("CLI: a run that fails (unknown bot) exits non-zero and stores nothing", cli_bad.returncode not in (0, None) and not runner.results_path("EX13", "selftest_rec7").exists(), f"exit {cli_bad.returncode}")

    # -- memory stays flat as committed batches accumulate
    purge("selftest_rec8")
    rss_log = []
    runner.run_many(cfg, "cand:rbb", "EX13", "selftest_rec8", list(range(96)), batch_size=12, log=lambda line: rss_log.append(line))
    rss = [float(m.group(1)) for line in rss_log for m in [re.search(r"this process (\d+) MiB", line)] if m]
    check("process memory stays flat across 8 committed batches (growth after the second batch under 40 MiB)", len(rss) == 8 and max(rss[2:]) - rss[1] < 40, f"MiB per batch: {rss}")
    check("config.json carries the recovery settings (batch size and memory limits)", cfg.get("batch_size", 0) >= 1 and cfg["resources"]["min_free_mb"] > 0 and cfg["resources"]["max_rss_mb"] > 0)
    for block in ("selftest_rec1", "selftest_rec2", "selftest_rec4", "selftest_rec5", "selftest_rec6", "selftest_rec7", "selftest_rec8"):
        purge(block)

    # ------------------------------------------------------------------ 15
    section("15. Nothing outside the harness changed")
    probe_dir = HERE / "selftest" / "guardprobe"
    for stale in ("a.txt", "b.txt", "c.txt"):
        paths.inside(probe_dir / stale).unlink(missing_ok=True)
    paths.write_text(probe_dir / "a.txt", "1")
    paths.write_text(probe_dir / "b.txt", "22")
    m0 = {str(probe_dir): fs_manifest(probe_dir)}
    paths.write_text(probe_dir / "c.txt", "3")  # added
    paths.inside(probe_dir / "a.txt").unlink()  # removed
    with open(probe_dir / "b.txt", "ab") as handle:  # changed
        handle.write(b"!")
    detected = ledger.guard_verify(m0)[str(probe_dir)]
    check("negative control: the file-system guard detects an added, a removed and a changed file",
          detected == {"added": ["c.txt"], "removed": ["a.txt"], "changed": ["b.txt"]} and not ledger.guard_clean(ledger.guard_verify(m0)))
    check("every guarded root really was listed (an empty listing would pass vacuously)", all(len(m) > 0 for m in before.values()), str({r: len(m) for r, m in before.items()}))
    changed = ledger.guard_verify(before)
    for root, d in changed.items():
        check(f"guarded root unchanged: {root}", not (d["added"] or d["removed"] or d["changed"]), json.dumps(d)[:300] if (d["added"] or d["removed"] or d["changed"]) else f"{len(before[root])} files compared")
    check("bots/*.py unchanged by the run", all(sha256_file(p) == h for p, h in bot_hashes_before.items()))
    check("submission myAI.py unchanged", sha256_file(sub_myai) == myai_before)
    check("no .pyc file was created or touched in the guarded repos (.venv included) or the harness", pyc_snapshot(cfg) == pyc_before and not any(HERE.rglob("*.pyc")))

    bad = [n for n, ok in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} checks passed in {time.perf_counter() - t_start:.1f}s" + (f"; FAILED: {bad}" if bad else ""))
    if not bad and not quick:
        ledger.write_green_stamp(len(RESULTS))
        print("green stamp written: register / confirm / experiment will now accept this version of the harness")
    elif not bad:
        print("quick run: no green stamp written (run the full selftest)")
    return 1 if bad else 0
