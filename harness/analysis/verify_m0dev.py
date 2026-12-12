"""Independent check of the M0 bake-off rows.  Reads results/*__m0dev.jsonl only; imports nothing from hx.
Re-derives seeds, seat rotation, score arithmetic and the paired statistics from the raw rows, so a bug in
hx/runner.py or hx/stats.py cannot silently agree with itself.  Usage (run.ps1 does not wrap this):
    ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\verify_m0dev.py
"""
import collections, hashlib, itertools, json, math, os, random, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(os.path.dirname(HERE), "results")
BLOCK, COUNT = "m0dev", 1000
FIELDS = {"EX13": 13, "DUP28": 28}
problems = []


def bad(msg):
    problems.append(msg)
    print("  [FAIL]", msg)


def load(field):
    by = collections.defaultdict(dict)
    with open(os.path.join(RES, f"{field}__{BLOCK}.jsonl"), encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["block"] != BLOCK or r["field"] != field:
                continue
            if r["k"] in by[r["bot"]]:
                bad(f"{field}: duplicate row {r['bot']} k={r['k']}")
            by[r["bot"]][r["k"]] = r
    return by


def structure(field, n, by):
    print(f"\n== structure {field} (n={n})")
    print("  bots:", ", ".join(sorted(by)))
    for bot, rows in sorted(by.items()):
        if sorted(rows) != list(range(COUNT)):
            bad(f"{field} {bot}: seeds k are not exactly 0..{COUNT - 1} ({len(rows)} rows)")
        sha_tail = bot.rsplit("-", 1)[-1]
        first = next(iter(rows.values()))
        for r in rows.values():
            if not r["bot_sha256"].startswith(sha_tail) or r["env"] != first["env"] or r["field_hash"] != first["field_hash"]:
                bad(f"{field} {bot} k={r['k']}: identity/env/field_hash mismatch"); break
            if not r.get("complete") or r["subject"]["load_error"] or r["subject"]["errors"]:
                bad(f"{field} {bot} k={r['k']}: incomplete / load error / engine errors {r['subject']}"); break
            if any(e["load_error"] or e["errors"] for e in r["all"]):
                bad(f"{field} {bot} k={r['k']}: an entrant had load_error/errors"); break
    ref = by[next(iter(by))]
    for k in range(COUNT):
        seed = int.from_bytes(hashlib.sha256(f"{field}/{BLOCK}/{k}".encode()).digest()[:6], "big")
        refothers = [x for x in ref[k]["order"] if x != "SUBJECT"]
        for bot, rows in by.items():
            r = rows[k]
            if r["seed"] != seed: bad(f"{field} {bot} k={k}: seed {r['seed']} != derived {seed}")
            if r["n"] != n or len(r["all"]) != n or len(r["order"]) != n: bad(f"{field} {bot} k={k}: wrong field size")
            if r["subject_index"] != k % n or r["order"][r["subject_index"]] != "SUBJECT": bad(f"{field} {bot} k={k}: seat rotation wrong")
            if [x for x in r["order"] if x != "SUBJECT"] != refothers: bad(f"{field} {bot} k={k}: opponents/order differ from the other arms at the same seed")
            if sorted(e["place"] for e in r["all"]) != list(range(1, n + 1)): bad(f"{field} {bot} k={k}: places are not a permutation")
            for e in r["all"]:
                if e["score"] != e["peak"] + 10 * (n + 1 - e["place"]): bad(f"{field} {bot} k={k}: score formula broken for {e['name']}")
            s = [e for e in r["all"] if e["name"] == "SUBJECT"]
            if len(s) != 1 or s[0]["score"] != r["subject"]["score"] or s[0]["place"] != r["subject"]["place"] or s[0]["peak"] != r["subject"]["peak"]:
                bad(f"{field} {bot} k={k}: subject row disagrees with the full standings")
    seats = collections.Counter(r["subject_index"] for r in ref.values())
    print(f"  seat counts per position: min {min(seats.values())} max {max(seats.values())} over {len(seats)} positions")
    print(f"  all {len(by)} arms x {COUNT} seeds checked: seeds, pairing, rotation, opponents, places, score formula, errors")


def pair_table(field, n, by, bots, m_family):
    z95 = 1.9623  # t_{0.975, 999}
    zb = statistics.NormalDist().inv_cdf(1 - 0.025 / m_family)
    print(f"\n== paired differences {field}: 95% CI (t) and Bonferroni CI for a family of {m_family} comparisons (z={zb:.2f})")
    print(f"  {'A':30s} {'B':30s} {'A-B':>8s} {'SE':>6s} {'95% CI':>17s} {'Bonferroni CI':>17s}  A>B/B>A  half1 half2  odd  even")
    for a, b in itertools.combinations(bots, 2):
        d = [by[a][k]["subject"]["score"] - by[b][k]["subject"]["score"] for k in range(COUNT)]
        m = statistics.fmean(d); se = statistics.stdev(d) / math.sqrt(COUNT)
        halves = [statistics.fmean(d[:COUNT // 2]), statistics.fmean(d[COUNT // 2:]), statistics.fmean(d[1::2]), statistics.fmean(d[0::2])]
        wins = sum(x > 0 for x in d), sum(x < 0 for x in d)
        print(f"  {a:30s} {b:30s} {m:+8.1f} {se:6.1f} [{m - z95 * se:+6.0f},{m + z95 * se:+6.0f}] [{m - zb * se:+6.0f},{m + zb * se:+6.0f}]  {wins[0]}/{wins[1]}  " + " ".join(f"{h:+5.0f}" for h in halves))


def rank_stability(field, by, bots):
    rng = random.Random(20261024)
    sc = {b: [by[b][k]["subject"]["score"] for k in range(COUNT)] for b in bots}
    top = collections.Counter(); order_counts = collections.Counter()
    for _ in range(2000):
        idx = [rng.randrange(COUNT) for _ in range(COUNT)]
        means = {b: sum(sc[b][i] for i in idx) / COUNT for b in bots}
        rank = sorted(bots, key=lambda b: -means[b])
        top[rank[0]] += 1; order_counts[tuple(rank)] += 1
    print(f"\n== rank stability {field}: 2000 paired bootstrap resamples of the 1000 seeds (a diagnostic, not a test)")
    for b, c in top.most_common(): print(f"  P(rank 1) {b:30s} {c / 2000:.3f}")
    (o, c), = order_counts.most_common(1)
    print(f"  most common full ordering ({c / 2000:.3f}): {' > '.join(o)}")


def seat_view(field, n, by, a, b):
    print(f"\n== {field}: {a} - {b} by the subject's seat (k mod n); ~{COUNT // n} seeds per seat")
    cell = collections.defaultdict(list)
    for k in range(COUNT):
        cell[k % n].append(by[a][k]["subject"]["score"] - by[b][k]["subject"]["score"])
    means = [statistics.fmean(cell[s]) for s in range(n)]
    print("  seat means:", " ".join(f"{x:+.0f}" for x in means))
    print(f"  seats with A>B: {sum(x > 0 for x in means)}/{n}  (min {min(means):+.0f}, max {max(means):+.0f})")


def shape(field, by, bots):
    print(f"\n== score shape {field}: where the points come from")
    for b in bots:
        s = sorted(by[b][k]["subject"]["score"] for k in range(COUNT))
        pl = collections.Counter(by[b][k]["subject"]["place"] for k in range(COUNT))
        tot = sum(s)
        print(f"  {b:30s} mean {tot / COUNT:7.1f} median {s[COUNT // 2]:6.0f} p10 {s[COUNT // 10]:5.0f} p90 {s[COUNT * 9 // 10]:6.0f} share of total from best 10% of seeds {sum(s[-(COUNT // 10):]) / tot:.2f}  1st {pl[1]:3d}  top3 {pl[1] + pl[2] + pl[3]:3d}  last {pl[max(pl)]:3d}")


def main():
    global BLOCK, COUNT
    jobs = [(f, n, BLOCK, COUNT) for f, n in FIELDS.items()]
    if len(sys.argv) == 5:   # field n block count, e.g.  COMPETENT13 13 confirma 1000
        jobs = [(sys.argv[1], int(sys.argv[2]), sys.argv[3], int(sys.argv[4]))]
    for field, n, BLOCK, COUNT in jobs:
        by = load(field)
        structure(field, n, by)
        cands = sorted(b for b in by if not b.startswith("myAI"))
        names = cands + [b for b in by if b.startswith("myAI")]
        pair_table(field, n, by, names, m_family=len(list(itertools.combinations(names, 2))) * len(jobs))
        rank_stability(field, by, cands)
        shape(field, by, names)
        mr = next(b for b in cands if b.startswith("potodds_minraise")); rb = next(b for b in cands if b.startswith("rbb"))
        seat_view(field, n, by, mr, rb)
    print("\nRESULT:", "no problems found" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
