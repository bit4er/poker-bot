"""Does a single-process replay of a stored seed reproduce the stored row? READ-ONLY: nothing is written to results/ or the ledger.

Picks N stored seeds of one bot (deterministically), plays each again with the harness's own play_one in THIS process (one worker),
and compares every deterministic field with the stored compact row (runner.replay_differences: seed, roster, hands, score, place,
peak, stack, bad actions, decision counts, opponent errors). The stored rows may have been written by a many-worker run or by a run
that was later killed, so a match shows that neither the worker count nor the interruption changed what a seed produces.
Usage:  ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\replay_check.py FIELD BLOCK SPEC N   (PYTHONHASHSEED=0)
"""
import os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
from hx import loader, memguard, runner  # noqa: E402
from hx.engine import fingerprint, load_engine  # noqa: E402


def main(field, block, spec, n):
    cfg = runner.load_config()
    engine = load_engine(cfg["engine_repo"])
    fd = runner.field_def(cfg, field)
    bots = runner.field_bots(cfg, fd)
    subject = loader.resolve(spec, cfg)
    env = runner.env_id(cfg, fingerprint(cfg["engine_repo"])["sha256"], False)
    fh = runner.field_identity(fd, bots)
    stored = {r["k"]: r for r in runner.iter_rows(field, block, bots={subject.id}, env=env, fh=fh)}  # the last stored row of a seed wins, as everywhere
    if not stored:
        print(f"no stored rows of {subject.id} on {field}/{block} in this environment")
        return 2
    ks = sorted(random.Random(f"replay/{field}/{block}/{subject.id}").sample(sorted(stored), min(n, len(stored))))
    rss0 = memguard.rss_mb()
    bad, t0 = 0, time.perf_counter()
    for k in ks:
        diffs = runner.replay_differences(stored[k], runner.compact(runner.play_one(engine, cfg, bots, fd, block, k, subject, False, env)))
        if diffs:
            bad += 1
            print(f"  MISMATCH seed {k}: {diffs}")
    print(f"{field}/{block} {subject.id}: replayed {len(ks)} of {len(stored)} stored seeds with one worker in {time.perf_counter() - t0:.1f}s; "
          f"{'ALL IDENTICAL' if not bad else f'{bad} DIFFER'}; process memory {rss0:.0f} -> {memguard.rss_mb():.0f} MiB; stored seeds checked: {ks[:6]}...")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])))
