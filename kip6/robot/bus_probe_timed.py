"""Ping motors the way Butter did: GPIO18 HIGH, send, wait the exact transmission
time (not flush(), which can return milliseconds late), then GPIO18 LOW to listen.

Run on the Pi:  ~/robot/.venv/bin/python ~/robot/bus_probe_timed.py
"""
import time

import lgpio
import serial

BAUD = 57600
PIN = 18
BIT = 1.0 / BAUD

h = lgpio.gpiochip_open(0)
lgpio.gpio_claim_output(h, PIN, 0)
s = serial.Serial("/dev/ttyAMA0", BAUD, timeout=0)


def ping(dxl_id):
    return bytes([0xFF, 0xFF, dxl_id, 0x02, 0x01, (~(dxl_id + 0x03)) & 0xFF])


def send_and_listen(packet, margin_us):
    tx_time = len(packet) * 10 * BIT + margin_us / 1e6
    s.reset_input_buffer()
    lgpio.gpio_write(h, PIN, 1)
    t0 = time.perf_counter()
    s.write(packet)
    while time.perf_counter() - t0 < tx_time:   # busy-wait, like Butter's timed sleep
        pass
    lgpio.gpio_write(h, PIN, 0)
    end, buf = time.time() + 0.05, b""
    while time.time() < end:
        buf += s.read(64)
    return buf


for margin in (0, 50, 100, 200, 400, 800):
    row = []
    for dxl_id in (1, 2, 3, 4):
        got = send_and_listen(ping(dxl_id), margin)
        row.append(f"ID{dxl_id}: {got.hex(' ') or '-'}")
    print(f"margin {margin:>3} us  " + " | ".join(row), flush=True)

lgpio.gpio_write(h, PIN, 0)
lgpio.gpiochip_close(h)
s.close()
