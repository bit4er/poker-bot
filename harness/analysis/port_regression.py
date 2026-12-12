"""Port regression analysis (READ-ONLY): block portdev of the experiment `port_regress` (see config.json).

For each field it recomputes from the raw stored rows:
  1. IDENTITY: the standalone port against the frozen F reference (cand:m1_potodds?MARGIN=0.15) seed by seed: the port makes the same
     decisions in the same games, so score, place, peak chips and error counts must be IDENTICAL on every seed, not merely similar.
  2. Paired differences (port - X) to the M1 control, the M0 potodds_minraise snapshot and the rbb clone, with an unadjusted 95% CI and
     two-sided p (normal approximation, N >= 500); health columns: bad actions, fallbacks, guard firings, load errors, latency.
Everything here is EXPLORATORY development evidence on a fresh block; it is not a confirmation window.
Run:  ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\port_regression.py [--block portdev]   (stdout is the report)
"""
import argparse, collections, json, math, os, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
from hx import loader, runner  # noqa: E402

cfg = json.load(open(os.path.join(HARNESS, "config.json"), encoding="utf-8"))
EXP = cfg["experiments"]["port_regress"]
PORT = EXP["baseline"]
REF = "cand:m1_potodds?MARGIN=0.15"
OTHERS = [("M1 control", "cand:m1_potodds"), ("M0 potodds_minraise", "snap:potodds_minraise-f0a2959cd5b1"), ("rbb clone", "cand:rbb")]


def norm_sf2(z):
    return math.erfc(abs(z) / math.sqrt(2))


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else float("nan")


