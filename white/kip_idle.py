#!/usr/bin/env python3
"""KIP on its own: dance, rest, repeat. Run by the `kip` systemd user service.

- Dances DANCE_S seconds in a random style (dance.run: ends at rest pose, torque off).
- Rests a random REST_S seconds with torque off between loops.
- If a motor reaches HOT_C it rests until both are back under COOL_C.
- Stops cleanly on SIGTERM (systemctl --user stop kip): pose restored, torque off.
"""
import random
import time

import dance
from dxl_bus import DxlBus

DANCE_S = 30
REST_S = (20, 60)
HOT_C, COOL_C = 60, 50
BOOT_DELAY_S = 10


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def temps():
    with DxlBus() as bus:
        return {s: bus.read(s, "temperature") for s in (dance.TURN, dance.BOW)}


def main():
    dance.stop_on_sigterm()
    log("kip_idle starting")
    try:
        time.sleep(BOOT_DELAY_S)          # let the motors power up with the Pi
        n = 0
        while True:
            try:
                t = temps()
            except IOError as e:
                log("motor read failed, retrying in 10 s:", e)
                time.sleep(10)
                continue
            if max(t.values()) >= HOT_C:
                log(f"hot {t}, resting until under {COOL_C} C")
                while max(temps().values()) >= COOL_C:
                    time.sleep(30)
                continue
            n += 1
            style = random.choice(list(dance.STYLES))
            log(f"dance {n} ({style}), temps {t}")
            dance.run(DANCE_S, style)
            rest = random.uniform(*REST_S)
            log(f"resting {rest:.0f} s")
            time.sleep(rest)
    except KeyboardInterrupt:
        log("stopped")


if __name__ == "__main__":
    main()
