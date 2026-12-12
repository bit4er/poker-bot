"""Independent verifier: paired contrasts straight from results/<FIELD>__<block>.jsonl. Standard library only; imports nothing from hx/ or analysis/.

Usage:
  python analysis/verify_raw.py --block ovndev --control "cand:m1_potodds?MARGIN=0.15" \
      --arm LABEL="cand:spec" [--arm ...] --window FIELD[@BLOCK]=LO:HI [--window ...] [--alpha-one-sided-per-arm A] [--json out.json]

A window FIELD@BLOCK=LO:HI reads results/FIELD__BLOCK.jsonl (BLOCK defaults to --block), seeds k in [LO,HI). Bot ids come from ledger.jsonl run_start events
(bot_spec -> bot). Per window and arm: completeness (each k exactly once per bot; duplicate rows are tolerated only if identical), pairing with the control row
(seed, subject_index, order, field_hash, env, n, field, block, complete), score == peak + 10*(n+1-place), health (errors, module_fallbacks, module_guard_fired,
load_error, counts.virtual_timeout; all must be 0). Then arm-minus-control paired differences: mean, sample SD, SE, z, two-sided normal p, percentile bootstrap
95% CI (score; 2000 resamples, seed 12345), and mean differences in peak, place, P(win). Fields are combined by Stouffer Z = sum(z)/sqrt(#windows). Holm is
over the arms within a window (descriptive). Exit status 1 if any check fails."""
import argparse, json, math, os, random, statistics, sys
from collections import defaultdict

HARNESS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOOT_B, BOOT_SEED = 2000, 12345


def phi_p2(z):  # two-sided normal p
    return math.erfc(abs(z) / math.sqrt(2))


def z_inv(q):  # inverse normal CDF by bisection on erf
    lo, hi = -40.0, 40.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if 0.5 * (1 + math.erf(mid / math.sqrt(2))) < q: lo = mid
        else: hi = mid
    return (lo + hi) / 2


def ledger_ids(path):
    ids = defaultdict(set)
    with open(path, encoding="utf-8") as f:
        for line in f:
            if '"run_start"' in line:
                d = json.loads(line)
                if d.get("event") == "run_start": ids[d["bot_spec"]].add(d["bot"])
    return ids


def read_window(path, spec_of, lo, hi, fails, tag):
    """-> {spec: {k: compact row}}; only lines mentioning a needed bot id are parsed."""
    rows, ndup = {s: {} for s in spec_of.values()}, 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not any(b in line for b in spec_of): continue
            d = json.loads(line)
            if d.get("bot") not in spec_of or not lo <= d["k"] < hi: continue
            s, sub, dg = spec_of[d["bot"]], d["subject"], d.get("diag", {})
            r = dict(k=d["k"], seed=d["seed"], si=d["subject_index"], order=d["order"], fh=d["field_hash"], env=d["env"], n=d["n"], field=d["field"],
                     block=d["block"], complete=d.get("complete"), score=sub["score"], place=sub["place"], peak=sub["peak"],
                     err=sub.get("errors") or 0, lerr=int(bool(sub.get("load_error"))), fb=dg.get("module_fallbacks") or 0,
                     guard=dg.get("module_guard_fired") or 0, vt=(dg.get("counts") or {}).get("virtual_timeout", 0))
            r["ident"] = json.dumps([sub, d.get("hands"), r["seed"], r["si"], r["order"], r["fh"], r["env"], r["n"], d["bot"]], sort_keys=True)
            old = rows[s].get(r["k"])
            if old is not None:
                ndup += 1
                if old["ident"] != r["ident"]: fails.append(f"{tag} {s}: k={r['k']} duplicate rows differ")
            rows[s][r["k"]] = r  # later row wins
    return rows, ndup


def contrast(x):  # x = list of paired differences
    n, m = len(x), statistics.fmean(x)
    sd = statistics.stdev(x) if n > 1 else 0.0
    se = sd / math.sqrt(n)
    z = 0.0 if m == 0 else (math.copysign(math.inf, m) if se == 0 else m / se)
    return dict(n=n, mean=m, sd=sd, se=se, z=z, p=1.0 if z == 0 else phi_p2(z))


def bootstrap_ci(x):
    rng, n = random.Random(BOOT_SEED), len(x)
    ms = sorted(sum(rng.choices(x, k=n)) / n for _ in range(BOOT_B))
    return [ms[int(0.025 * BOOT_B)], ms[int(0.975 * BOOT_B) - 1]]