def summarise(rows):
    sc = [r["subject"]["score"] for r in rows]
    place = [r["subject"]["place"] for r in rows]
    lat = [x for r in rows for x in r["diag"].get("lat_us", [])]
    return {"n": len(rows), "mean": statistics.fmean(sc), "sd": statistics.stdev(sc), "win": sum(p == 1 for p in place) / len(rows), "place": statistics.fmean(place),
            "peak": statistics.fmean(r["subject"]["peak"] for r in rows), "bad": sum(r["subject"]["errors"] for r in rows),
            "fb": sum((r["diag"].get("module_fallbacks") or 0) for r in rows), "guard": sum((r["diag"].get("module_guard_fired") or 0) for r in rows),
            "vt": sum(r["diag"]["counts"].get("virtual_timeout", 0) for r in rows), "load": sum(bool(r["subject"]["load_error"]) for r in rows),
            "p50": pct(lat, .5) / 1000, "p99": pct(lat, .99) / 1000, "max": (max(lat) / 1000 if lat else float("nan")), "dec": len(lat)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--block", default=EXP["block"])
    ap.add_argument("--fields", default=",".join(EXP["fields"]))
    a = ap.parse_args()
    specs = {"PORT": PORT, "F reference": REF, **dict(OTHERS)}
    ids = {k: loader.resolve(s, cfg).id for k, s in specs.items()}
    print(f"port regression, block {a.block}: " + ", ".join(f"{k} = {v}" for k, v in ids.items()))
    problems = []
    for field in a.fields.split(","):
        n_want = EXP["fields"][field]
        by = collections.defaultdict(dict)
        for r in runner.iter_rows(field, a.block, bots=set(ids.values())):
            if r["block"] == a.block and r["field"] == field:
                by[r["bot"]][r["k"]] = r
        port = by[ids["PORT"]]
        ks = sorted(port)
        print(f"\n== {field}: {len(ks)} seeds for the port (wanted {n_want}), N = {port[ks[0]]['n'] if ks else '?'} entrants")
        if len(ks) != n_want:
            problems.append(f"{field}: port has {len(ks)} of {n_want} seeds")
        for name, bid in ids.items():
            rows = by[bid]
            if sorted(rows) != ks:
                problems.append(f"{field}: {name} has {len(rows)} seeds, port has {len(ks)}")
            if not all(k in rows and rows[k]["seed"] == port[k]["seed"] and rows[k]["subject_index"] == port[k]["subject_index"] and rows[k]["order"] == port[k]["order"]
                       and rows[k]["field_hash"] == port[k]["field_hash"] and rows[k]["env"] == port[k]["env"] for k in ks):
                problems.append(f"{field}: {name} is not paired with the port (seed/seat/order/field/env differ)")
        ref = by[ids["F reference"]]
        both = [k for k in ks if k in ref]
        n = len(both)
        same = lambda f: sum(f(port[k]) == f(ref[k]) for k in both)  # noqa: E731
        s_same, p_same, k_same, e_same = same(lambda r: r["subject"]["score"]), same(lambda r: r["subject"]["place"]), same(lambda r: r["subject"]["peak"]), same(lambda r: r["subject"]["errors"])
        print(f"  IDENTITY port vs F reference on {n} paired seeds: score identical {s_same}/{n}, place {p_same}/{n}, peak {k_same}/{n}, bad-action count {e_same}/{n}")
        if not (n == s_same == p_same == k_same == e_same == len(ks)):
            problems.append(f"{field}: port and F reference differ on {n - s_same} of {n} seeds")
            diff = [(k, port[k]["subject"]["score"], ref[k]["subject"]["score"]) for k in both if port[k]["subject"]["score"] != ref[k]["subject"]["score"]][:8]
            print(f"  DIFFERENT SEEDS (k, port, reference): {diff}")
        print(f"  {'bot':24s} {'mean':>7s} {'sd':>6s} {'win%':>5s} {'place':>5s} {'peak':>6s} {'bad':>3s} {'fb':>2s} {'gd':>2s} {'vt':>2s} {'ld':>2s} {'p50ms':>6s} {'p99ms':>6s} {'maxms':>6s} {'decisions':>9s}")
        for name, bid in ids.items():
            s = summarise([by[bid][k] for k in ks if k in by[bid]])
            print(f"  {name:24s} {s['mean']:7.1f} {s['sd']:6.0f} {100 * s['win']:5.1f} {s['place']:5.2f} {s['peak']:6.0f} {s['bad']:3d} {s['fb']:2d} {s['guard']:2d} {s['vt']:2d} {s['load']:2d} {s['p50']:6.2f} {s['p99']:6.1f} {s['max']:6.1f} {s['dec']:9d}")
            if name in ("PORT", "F reference") and (s["bad"] or s["fb"] or s["guard"] or s["vt"] or s["load"]):
                problems.append(f"{field}: {name} has health events {s}")
        print("  paired difference of tournament score, port - X (unadjusted 95% CI, two-sided p; EXPLORATORY):")
        for name, spec in OTHERS:
            rows = by[ids[name]]
            use = [k for k in ks if k in rows]
            d = [port[k]["subject"]["score"] - rows[k]["subject"]["score"] for k in use]
            m, se = statistics.fmean(d), statistics.stdev(d) / math.sqrt(len(d))
            dpl = statistics.fmean(rows[k]["subject"]["place"] - port[k]["subject"]["place"] for k in use)
            dpk = statistics.fmean(port[k]["subject"]["peak"] - rows[k]["subject"]["peak"] for k in use)
            dw = statistics.fmean((port[k]["subject"]["place"] == 1) - (rows[k]["subject"]["place"] == 1) for k in use)
            print(f"    port - {name:20s} {m:+8.1f}  SE {se:5.1f}  95% CI [{m - 1.96 * se:+7.0f},{m + 1.96 * se:+7.0f}]  p={norm_sf2(m / se) if se else 1.0:.4f}   peak {dpk:+6.0f}  places gained {dpl:+5.2f}  P(win) {100 * dw:+5.1f} pts")
    print("\nPROBLEMS: " + ("none" if not problems else ""))
    for p in problems:
        print("  -", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
