#!/usr/bin/env python3
"""KIP's day on its own: dance all day, sleep at night. Run by the `kip` systemd user service.

- Dances without breaks, in a random style each loop (dance.run).
- Dances together with kip2 whenever kip2 says so (duet.py), otherwise alone.
- Bows hello when kip2 says it sees a visitor (kip_link.py brings the message, follower.py has the rules).
- Sleeps during the hours both robots share (schedule.py): rest pose, torque off.
- If a motor reaches HOT_C it rests until both are back under COOL_C (motors.py, the same for both robots).
- If a motor reports overheating or overload it rests until the alarm is gone (an overload may need a power cycle).
- Stops cleanly on SIGTERM (systemctl --user stop kip): pose restored, torque off.
"""
import math
import time

import dance
from dxl_bus import DxlBus
from follower import Follower
from kip_link import Link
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


def ear(link, follower):
    """A function that reads kip2's new messages and says whether to greet now. It is called all the time while KIP
    dances, so it also tells kip2 "I'm here": a KIP that rests or sleeps is silent."""
    def visitor():
        now = time.monotonic()
        link.tick(now)
        return any([follower.on_message(msg, now) for msg in link.receive()])     # a list: every message must be read
    return visitor


def main():
    stamp_output()
    catch_stop_signals()
    log("kip_idle starting")
    link = Link("kip2.local")
    follower = Follower()
    visitor = ear(link, follower)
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
            while link.receive():
                pass                      # hellos from while KIP was resting are too old to answer
            log(f"dancing, temps {t}")
            why = dance.run(math.inf, "any", until=asleep_now, visitor=visitor,
                            partner=lambda: follower.dance_start(time.monotonic()),
                            look=lambda: follower.look_yaw(time.monotonic()))
            if why:
                log(f"{why}: resting until under {COOL_C} C with no alarm")
            resting = bool(why)           # after a hot dance it must really cool down, not just dip under HOT_C
    except KeyboardInterrupt:
        log("stopped")


if __name__ == "__main__":
    main()
