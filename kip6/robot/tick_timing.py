"""Where does each 50 Hz control tick's time go? Reads follow_person.py --log files.

    python3 tick_timing.py logs/a.csv logs/b.csv ...
"""
import csv
import sys

import numpy as np

for path in sys.argv[1:]:
    rows = list(csv.DictReader(open(path)))
    t = np.array([float(r["t"]) for r in rows])
    gap = np.diff(t) * 1000
    go = np.array([float(r["ms_go"]) for r in rows])
    rd = np.array([float(r["ms_read"]) for r in rows])
    late = gap > 30
    print(f"{path}\n  tick interval: median {np.median(gap):.1f} ms, 99th pct {np.percentile(gap, 99):.0f} ms, "
          f"worst {gap.max():.0f} ms, late (>30 ms) {100 * late.mean():.1f}%")
    print(f"  sending the goal: median {np.median(go):.1f} ms, worst {go.max():.0f} ms")
    print(f"  reading position: median {np.median(rd):.1f} ms, 99th pct {np.percentile(rd, 99):.0f} ms, "
          f"worst {rd.max():.0f} ms, slow (>20 ms) {100 * (rd > 20).mean():.1f}%")
