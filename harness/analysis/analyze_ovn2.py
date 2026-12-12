"""Programme O2 analysis (rules in overnight/PREREGISTRATION_O2.md; same rules as analyze_ovn.py with the control W). Reads results/<FIELD>__ovn2dev.jsonl via runner.iter_rows.

  screen  : seeds 0..799 of EX13 and COMPETENT13_M1 (rule S1)       -> writes overnight/advancing2.json
  stage2  : EX13 k 800..1799, DUP28 k 0..1199, COMPETENT13_M1 k 800..1399, only the advancing arms (rules S2-S4) -> overnight/stage2_decision2.json
Paired differences are arm minus F (same seed, seat, opponents); z = mean / SE (normal approximation, N >= 500).
Run:  ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\analyze_ovn2.py screen|stage2   (stdout is the report)
"""
import collections, json, math, os, statistics, sys
from statistics import NormalDist

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
from hx import loader, runner  # noqa: E402

cfg = json.load(open(os.path.join(HARNESS, "config.json"), encoding="utf-8"))
ND = NormalDist()
BLOCK = "ovn2dev"
F = "cand:ovn_potodds?VALUE_EQ=0.7"  # in this programme the control called "F" below is W
ARMS = json.load(open(os.path.join(HARNESS, "overnight", "arms2.json"), encoding="utf-8"))  # label -> spec, written with the plan
SCREEN_FIELDS = {"EX13": (0, 800), "COMPETENT13_M1": (0, 800)}
STAGE2_FIELDS = {"EX13": (800, 1800), "DUP28": (0, 1200), "COMPETENT13_M1": (800, 1400)}
K_MAX = 4
Z_ADVANCE = ND.inv_cdf(0.90)  # one-sided 0.10 on the pooled screen z


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else float("nan")


def load(field, lo, hi, ids):
    by = collections.defaultdict(dict)
    for r in runner.iter_rows(field, BLOCK, bots=set(ids)):
        if r["block"] == BLOCK and r["field"] == field and lo <= r["k"] < hi:
            by[r["bot"]][r["k"]] = r
    return by


def summ(rows):
    place = [r["subject"]["place"] for r in rows]
    lat = [x for r in rows for x in r["diag"].get("lat_us", [])]
    return {"n": len(rows), "mean": statistics.fmean(r["subject"]["score"] for r in rows), "win": sum(p == 1 for p in place) / len(rows), "place": statistics.fmean(place),
            "peak": statistics.fmean(r["subject"]["peak"] for r in rows), "bad": sum(r["subject"]["errors"] for r in rows),
            "fb": sum((r["diag"].get("module_fallbacks") or 0) for r in rows), "guard": sum((r["diag"].get("module_guard_fired") or 0) for r in rows),
            "load": sum(bool(r["subject"]["load_error"]) for r in rows), "vt": sum(r["diag"]["counts"].get("virtual_timeout", 0) for r in rows),
            "p99": pct(lat, .99) / 1000, "max": (max(lat) / 1000 if lat else float("nan"))}


def contrast(arm, ctrl, ks):
    d = [arm[k]["subject"]["score"] - ctrl[k]["subject"]["score"] for k in ks]
    m, se = statistics.fmean(d), statistics.stdev(d) / math.sqrt(len(d))
    return m, se, (m / se if se else 0.0)


def healthy(s):
    """bad actions, fallbacks, load errors, virtual timeouts disqualify; a guard firing disqualifies only if the slowest decision reached 250 ms."""
    return not (s["bad"] or s["fb"] or s["load"] or s["vt"] or (s["guard"] and s["max"] >= 250))


