"""Runtime gates (bad actions, fallbacks, guard firings, virtual timeouts, decision latency) of given bot ids on given field/block windows.  READ-ONLY.
Usage: python analysis/ovn_runtime_gates.py FIELD@BLOCK[,FIELD@BLOCK...] LABEL=BOT_ID [LABEL=BOT_ID ...]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hx import runner

def pct(x, p):
    x = sorted(x)
    return x[min(len(x) - 1, int(p * len(x)))]

windows = [w.split("@") for w in sys.argv[1].split(",")]
bots = [a.split("=", 1) for a in sys.argv[2:]]
worst = {}
for field, block in windows:
    for lab, bid in bots:
        rows = list(runner.iter_rows(field, block, bots={bid}))
        lat = [x for r in rows for x in r["diag"].get("lat_us", [])]
        bad = sum(r["subject"]["errors"] for r in rows); fb = sum(r["diag"]["module_fallbacks"] or 0 for r in rows)
        gd = sum(r["diag"]["module_guard_fired"] or 0 for r in rows); vt = sum(r["diag"]["counts"].get("virtual_timeout", 0) for r in rows)
        p99, mx = pct(lat, .99) / 1000, max(lat) / 1000
        w = worst.setdefault(lab, [0, 0, 0, 0, 0.0, 0.0])
        w[:4] = [w[0] + bad, w[1] + fb, w[2] + gd, w[3] + vt]; w[4] = max(w[4], p99); w[5] = max(w[5], mx)
        print(f"{field:15s}@{block:9s} {lab:3s} rows {len(rows):5d} bad {bad} fallbacks {fb} guard {gd} virtual_timeouts {vt} decisions {len(lat):7d} p50 {pct(lat, .5) / 1000:.2f} ms p99 {p99:.1f} ms max {mx:.1f} ms")
for lab, w in worst.items():
    ok = w[0] == w[1] == w[2] == w[3] == 0 and w[4] < 100 and w[5] < 250
    print(f"{lab}: bad {w[0]}, fallbacks {w[1]}, guard {w[2]}, virtual timeouts {w[3]}, worst p99 {w[4]:.1f} ms, worst max {w[5]:.1f} ms -> {'WITHIN' if ok else 'OUTSIDE'} the local gates (p99<100 ms, max<250 ms, zero events)")
