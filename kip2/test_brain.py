"""Run on the laptop:  python3 kip2/test_brain.py   (no robot, camera or extra libraries needed; nothing moves).

Runs kip2's real behaviour code against pretend motors, a pretend camera and a pretend clock.
Not covered: the real camera, the person detector, and how the motors really move.
"""
import contextlib
import io
import json
import os
import runpy
import signal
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
        self.start, self.events = now, []                         # events: (seconds from the start, what to do)

    def sleep(self, seconds):
        self.now += seconds
        while self.events and self.now - self.start >= self.events[0][0]:
            self.events.pop(0)[1]()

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


class Show:
    """The whole of kip_brain.py as the service runs it, on the pretend clock.

    asleep: the sleep hours, as (start, end) in seconds from the program's start (default: not asleep).
    visits: function (seconds from the start) -> True while a person is in view.
    events: {seconds from the start: function(show)}, in time order.
    eyes_start: called when the camera starts."""
    def __init__(self, seconds, asleep=(-7200, -3600), visits=lambda t: False, events=None, eyes_start=lambda: None,
                 temp=40):
        self.m, out, self.error = kip2_motors(2000, 2100), io.StringIO(), None
        self.m[TURN].mem[43] = temp
        self.clock = clock = FakeClock()
        handlers = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}

        class Eyes:
            target = 2300

            def __init__(self, to_motor, start):
                self.seen = 0.0

            def start(self):
                eyes_start()

            def close(self):
                time.sleep(2)                                     # the longest it waits for the camera process

            @property
            def last_seen(self):
                if visits(clock.now - clock.start):
                    self.seen = clock.now
                return self.seen

        real, argv = perception.Perception, sys.argv
        clock.events = [(t, lambda do=do: do(self)) for t, do in (events or {}).items()]
        with clock:
            sleep_at, wake_at = (REAL_STRFTIME("%H:%M:%S", REAL_LOCALTIME(clock.now + s)) for s in asleep)
            perception.Perception = Eyes
            sys.argv = ["kip_brain.py", str(seconds), "--sleep-at", sleep_at, "--wake-at", wake_at]
            try:
                with contextlib.redirect_stdout(out):
                    runpy.run_path(str(HERE / "kip_brain.py"), run_name="__main__")
            except (Exception, KeyboardInterrupt) as err:
                self.error = err
            finally:
                perception.Perception, sys.argv = real, argv
                for s, handler in handlers.items():
                    signal.signal(s, handler)
        self.out, self.seconds = out.getvalue(), clock.now - clock.start

    def relaxed(self):
        return self.m[TURN].mem[24] == self.m[BOW].mem[24] == 0

    def goals_while_relaxed(self):
        """How many goals were streamed while a motor had torque off."""
        on, count = {TURN: 0, BOW: 0}, 0
        for p in FakeSerial.packets:
            if p[4] == 0x03 and p[5] == 24:
                on[p[2]] = p[6]
            count += p[4] == 0x83 and not all(on.values())
        return count


def stop(show):
    os.kill(os.getpid(), signal.SIGTERM)


def heat(show):
    show.m[TURN].mem[43] = 70


def cool(show):
    show.m[TURN].mem[43] = 40


def test_program_ends_relaxed():
    show = Show(60)
    assert show.error is None and "KIP is awake" in show.out and show.out.endswith("KIP relaxed.\n")
    assert show.relaxed() and show.m[TURN].mem[73] == 7           # torque off, ramp restored
    assert "temperatures" in show.out                             # checked after a full dance loop


def test_program_sleeps_and_wakes():
    show = Show(300, asleep=(60, 200))
    order = [show.out.index(text) for text in ("KIP is awake", "-> SLEEPING", "waking up", "KIP relaxed.")]
    assert order == sorted(order) and show.relaxed() and show.error is None


# --- 1. temperature ---
def busy(t):                                                      # a new visitor every 9 s, all day
    return t % 9 < 3


def test_heat_is_noticed_with_constant_visitors():
    show = Show(400, visits=busy, events={100: heat, 250: cool})
    assert show.out.count("greeting #") > 20
    assert "motors warm" in show.out and "cooled to" in show.out and show.relaxed() and show.error is None


