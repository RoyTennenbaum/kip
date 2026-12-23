"""Run on the laptop:  python3 shared/tests/test_choreography.py   (prints OK when pose_at is right)."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from choreography import pose_at, routine_seconds

# A tiny routine: 3 moves of 1 + 2 + 1 beats, at 0.5 s per beat = 2.0 s per loop.
R = [(-1, 0, 1), (1, 0.5, 2), (0, 0, 1)]
B = 0.5


def check(t, want):
    got = pose_at(R, B, t)
    if want is None or got is None:
        ok = got is want
    else:
        ok = got[:4] == want[:4] and math.isclose(got[4], want[4], abs_tol=1e-9)
    print(f"{'ok  ' if ok else 'FAIL'} t={t:<6} got={got}  want={want}")
    return ok


cases = [
    (-0.1, None),                       # not started
    (0.0, (0, 0, -1, 0, 0.5)),          # very start: move 0, all of it left
    (0.25, (0, 0, -1, 0, 0.25)),        # halfway through move 0
    (0.5, (0, 1, 1, 0.5, 1.0)),         # boundary -> next move
    (1.4, (0, 1, 1, 0.5, 0.1)),
    (1.5, (0, 2, 0, 0, 0.5)),
    (2.0, (1, 0, -1, 0, 0.5)),          # second loop starts
    (7.3, (3, 1, 1, 0.5, 0.2)),         # loop 3, 1.3 s in
]

assert routine_seconds(R, B) == 2.0
results = [check(t, w) for t, w in cases]
print("OK" if all(results) else f"{results.count(False)} failing")
