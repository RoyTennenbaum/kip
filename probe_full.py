#!/usr/bin/env python3
"""Wide Dynamixel search. PING only - nothing moves.

Every GPIO 0-27 except I2C (2,3) and UART (14,15) is tried as the half-duplex
direction pin, in both polarities, plus a "no pin" pass. Pins are driven through
/dev/gpiomem registers (no sudo; works on SPI-owned GPIO 7/8 too) and each pin's
original function and level are restored after it is tested.
Covers all Dynamixel MX baud rates for Protocol 1 and 2.
"""
import mmap
import os
import struct
import sys
import time

import serial

from probe_servos import find_p1_status, find_p2_status, p1_ping, p2_ping

PORT = "/dev/serial0"
PINS = [None, 7, 8, 0, 1, 4, 5, 6, 9, 10, 11, 12, 13, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]
# Protocol 1 MX baud = 2_000_000/(n+1) plus 2.25M/2.5M/3M; Protocol 2 table.
BAUDS = [57_600, 1_000_000, 115_200, 9_600, 19_200, 200_000, 250_000, 400_000,
         500_000, 117_647, 2_000_000, 2_250_000, 2_500_000, 3_000_000]
IDS = [1, 2, 3, 4]


class GpioMem:
    def __init__(self):
        self.fd = os.open("/dev/gpiomem", os.O_RDWR | os.O_SYNC)
        self.m = mmap.mmap(self.fd, 4096)

    def _r(self, off):
        return struct.unpack_from("<I", self.m, off)[0]

    def _w(self, off, v):
        struct.pack_into("<I", self.m, off, v)

    def get_fsel(self, pin):
        return (self._r(pin // 10 * 4) >> (pin % 10 * 3)) & 7

    def set_fsel(self, pin, mode):
        off, sh = pin // 10 * 4, pin % 10 * 3
        self._w(off, (self._r(off) & ~(7 << sh)) | (mode << sh))

    def level(self, pin):
        return (self._r(0x34) >> pin) & 1

    def write(self, pin, val):
        self._w(0x1C if val else 0x28, 1 << pin)


def ping(g, ser, pin, tx_level, proto, sid):
    req = p1_ping(sid) if proto == 1 else p2_ping(sid)
    ser.reset_input_buffer()
    if pin is not None:
        g.write(pin, tx_level)
    ser.write(req)
    ser.flush()
    # tcdrain may return while the last byte is still shifting out; wait ~2 byte times
    time.sleep(max(0.0002, 20 / ser.baudrate))
    if pin is not None:
        g.write(pin, 1 - tx_level)
    time.sleep(0.015)
    buf = ser.read(64)
    return (find_p1_status if proto == 1 else find_p2_status)(buf, sid), buf


def main():
    bauds = [int(b) for b in sys.argv[1:]] or BAUDS
    g = GpioMem()
    found, bytes_seen = [], []
    for baud in bauds:
        try:
            ser = serial.Serial(PORT, baud, timeout=0.01)
        except Exception as e:
            print(f"baud {baud}: cannot open ({e})")
            continue
        line = []
        with ser:
            for pin in PINS:
                for tx_level in ((1,) if pin is None else (1, 0)):
                    saved = None
                    if pin is not None:
                        saved = (g.get_fsel(pin), g.level(pin))
                        g.write(pin, 1 - tx_level)
                        g.set_fsel(pin, 1)  # output
                    try:
                        for proto in (1, 2):
                            for sid in IDS:
                                st, raw = ping(g, ser, pin, tx_level, proto, sid)
                                if raw:
                                    bytes_seen.append((baud, pin, tx_level, proto, sid, raw[:16].hex(" ")))
                                if st:
                                    found.append((baud, pin, tx_level, proto, sid, st.hex(" ")))
                    finally:
                        if saved is not None:
                            g.write(pin, saved[1])
                            g.set_fsel(pin, saved[0])
        n = sum(1 for f in found if f[0] == baud)
        print(f"baud {baud:>9}: {'FOUND ' + str(n) if n else 'none'}", flush=True)
    print()
    if found:
        print("FOUND:")
        for baud, pin, tx, proto, sid, st in found:
            print(f"  baud={baud} dir_pin={'none' if pin is None else 'GPIO%d' % pin} tx_level={tx} "
                  f"protocol={proto} id={sid} status={st}")
    else:
        print("No servo answered.")
    if bytes_seen:
        print(f"\nRaw bytes were received in {len(bytes_seen)} pings, first few:")
        for b in bytes_seen[:10]:
            print("  ", b)
    else:
        print("Not a single byte was received at any setting.")


if __name__ == "__main__":
    main()
