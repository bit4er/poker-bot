"""M1 analysis of a development block: paired differences to the control with Holm-adjusted p-values and health columns.

Reads results/<FIELD>__<block>.jsonl (written by `run.ps1 experiment m1_screen` and `run.ps1 run`); recomputes everything from the
raw rows (the `hx.stats` module is not used), restricted to the seed window --start..--end (inclusive start, exclusive end).
Stage 1 (screen):    analyze_m1.py --start 0 --end 600 --advance          (rule R1; writes m1/advancing.json)
Stage 2 (replicate): analyze_m1.py --start 600 --end 2600 --only m1/advancing.json     (rules R2/R3; seeds 0..599 are NOT used)
Run:  ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\analyze_m1.py [options]    (stdout is the report)
"""
import argparse, collections, json, math, os, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
from hx import loader, runner  # noqa: E402  (loader: bot spec -> id stored in the rows; runner: the streaming, compacting row reader)

cfg = json.load(open(os.path.join(HARNESS, "config.json"), encoding="utf-8"))
REFS = ("snap:potodds_minraise-f0a2959cd5b1", "cand:rbb")


def norm_sf2(z):
    return math.erfc(abs(z) / math.sqrt(2))  # two-sided normal p; df >= 500 here, so the t distribution is indistinguishable


def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, running = [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(ps) - rank) * ps[i]))
        adj[i] = running
    return adj


def load_rows(field, block, lo, hi, ids):
    """Stream the result file, keeping only the wanted bots and seed window, in the harness's compact in-memory form (about 1/10 of
    the memory of the raw dicts; the numbers used here are all preserved). A later row for the same (bot, seed) replaces an earlier one."""
    by = collections.defaultdict(dict)
    for r in runner.iter_rows(field, block, bots=set(ids)):
        if r["block"] == block and r["field"] == field and lo <= r["k"] < hi:
            by[r["bot"]][r["k"]] = r
    return by


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else float("nan")


