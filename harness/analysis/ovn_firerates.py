"""How often do the OVN switches fire?  Plays tournaments of one spec in the subject seat of a field and prints the per-tournament means
of every `_stats` counter of bots/ovn_potodds.py, the share of tournaments in which each fired at least once, the mean number of hands
the subject played and its mean tournament score.

    python analysis/ovn_firerates.py --field EX13 --tournaments 60 --block ovnfire --spec "cand:ovn_potodds?VALUE_EQ=0.7"

Same machinery as analysis/verify_parity.py section B and hx.runner.play_one: derive_roster / field_bots / entrant_names, E.Tournament with
every seat (the subject included) wrapped by runner.wrap, global random reseeded per tournament. Tournament k uses the same table and seed
as run.py would for (field, block, k). The module's _stats is zeroed at the start of each tournament. One process; writes no file of its own
(loader.resolve may create the content-addressed snapshot folder of a spec it has not seen, which is how every harness run works).
"""
import argparse, json, os, random, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
from hx import loader, runner  # noqa: E402
from hx.engine import load_engine  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--field", default="EX13")
    ap.add_argument("--tournaments", type=int, default=60)
    ap.add_argument("--block", default="ovnfire")
    ap.add_argument("--spec", default="cand:ovn_potodds")
    ap.add_argument("--first", type=int, default=0, help="index of the first tournament (default 0)")
    ap.add_argument("--non-strict", action="store_true", help="load the subject with _STRICT off (default: on, so an exception is loud)")
    args = ap.parse_args(argv)

    cfg = json.load(open(os.path.join(HARNESS, "config.json"), encoding="utf-8"))
    E = load_engine(cfg["engine_repo"])
    fd = runner.field_def(cfg, args.field)
    bots = runner.field_bots(cfg, fd)
    subject = loader.resolve(args.spec, cfg)
    ks = range(args.first, args.first + args.tournaments)

    rows, scores, hands, bad = [], [], [], 0
    keys = None
    for k in ks:
        ros = runner.derive_roster(fd, args.block, k)
        names = runner.entrant_names(ros["order_specs"], {**bots, runner.SUBJECT: subject})
        ais, sub_ld = [], None
        for spec, name in zip(ros["order_specs"], names):
            ld = loader.load(E, subject if spec == runner.SUBJECT else bots[spec], strict=(not args.non_strict) if spec == runner.SUBJECT else True)
            if spec == runner.SUBJECT:
                sub_ld = ld
            ais.append((name, runner.wrap(E, ld, cfg, runner.Diag())))
        mod = sub_ld.module
        stats = getattr(mod, "_stats", None)
        if isinstance(stats, dict):
            for key in stats:  # reset in place, at the start of the tournament
                stats[key] = 0
        random.seed(f"{fd['name']}/{args.block}/{k}")
        tour = E.Tournament(ais=ais, rules=E.Rules(), seed=ros["seed"])
        tour.play()
        by_name = {r.name: r for r in tour.standings()}
        me = by_name[runner.SUBJECT]
        scores.append(me.score)
        hands.append(me.hand if me.hand is not None else max(t.hands_played() for t in tour.tables))
        bad += getattr(mod, "_fallbacks", 0) + getattr(mod, "_guard_fired", 0)
        if isinstance(stats, dict):
            keys = keys or list(getattr(mod, "_STAT_KEYS", stats))
            rows.append({key: stats.get(key, 0) for key in keys})

    n = len(scores)
    print(f"spec {args.spec}  ->  {subject.id}\nfield {args.field}, block {args.block}, tournaments {args.first}..{args.first + n - 1} ({n})")
    print(f"mean tournament score {statistics.fmean(scores):.2f} (sd {statistics.pstdev(scores):.2f}); mean hands played by the subject {statistics.fmean(hands):.1f}; fallbacks+guard firings {bad}")
    if not rows:
        print("this module has no _stats dict: nothing to report")
        return 0
    tot_hands = sum(hands)
    print(f"{'counter':<22}{'mean/tourn':>12}{'per 100 hands':>15}{'share with >=1':>16}")
    for key in keys:
        col = [r[key] for r in rows]
        print(f"{key:<22}{statistics.fmean(col):>12.2f}{100.0 * sum(col) / tot_hands:>15.2f}{sum(1 for c in col if c) / n:>16.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
