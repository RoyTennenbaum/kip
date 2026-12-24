#!/usr/bin/env python3
"""KIP's day on its own: dance all day, sleep at night. Run by the `kip` systemd user service.

- Dances without breaks, in a random style each loop (dance.run).
- Sleeps during the hours both robots share (schedule.py): rest pose, torque off.
- If a motor reaches HOT_C it rests until both are back under COOL_C (motors.py, the same for both robots).
- If a motor reports overheating or overload it rests until the alarm is gone (an overload may need a power cycle).
- Stops cleanly on SIGTERM (systemctl --user stop kip): pose restored, torque off.
"""
import math
import time

import dance
from dxl_bus import DxlBus
from motors import COOL_C, Motors, catch_stop_signals
from schedule import WAKE_AT, asleep_now
from stamped import stamp_output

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
        resting = False
        while True:
            if asleep_now():
                log(f"sleeping until {WAKE_AT}")
                while asleep_now():
                    time.sleep(30)
                log("waking up")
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
            log(f"dancing, temps {t}")
            why = dance.run(math.inf, "any", until=asleep_now)
            if why:
                log(f"{why}: resting until under {COOL_C} C with no alarm")
            resting = bool(why)           # after a hot dance it must really cool down, not just dip under HOT_C
    except KeyboardInterrupt:
        log("stopped")


if __name__ == "__main__":
    main()