def summarise(rows, n):
    sc = [r["subject"]["score"] for r in rows]
    place = [r["subject"]["place"] for r in rows]
    lat = [x for r in rows for x in r["diag"].get("lat_us", [])]
    return {"n": len(rows), "mean": statistics.fmean(sc), "win": sum(p == 1 for p in place) / len(rows), "place": statistics.fmean(place),
            "peak": statistics.fmean(r["subject"]["peak"] for r in rows), "bonus": statistics.fmean(10 * (n + 1 - p) for p in place),
            "bad": sum(r["subject"]["errors"] for r in rows), "fb": sum((r["diag"].get("module_fallbacks") or 0) for r in rows),
            "guard": sum((r["diag"].get("module_guard_fired") or 0) for r in rows), "load": sum(bool(r["subject"]["load_error"]) for r in rows),
            "p50": pct(lat, .5) / 1000, "p99": pct(lat, .99) / 1000, "max": (max(lat) / 1000 if lat else float("nan"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--block", default="m1dev")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--end", type=int, default=600)
    ap.add_argument("--control", default="cand:m1_potodds")
    ap.add_argument("--only", help="JSON file listing the variant specs to analyse (stage 2)")
    ap.add_argument("--advance", action="store_true", help="apply rule R1 and write m1/advancing.json")
    ap.add_argument("--fields", default="EX13,DUP28,COMPETENT13_M1")
    a = ap.parse_args()
    specs = list(cfg["experiments"]["m1_screen"]["bots"])
    if a.only:
        keep = set(json.load(open(os.path.join(HARNESS, a.only), encoding="utf-8")))
        specs = [s for s in specs if s in keep or s in REFS]
    ids = {s: loader.resolve(s, cfg).id for s in [a.control] + specs}
    variants = [s for s in specs if s not in REFS]
    print(f"M1 analysis: block {a.block}, seeds {a.start}..{a.end - 1}, control {a.control} ({ids[a.control]}), {len(variants)} variants + 2 references")
    print("tests are two-sided on the paired difference of tournament scores (variant - control); Holm adjustment is over the variants within a field\n")
    verdict = collections.defaultdict(dict)  # spec -> field -> (diff, p, p_holm, health problems)
    problems = []
    for field in a.fields.split(","):
        by = load_rows(field, a.block, a.start, a.end, ids.values())
        ctrl = by[ids[a.control]]
        ks = sorted(ctrl)
        n_entrants = ctrl[ks[0]]["n"]
        print(f"== {field} (N={n_entrants}) seeds {ks[0]}..{ks[-1]} ({len(ks)} control rows)")
        if len(ks) != a.end - a.start:
            problems.append(f"{field}: control has {len(ks)} rows, expected {a.end - a.start}")
        ps, table = [], []
        for s in specs:
            rows = by.get(ids[s], {})
            have = [k for k in ks if k in rows]
            if len(have) != len(ks):
                problems.append(f"{field}: {s} has {len(have)} of {len(ks)} seeds")
            if not all(rows[k]["seed"] == ctrl[k]["seed"] and rows[k]["subject_index"] == ctrl[k]["subject_index"] and rows[k]["order"] == ctrl[k]["order"]
                       and rows[k]["field_hash"] == ctrl[k]["field_hash"] and rows[k]["env"] == ctrl[k]["env"] for k in have):
                problems.append(f"{field}: {s} is not paired with the control (seed/seat/order/field/env differ)")
            d = [rows[k]["subject"]["score"] - ctrl[k]["subject"]["score"] for k in have]
            m, se = statistics.fmean(d), statistics.stdev(d) / math.sqrt(len(d))
            p = norm_sf2(m / se) if se else 1.0
            table.append((s, summarise([rows[k] for k in have], n_entrants), m, se, p))
            if s in variants:
                ps.append(p)
        adj = dict(zip([t[0] for t in table if t[0] in variants], holm(ps)))
        base = summarise([ctrl[k] for k in ks], n_entrants)
        print(f"  {'bot':44s} {'mean':>7s} {'diff':>7s} {'SE':>5s} {'95% CI':>15s} {'p':>6s} {'p_holm':>6s} {'win%':>5s} {'place':>5s} {'peak':>6s} {'bonus':>5s} {'bad':>3s} {'fb':>2s} {'gd':>2s} {'p99ms':>6s} {'maxms':>6s}")
        print(f"  {'CONTROL ' + a.control:44s} {base['mean']:7.1f} {'':>7s} {'':>5s} {'':>15s} {'':>6s} {'':>6s} {100 * base['win']:5.1f} {base['place']:5.2f} {base['peak']:6.0f} {base['bonus']:5.0f} {base['bad']:3d} {base['fb']:2d} {base['guard']:2d} {base['p99']:6.1f} {base['max']:6.1f}")
        for s, sm, m, se, p in table:
            h = adj.get(s)
            print(f"  {s.replace('cand:m1_potodds', 'm1')[:44]:44s} {sm['mean']:7.1f} {m:+7.1f} {se:5.1f} [{m - 1.96 * se:+6.0f},{m + 1.96 * se:+6.0f}] {p:6.3f} {'' if h is None else format(h, '6.3f'):>6s} {100 * sm['win']:5.1f} {sm['place']:5.2f} {sm['peak']:6.0f} {sm['bonus']:5.0f} {sm['bad']:3d} {sm['fb']:2d} {sm['guard']:2d} {sm['p99']:6.1f} {sm['max']:6.1f}")
            if s in variants:
                verdict[s][field] = (m, p, h, sm["bad"] + sm["fb"] + sm["guard"] + sm["load"])
        print()
    if problems:
        print("PROBLEMS:")
        for pr in problems:
            print("  -", pr)
    if a.advance:
        adv = [s for s in variants if any(v[1] < 0.10 for v in verdict[s].values()) and not any(v[3] for v in verdict[s].values())]
        print(f"R1 (unadjusted p < 0.10 in at least one field, clean health): {len(adv)} of {len(variants)} variants advance")
        for s in adv:
            print("  advance:", s, {f: f"{v[0]:+.0f} (p={v[1]:.3f})" for f, v in verdict[s].items()})
        for s in variants:
            if any(v[3] for v in verdict[s].values()):
                print("  HEALTH PROBLEM, not advanced until explained:", s)
        json.dump(adv, open(os.path.join(HARNESS, "m1", "advancing.json"), "w", encoding="utf-8"), indent=1)
        print("written m1/advancing.json")
    elif a.only:
        print("R3: dev-supported = Holm-adjusted p < 0.05 with a positive difference in at least 2 fields, and not significantly negative (unadjusted p < 0.05) in any field")
        for s in variants:
            v = verdict[s]
            pos = [f for f, x in v.items() if x[0] > 0 and x[2] is not None and x[2] < 0.05]
            neg = [f for f, x in v.items() if x[0] < 0 and x[1] < 0.05]
            sick = [f for f, x in v.items() if x[3]]
            ok = len(pos) >= 2 and not neg and not sick
            print(f"  {'SUPPORTED' if ok else 'not supported':14s} {s}  mean diff over fields {statistics.fmean(x[0] for x in v.values()):+.1f}; significantly positive {pos}; significantly negative {neg}; health problems {sick}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