def holm(ps):
    order, adj, run = sorted(range(len(ps)), key=lambda i: ps[i]), [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        run = max(run, (len(ps) - rank) * ps[i]); adj[i] = min(1.0, run)
    return adj


def analyse_window(win, arms, control, ids, fails):
    field, block, lo, hi = win
    tag = f"{field}@{block}[{lo}:{hi})"
    need = {control, *arms.values()}
    spec_of = {b: s for s, bs in ids.items() if s in need for b in bs}
    rows, ndup = read_window(os.path.join(HARNESS, "results", f"{field}__{block}.jsonl"), spec_of, lo, hi, fails, tag)
    out = dict(window=tag, identical_duplicates=ndup, health={}, arms={})
    ctl = rows[control]
    for spec, rs in rows.items():
        miss = [k for k in range(lo, hi) if k not in rs]
        if miss: fails.append(f"{tag} {spec}: {len(miss)} missing k (first {miss[:3]})")
        for r in rs.values():
            if r["score"] != r["peak"] + 10 * (r["n"] + 1 - r["place"]): fails.append(f"{tag} {spec}: score identity broken at k={r['k']}")
            if r["complete"] is not True: fails.append(f"{tag} {spec}: complete != true at k={r['k']}")
        h = {key: sum(r[key] for r in rs.values()) for key in ("err", "fb", "guard", "vt", "lerr")}
        out["health"][spec] = h
        if any(h.values()): fails.append(f"{tag} {spec}: health nonzero {h}")
    for label, spec in arms.items():
        ks = [k for k in range(lo, hi) if k in ctl and k in rows[spec]]
        for k in ks:
            a, c = rows[spec][k], ctl[k]
            bad = [f for f in ("seed", "si", "order", "fh", "env", "n", "field", "block") if a[f] != c[f]]
            if bad: fails.append(f"{tag} {label}: k={k} not paired with control on {bad}")
        res = {}
        for m, f in (("score", lambda r: r["score"]), ("peak", lambda r: r["peak"]), ("place", lambda r: r["place"]), ("pwin", lambda r: float(r["place"] == 1))):
            res[m] = contrast([f(rows[spec][k]) - f(ctl[k]) for k in ks])
            res[m]["arm_mean"], res[m]["control_mean"] = statistics.fmean(f(rows[spec][k]) for k in ks), statistics.fmean(f(ctl[k]) for k in ks)
        res["score"]["boot_ci95"] = bootstrap_ci([rows[spec][k]["score"] - ctl[k]["score"] for k in ks])
        out["arms"][label] = res
    for label, adj in zip(arms, holm([out["arms"][l]["score"]["p"] for l in arms])): out["arms"][label]["score"]["holm_p"] = adj
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--block", required=True); ap.add_argument("--control", required=True)
    ap.add_argument("--arm", action="append", required=True, help='LABEL="spec"'); ap.add_argument("--window", action="append", required=True, help="FIELD[@BLOCK]=LO:HI")
    ap.add_argument("--alpha-one-sided-per-arm", type=float); ap.add_argument("--json")
    a = ap.parse_args()
    arms = dict(x.split("=", 1) for x in a.arm)
    wins = []
    for w in a.window:
        fb, rng = w.split("=", 1); field, _, block = fb.partition("@"); lo, hi = rng.split(":")
        wins.append((field, block or a.block, int(lo), int(hi)))
    ids, fails = ledger_ids(os.path.join(HARNESS, "ledger.jsonl")), []
    for s in [a.control, *arms.values()]:
        if not ids.get(s): fails.append(f"spec {s!r} has no run_start in ledger.jsonl")
    if fails: print("\n".join("FAIL " + f for f in fails)); sys.exit(1)
    results = [analyse_window(w, arms, a.control, ids, fails) for w in wins]
    pooled, thr = {}, (z_inv(1 - a.alpha_one_sided_per_arm) if a.alpha_one_sided_per_arm else None)
    for label in arms:
        Z = sum(r["arms"][label]["score"]["z"] for r in results) / math.sqrt(len(results))
        pooled[label] = dict(stouffer_Z=Z, p_one_sided=phi_p2(Z) / 2 if Z > 0 else 1 - phi_p2(Z) / 2, windows=len(results))
        if thr is not None: pooled[label].update(z_threshold=thr, passes=Z > thr)
    print(f"control={a.control}  bootstrap B={BOOT_B} seed={BOOT_SEED}")
    for r in results:
        print(f"\n== {r['window']}  (identical duplicate rows ignored: {r['identical_duplicates']})")
        for label, res in r["arms"].items():
            s = res["score"]
            print(f"{label:16s} n={s['n']} dScore={s['mean']:+.1f} sd={s['sd']:.1f} se={s['se']:.1f} z={s['z']:+.2f} p={s['p']:.4f} holm={s['holm_p']:.4f} "
                  f"CI=[{s['boot_ci95'][0]:+.1f},{s['boot_ci95'][1]:+.1f}] dPeak={res['peak']['mean']:+.1f} dPlace={res['place']['mean']:+.3f} "
                  f"dPwin={100 * res['pwin']['mean']:+.2f}pt (control {s['control_mean']:.1f}, arm {s['arm_mean']:.1f})")
    print("\n== pooled (Stouffer over windows)")
    for label, p in pooled.items():
        print(f"{label:16s} Z={p['stouffer_Z']:+.3f} one-sided p={p['p_one_sided']:.4g}" + (f"  passes z(1-A)={thr:.4f}: {p['passes']}" if thr is not None else ""))
    print("\n" + ("ALL CHECKS PASSED" if not fails else "\n".join("FAIL " + f for f in fails[:50]) + f"\n{len(fails)} check failure(s)"))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f: json.dump(dict(control=a.control, windows=results, pooled=pooled, failures=fails), f, indent=1)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
