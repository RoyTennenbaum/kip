"""Run on the laptop:  python3 kip1/tests/test_dance.py   (no robot needed; nothing moves).

Runs kip1's real dance.py and kip_idle.py against pretend motors and a pretend clock.
Not covered: how the real motors move, and real serial timing.
"""
import contextlib
import io
import os
import signal
import sys
import time
from pathlib import Path

KIP1 = Path(__file__).resolve().parents[1]
SHARED = KIP1.parent / "shared"                                   # on the robot, shared/*.py sits next to dance.py
sys.path[:0] = [str(KIP1), str(SHARED), str(SHARED / "tests")]

from fake_motors import FakeClock, FakeSerial, goals_while_relaxed, kip1_motors, run_tests      # first: fakes serial

import dance                                                      # noqa: E402
import duet                                                       # noqa: E402
import hello_bow                                                  # noqa: E402
import kip_idle                                                   # noqa: E402
from motors import BOW, TURN, catch_stop_signals                  # noqa: E402
from placement import AWAY, seen_from_kip1                            # noqa: E402

HOME = 21                          # as the pretend motor counts: it starts at -20
MIDDLE = HOME + round(AWAY["kip1"] * 4096 / 360)
VOLTAGE, OVERHEATING, OVERLOAD = 0x01, 0x04, 0x20


class Show:
    """Run a program on the pretend clock. events: {seconds from the start: function(show)}, in time order."""
    def __init__(self, program, events=None, before=lambda m: None, **pose):
        self.m, out, self.error = kip1_motors(**pose), io.StringIO(), None
        before(self.m)
        self.clock = clock = FakeClock()
        clock.events = [(t, lambda do=do: do(self)) for t, do in (events or {}).items()]
        self.goals, real_write = [], FakeSerial.write              # (seconds, turn, bow, turn speed, bow speed)

        def spy(serial, pkt):
            real_write(serial, pkt)
            if pkt[4] == 0x83:
                turn, turn_speed, bow, bow_speed = (pkt[k] | pkt[k + 1] << 8 for k in (8, 10, 13, 15))
                self.goals.append((clock.now - clock.start, turn - (turn >> 15 << 16), bow, turn_speed, bow_speed))
        handlers = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
        FakeSerial.write = spy
        try:
            with clock, contextlib.redirect_stdout(out):
                catch_stop_signals()
                program()
        except (Exception, KeyboardInterrupt) as err:
            self.error = err
        finally:
            FakeSerial.write = real_write
            for s, handler in handlers.items():
                signal.signal(s, handler)
        self.out, self.seconds = out.getvalue(), clock.now - clock.start

    def rested(self):
        """Ended in the rest pose with torque confirmed off."""
        return (self.m[TURN].mem[24] == self.m[BOW].mem[24] == 0 and self.m[BOW].word(30) == dance.DANCE_POSE
                and self.out.rstrip().endswith("at rest pose, torque off (verified)"))


def once(style="groove"):
    return lambda: dance.run(style=style, loops=1)


def stop(show):
    os.kill(os.getpid(), signal.SIGTERM)


def alarm(bits, sid=BOW):
    def do(show):
        show.m[sid].error = bits
    return do


def test_normal_run():
    for style, (routine, turn_deg, _, beat) in dance.STYLES.items():
        show = Show(once(style))
        assert show.error is None and "torque on (verified)" in show.out and show.rested()
        assert len(show.goals) == len(routine) + 2                # rise + moves + rest
        for (a, *_), (b, *_), (_, _, beats) in zip(show.goals[1:], show.goals[2:], routine):
            assert abs(b - a - beats * beat - dance.SEND_GAP_S) < 1e-3
        assert all(abs(g[1] - MIDDLE) <= turn_deg * 4096 / 360 and 1598 <= g[2] <= 3177 for g in show.goals[:-1])
        assert show.goals[-1][1] == HOME                          # rests facing home, so the next start knows where it is
        assert goals_while_relaxed() == 0


def test_the_measured_directions():
    assert dance.UPRIGHT - dance.DANCE_POSE == 983 and dance.HELLO_START < dance.DANCE_POSE     # folded = LOWER numbers
    show = Show(lambda: dance.run(style="basic", loops=1))
    nod_dip, nod_rise = show.goals[5][2], show.goals[6][2]        # basic's first nod: (0, 1), (0, -0.6)
    assert nod_dip < dance.DANCE_POSE < nod_rise


