"""Run on the laptop:  python3 shared/test_motors.py   (no robot needed; nothing moves).

Tests the real dxl_bus.py and motors.py against two pretend MX-28s on a pretend serial port.
"""
import os
import signal
import sys
import types

pin = {"level": 0}                  # GPIO18: 1 = the Pi sends, 0 = it listens


class FakeMotor:
    def __init__(self, cw, ccw, position):
        self.mem = bytearray(80)
        for addr, value in ((6, cw), (8, ccw), (36, position & 0xFFFF)):
            self.mem[addr:addr + 2] = value.to_bytes(2, "little")
        self.mem[43], self.mem[73] = 40, 7          # 40 C, acceleration 7
        self.stuck = set()                          # addresses that ignore writes

    def word(self, addr):
        return self.mem[addr] | self.mem[addr + 1] << 8

    def store(self, addr, data):
        if addr in self.stuck:
            return
        if addr == 30:                              # refuses goals outside its stored limits
            low, high = self.word(6), self.word(8)
            if (low, high) != (4095, 4095) and not low <= data[0] | data[1] << 8 <= high:
                return
        self.mem[addr:addr + len(data)] = data


class FakeSerial:
    motors, lose, packets = {}, 0, []

    def __init__(self, *_, **__):
        self.inbox = b""

    def reset_input_buffer(self):
        self.inbox = b""

    def close(self):
        pass

    def read(self, n):
        assert pin["level"] == 0, "read while GPIO18 is still set to send"
        out, self.inbox = self.inbox[:n], self.inbox[n:]
        return out

    def write(self, pkt):
        assert pin["level"] == 1, "wrote without setting GPIO18 to send"
        assert pkt[:2] == b"\xff\xff" and pkt[3] == len(pkt) - 4 and sum(pkt[2:]) & 0xFF == 0xFF, "bad packet"
        FakeSerial.packets.append(bytes(pkt))
        if FakeSerial.lose:
            FakeSerial.lose -= 1
            return
        sid, inst, params = pkt[2], pkt[4], pkt[5:-1]
        if inst == 0x02:                            # READ: the only instruction that gets a reply
            data = self.motors[sid].mem[params[0]:params[0] + params[1]]
            body = bytes([sid, len(data) + 2, 0, *data])
            self.inbox = b"\xff\xff" + body + bytes([~sum(body) & 0xFF])
        elif inst == 0x03:                          # WRITE
            self.motors[sid].store(params[0], params[1:])
        elif inst == 0x83:                          # SYNC_WRITE
            addr, size = params[:2]
            for k in range(2, len(params), size + 1):
                self.motors[params[k]].store(addr, params[k + 1:k + 1 + size])


sys.modules["serial"] = types.SimpleNamespace(Serial=FakeSerial)
sys.modules["lgpio"] = types.SimpleNamespace(
    gpiochip_open=lambda _: 0, gpio_claim_output=lambda *_: 0, gpio_free=lambda *_: 0,
    gpiochip_close=lambda _: 0, gpio_write=lambda _h, _p, level: pin.update(level=level))

from dxl_bus import DxlBus                                                              # noqa: E402
from motors import BOW, TURN, Motors, catch_stop_signals, finish_first                  # noqa: E402

NO_RAMP = {TURN: 0, BOW: 0}


def kip2(turn=2000, bow=2200):
    FakeSerial.motors = {TURN: FakeMotor(1037, 3668, turn), BOW: FakeMotor(959, 2406, bow)}
    FakeSerial.lose, FakeSerial.packets = 0, []
    return Motors(DxlBus()), FakeSerial.motors


def kip1(turn=-20, bow=3150):
    FakeSerial.motors = {TURN: FakeMotor(4095, 4095, turn), BOW: FakeMotor(0, 4095, bow)}
    FakeSerial.lose, FakeSerial.packets = 0, []
    return Motors(DxlBus()), FakeSerial.motors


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


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print("ok  ", name)
print("OK")