def test_temperature_checks_wait_for_a_gap_but_not_forever():
    times, real = [], Motors.temperatures

    def spy(motors):
        times.append(time.time())
        return real(motors)
    Motors.temperatures = spy
    try:
        show = Show(1000, visits=busy)
    finally:
        Motors.temperatures = real
    assert len(times) > 10 and max(b - a for a, b in zip(times, times[1:])) <= kip_brain.TEMP_LATEST + 0.1
    before = [text.rsplit("-> ", 1)[1].split()[0] for text in show.out.split("temperatures {")[:-1]]
    assert set(before) == {"DANCING"}, before                     # never in the middle of TURNING or HELLO

    with FakeClock() as clock:                                    # stuck in HELLO: the last limit still holds
        kip = kip_brain.Kip(None, HELLO, None, "00:00", "00:00")
        kip.brain = types.SimpleNamespace(state="HELLO", between_moves=False)
        kip.next_check(46, 75)
        assert not kip.check_due(clock.now + 74.9) and kip.check_due(clock.now + 75)


def test_failed_temperature_checks_stop_the_program():
    show = Show(600, events={100: lambda show: show.m[BOW].mute.add(43)})
    assert isinstance(show.error, IOError) and "check failed (3 in a row)" in show.out
    assert show.relaxed() and show.seconds < 200                  # an error exit: systemd starts it again


def test_one_failed_check_is_logged_and_retried():
    show = Show(200, events={90: lambda show: show.m[BOW].mute.add(43), 97: lambda show: show.m[BOW].mute.clear()})
    assert show.error is None and "check failed (1 in a row)" in show.out and "(2 in a row)" not in show.out


# --- 2. always relaxed at the end ---
def test_camera_error_at_start_relaxes():
    def broken():
        raise RuntimeError("no camera")
    show = Show(60, eyes_start=broken)
    assert isinstance(show.error, RuntimeError) and show.relaxed()


def test_stop_during_start_relaxes():
    show = Show(60, eyes_start=lambda: stop(None))
    assert show.error is None and show.relaxed()


def test_second_stop_doesnt_cut_the_cleanup_short():
    show = Show(600, events={30: stop, 31: stop, 32.5: stop})
    assert show.error is None and show.relaxed() and show.out.endswith("KIP relaxed.\n")
    assert show.seconds - 30 < 10                                 # kip.service allows 15 s


# --- 3. a failed torque-on ---
def test_failed_torque_on_after_cooling_exits():
    def cool_but_broken(show):
        cool(show)
        show.m[BOW].stuck.add(24)
    show = Show(600, events={30: heat, 100: cool_but_broken})
    assert "cooled to" in show.out and isinstance(show.error, IOError)
    assert show.relaxed() and show.goals_while_relaxed() == 0


def test_failed_torque_on_after_sleeping_exits():
    show = Show(600, asleep=(60, 200), events={150: lambda show: show.m[BOW].stuck.add(24)})
    assert "waking up" in show.out and isinstance(show.error, IOError)
    assert show.relaxed() and show.goals_while_relaxed() == 0


# --- 4. stopping while relaxed ---
def test_stop_while_asleep_sends_no_goals():
    show = Show(900, asleep=(60, 800), events={300: stop})
    assert show.error is None and "SLEEPING" in show.out and show.seconds < 340
    assert show.relaxed() and show.goals_while_relaxed() == 0


def test_stop_while_cooling_sends_no_goals():
    show = Show(900, events={30: heat, 300: stop})
    assert show.error is None and "resting" in show.out and show.seconds < 340
    assert show.relaxed() and show.goals_while_relaxed() == 0


def test_stop_at_night_after_a_reboot():
    show = Show(900, asleep=(-60, 800), events={300: stop})
    assert show.error is None and show.relaxed() and show.goals_while_relaxed() == 0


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


def test_closing_eyes_that_never_opened():
    perception.Perception(perception.load_model(), 2000).close()


def test_stuck_camera_process_is_killed():
    """A camera process that hangs must not keep the program from exiting (systemd couldn't restart it)."""
    real = FakeCamera.get
    FakeCamera.get = lambda self: time.sleep(60)
    try:
        eyes = perception.Perception(perception.load_model(), 2000)
        eyes.start()
        time.sleep(0.3)
        eyes.close()
        assert not eyes._proc.is_alive()
    finally:
        FakeCamera.get = real


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    test()
                print("ok  ", name)
            except (Exception, KeyboardInterrupt) as err:
                failed += 1
                print("FAIL", name, type(err).__name__, err)
    print("OK" if not failed else f"{failed} failing")
    sys.exit(failed > 0)
