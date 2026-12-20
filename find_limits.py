#!/usr/bin/env python3
"""Measure each joint's safe range by hand. Torque stays OFF the whole time.

Usage: python3 find_limits.py [seconds]   (default 40)
While it runs, slowly move each joint by hand through its full comfortable range,
stopping a little before anything touches. It prints live positions and, at the end,
the min/max seen per motor plus a suggested range with a safety margin.
"""
import json
import sys
import time

from dxl_bus import DxlBus

IDS = (1, 2)
MARGIN = 60  # ticks (~5 deg) kept away from the hand-measured ends


def main():
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 40
    with DxlBus() as bus:
        for sid in IDS:
            bus.write(sid, "torque_enable", 0)
        lo = {s: 4095 for s in IDS}
        hi = {s: 0 for s in IDS}
        end = time.time() + secs
        while time.time() < end:
            pos = {}
            for sid in IDS:
                try:
                    p = bus.read(sid, "present_position")
                except IOError:
                    continue
                pos[sid] = p
                lo[sid], hi[sid] = min(lo[sid], p), max(hi[sid], p)
            print(f"\r{end - time.time():4.0f}s left  " +
                  "  ".join(f"ID{s}: {pos.get(s, '?'):>4} [{lo[s]}..{hi[s]}]" for s in IDS),
                  end="", flush=True)
            time.sleep(0.05)
    print("\n")
    result = {}
    for sid in IDS:
        safe = (lo[sid] + MARGIN, hi[sid] - MARGIN)
        result[sid] = {"seen_min": lo[sid], "seen_max": hi[sid], "safe_min": safe[0], "safe_max": safe[1]}
        print(f"ID {sid}: seen {lo[sid]}..{hi[sid]}  -> suggested safe range {safe[0]}..{safe[1]}")
    with open("limits_measured.json", "w") as f:
        json.dump(result, f, indent=2)
    print("saved limits_measured.json")


if __name__ == "__main__":
    main()
