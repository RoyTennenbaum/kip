"""Run on the laptop:  python3 kip1/tests/test_follower.py   (prints OK when all the rules are right)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "kip1"), str(ROOT / "shared")]

import follower
from follower import Follower

ALIVE = {"type": "alive"}


def hello(id):
    return {"type": "hello", "id": id}


def test_alive_is_not_a_greeting():
    assert Follower().on_message(ALIVE, 100) is False, "an 'alive' message must not cause a greeting"


def test_hello_greets():
    assert Follower().on_message(hello(7), 100) is True, "the first hello should return True"


def test_repeated_hello_greets_once():
    f = Follower()
    got = [f.on_message(hello(7), 100 + k / 10) for k in range(3)]
    assert got == [True, False, False], f"same id 3 times should give [True, False, False], got {got}"


def test_next_visitor_greets_again():
    f = Follower()
    got = [f.on_message(m, 100) for m in (hello(7), ALIVE, hello(7), hello(8))]
    assert got == [True, False, False, True], f"hello 7, alive, hello 7, hello 8: got {got}"


def test_never_heard():
    assert Follower().kip2_is_here(100) is False, "we never heard from kip2, so it isn't here"


def test_silent_s_is_sensible():
    assert follower.SILENT_S is not None, "choose a number for SILENT_S"
    assert 2 <= follower.SILENT_S <= 10, "under 2 s, one lost message looks like silence; over 10 s is a long wait"


def test_goes_silent_and_comes_back():
    f, s = Follower(), follower.SILENT_S
    assert s is not None, "choose a number for SILENT_S"
    f.on_message(ALIVE, 100)
    assert f.kip2_is_here(100 + s - 0.5) is True, "heard from it recently enough: still here"
    assert f.kip2_is_here(100 + s + 0.5) is False, "silent too long: gone"
    f.on_message(hello(7), 200)
    assert f.kip2_is_here(200.5) is True, "a hello counts as hearing from kip2 too"
    f.on_message(hello(7), 200 + s)
    assert f.kip2_is_here(200 + s + 0.5) is True, "even a repeated hello shows kip2 is here"



def test_dance_start():
    now_clock, f, s = follower.time.time(), Follower(), follower.SILENT_S
    assert f.dance_start(100) is None
    assert f.on_message({"type": "dance", "start_at": now_clock - 50}, 100) is False
    assert f.dance_start(101) == now_clock - 50
    f.on_message(ALIVE, 100 + s)
    assert f.dance_start(100 + s + 0.5) is None, "kip2 is here but stopped announcing: dance alone"


def test_strange_start_times_are_ignored():
    for value in ("soon", None, True, float("nan"), float("inf"), 0, -5, 1e300, [1]):
        f = Follower()
        f.on_message({"type": "dance", "start_at": value}, 100)
        assert f.dance_start(100) is None, value


def test_look():
    f = Follower()
    assert f.look_yaw(100) is None
    assert f.on_message({"type": "look", "yaw": 0}, 100) is False, "looking is not greeting"
    assert -30 < f.look_yaw(101) < -10, "kip1 stands on kip2's left, so it sees somebody in front of kip2 on its right"
    assert f.look_yaw(100 + follower.LOOK_S) is None
    f.on_message({"type": "hello", "id": 1, "yaw": 30}, 200)
    assert f.look_yaw(201) > 0, "every 'look' was lost, but the hello says where too"
    f.on_message({"type": "hello", "id": 2}, 300)
    assert -30 < f.look_yaw(301) < -10, "no direction at all: to the front"
    for value in ("left", None, True, float("nan"), float("inf"), 500):
        f = Follower()
        f.on_message({"type": "look", "yaw": value}, 100)
        assert f.look_yaw(100) is None, value


failed = 0
for name, test in list(globals().items()):
    if name.startswith("test_"):
        try:
            test()
            print("ok  ", name)
        except NotImplementedError:
            failed += 1
            print("TODO", name)
        except Exception as e:
            failed += 1
            print("FAIL", name, "-", e if isinstance(e, AssertionError) else repr(e))
print(f"{failed} to go" if failed else "OK")
sys.exit(bool(failed))
