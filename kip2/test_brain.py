"""Run on the laptop:  python3 kip2/test_brain.py   (no robot, camera or extra libraries needed; nothing moves).

Runs kip2's real behaviour code against pretend motors, a pretend camera and a pretend clock.
Not covered: the real camera, the person detector, and how the motors really move.
"""
import contextlib
import io
import json
import runpy
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "shared")]          # on the robot all files sit in one folder

from fake_motors import FakeSerial, kip2_motors                   # first: it replaces serial and lgpio


class FakeCamera:
    def get(self):
        time.sleep(0.01)
        return "frame", time.time()

    def close(self):
        pass


class FakeDetector:                                               # always sees one person, at x = 100
    def __init__(self, threads):
        pass

    def detect(self, frame):
        return [types.SimpleNamespace(center_x=100.0)]


sys.modules["camera"] = types.SimpleNamespace(Camera=FakeCamera)
sys.modules["person_detector"] = types.SimpleNamespace(PersonDetector=FakeDetector)

import kip_brain                                                  # noqa: E402
import perception                                                 # noqa: E402
from dxl_bus import DxlBus                                        # noqa: E402
from motors import BOW, TURN, Motors                              # noqa: E402
from spring import Spring                                         # noqa: E402

HELLO = json.loads(kip_brain.HELLO.read_text())
DT = 1 / kip_brain.RATE
REAL_LOCALTIME, REAL_STRFTIME = time.localtime, time.strftime


class FakeClock:
    """While active, time.sleep() returns at once and moves the clock forward instead."""
    def __init__(self, now=1_800_000_000.0):
        self.now, self.spin = now, 0.0

    def sleep(self, seconds):
        self.now += seconds

    def perf_counter(self):                                       # ends the driver's busy-wait straight away
        self.spin += 1.0
        return self.spin

    def __enter__(self):
        self.real = time.time, time.sleep, time.perf_counter, time.localtime
        time.time, time.sleep, time.perf_counter = lambda: self.now, self.sleep, self.perf_counter
        time.localtime = lambda: REAL_LOCALTIME(self.now)
        return self

    def __exit__(self, *_):
        time.time, time.sleep, time.perf_counter, time.localtime = self.real


class FakeEyes:
    """Perception's interface, with a person in view whenever `person` is a turn-motor position."""
    def __init__(self, clock, target):
        self.clock, self.target, self.last_seen, self.person = clock, target, 0.0, None

    def look(self):
        if self.person is not None:
            self.target, self.last_seen = self.person, self.clock.now


class Stage:
    """A Brain at 50 Hz: play(seconds) returns every tick as (time, state, turn goal, bow goal)."""
    def __init__(self, clock, turn=2000, bow=2100):
        self.clock, self.m = clock, kip2_motors(turn, bow)
        self.motors = Motors(DxlBus())
        self.motors.torque_on(kip_brain.MOTOR_SPEED, kip_brain.NO_RAMP)
        self.eyes = FakeEyes(clock, turn)
        self.brain = kip_brain.Brain(self.motors, self.eyes, HELLO)

    def play(self, seconds):
        ticks = []
        for _ in range(round(seconds / DT)):
            self.clock.now += DT
            self.eyes.look()
            self.brain.tick(self.clock.now, DT)
            ticks.append((self.clock.now, self.brain.state, self.m[TURN].word(30), self.m[BOW].word(30)))
        return ticks


def states(ticks):
    """The states in order, without repeats."""
    return [s for k, (_, s, *_) in enumerate(ticks) if k == 0 or s != ticks[k - 1][1]]


def test_dance_turn_hello_dance():
    with FakeClock() as clock:
        stage = Stage(clock)
        assert states(stage.play(20)) == ["DANCING"]
        stage.eyes.person, seen_at = 2600, clock.now
        ticks = stage.play(12)
        assert states(ticks) == ["DANCING", "TURNING", "HELLO", "DANCING"], states(ticks)
        starts = {s: next(t for t, state, *_ in ticks if state == s) for s in ("TURNING", "HELLO")}
        assert 0.5 <= starts["TURNING"] - seen_at <= 0.56
        assert 0.3 < starts["HELLO"] - starts["TURNING"] <= kip_brain.TURN_TIMEOUT + 2 * DT
        hello = [t for t in ticks if t[1] == "HELLO"]
        assert abs(len(hello) * DT - len(HELLO["body_positions"]) / HELLO["rate"]) < 3 * DT
        assert abs(hello[0][2] - 2600) <= 5 * 4096 / 360          # facing the person when the hello starts
        assert min(h[3] for h in hello) < 1100                    # and it really is the deep recorded bow


