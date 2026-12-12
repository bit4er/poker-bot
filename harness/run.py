"""M0 experiment harness CLI. Run it with the engine venv's python from the harness directory (see README.md / run.ps1).

    python -B -s -P run.py selftest
    python -B -s -P run.py experiment smoke
    python -B -s -P run.py run --subject cand:potodds --field EX13 --block dev1 --count 100
    python -B -s -P run.py compare --a cand:potodds --b cand:rbb --field EX13 --block dev1

Everything it writes lives under this directory (hx/paths.py enforces that). It only ever READS the engine repo.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


def need_fixed_hash_seed(allow: bool):
    if sys.flags.hash_randomization and not allow:
        raise SystemExit("hx: set PYTHONHASHSEED=0 (run.ps1 does) so runs are reproducible across processes, or pass --allow-hashseed.\n"
                         "    Do NOT start python with -I or -E: they ignore PYTHONHASHSEED. Use -B -s -P.")


def cmd_snapshot(args, cfg):
    from hx import loader
    for spec in args.specs:
        b = loader.resolve(spec, cfg)
        print(f"{spec:40} -> {b.id}   sha256={b.sha256[:16]}   file={b.path}")


def cmd_lint(args, cfg):
    from hx import loader
    bad = 0
    for spec in args.specs:
        b = loader.resolve(spec, cfg)
        findings = loader.lint(b.path)
        bad += bool(findings)
        print(f"{spec}: " + ("clean" if not findings else ""))
        for f in findings:
            print("    " + f)
    return 1 if bad else 0


def guarded(cfg, fn):
    """Run fn with a before/after listing of the guarded roots (engine repo, submission repo, home .git): any change is reported."""
    from hx import ledger, memguard
    before = ledger.guard_snapshot(cfg)
    rc = 0
    try:
        rc = fn()
        rc = rc if isinstance(rc, int) and not isinstance(rc, bool) else 0  # commands return summaries (dicts) as well as exit codes
    except memguard.MemoryLow as stop:
        print(f"hx: STOPPED SAFELY, not finished: {stop}. Every completed batch is committed; run the same command again when memory is free.")
        rc = 3
    finally:
        changed = ledger.guard_verify(before)
        clean = ledger.guard_clean(changed)
        print("filesystem guard: " + ("clean, nothing was added, removed or changed outside the harness" if clean else "CHANGES DETECTED " + json.dumps(changed)[:800]))
    return rc if clean else 2


def cmd_run(args, cfg):
    from hx import ledger
    return guarded(cfg, lambda: ledger.ledgered_run(cfg, args.subject, args.field, args.block, args.start, args.count, workers=args.workers, strict=args.strict,
                                                    batch_size=args.batch_size or None))


def show_health(h: dict) -> str:
    fb = "n/a (bot exposes no counter)" if h["fallbacks"] is None else h["fallbacks"]
    text = (f"bad actions {h['bad_actions']}, load errors {h['load_errors']}, virtual timeouts {h['virtual_timeouts']}, fallbacks {fb}; "
            f"opponents: bad actions {h['opponent_bad_actions']}, load errors {h['opponent_load_errors']}")
    bad = h["bad_actions"] or h["load_errors"] or h["virtual_timeouts"] or (h["fallbacks"] or 0) or h["opponent_bad_actions"] or h["opponent_load_errors"] or h["strict_requested_but_unsupported"]
    return ("  !! " if bad else "     ") + text + (f"; --strict requested but the bot has no _STRICT hook in {h['strict_requested_but_unsupported']} runs" if h["strict_requested_but_unsupported"] else "")


def show_comparison(res: dict) -> str:
    from hx import stats
    lines = [stats.format_summary(f"{res['a']}  vs  {res['b']}   [{res['field']}/{res['block']}, seeds {res['ks'][0]}..{res['ks'][1]}, {res['ks'][2]} pairs, env {res['env']}, field {res['field_hash']}]", res["score"])]
    if res["dropped"]["only_in_a"] or res["dropped"]["only_in_b"]:
        lines.append(f"    NOTE: {res['dropped']['only_in_a']} seeds exist only for A and {res['dropped']['only_in_b']} only for B; they are not in this comparison")
    lines.append("    health A:" + show_health(res["health"]["a"]).lstrip())
    lines.append("    health B:" + show_health(res["health"]["b"]).lstrip())
    for key, label in (("peak", "peak chips"), ("place", "finishing place"), ("win", "P(win)")):
        s = res[key]
        if "mean_diff" in s:
            lines.append(f"    {label:16}: A={s['mean_a']:.3f}  B={s['mean_b']:.3f}  A-B={s['mean_diff']:+.3f} (SE {s['se']:.3f})")
    if "decomposition_residual" in res:
        lines.append(f"    check: score diff = peak diff - 10 x place diff, residual {res['decomposition_residual']:.2e}")
    return "\n".join(lines)


def cmd_compare(args, cfg):
    from hx import ledger, runner
    ledger.refuse_if_locked(args.field, args.block)
    ks = list(range(args.start, args.start + args.count)) if args.count else None
    print(show_comparison(runner.compare(cfg, args.a, args.b, args.field, args.block, ks=ks, env=args.env, alpha=args.alpha, field_hash=args.field_hash)))


def cmd_pair(args, cfg):
    from hx import ledger

    def work():
        for spec in (args.subject, args.baseline):
            ledger.ledgered_run(cfg, spec, args.field, args.block, args.start, args.count, workers=args.workers, strict=args.strict, batch_size=args.batch_size or None)
        cmd_compare(argparse.Namespace(a=args.subject, b=args.baseline, field=args.field, block=args.block, start=args.start, count=args.count, env=None, alpha=0.05, field_hash=None), cfg)

    return guarded(cfg, work)


def cmd_report(args, cfg):
    from hx import ledger, runner
    ledger.refuse_if_locked(args.field, args.block)
    print(runner.report(args.field, args.block, args.env))


def cmd_experiment(args, cfg):
    from hx import ledger, memguard, paths, runner
    exp = cfg["experiments"].get(args.name)
    if exp is None:
        raise SystemExit(f"hx: no experiment {args.name!r}; known: {', '.join(cfg['experiments'])}")
    out = []

    def say(text=""):
        print(text)
        out.append(text)

    before = ledger.guard_snapshot(cfg)
    workers = args.workers or exp.get("workers", 1)
    comparisons = len(exp["bots"]) * (2 if "cand:rbb" in exp["bots"] else 1) - (1 if "cand:rbb" in exp["bots"] else 0)
    ok, msg = ledger.green_status()
    say(f"experiment {args.name}: {exp['description']}")
    say(f"block={exp['block']}  baseline={exp['baseline']}  workers={workers}  EVERYTHING BELOW IS EXPLORATORY")
    say(f"harness validation: {'OK - ' if ok else 'WARNING - '}{msg}")
    say(f"{comparisons} score comparisons per field are printed below with UNADJUSTED intervals: expect false positives, and the top-ranked bot is a selected winner (winner's curse)")
    batch_size = args.batch_size or exp.get("batch_size") or None
    chosen = [f.strip() for f in args.fields.split(",") if f.strip()] if args.fields else list(exp["fields"])
    if any(f not in exp["fields"] for f in chosen):
        raise SystemExit(f"hx: --fields {chosen} must all be fields of experiment {args.name!r}: {list(exp['fields'])}")
    try:
        for field, count in exp["fields"].items():
            if field not in chosen:
                continue
            count = args.count or count
            bots = [exp["baseline"]] + exp["bots"]
            group = {}
            for spec in bots:
                group = ledger.ledgered_run(cfg, spec, field, exp["block"], 0, count, workers=workers, strict=args.strict, log=say, batch_size=batch_size)
            say("")
            say(runner.report(field, exp["block"]))
            say("")
            pick = dict(env=group["env"], field_hash=group["field_hash"])  # compare exactly the group that was just run, even if the block holds older ones
            for spec in exp["bots"]:
                say(show_comparison(runner.compare(cfg, spec, exp["baseline"], field, exp["block"], ks=list(range(count)), **pick)))
                if "cand:rbb" in exp["bots"] and spec != "cand:rbb":
                    say(show_comparison(runner.compare(cfg, spec, "cand:rbb", field, exp["block"], ks=list(range(count)), **pick)))
                say("")
    except memguard.MemoryLow as stop:
        say(f"hx: STOPPED SAFELY, experiment {args.name} is NOT finished: {stop}. Every completed batch is committed; run the same command again when memory is free.")
        ledger.append("experiment_stopped", name=args.name, reason=str(stop))
        return 3
    changed = ledger.guard_verify(before)
    clean = ledger.guard_clean(changed)
    say(f"filesystem guard over {list(changed)}: " + ("no file was added, removed or changed" if clean else f"CHANGES DETECTED {json.dumps(changed)[:500]}"))
    ledger.append("experiment_end", name=args.name, fields=chosen, guard_clean=clean)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = paths.write_text(HERE / "reports" / f"{args.name}-{stamp}.txt", "\n".join(out) + "\n")
    print(f"report written to {path}")
    return 0 if clean else 1


def cmd_audit(args, cfg):
    """READ-ONLY (no lock, nothing written): for every (field, bot) of a named experiment, how many of the wanted seeds are stored AND
    re-verify as complete tournaments of exactly that seed, how many stored rows are rejected, how many belong to a batch that never
    committed, and how many seeds a resume would still have to run."""
    from hx import loader, memguard, runner
    from hx.engine import fingerprint
    exp = cfg["experiments"].get(args.name)
    if exp is None:
        raise SystemExit(f"hx: no experiment {args.name!r}; known: {', '.join(cfg['experiments'])}")
    env = runner.env_id(cfg, fingerprint(cfg["engine_repo"])["sha256"], False)
    print(f"audit of experiment {args.name} (block {exp['block']}); {memguard.snapshot()}")
    unfinished = 0
    for field, count in exp["fields"].items():
        count = args.count or count
        fd = runner.field_def(cfg, field)
        bots = runner.field_bots(cfg, fd)
        fh = runner.field_identity(fd, bots)
        live = " (a LIVE process holds the lock)" if runner.lock_is_live(field, exp["block"]) else ""
        print(f"\n{field}/{exp['block']}: wanted seeds 0..{count - 1}, field {fh}{live}")
        print(f"  {'bot':54} {'verified':>9} {'rejected':>8} {'uncommitted':>11} {'unbatched':>9} {'to run':>7}  status")
        for spec in [exp["baseline"]] + exp["bots"]:
            subject = loader.resolve(spec, cfg)
            scan = runner.scan_stored(subject, bots, fd, field, exp["block"], list(range(count)), env, fh)
            todo = count - len(scan["accepted"])
            unfinished += bool(todo)
            status = "COMPLETE" if not todo else ("NOT STARTED" if not scan["accepted"] and not scan["rejected"] and not scan["replay"] else "PARTIAL")
            print(f"  {subject.id[:54]:54} {len(scan['accepted']):9d} {len(scan['rejected']):8d} {len(scan['replay']):11d} {scan['legacy']:9d} {todo:7d}  {status}")
    print(f"\n{unfinished} (field, bot) jobs still have seeds to run. 'unbatched' rows predate the batch records and are accepted on row-level verification only.")
    return 0


def cmd_register(args, cfg):
    from hx import ledger
    print(json.dumps(ledger.register(cfg, args.id, args.subject, args.baseline, args.field, args.block, args.start, args.count, args.alpha, args.hypothesis), indent=2))


def cmd_confirm(args, cfg):
    from hx import ledger

    def work():
        rec = ledger.confirm(cfg, args.id, workers=args.workers)
        print(show_comparison(rec["summary"]))
        if rec["health_warnings"]:
            print("!! HEALTH WARNINGS (a bot misbehaved during the confirmatory window; read before believing the verdict): " + "; ".join(rec["health_warnings"]))
        print(f"attempt {rec['attempt']} for this (candidate, baseline, field); alpha is not adjusted for other attempts")

    return guarded(cfg, work)


def cmd_selftest(args, cfg):
    from hx import selftest
    return selftest.main(cfg, quick=args.quick)


def cmd_digest(args, cfg):
    """Used by selftest: play the first N seeds without storing anything and print one hash of the deterministic results."""
    from hx import selftest
    print(selftest.digest(cfg, args.subject, args.field, args.block, args.count))


def main(argv=None):
    p = argparse.ArgumentParser(prog="run.py", description=__doc__.splitlines()[0])
    p.add_argument("--config", default=None)
    p.add_argument("--allow-hashseed", action="store_true", help="skip the PYTHONHASHSEED=0 check (only the hash-seed variance test needs this)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("selftest", help="validation suite; touches only the harness directory")
    s.add_argument("--quick", action="store_true")
    s.set_defaults(fn=cmd_selftest)

    s = sub.add_parser("digest", help=argparse.SUPPRESS)
    s.add_argument("--subject", required=True)
    s.add_argument("--field", required=True)
    s.add_argument("--block", required=True)
    s.add_argument("--count", type=int, required=True)
    s.set_defaults(fn=cmd_digest)

    s = sub.add_parser("snapshot", help="snapshot bot specs and print their ids")
    s.add_argument("specs", nargs="+")
    s.set_defaults(fn=cmd_snapshot)

    s = sub.add_parser("lint", help="static checks for the traps found in the audit")
    s.add_argument("specs", nargs="+")
    s.set_defaults(fn=cmd_lint)

    def window(s):
        s.add_argument("--field", required=True)
        s.add_argument("--block", required=True)
        s.add_argument("--start", type=int, default=0)
        s.add_argument("--count", type=int, required=True)
        s.add_argument("--workers", type=int, default=1)
        s.add_argument("--batch-size", dest="batch_size", type=int, default=0, help="seeds per committed batch (default: config.json batch_size)")
        s.add_argument("--strict", action="store_true", help="set _STRICT in candidates so internal fallbacks re-raise and show up as bad actions")

    s = sub.add_parser("run", help="run one bot in the subject seat over a seed window (resumable)")
    s.add_argument("--subject", required=True)
    window(s)
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("pair", help="run a subject and a baseline on the same seeds, then compare")
    s.add_argument("--subject", required=True)
    s.add_argument("--baseline", required=True)
    window(s)
    s.set_defaults(fn=cmd_pair)

    s = sub.add_parser("compare", help="paired comparison of two bots already run on the same seeds (always EXPLORATORY)")
    s.add_argument("--a", required=True)
    s.add_argument("--b", required=True)
    s.add_argument("--field", required=True)
    s.add_argument("--block", required=True)
    s.add_argument("--start", type=int, default=0)
    s.add_argument("--count", type=int, default=0)
    s.add_argument("--env", default=None, help="choose an environment when the two bots share several")
    s.add_argument("--field-hash", dest="field_hash", default=None, help="choose a field identity when the two bots share several")
    s.add_argument("--alpha", type=float, default=0.05)
    s.set_defaults(fn=cmd_compare)

    s = sub.add_parser("report", help="table of every bot run on a field/block")
    s.add_argument("--field", required=True)
    s.add_argument("--block", required=True)
    s.add_argument("--env", default=None)
    s.set_defaults(fn=cmd_report)

    s = sub.add_parser("experiment", help="run a named experiment from config.json")
    s.add_argument("name")
    s.add_argument("--count", type=int, default=0, help="override the seed count of every field")
    s.add_argument("--workers", type=int, default=0)
    s.add_argument("--batch-size", dest="batch_size", type=int, default=0, help="seeds per committed batch (default: the experiment's, else config.json batch_size)")
    s.add_argument("--fields", default="", help="comma-separated subset of the experiment's fields to run now (default: all); lets each field use its own --workers")
    s.add_argument("--strict", action="store_true")
    s.set_defaults(fn=cmd_experiment)

    s = sub.add_parser("audit", help="READ-ONLY status of a named experiment: which stored seeds are verified, rejected or uncommitted, and what a resume would run")
    s.add_argument("name")
    s.add_argument("--count", type=int, default=0, help="override the seed count of every field")
    s.set_defaults(fn=cmd_audit)

    s = sub.add_parser("register", help="pre-register a confirmatory comparison (block must be named confirm*)")
    s.add_argument("--id", required=True)
    s.add_argument("--subject", required=True)
    s.add_argument("--baseline", required=True)
    s.add_argument("--field", required=True)
    s.add_argument("--block", required=True)
    s.add_argument("--start", type=int, default=0)
    s.add_argument("--count", type=int, required=True)
    s.add_argument("--alpha", type=float, default=0.05)
    s.add_argument("--hypothesis", required=True)
    s.set_defaults(fn=cmd_register)

    s = sub.add_parser("confirm", help="run and analyse a registered window, exactly once")
    s.add_argument("--id", required=True)
    s.add_argument("--workers", type=int, default=1)
    s.set_defaults(fn=cmd_confirm)

    args = p.parse_args(argv)
    need_fixed_hash_seed(args.allow_hashseed)
    from hx import runner
    cfg = runner.load_config(args.config)
    return args.fn(args, cfg) or 0


if __name__ == "__main__":
    sys.exit(main())