def run(mode):
    fields = SCREEN_FIELDS if mode == "screen" else STAGE2_FIELDS
    labels = list(ARMS) if mode == "screen" else json.load(open(os.path.join(HARNESS, "overnight", "advancing2.json"), encoding="utf-8"))["advancing"]
    ids = {lab: loader.resolve(ARMS[lab], cfg).id for lab in labels}
    fid = loader.resolve(F, cfg).id
    print(f"{mode}: block {BLOCK}; control F = {F} ({fid}); {len(labels)} arms; window {fields}")
    res = collections.defaultdict(dict)  # label -> field -> (m, se, z, summ)
    problems = []
    fsum = {}
    for field, (lo, hi) in fields.items():
        by = load(field, lo, hi, list(ids.values()) + [fid])
        ctrl = by[fid]
        ks = list(range(lo, hi))
        if sorted(ctrl) != ks:
            problems.append(f"{field}: F has {len(ctrl)} rows in the window, expected {hi - lo}")
        fsum[field] = summ([ctrl[k] for k in ks if k in ctrl])
        print(f"\n== {field} seeds {lo}..{hi - 1} (N={ctrl[min(ctrl)]['n'] if ctrl else '?'} entrants)")
        print(f"  {'arm':44s} {'mean':>7s} {'diff':>7s} {'SE':>5s} {'z':>6s} {'win%':>5s} {'place':>5s} {'peak':>6s} {'bad':>3s} {'fb':>2s} {'gd':>2s} {'p99ms':>6s} {'maxms':>6s}")
        s = fsum[field]
        print(f"  {'F ' + F:44s} {s['mean']:7.1f} {'':>7s} {'':>5s} {'':>6s} {100 * s['win']:5.1f} {s['place']:5.2f} {s['peak']:6.0f} {s['bad']:3d} {s['fb']:2d} {s['guard']:2d} {s['p99']:6.1f} {s['max']:6.1f}")
        for lab in labels:
            rows = by.get(ids[lab], {})
            have = [k for k in ks if k in rows and k in ctrl]
            if len(have) != len(ks):
                problems.append(f"{field}: {lab} has {len(have)} of {len(ks)} seeds")
            if not all(rows[k]["seed"] == ctrl[k]["seed"] and rows[k]["subject_index"] == ctrl[k]["subject_index"] and rows[k]["order"] == ctrl[k]["order"]
                       and rows[k]["field_hash"] == ctrl[k]["field_hash"] and rows[k]["env"] == ctrl[k]["env"] for k in have):
                problems.append(f"{field}: {lab} is not paired with F")
            m, se, z = contrast(rows, ctrl, have)
            sm = summ([rows[k] for k in have])
            res[lab][field] = (m, se, z, sm)
            print(f"  {lab + ' ' + ARMS[lab].replace('cand:', ''):44.44s} {sm['mean']:7.1f} {m:+7.1f} {se:5.1f} {z:+6.2f} {100 * sm['win']:5.1f} {sm['place']:5.2f} {sm['peak']:6.0f} {sm['bad']:3d} {sm['fb']:2d} {sm['guard']:2d} {sm['p99']:6.1f} {sm['max']:6.1f}")
    if not all(healthy(s) for s in fsum.values()):
        problems.append(f"F itself has health events: {fsum}")
    out = {"mode": mode, "block": BLOCK, "control": F, "control_id": fid, "windows": fields, "problems": problems, "arms": {}}
    rows_out = []
    for lab in labels:
        zs = [res[lab][f][2] for f in fields if f in res[lab]]
        zsum = sum(zs) / math.sqrt(len(zs)) if zs else float("nan")
        sick = [f for f in res[lab] if not healthy(res[lab][f][3])]
        neg = [f for f in res[lab] if res[lab][f][2] < -1.96]
        pos = [f for f in res[lab] if res[lab][f][0] > 0]
        rows_out.append((lab, zsum, pos, neg, sick))
        out["arms"][lab] = {"spec": ARMS[lab], "id": ids[lab], "Z": zsum, "z": {f: res[lab][f][2] for f in res[lab]}, "diff": {f: res[lab][f][0] for f in res[lab]},
                            "se": {f: res[lab][f][1] for f in res[lab]}, "positive_fields": pos, "significantly_negative_fields": neg, "health_problem_fields": sick}
    rows_out.sort(key=lambda t: -t[1])
    print("\n" + ("S1 (screen): advance the top %d arms with pooled Z >= %.3f (one-sided 0.10), no field z < -1.96, clean health" % (K_MAX, Z_ADVANCE) if mode == "screen"
                  else "S2-S4 (stage 2): pooled Stouffer Z >= z(1 - 0.05/K) with K advancing arms, >= 2 of 3 fields positive, no field z < -1.96, clean health; best = largest Z, ties to the smaller change"))
    for lab, zsum, pos, neg, sick in rows_out:
        print(f"  {lab:12s} pooled Z {zsum:+6.2f}  positive in {len(pos)} field(s) {pos}  significantly negative {neg}  health problems {sick}")
    if mode == "screen":
        adv = [lab for lab, zsum, pos, neg, sick in rows_out if zsum >= Z_ADVANCE and not neg and not sick][:K_MAX]
        print(f"\nADVANCING ({len(adv)}): {adv}")
        json.dump({"advancing": adv, "screen": out}, open(os.path.join(HARNESS, "overnight", "advancing2.json"), "w", encoding="utf-8"), indent=1)
    else:
        K = len(labels)
        thr = ND.inv_cdf(1 - 0.05 / K)
        passing = [(lab, zsum) for lab, zsum, pos, neg, sick in rows_out if zsum >= thr and len(pos) >= 2 and not neg and not sick]
        print(f"\nthreshold z(1-0.05/{K}) = {thr:.3f}; passing arms: {passing}")
        best = passing[0][0] if passing else None
        print("STAGE-2 WINNER (the only arm that may be confirmed): " + (f"{best} = {ARMS[best]}" if best else "none - F retained, nothing is confirmed"))
        out.update({"threshold": thr, "passing": passing, "winner": best, "winner_spec": ARMS[best] if best else None})
        json.dump(out, open(os.path.join(HARNESS, "overnight", "stage2_decision2.json"), "w", encoding="utf-8"), indent=1)
    print("\nPROBLEMS: " + ("none" if not problems else ""))
    for p in problems:
        print("  -", p)
    return 1 if problems else 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("screen", "stage2"):
        raise SystemExit("usage: analyze_ovn2.py screen|stage2")
    sys.exit(run(sys.argv[1]))