def test_greets_once_until_the_view_is_empty():
    with FakeClock() as clock:
        stage = Stage(clock)
        stage.eyes.person = 2300
        assert "HELLO" in states(stage.play(10))
        assert states(stage.play(20)) == ["DANCING"]              # still there: no second hello
        stage.eyes.person = None
        stage.play(3)
        stage.eyes.person = 2300
        assert states(stage.play(5)) == ["DANCING"]               # away for only 3 s: still no
        stage.eyes.person = None
        stage.play(5.5)
        stage.eyes.person = 2300
        assert "HELLO" in states(stage.play(5))                   # away for over 5 s: yes


def test_short_sighting_is_ignored():
    with FakeClock() as clock:
        stage = Stage(clock)
        stage.eyes.person = 2300
        stage.play(0.1)                                           # DROPOUT adds 0.3 s, so ~0.2 s would be enough
        stage.eyes.person = None
        assert states(stage.play(5)) == ["DANCING"]


def test_goals_stay_in_limits_and_never_jump():
    with FakeClock() as clock:
        stage = Stage(clock)
        ticks = stage.play(10)
        for person in (3600, None, 1100, None, 2000):             # corner to corner
            stage.eyes.person = person
            ticks += stage.play(8)
        assert all(1037 <= t[2] <= 3668 and 959 <= t[3] <= 2406 for t in ticks)
        fastest = {2: 90, 3: 180}                                 # deg/s, from FEEL
        for k, deg_s in fastest.items():
            assert max(abs(b[k] - a[k]) for a, b in zip(ticks, ticks[1:])) <= deg_s * 4096 / 360 * DT + 1


def run_program(seconds, asleep, person=None):
    """The whole of kip_brain.py as the service runs it, on the pretend clock. Returns (motors, output).

    asleep: the sleep hours, as (start, end) in seconds from the program's start."""
    m, out = kip2_motors(2000, 2100), io.StringIO()
    with FakeClock() as clock:
        sleep_at, wake_at = (REAL_STRFTIME("%H:%M:%S", REAL_LOCALTIME(clock.now + s)) for s in asleep)
        args = [str(seconds), "--sleep-at", sleep_at, "--wake-at", wake_at]
        class Eyes(FakeEyes):
            def __init__(self, to_motor, start):
                super().__init__(clock, start)
                self.person = person

            def start(self):
                self.last_seen = clock.now if person else 0.0

            close = start
        real, argv = perception.Perception, sys.argv
        perception.Perception, sys.argv = Eyes, ["kip_brain.py", *args]
        try:
            with contextlib.redirect_stdout(out):
                runpy.run_path(str(HERE / "kip_brain.py"), run_name="__main__")
        finally:
            perception.Perception, sys.argv = real, argv
    return m, out.getvalue()


def test_program_ends_relaxed():
    m, out = run_program(60, asleep=(-7200, -3600))
    assert "KIP is awake" in out and out.endswith("KIP relaxed.\n")
    assert m[TURN].mem[24] == m[BOW].mem[24] == 0 and m[TURN].mem[73] == 7          # torque off, ramp restored
    assert "temperatures" in out                                                    # checked after a full dance loop


def test_program_sleeps_and_wakes():
    m, out = run_program(300, asleep=(60, 200))
    order = [out.index(text) for text in ("KIP is awake", "-> SLEEPING", "waking up", "KIP relaxed.")]
    assert order == sorted(order) and m[TURN].mem[24] == m[BOW].mem[24] == 0


def test_spring_arrives_without_overshoot():
    s = Spring(0)
    path = [s.step(500, DT) for _ in range(200)]
    assert abs(path[-1] - 500) < 1 and max(path) < 501


def test_perception_process():
    """The real Perception process, with a pretend camera and detector."""
    to_motor = perception.load_model()
    eyes = perception.Perception(to_motor, 2000)
    eyes.start()
    end = time.time() + 5
    while eyes.last_seen == 0 and time.time() < end:
        time.sleep(0.01)
    assert eyes.x == 100.0 and eyes.target == to_motor(100.0) and time.time() - eyes.last_seen < 1
    eyes.close()
    assert not eyes._proc.is_alive()


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet):
                test()
            print("ok  ", name)
    print("OK")
