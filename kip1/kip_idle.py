#!/usr/bin/env python3
"""KIP on its own: dance, rest, repeat. Run by the `kip` systemd user service.

- Dances DANCE_S seconds in a random style (dance.run: ends at rest pose, torque off).
- Rests a random REST_S seconds with torque off between loops.
- If a motor reaches HOT_C it rests until both are back under COOL_C.
- If a motor reports overheating or overload it rests until the alarm is gone (an overload may need a power cycle).
- Stops cleanly on SIGTERM (systemctl --user stop kip): pose restored, torque off.
"""
import random
import time

import dance
from dxl_bus import DxlBus
from motors import IDS, catch_stop_signals, stop_alarms

DANCE_S = 30
REST_S = (20, 60)
HOT_C, COOL_C = 60, 50
BOOT_DELAY_S = 10


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def check_motors():
    """({id: temperature}, serious alarms as text)."""
    with DxlBus() as bus:
        return {s: bus.read(s, "temperature") for s in IDS}, stop_alarms(bus)


def main():
    catch_stop_signals()
    log("kip_idle starting")
    try:
        time.sleep(BOOT_DELAY_S)          # let the motors power up with the Pi
        n, resting = 0, None
        while True:
            try:
                t, alarms = check_motors()
            except IOError as e:
                log("motor read failed, retrying in 10 s:", e)
                time.sleep(10)
                continue
            why = alarms or (f"hot {t}" if max(t.values()) >= (COOL_C if resting else HOT_C) else None)
            if why:
                if why != resting and (alarms or not resting):
                    log(f"{why}: resting until under {COOL_C} C with no alarm")
                resting = why
                time.sleep(60 if alarms else 30)
                continue
            resting = None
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
