"""How far behind the person is KIP? Measured from follow_person.py --log files.

    python3 lag_analysis.py logs/baseline.csv logs/quick.csv

Method: put "where the person is" (target) and "where the motor actually is" (present) on a
common 10 ms time grid, then slide the motor curve back in time until it best matches the
target curve. The best shift is the motor's lag behind the detector. Add the camera's frame
age (measured in the log) to get the full lag from the real world to KIP's head.
"""
import csv
import sys

import numpy as np

TICKS_PER_DEG = 4096 / 360


def load(path):
    t, tgt, pres, age = [], [], [], []
    for row in csv.DictReader(open(path)):
        if row["target"] and row["present"]:
            t.append(float(row["t"]))
            tgt.append(float(row["target"]))
            pres.append(float(row["present"]))
            age.append(float(row["frame_age"]))
    return np.array(t), np.array(tgt), np.array(pres), np.array(age)


def analyse(path):
    t, tgt, pres, age = load(path)
    if len(t) < 20:
        return f"{path}: too few frames with a person ({len(t)})"
    grid = np.arange(t[0], t[-1], 0.01)
    tg, pr = np.interp(grid, t, tgt), np.interp(grid, t, pres)
    shifts = np.arange(0, 150)                                # 0 .. 1.5 s in 10 ms steps
    errs = [np.mean(np.abs(tg[: len(tg) - s] - pr[s:])) for s in shifts]
    best = int(np.argmin(errs))
    travel = (tgt.max() - tgt.min()) / TICKS_PER_DEG
    # smoothness: how often does the motor stop while the person is walking?
    speed = np.abs(np.gradient(pr, 0.01)) / TICKS_PER_DEG                       # deg/s on the grid
    walking = np.abs(np.gradient(np.convolve(tg, np.ones(30) / 30, "same"), 0.01)) / TICKS_PER_DEG > 3
    stopped = (speed < 2) & walking
    cycles, was_stopped = 0, False
    for s in speed[walking]:
        if s < 2:
            was_stopped = True
        elif s > 5 and was_stopped:
            cycles, was_stopped = cycles + 1, False
    duration = grid[-1] - grid[0]
    return (f"{path}\n"
            f"  person seen in {len(t)} frames, range {travel:.0f} deg\n"
            f"  motor lag behind detector: {best * 10} ms  (remaining error {errs[best] / TICKS_PER_DEG:.1f} deg)\n"
            f"  camera frame age:          {1000 * np.median(age):.0f} ms\n"
            f"  => total, world to KIP:    about {best * 10 + 1000 * np.median(age):.0f} ms\n"
            f"  average miss while following: {np.mean(np.abs(tgt - pres)) / TICKS_PER_DEG:.1f} deg\n"
            f"  SMOOTHNESS: motor stopped in {100 * stopped.sum() / max(1, walking.sum()):.0f}% of the time you walked, "
            f"{cycles} stop-start cycles ({cycles / duration:.1f}/s)")


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(analyse(p), "\n")
