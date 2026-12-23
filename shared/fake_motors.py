"""Two pretend MX-28s on a pretend serial port, so the real driver can be tested on the laptop.

Import this BEFORE dxl_bus or motors: it stands in for the `serial` and `lgpio` libraries. Never deploy it to a robot.
"""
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
        self.mute = set()                           # addresses that don't answer reads
        self.error = 0                              # error byte in every reply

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
            if params[0] in self.motors[sid].mute:
                return
            data = self.motors[sid].mem[params[0]:params[0] + params[1]]
            body = bytes([sid, len(data) + 2, self.motors[sid].error, *data])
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


def kip1_motors(turn=-20, bow=3150):
    """kip1: the turn motor is multi-turn (both stored limits 4095)."""
    return _connect(FakeMotor(4095, 4095, turn), FakeMotor(0, 4095, bow))


def kip2_motors(turn=2000, bow=2200):
    return _connect(FakeMotor(1037, 3668, turn), FakeMotor(959, 2406, bow))


def _connect(turn, bow):
    FakeSerial.motors = {1: turn, 2: bow}
    FakeSerial.lose, FakeSerial.packets = 0, []
    return FakeSerial.motors
