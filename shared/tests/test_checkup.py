"""Run on the laptop:  python3 shared/tests/test_checkup.py   (pretend logs; no robot needed; prints OK)."""
import datetime as dt
import io
import subprocess
import sys
from pathlib import Path

SHARED = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SHARED), str(SHARED / "tools")]

from checkup import read_log, report
from stamped import Stamped

LONG_AGO = dt.datetime(2000, 1, 1)


def read(text, since=LONG_AGO):
    return read_log(io.StringIO(text), since)


def test_new_log():
    r = read("""2026-12-24 10:00:00  dance 1 (groove), temps {1: 40, 2: 44}
2026-12-24 10:00:01  start pose {1: -2, 2: 3149}, temps {1: 41, 2: 47}
2026-12-24 10:05:00  MOTOR ALARM: ID 2: overheating
2026-12-24 10:06:00  MOTOR ALARM: ID 2: overheating
2026-12-24 11:00:00  hot {1: 61, 2: 40}: resting until under 50 C with no alarm
2026-12-24 12:00:00  dance 2 (basic), temps {1: 42, 2: 39}
""")
    assert (r["highest"], r["latest"], r["last_line"]) == (61, 42, "2026-12-24 12:00:00"), r
    assert {k: p["count"] for k, p in r["problems"].items()} == {"motor alarm": 1, "too hot": 1}, r
    assert r["problems"]["motor alarm"]["when"] == "2026-12-24 10:06:00"


def test_old_kip2_log():                        # only greetings have a date; it goes past midnight
    r = read("""10:00:00  -> DANCING
2026-12-20 20:59:00  greeting #5
20:59:00  -> HELLO
21:00:00  -> SLEEPING until 07:00
07:00:00  waking up
07:01:00     temperatures {1: 43, 2: 38}
07:02:00     temperature check failed (1 in a row): no reply
""")
    assert r["last_line"] == "2026-12-21 07:02:00" and r["highest"] == 43, r
    assert r["problems"]["motor not answering"]["when"] == "2026-12-21 07:02:00"


def test_only_recent_days_count():
    log = """2026-12-01 10:00:00  temps {1: 64, 2: 40}
2026-12-01 10:00:01  MOTOR ALARM: ID 1: overload
2026-12-24 10:00:00  temps {1: 41, 2: 40}
"""
    r = read(log, dt.datetime(2026, 12, 20))
    assert r["highest"] == 41 and r["problems"] == {}, r


def crash(text):
    """The real output of a crashing program that uses stamp_output()."""
    code = f"import sys; sys.path.insert(0, {str(SHARED)!r})\nfrom stamped import stamp_output\nstamp_output()\n{text}"
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stderr


def test_real_crash_is_stamped_and_explained():
    err = crash("raise IOError('motor 2 gone')")
    assert all(line[:2] == "20" and line[19:21] == "  " for line in err.splitlines()), err
    r = read(err * 2)
    assert r["problems"]["crash"]["count"] == 2 and r["problems"]["crash"]["text"] == "OSError: motor 2 gone", r
    r = read(crash("try:\n    1/0\nexcept ZeroDivisionError:\n    raise IOError('second')"))
    assert r["problems"]["crash"]["count"] == 1, r


def test_stamps_each_line_once():
    out = io.StringIO()
    print("one", "two", file=Stamped(out))
    s = Stamped(out)
    print("a\nb", end="", file=s)
    print("c\n", file=s)
    lines = out.getvalue().split("\n")
    assert [line[21:] for line in lines] == ["one two", "a", "bc", "", ""], lines


def test_report():
    fine = {"ActiveState": "active", "ActiveEnterTimestamp": "Thu", "log_mb": 1, "free_gb": 20,
            **read("2026-12-24 10:00:00  temps {1: 41, 2: 40}\n")}
    assert report("kip1", fine, 7)[1] and "no problems" in report("kip1", fine, 7)[0]
    for bad in ({**fine, "ActiveState": "failed"}, {"error": "timed out"}, {"ActiveState": "active"},
                {**fine, **read("MOTOR ALARM: ID 1: overload\n")}):
        assert not report("kip1", bad, 7)[1], bad


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print("ok  ", name)
print("OK")
