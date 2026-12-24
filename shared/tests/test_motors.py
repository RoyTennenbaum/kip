"""Run on the laptop:  python3 shared/tests/test_motors.py   (no robot needed; nothing moves).

Tests the real dxl_bus.py and motors.py against two pretend MX-28s on a pretend serial port.
"""
import contextlib
import io
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fake_motors import FakeSerial, kip1_motors, kip2_motors          # first: it replaces serial and lgpio

from dxl_bus import DxlBus
from motors import BOW, TURN, Motors, catch_stop_signals, finish_first

NO_RAMP = {TURN: 0, BOW: 0}


def kip2(**pose):
    m = kip2_motors(**pose)
    return Motors(DxlBus()), m


def kip1(**pose):
    m = kip1_motors(**pose)
    return Motors(DxlBus()), m


def raises(kind, fn):
    try:
        fn()
    except kind:
        return True
    return False


def torque(m):
    return m[TURN].mem[24], m[BOW].mem[24]


def test_torque_on_holds_the_pose():
    motors, m = kip2()
    assert motors.torque_on(400, NO_RAMP) == {TURN: 2000, BOW: 2200}
    assert torque(m) == (1, 1) and (m[TURN].word(30), m[BOW].word(30)) == (2000, 2200)
    assert m[TURN].word(32) == 400 and m[TURN].mem[73] == 0
    assert motors.torque_off() and torque(m) == (0, 0) and m[TURN].mem[73] == 7


def test_torque_on_outside_stored_limits():
    motors, m = kip2(bow=900)
    assert motors.torque_on(400, NO_RAMP)[BOW] == 900 and m[BOW].word(30) == 959


def test_lost_packets_are_retried():
    motors, m = kip2()
    FakeSerial.lose = 3
    motors.torque_on(400, NO_RAMP)
    FakeSerial.lose = 3
    assert torque(m) == (1, 1) and motors.torque_off() and torque(m) == (0, 0)


def test_failed_torque_on_relaxes_both():
    motors, m = kip2()
    m[BOW].stuck.add(32)                            # the turn motor is already on when this fails
    assert raises(IOError, lambda: motors.torque_on(400, NO_RAMP)) and torque(m) == (0, 0)


def test_torque_off_tries_both_and_reports():
    motors, m = kip2()
    motors.torque_on(400, NO_RAMP)
    m[TURN].stuck.add(24)
    assert motors.torque_off() is False and torque(m) == (1, 0)


def test_send_clamps_in_one_packet():
    motors, m = kip2()
    FakeSerial.packets = []
    motors.send({TURN: 9999, BOW: 100.4})
    assert len(FakeSerial.packets) == 1 and (m[TURN].word(30), m[BOW].word(30)) == (3668, 959)


def test_send_never_means_full_speed():
    motors, m = kip2()
    motors.send({TURN: 2000, BOW: 2000}, {TURN: 0, BOW: 120})
    assert (m[TURN].word(32), m[BOW].word(32)) == (1, 120)
    assert raises(ValueError, lambda: motors.torque_on(0, NO_RAMP))


def test_same_bytes_as_kip1s_approved_dance():
    motors, _ = kip1()
    motors.set_limits(TURN, -600, 600)
    FakeSerial.packets = []
    motors.send({TURN: -500, BOW: 3002}, {TURN: 400, BOW: 120})
    body = [0xFE, 14, 0x83, 30, 4]                  # what kip1's sync_goals builds
    for sid, pos, spd in ((1, -500 & 0xFFFF, 400), (2, 3002, 120)):
        body += [sid, pos & 0xFF, pos >> 8, spd & 0xFF, spd >> 8]
    assert FakeSerial.packets == [bytes([0xFF, 0xFF, *body, ~sum(body) & 0xFF])]


def test_multi_turn():
    motors, m = kip1()
    assert motors.positions()[TURN] == -20
    assert raises(ValueError, lambda: motors.send({TURN: 0}))       # no limits yet: refuse to move
    motors.torque_on(30, {TURN: 60, BOW: 10})
    assert m[TURN].word(30) == -20 & 0xFFFF and m[BOW].mem[73] == 10


def test_stop_signal_waits_for_cleanup():
    catch_stop_signals()
    done = []

    def cleanup():
        with finish_first():
            os.kill(os.getpid(), signal.SIGTERM)
            done.append(True)
    assert raises(KeyboardInterrupt, cleanup) and done
    assert raises(KeyboardInterrupt, lambda: os.kill(os.getpid(), signal.SIGTERM))      # handler is back


def test_alarm_keeps_the_reading_and_logs_once():
    motors, m = kip2()
    m[BOW].error, m[BOW].mem[43] = 0x04, 82         # overheating
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        temps = [motors.temperatures()[BOW] for _ in range(50)]
    assert set(temps) == {82} and motors.bus.alarms == {TURN: 0, BOW: 0x04}
    assert out.getvalue() == "MOTOR ALARM: ID 2: overheating\n"
    m[BOW].error = 0
    motors.temperatures()
    assert motors.bus.alarms[BOW] == 0


def test_health_is_the_same_rule_for_both_robots():
    for make in (kip1, kip2):
        motors, m = make()
        for temp, resting, ok in ((59, False, True), (60, False, False), (50, True, False), (49, True, True)):
            for hot, other in ((TURN, BOW), (BOW, TURN)):
                m[hot].mem[43], m[other].mem[43] = temp, 30
                temps, why = motors.health(resting)
                assert temps[hot] == temp and (why == "") == ok, (temp, resting, why)
        m[TURN].mem[43] = m[BOW].mem[43] = 30
        with contextlib.redirect_stdout(io.StringIO()):
            for bits, ok in ((0x04, False), (0x20, False), (0x01, True), (0x02, True)):     # voltage, angle: only logged
                m[BOW].error = bits
                assert (motors.health()[1] == "") == ok, bits


def test_alarm_doesnt_block_torque_off():
    motors, m = kip2()
    motors.torque_on(400, NO_RAMP)
    m[BOW].error = 0x20                             # overload
    with contextlib.redirect_stdout(io.StringIO()):
        assert motors.torque_off() and torque(m) == (0, 0)


def test_rejected_packet_is_still_an_error():
    motors, m = kip2()
    for error in (0x08, 0x10, 0x40, 0x44):          # range, checksum, instruction, instruction + overheating
        m[BOW].error = error
        with contextlib.redirect_stdout(io.StringIO()):
            assert raises(IOError, motors.temperatures), hex(error)


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print("ok  ", name)
print("OK")
