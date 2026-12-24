"""Run on the laptop:  python3 shared/tests/test_schedule.py   (prints OK)."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from schedule import asleep_now

real = time.localtime
try:
    for clock, asleep in (("00:00", True), ("06:59", True), ("07:00", False), ("12:00", False), ("20:59", False),
                          ("21:00", True), ("23:59", True)):
        time.localtime = lambda: time.strptime(clock, "%H:%M")
        assert asleep_now() is asleep, clock
finally:
    time.localtime = real
print("OK")