def test_starting_at_the_forward_hard_stop():
    show = Show(once(), bow=3229)                                 # outside BOW_SAFE
    seconds, _, bow, _, speed = show.goals[0]
    assert bow == dance.DANCE_POSE and speed <= 66                   # up to ~45 deg/s, not a jump
    assert show.goals[1][0] - seconds > 2.4 and show.rested()


def test_stop_mid_dance():
    show = Show(once(), {8: stop})
    assert isinstance(show.error, KeyboardInterrupt) and show.rested() and show.seconds < 13


def test_second_stop_doesnt_cut_the_cleanup_short():
    show = Show(once(), {8: stop, 9: stop, 11: stop})
    assert isinstance(show.error, KeyboardInterrupt) and show.rested()
    assert 12 < show.seconds < 15                                 # the full 4 s rest; kip.service allows 15 s


def test_failed_torque_on_sends_no_goals():
    show = Show(once(), before=lambda m: m[BOW].stuck.add(24))
    assert isinstance(show.error, IOError) and show.goals == [] and "torque on (verified)" not in show.out
    assert show.m[TURN].mem[24] == show.m[BOW].mem[24] == 0


def test_verified_is_only_printed_when_true():
    show = Show(once(), {8: lambda show: show.m[TURN].stuck.add(24)})
    assert "torque off (verified)" not in show.out and "torque-off not confirmed" in show.out


def test_serious_alarm_stops_the_dance_quickly():
    for bits in (OVERLOAD, OVERHEATING, OVERLOAD | VOLTAGE):
        for sid in (TURN, BOW):
            for at in (1, 8.02, 8.1, 14.7):                       # the first one is during the rise
                show = Show(once(), {at: alarm(bits, sid)})
                assert show.error is None and "stopping" in show.out and show.rested()
                assert show.goals[-1][0] - at < 0.35, (bits, sid, at, show.goals[-1][0])


def test_voltage_and_angle_alarms_are_only_logged():
    show, plain = Show(once(), {8: alarm(VOLTAGE | 0x02)}), Show(once())
    assert "MOTOR ALARM: ID 2: voltage" in show.out and show.rested() and show.goals == plain.goals


def test_doesnt_start_with_an_alarm_or_too_hot():
    show = Show(once(), before=lambda m: setattr(m[BOW], "error", OVERLOAD))
    assert "not dancing" in show.out and show.goals == [] and show.error is None
    show = Show(once(), before=lambda m: m[TURN].mem.__setitem__(43, 60))
    assert "not dancing" in show.out and show.goals == [] and show.error is None


def test_getting_hot_stops_after_the_loop():
    show = Show(lambda: dance.run(120, "groove"), {8: lambda show: show.m[TURN].mem.__setitem__(43, 60)})
    assert "loop 1 (groove) done" in show.out and "hot {1: 60" in show.out and "loop 2" not in show.out and show.rested()


def test_lost_replies_dont_change_the_timing():
    def silent(show):                                             # the bow motor stops answering during the moves
        show.m[BOW].mute.add(43)

    def answers(show):
        show.m[BOW].mute.clear()
    assert Show(once(), {8: silent, 12: answers}).goals == Show(once()).goals


def test_multi_turn_setup_is_verified():
    def one_turn(m):
        m[TURN].mem[6:10] = bytes([0, 0, 0xFF, 0x0F])             # limits 0..4095
    show = Show(once(), before=one_turn, turn=100)
    assert show.m[TURN].word(6) == show.m[TURN].word(8) == 4095 and show.rested()

    def refuses(m):
        one_turn(m)
        m[TURN].stuck.add(6)
    show = Show(once(), before=refuses, turn=100)
    assert isinstance(show.error, IOError) and show.goals == []


# --- the service ---
class FakeLink:
    """Messages that arrive from kip2: [(seconds from the start, message)]."""
    def __init__(self, mail):
        self.mail, self.start = list(mail), time.time()

    def tick(self, now):
        pass

    def receive(self):
        here = [m for m in self.mail if m[0] <= time.time() - self.start][:50]
        del self.mail[:len(here)]
        return [msg for _, msg in here]


