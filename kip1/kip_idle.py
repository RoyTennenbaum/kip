#!/usr/bin/env python3
"""KIP on its own: dance, rest, repeat. Run by the `kip` systemd user service.

- Dances DANCE_S seconds in a random style (dance.run: ends at rest pose, torque off).
- Rests a random REST_S seconds with torque off between loops.
- If a motor reaches HOT_C it rests until both are back under COOL_C (motors.py, the same for both robots).
- If a motor reports overheating or overload it rests until the alarm is gone (an overload may need a power cycle).
- Stops cleanly on SIGTERM (systemctl --user stop kip): pose restored, torque off.
"""
import random
import time

import dance
from dxl_bus import DxlBus
from motors import COOL_C, Motors, catch_stop_signals
from stamped import stamp_output

DANCE_S = 30
REST_S = (20, 60)
BOOT_DELAY_S = 10


def log(*a):
    print(*a, flush=True)               # stamp_output() adds the date and time


def check_motors(resting):
    """({id: temperature}, why KIP must rest, "" = it can dance)."""
    with DxlBus() as bus:
        return Motors(bus).health(resting)


def main():
    stamp_output()
    catch_stop_signals()
    log("kip_idle starting")
    try:
        time.sleep(BOOT_DELAY_S)          # let the motors power up with the Pi
        n, resting = 0, False
        while True:
            try:
                t, why = check_motors(resting)
            except IOError as e:
                log("motor read failed, retrying in 10 s:", e)
                time.sleep(10)
                continue
            if why:
                if not resting:
                    log(f"{why}: resting until under {COOL_C} C with no alarm")
                resting = True
                time.sleep(30)
                continue
            resting = False
            n += 1
            style = random.choice(list(dance.STYLES))
            log(f"dance {n} ({style}), temps {t}")
            if why := dance.run(DANCE_S, style):
                log(f"{why}: resting until under {COOL_C} C with no alarm")
                resting = True          # so it must really cool down, not just dip under HOT_C
                continue
            rest = random.uniform(*REST_S)
            log(f"resting {rest:.0f} s")
            time.sleep(rest)
    except KeyboardInterrupt:
        log("stopped")


if __name__ == "__main__":
    main()
