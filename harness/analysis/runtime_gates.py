"""Runtime gates for the M1 candidates on the held-out confirmation rows: bad actions, fallbacks, guard firings, virtual timeouts and
per-decision latency (p50, p99, p99.99, max) from the raw per-decision timings stored in every result row.  READ-ONLY.
Gates from the audit: zero guard firings in normal runs, p99 < 100 ms, max < 250 ms (local laptop numbers, one tournament process
per worker; the competition container may be slower).
Run:  ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\runtime_gates.py   (PYTHONHASHSEED=0)
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from hx import runner  # noqa: E402

BOTS = {
    "control  m1_potodds": "m1_potodds-2c653cfd7c2e",
    "F  MARGIN=0.15": "m1_potodds+MARGIN=0.15-e168cb283890",
    "F2 MARGIN=0.15+RANGE_PCT=30": "m1_potodds+MARGIN=0.15+RANGE_PCT=30.0-4a6ef4c86ff8",
}


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def main():
    worst_p99, worst_max, guard_total = 0.0, 0.0, 0
    for field, block in (("EX13", "confirmc"), ("DUP28", "confirmd"), ("COMPETENT13_M1", "confirme")):
        print(f"== {field}/{block} (held-out rows)")
        for label, bot_id in BOTS.items():
            rows = list(runner.iter_rows(field, block, bots={bot_id}))
            lat = [x for r in rows for x in r["diag"].get("lat_us", [])]
            guard = sum(r["diag"]["module_guard_fired"] or 0 for r in rows)
            print(f"  {label:30s} rows {len(rows):5d}  bad actions {sum(r['subject']['errors'] for r in rows)}  fallbacks {sum(r['diag']['module_fallbacks'] or 0 for r in rows)}  "
                  f"guard firings {guard}  virtual timeouts {sum(r['diag']['counts'].get('virtual_timeout', 0) for r in rows)}  decisions {len(lat):7d}  "
                  f"latency ms: p50 {pct(lat, .5) / 1000:.2f}  p99 {pct(lat, .99) / 1000:.1f}  p99.99 {pct(lat, .9999) / 1000:.1f}  max {max(lat) / 1000:.1f}")
            if label.startswith("F "):
                worst_p99, worst_max, guard_total = max(worst_p99, pct(lat, .99) / 1000), max(worst_max, max(lat) / 1000), guard_total + guard
    print(f"\nF over the three fields: guard firings {guard_total}, worst p99 {worst_p99:.1f} ms, worst max {worst_max:.1f} ms -> "
          f"{'WITHIN' if guard_total == 0 and worst_p99 < 100 and worst_max < 250 else 'OUTSIDE'} the audit's budget (p99 < 100 ms, max < 250 ms, no guard firing) on this machine")


if __name__ == "__main__":
    main()
