#!/usr/bin/env python3
"""Find the 74HC244 enable pins on the Dynamixel HAT. No servo commands are sent
except a PING; nothing moves.

Idea: the '244 has two active-LOW enables (TX half, RX half). If both are LOW,
whatever the Pi transmits is echoed straight back to RX. So:
  1. drive all candidate GPIOs LOW, send bytes, check for an echo;
  2. bisect to find the minimal set of pins that must be LOW for the echo.
Every pin's original function and level is restored afterwards.
"""
import time

import serial

from probe_full import GpioMem

PORT = "/dev/serial0"
CANDIDATES = [4, 5, 6, 7, 8, 12, 13, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 0, 1]
TEST = bytes([0xFF, 0xFF, 0x01, 0x02, 0x01, 0xFB])  # P1 ping id 1


class Pins:
    def __init__(self, g):
        self.g = g
        self.saved = {p: (g.get_fsel(p), g.level(p)) for p in CANDIDATES}

    def drive(self, low_set):
        for p in CANDIDATES:
            self.g.write(p, 0 if p in low_set else 1)
            self.g.set_fsel(p, 1)

    def restore(self):
        for p, (fsel, lvl) in self.saved.items():
            self.g.write(p, lvl)
            self.g.set_fsel(p, fsel)


def echo(ser):
    ser.reset_input_buffer()
    ser.write(TEST)
    ser.flush()
    time.sleep(0.02)
    return ser.read(64)


def main():
    g = GpioMem()
    pins = Pins(g)
    try:
        for baud in (57_600, 1_000_000):
            with serial.Serial(PORT, baud, timeout=0.02) as ser:
                pins.drive(set(CANDIDATES))
                r = echo(ser)
                print(f"baud {baud}: all candidates LOW -> received {r.hex(' ') or 'nothing'}")
                pins.drive(set())
                r2 = echo(ser)
                print(f"baud {baud}: all candidates HIGH -> received {r2.hex(' ') or 'nothing'}")
                if not r:
                    continue
                # Greedy minimisation: drop pins one at a time while the echo survives.
                need = list(CANDIDATES)
                for p in list(need):
                    trial = set(need) - {p}
                    pins.drive(trial)
                    if echo(ser):
                        need.remove(p)
                pins.drive(set(need))
                print(f"baud {baud}: echo needs these GPIOs LOW: {need} -> {echo(ser).hex(' ')}")
                # Full ping exchange using that pair: TX-only and RX-only phases.
                if len(need) == 2:
                    a, b = need
                    for tx_pin, rx_pin in ((a, b), (b, a)):
                        for sid in range(0, 8):
                            pins.drive({tx_pin})           # TX half on, RX half off
                            ser.reset_input_buffer()
                            req = bytes([0xFF, 0xFF, sid, 2, 1, (~(sid + 3)) & 0xFF])
                            ser.write(req)
                            ser.flush()
                            time.sleep(max(0.0002, 20 / baud))
                            pins.drive({rx_pin})           # RX half on, TX half off
                            time.sleep(0.015)
                            resp = ser.read(64)
                            if resp:
                                print(f"  TX=GPIO{tx_pin} RX=GPIO{rx_pin} id={sid}: {resp.hex(' ')}")
                break
    finally:
        pins.restore()


if __name__ == "__main__":
    main()