def idle(events, asleep=(-2, -1), mail=(), **kw):
    """The service, asleep between these seconds from its start (default: never)."""
    def program():
        start, real = time.time(), (kip_idle.asleep_now, kip_idle.Link)
        kip_idle.asleep_now = lambda: asleep[0] <= time.time() - start < asleep[1]
        kip_idle.Link = lambda peer: FakeLink(mail)
        try:
            kip_idle.main()
        finally:
            kip_idle.asleep_now, kip_idle.Link = real
    return Show(program, events, **kw)


def test_idle_dances_without_breaks_and_stops_cleanly():
    show = idle({3600: stop})
    times = [g[0] for g in show.goals]
    assert show.error is None and "stopped" in show.out and times[-1] >= 3600
    assert max(b - a for a, b in zip(times, times[1:])) < 3        # the longest gap is one move
    assert show.out.count("torque on (verified)") == 1 and "(basic)" in show.out and "(groove)" in show.out
    assert all(abs(g[1] - MIDDLE) <= 45 * 4096 / 360 and 1598 <= g[2] <= 3177 for g in show.goals[:-1])
    assert show.m[TURN].mem[24] == show.m[BOW].mem[24] == 0 and goals_while_relaxed() == 0


def test_idle_sleeps_at_night():
    show = idle({1500: stop}, asleep=(300, 1200))
    assert show.error is None and "sleeping until 07:00" in show.out and "waking up" in show.out
    assert not [g for g in show.goals if 330 < g[0] < 1200] and [g for g in show.goals if g[0] > 1200]
    assert show.out.count("at rest pose, torque off (verified)") == 2 and goals_while_relaxed() == 0


def test_idle_started_at_night_stays_still():
    show = idle({900: stop}, asleep=(0, 1200))
    assert show.error is None and show.goals == [] and "stopped" in show.out


def test_idle_waits_for_the_alarm_to_clear():
    show = idle({300: alarm(0), 400: stop},
                before=lambda m: setattr(m[BOW], "error", OVERLOAD))
    assert show.goals and show.goals[0][0] >= 300 and show.out.count("overload: resting until") == 1


def test_idle_cools_down():
    def temp(value):
        return lambda show: show.m[TURN].mem.__setitem__(43, value)
    show = idle({200: temp(55), 300: temp(49), 400: stop},
                before=lambda m: m[TURN].mem.__setitem__(43, 62))
    assert show.goals[0][0] >= 300 and show.out.count("resting until under") == 1


def test_idle_cools_down_after_a_hot_dance():
    def temp(value):
        return lambda show: show.m[TURN].mem.__setitem__(43, value)
    show = idle({20: temp(60), 50: temp(59), 300: temp(49), 400: stop})     # 59 is not cool enough
    assert not [g for g in show.goals if 60 < g[0] < 300] and [g for g in show.goals if g[0] >= 300]
    assert show.out.count("resting until under") == 1


# --- hello ---
def forward(goal):
    return (goal[2] - dance.HELLO_START) * 360 / 4096


def hello(at, id=1):
    return [(at + k / 10, {"type": "hello", "id": id}) for k in range(3)]


def bows(show):
    """When each hello bow passed 30 degrees forward (the dances never do)."""
    return [b[0] for a, b in zip(show.goals, show.goals[1:]) if forward(a) < 30 <= forward(b)]


def faces_the_front(show, hello_at, bow_ends, yaw=0):
    """Towards the visitor before the bow is deep, and until it ends, though it began far away."""
    there = HOME + seen_from_kip1(yaw) * 4096 / 360
    late = [g[0] - hello_at for g in show.goals if hello_at + 1.7 < g[0] < bow_ends - 0.15 and abs(g[1] - there) > 5 * 4096 / 360]
    assert not late, (hello_at, late[-1])


