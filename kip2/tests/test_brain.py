"""Run on the laptop:  python3 kip2/tests/test_brain.py   (no robot, camera or extra libraries needed; nothing moves).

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

KIP2 = Path(__file__).resolve().parents[1]
SHARED = KIP2.parent / "shared"                                   # on the robot, shared/*.py sits next to kip_brain.py
sys.path[:0] = [str(KIP2), str(SHARED), str(SHARED / "tests")]

from fake_motors import FakeClock, goals_while_relaxed, kip2_motors, run_tests                   # first: it replaces serial and lgpio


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


sys.modules["vision.camera"] = types.SimpleNamespace(Camera=FakeCamera)
sys.modules["vision.person_detector"] = types.SimpleNamespace(PersonDetector=FakeDetector)

import duet                                                       # noqa: E402
import hello_bow                                                  # noqa: E402
import kip_brain                                                  # noqa: E402
import kip_link                                                   # noqa: E402
from dxl_bus import DxlBus                                        # noqa: E402
from motors import BOW, TURN, Motors                              # noqa: E402
from spring import Spring                                         # noqa: E402
from vision import perception                                     # noqa: E402

HELLO = json.loads(kip_brain.HELLO.read_text())
DT = 1 / kip_brain.RATE
REAL_LOCALTIME, REAL_STRFTIME = time.localtime, time.strftime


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
        self.eyes, self.looks = FakeEyes(clock, turn), []
        self.brain = kip_brain.Brain(self.motors, self.eyes, HELLO, types.SimpleNamespace(
            say_hello=lambda now, yaw: None, say_look=lambda now, yaw: self.looks.append(yaw)))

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
        assert len(stage.looks) == 1 and abs(stage.looks[0] - (2600 - kip_brain.HOME) * 360 / 4096) < 1e-6      # for kip1
        starts = {s: next(t for t, state, *_ in ticks if state == s) for s in ("TURNING", "HELLO")}
        assert 0.4 <= starts["TURNING"] - seen_at <= 0.56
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
        stage.play(1.2)
        stage.eyes.person = 2300
        assert states(stage.play(5)) == ["DANCING"]               # away for only 1.2 s: still no
        stage.eyes.person = None
        stage.play(5.5)
        stage.eyes.person = 2300
        assert "HELLO" in states(stage.play(5))                   # away for over 2 s: yes


def test_short_sighting_is_ignored():
    with FakeClock() as clock:
        stage = Stage(clock)
        stage.eyes.person = 2300
        stage.play(0.1)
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
                 temp=40, kip1=lambda t: False):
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

        self.sent = sent = []                                     # hellos to kip1: (seconds from the start, printed so far)
        self.ticks = 0

        class PretendLink:
            def __init__(self, peer):
                pass

            def say_hello(self, now, yaw):
                sent.append((clock.now - clock.start, out.getvalue()))

            def say_look(self, now, yaw):
                pass

            def tick(self, now):
                show.ticks += 1

            def receive(self):                                    # kip1 is there when kip1(seconds) is true
                return [{"type": "alive"}] if kip1(clock.now - clock.start) else []

        show, real_link = self, kip_link.Link
        real, argv = perception.Perception, sys.argv
        clock.events = [(t, lambda do=do: do(self)) for t, do in (events or {}).items()]
        with clock:
            sleep_at, wake_at = (REAL_STRFTIME("%H:%M:%S", REAL_LOCALTIME(clock.now + s)) for s in asleep)
            perception.Perception, kip_link.Link = Eyes, PretendLink
            sys.argv = ["kip_brain.py", str(seconds), "--sleep-at", sleep_at, "--wake-at", wake_at]
            try:
                with contextlib.redirect_stdout(out):
                    runpy.run_path(str(KIP2 / "kip_brain.py"), run_name="__main__")
            except (Exception, KeyboardInterrupt) as err:
                self.error = err
            finally:
                perception.Perception, sys.argv, kip_link.Link = real, argv, real_link
                for s, handler in handlers.items():
                    signal.signal(s, handler)
        self.out, self.seconds = out.getvalue(), clock.now - clock.start

    def relaxed(self):
        return self.m[TURN].mem[24] == self.m[BOW].mem[24] == 0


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


def test_kip1_is_told_once_per_visitor_as_the_hello_starts():
    show = Show(60, visits=lambda t: 10 < t < 13 or 30 < t < 33)
    assert show.out.count("greeting #") == 2 and show.ticks > 1000
    assert len(show.sent) == 2, f"2 visitors, but kip1 was told {len(show.sent)} times"
    for (when, printed), arrives in zip(show.sent, (10, 30)):
        assert arrives < when < arrives + 4 and printed.rstrip().splitlines()[-1].endswith("-> TURNING"), printed


def test_dances_with_kip1_only_while_it_is_there():
    show = Show(120, kip1=lambda t: 20 < t < 60)
    here, gone = (show.out.index(text) for text in ("kip1 is here", "kip1 went silent"))
    assert here < gone and show.out.count("kip1 is here") == 1 and show.error is None and show.relaxed()


def test_the_shared_dance_follows_the_clock_even_after_a_hello():
    with FakeClock() as clock:
        stage = Stage(clock, turn=2100, bow=2186)
        stage.brain.start_at = clock.now + 1
        stage.play(20)
        stage.eyes.person = 2100
        ticks = stage.play(12)
        stage.eyes.person = None
        assert "HELLO" in states(ticks)
        for now, _, turn, _ in stage.play(30)[100:]:              # 2 s to join again
            wanted = [duet.target_at(stage.brain.part, now - stage.brain.start_at - late / 50)[1] for late in range(40)]
            assert min(wanted) - 2 <= (turn - kip_brain.MIDDLE) * 360 / 4096 <= max(wanted) + 2, now


def test_faces_the_front_only_to_greet():
    whole = round(sum(m[2] for m in duet.whole_part("kip2")))
    for alone in (True, False):
        with FakeClock() as clock:
            stage = Stage(clock)
            stage.brain.start_at = None if alone else clock.now
            stage.play(4)
            yaw = [(t[2] - kip_brain.HOME) * 360 / 4096 for t in stage.play(50 if alone else whole)]
            assert sum(abs(y) < 20 for y in yaw) / len(yaw) < 0.06 and min(yaw) > 5, (alone, min(yaw))
    songs = [sum(m[2] for m in parts["kip2"]) for _, parts in duet.SETLIST]
    for k in range(len(songs)):                                   # a visitor on either side, in the middle of each song
        for person in (kip_brain.HOME - 370, kip_brain.HOME + 370):
            with FakeClock() as clock:
                stage = Stage(clock)
                stage.brain.start_at = clock.now
                stage.play(sum(songs[:k]) + songs[k] / 2)
                stage.eyes.person = person
                ticks = stage.play(8)
                stage.eyes.person = None
                hello = [t for t in ticks if t[1] == "HELLO"]
                assert abs(hello[0][2] - person) < 5 * 4096 / 360, "facing them before the hello, not cut short"
                assert max(abs(b[2] - a[2]) for a, b in zip(ticks, ticks[1:]) if b[1] != "DANCING") < 95 * 4096 / 360 * DT
                after = stage.play(12)[200:]
                assert min(t[2] for t in after) > kip_brain.HOME + 10 * 4096 / 360, k


def test_kip1_has_the_same_bow():
    body, ticks = HELLO["body_positions"], 4096 / 360
    for i, position in enumerate(body[:-1]):
        assert abs(min(116, (body[0] - position) / ticks) - hello_bow.forward_deg(i / HELLO["rate"])) < 1.5, i


# --- 1. temperature ---
def busy(t):                                                      # a new visitor every 9 s, all day
    return t % 9 < 3


def test_heat_is_noticed_with_constant_visitors():
    show = Show(400, visits=busy, events={100: heat, 250: cool})
    assert show.out.count("greeting #") > 20
    assert "hot {1: 70" in show.out and "cooled to" in show.out and show.relaxed() and show.error is None


def test_overheating_or_overload_alarm_rests():
    for bits, name in ((0x04, "overheating"), (0x20, "overload")):
        show = Show(400, events={100: lambda show: setattr(show.m[BOW], "error", bits),
                                 250: lambda show: setattr(show.m[BOW], "error", 0)})
        assert f"ID 2: {name}: resting" in show.out and "cooled to" in show.out, show.out
        assert show.relaxed() and show.error is None and goals_while_relaxed() == 0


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
        kip = kip_brain.Kip(None, HELLO, None, "00:00", "00:00", None)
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
    assert show.relaxed() and goals_while_relaxed() == 0


def test_failed_torque_on_after_sleeping_exits():
    show = Show(600, asleep=(60, 200), events={150: lambda show: show.m[BOW].stuck.add(24)})
    assert "waking up" in show.out and isinstance(show.error, IOError)
    assert show.relaxed() and goals_while_relaxed() == 0


# --- 4. stopping while relaxed ---
def test_stop_while_asleep_sends_no_goals():
    show = Show(900, asleep=(60, 800), events={300: stop})
    assert show.error is None and "SLEEPING" in show.out and show.seconds < 340
    assert show.relaxed() and goals_while_relaxed() == 0


def test_stop_while_cooling_sends_no_goals():
    show = Show(900, events={30: heat, 300: stop})
    assert show.error is None and "resting" in show.out and show.seconds < 340
    assert show.relaxed() and goals_while_relaxed() == 0


def test_stop_at_night_after_a_reboot():
    show = Show(900, asleep=(-60, 800), events={300: stop})
    assert show.error is None and show.relaxed() and goals_while_relaxed() == 0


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


def looks_in_2_s(people):
    looks, real = perception.mp.Value("i", 0), perception.PersonDetector

    class Counting(FakeDetector):
        def detect(self, frame):
            looks.value += 1
            return super().detect(frame) if people else []
    perception.PersonDetector = Counting
    try:
        eyes = perception.Perception(lambda x: x, 0)
        eyes.start()
        time.sleep(2)
        eyes.close()
    finally:
        perception.PersonDetector = real
    return looks.value


def test_detector_rests_between_looks():
    for people in (True, False):                                  # 2 per second, whether somebody is there or not
        assert 3 <= looks_in_2_s(people) <= 5


def test_one_glimpse_is_not_a_visitor_but_one_missed_look_is_forgiven():
    glimpse = Show(20, visits=lambda t: 10 <= t < 10.02)
    assert "greeting #" not in glimpse.out
    missed = Show(20, visits=lambda t: any(abs(t - s) < 0.011 for s in (10, 11.05)))                 # 10.5 was missed
    assert missed.out.count("greeting #") == 1


def test_greets_each_visitor_once_at_two_looks_a_second():
    jitter = (0, 0.05, -0.05, 0.03, -0.04, 0.05)
    for miss in (None, 1, 2, 5):                                  # which look of each visit doesn't see them
        looks = [start + k * 0.5 + jitter[k % 6] for start in (10, 40) for k in range(24) if k != miss]     # 12 s each
        show = Show(70, visits=lambda t: any(0 <= t - s < 0.021 for s in looks))
        assert show.error is None and show.out.count("greeting #") == 2, (miss, show.out)
        for (when, _), arrives in zip(show.sent, (10, 40)):
            assert arrives + 0.4 < when < arrives + 4.2, (miss, when)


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
    run_tests(globals())
