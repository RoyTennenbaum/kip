#!/usr/bin/env python3
"""Measure the turn joint (ID 1) relative to KIP's front, across the 0/4095 seam.
Torque stays OFF.

Usage: python3 find_turn_range.py [seconds]   (default 35)
  0-5 s : hold KIP facing straight FRONT (this becomes 0 deg)
  then  : turn slowly to the LEFT end, back through front, to the RIGHT end, back to front.
Positions are unwrapped, so passing through the motor's zero is handled.
"""
import json
import sys
import time

from dxl_bus import DxlBus

SID = 1
DEG = 360 / 4096


def main():
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 35
    with DxlBus() as bus:
        bus.write(SID, "torque_enable", 0)
        t0 = time.time()
        front_samples = []
        while time.time() - t0 < 5:
            front_samples.append(bus.read(SID, "present_position"))
            print(f"\rHOLD FRONT... {5 - (time.time() - t0):3.1f}s  raw {front_samples[-1]:>4}", end="", flush=True)
            time.sleep(0.03)
        front = sorted(front_samples)[len(front_samples) // 2]
        print(f"\nfront = raw {front}. Now turn LEFT end -> RIGHT end -> front.")
        prev, unwrapped = front, 0
        lo = hi = 0
        end = time.time() + secs
        while time.time() < end:
            try:
                p = bus.read(SID, "present_position")
            except IOError:
                continue
            d = p - prev
            if d > 2048:
                d -= 4096
            elif d < -2048:
                d += 4096
            unwrapped += d
            prev = p
            lo, hi = min(lo, unwrapped), max(hi, unwrapped)
            print(f"\r{end - time.time():4.0f}s  now {unwrapped * DEG:+7.1f} deg   range [{lo * DEG:+.1f} .. {hi * DEG:+.1f}]",
                  end="", flush=True)
            time.sleep(0.01)
    print("\n")
    res = {"front_raw": front, "min_ticks_from_front": lo, "max_ticks_from_front": hi,
           "min_deg": round(lo * DEG, 1), "max_deg": round(hi * DEG, 1),
           "final_ticks_from_front": unwrapped}
    print(json.dumps(res, indent=2))
    with open("turn_range.json", "w") as f:
        json.dump(res, f, indent=2)


if __name__ == "__main__":
    main()