def test_bows_at_once_like_kip2_then_dances_on():
    alive = [(t, {"type": "alive"}) for t in range(200)]
    mail = sorted(alive + hello(40) + hello(90, id=2), key=lambda m: m[0])
    show = idle({200: stop}, mail=mail)
    assert show.error is None and len(bows(show)) == 2, bows(show)
    for sent in (40, 90):
        during = [g for g in show.goals if sent + 0.15 < g[0] < sent + 4]
        assert len(during) > 180                                               # 50 goals a second
        faces_the_front(show, sent, sent + 4)
        assert 114 < max(map(forward, during)) <= 116.1
        for g in [g for g in during if g[0] > sent + 0.6]:                       # the recorded curve, slightly behind
            near = [hello_bow.forward_deg(g[0] - sent - late / 100) for late in range(0, 30)]
            assert min(near) - 1 <= forward(g) <= max(near) + 1, (g[0] - sent, forward(g))
    steps = [abs(forward(b) - forward(a)) for a, b in zip(show.goals, show.goals[1:]) if b[0] - a[0] < 0.03]
    assert max(steps) < 5                                                        # never a jump
    assert show.m[BOW].mem[73] == dance.ACCEL[BOW] or show.m[BOW].mem[24] == 0
    assert show.out.count("torque on (verified)") == 1 and show.goals[-2][0] > 190


def test_stop_in_the_middle_of_a_bow():
    show = idle({41.5: stop}, mail=hello(40))
    assert show.error is None and show.m[BOW].word(30) == dance.DANCE_POSE
    assert show.goals[-1][4] * 7.78 * 3.5 > show.goals[-2][2] - dance.DANCE_POSE > 300    # back before torque goes off


def test_no_bow_when_hot_or_with_an_alarm():
    def hot(show):
        show.m[TURN].mem[43] = 60
    for trouble in (hot, alarm(OVERHEATING)):
        show = idle({40: trouble, 100: stop}, mail=hello(40.01))
        assert bows(show) == [] and "resting until under" in show.out and not [g for g in show.goals if g[0] > 60]


def announced(start, first, last):
    """kip2's messages: `start` = when the dance starts, repeated every second from `first` to `last`."""
    zero = [None]

    class Announcement(dict):                                     # start_at by the pretend clock, once that runs
        def __getitem__(self, key):
            if key == "start_at":
                return zero[0] + start
            return super().__getitem__(key)
    return zero, [(t, Announcement(type="dance", start_at=0)) for t in range(first, last)]


def dance_with_kip2(events, start, first, last, extra=(), **kw):
    zero, mail = announced(start, first, last)
    real = FakeLink.__init__

    def init(self, mail):
        real(self, mail)
        zero[0] = self.start
    FakeLink.__init__ = init
    try:
        return idle(events, mail=sorted(mail + list(extra), key=lambda m: m[0]), **kw)
    finally:
        FakeLink.__init__ = real


def follows_the_clock(show, start, a, b):
    part = duet.whole_part("kip1")
    for t, turn, *_ in show.goals:
        if a < t < b:
            wanted = [duet.target_at(part, t - start - late / 50)[1] for late in range(40)]
            assert min(wanted) - 2 <= (turn - MIDDLE) * 360 / 4096 <= max(wanted) + 2, (t, turn)


def test_dances_together_by_the_clock_and_greets_in_between():
    show = dance_with_kip2({200: stop}, 22, 20, 120, extra=hello(60))
    assert show.error is None and len(bows(show)) == 1 and 60 < bows(show)[0] < 61.5
    follows_the_clock(show, 22, 30, 60)
    follows_the_clock(show, 22, 67, 128)                          # joins again after the hello
    assert "together, temps" in show.out and show.goals[-2][0] > 190                       # and then dances on alone
    close = [(a, b) for a, b in zip(show.goals, show.goals[1:]) if 24 < a[0] < 128]
    assert max(b[0] - a[0] for a, b in close) < 0.06 and max(abs(b[1] - a[1]) for a, b in close) < 25
    assert show.m[TURN].mem[24] == show.m[BOW].mem[24] == 0 and goals_while_relaxed() == 0


def test_alarm_heat_and_stop_while_together():
    def hot(show):
        show.m[TURN].mem[43] = 60
    show = dance_with_kip2({60: alarm(OVERLOAD), 100: stop}, 22, 20, 100)
    assert not [g for g in show.goals if g[0] > 60.4] and "resting until" in show.out
    show = dance_with_kip2({60: hot, 130: stop}, 22, 20, 130)
    assert not [g for g in show.goals if g[0] > 60 + dance.HEALTH_S + 1] and "resting until" in show.out
    show = dance_with_kip2({62: stop}, 22, 20, 100, extra=hello(60))
    assert show.error is None and show.m[BOW].word(30) == dance.DANCE_POSE and show.m[TURN].mem[24] == 0


