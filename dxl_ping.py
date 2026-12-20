#!/usr/bin/env python3
"""PING the Dynamixels through the Butter HAT. Nothing moves.

Butter HAT bus: /dev/ttyAMA0, Protocol 1.0, 57600 baud, direction pin BCM GPIO18
(HIGH = send, LOW = listen). Switch back to LOW with a timed busy-wait after write(),
not ser.flush(): tcdrain returns too late and the reply is missed.
"""
import time

import lgpio
import serial

from probe_servos import find_p1_status, p1_ping

PORT, BAUD, DIR_PIN = "/dev/ttyAMA0", 57_600, 18


def busy_wait(seconds):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        pass


def main():
    h = lgpio.gpiochip_open(0)
    lgpio.gpio_claim_output(h, DIR_PIN, 0)
    try:
        with serial.Serial(PORT, BAUD, timeout=0.02) as ser:
            for sid in range(0, 11):
                req = p1_ping(sid)
                ser.reset_input_buffer()
                lgpio.gpio_write(h, DIR_PIN, 1)
                try:
                    ser.write(req)
                    busy_wait(len(req) * 10 / BAUD + 100e-6)
                finally:
                    lgpio.gpio_write(h, DIR_PIN, 0)
                raw = ser.read(32)
                st = find_p1_status(raw, sid)
                if st:
                    print(f"ID {sid}: ANSWERED  status={st.hex(' ')}  (error byte 0x{st[4]:02x})")
                elif raw:
                    print(f"ID {sid}: bytes but no valid status: {raw.hex(' ')}")
    finally:
        lgpio.gpio_write(h, DIR_PIN, 0)
        lgpio.gpio_free(h, DIR_PIN)
        lgpio.gpiochip_close(h)


if __name__ == "__main__":
    main()
