"""Raw test of the HAT's motor bus: tries every GPIO18 direction pattern.

Run on the Pi:  ~/robot/.venv/bin/python ~/robot/bus_probe.py [baud]
Prints whatever comes back for a Protocol 1.0 PING to IDs 1, 2 and broadcast (254).
"""
import sys
import time

import lgpio
import serial

BAUD = int(sys.argv[1]) if len(sys.argv) > 1 else 57600
PIN = 18

h = lgpio.gpiochip_open(0)
lgpio.gpio_claim_output(h, PIN, 0)
s = serial.Serial("/dev/ttyAMA0", BAUD, timeout=0.05)


def ping(dxl_id):
    return bytes([0xFF, 0xFF, dxl_id, 0x02, 0x01, (~(dxl_id + 0x03)) & 0xFF])


def trial(name, during, after):
    results = []
    for dxl_id in (1, 2, 0xFE):
        lgpio.gpio_write(h, PIN, during)
        time.sleep(0.002)
        s.reset_input_buffer()
        s.write(ping(dxl_id))
        s.flush()
        lgpio.gpio_write(h, PIN, after)
        start, buf = time.time(), b""
        while time.time() - start < 0.15:
            buf += s.read(64)
        results.append(f"ID{dxl_id}: {buf.hex(' ') or '-'}")
    print(f"{name:<22} " + " | ".join(results))


print(f"baud {BAUD}")
trial("hold HIGH", 1, 1)
trial("hold LOW", 0, 0)
trial("HIGH send, LOW listen", 1, 0)
trial("LOW send, HIGH listen", 0, 1)

lgpio.gpio_write(h, PIN, 0)
lgpio.gpiochip_close(h)
s.close()