def test_looks_at_a_visitor_with_kip2_and_greets_towards_them():
    look = [(60 + k / 10, {"type": "look", "yaw": -15.0}) for k in range(3)]
    show = dance_with_kip2({100: stop}, 22, 20, 100, extra=look + hello(61.5))
    there = HOME + seen_from_kip1(-15) * 4096 / 360
    assert show.error is None and len(bows(show)) == 1
    assert all(abs(g[1] - there) < 12 for g in show.goals if 63 < g[0] < 65.4), "the whole bow towards the visitor"
    follows_the_clock(show, 22, 68, 100)
    show = dance_with_kip2({100: stop}, 22, 20, 100, extra=look)              # the hello never comes: dance on
    assert bows(show) == []
    follows_the_clock(show, 22, 66, 100)


def test_every_hello_is_to_the_front_and_then_away_again():
    songs = [sum(m[2] for m in parts["kip1"]) for _, parts in duet.SETLIST]
    for k in range(len(songs)):                                               # a visitor in the middle of each song
        at = round(22 + sum(songs[:k]) + songs[k] / 2)
        look = [(at + c / 10, {"type": "look", "yaw": 30.0}) for c in range(3)]
        for extra, yaw in ((look + hello(at + 2), 30), (hello(at + 2), 0)):    # and once with every "look" lost
            show = dance_with_kip2({at + 20: stop}, 22, 20, at + 20, extra=extra)
            assert show.error is None and len(bows(show)) == 1, (k, yaw)
            faces_the_front(show, at + 2, at + 6, yaw)
            if yaw:                                                           # told in time: there before the bow begins
                assert abs(next(g[1] for g in show.goals if g[0] > at + 2) - HOME - seen_from_kip1(30) * 4096 / 360) < 60
            after = [(g[1] - HOME) * 360 / 4096 for g in show.goals if at + 9 < g[0] < at + 19]
            assert max(after) < -15, (k, yaw, max(after))
            steps = [abs(b[1] - a[1]) for a, b in zip(show.goals, show.goals[1:]) if at < a[0] < at + 9 and b[0] - a[0] < 0.03]
            assert max(steps) < 95 * 4096 / 360 * 0.026, "never faster than before"


def test_alone_it_also_greets_to_the_front_and_glides_back():
    look = [(40 + c / 10, {"type": "look", "yaw": 30.0}) for c in range(3)]
    show = idle({80: stop}, mail=look + hello(42))
    assert show.error is None and len(bows(show)) == 1 and show.out.count("greeting a visitor") == 1
    faces_the_front(show, 42, 46, 30)
    back = next(g[0] for g in show.goals if g[0] > 46 and abs(g[1] - MIDDLE) < 30)
    assert 46.5 < back < 49 and "dancing together" not in show.out
    assert max((g[1] - HOME) * 360 / 4096 for g in show.goals if 49 < g[0] < 80) < -20
    show = idle({80: stop}, mail=look)                                        # the hello never comes: dance on
    assert show.error is None and bows(show) == [] and show.goals[-2][0] > 75


def test_knows_home_only_from_nearby():
    assert dance.home_for(4006) == 4117 and dance.home_for(21) == 21
    assert dance.home_for(4117 - 1100) == 4117, "the power went off during a dance"
    assert dance.home_for(4117 + 1500) is None and dance.home_for(4117 - 1500) is None
    show = dance_with_kip2({130: stop}, 22, 20, 130, turn=1500, extra=hello(60))       # lost: never far from where it was
    assert "not near home" in show.out and all(abs(g[1] - 1500) <= 45 * 4096 / 360 + 1 for g in show.goals)


def test_old_hellos_are_not_answered():
    alive = [(t, {"type": "alive"}) for t in range(10, 700)]
    show = idle({900: stop}, asleep=(5, 800), mail=sorted(alive + hello(300), key=lambda m: m[0]))
    assert [g for g in show.goals if g[0] > 800] and bows(show) == []


def test_silence_changes_nothing():
    show = idle({200: stop})
    assert bows(show) == [] and "greeting" not in show.out


if __name__ == "__main__":
    run_tests(globals())
