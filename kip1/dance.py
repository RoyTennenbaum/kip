#!/usr/bin/env python3
"""KIP dances: expressive moves that don't rock the base. The moves themselves are in routines.py (shared/).

Styles:
  basic  - sway, nods, look left/right with a bob, wiggle, dip (turn +-25 deg, bow +-10 deg)
  groove - "huh?" look, turn hits, groove step, freeze + surprise, two-way head roll,
           robot ticks, shimmy, sweep + rise + deep bow finale (turn +-35 deg, bow +-12 deg)

Stability rules (learned on video 2026-12-03: fast bow reversals rock the base):
- The TURN joint (ID 1, yaw) does the big moves: it barely tips the base.
- The BOW joint (ID 2, pitch) moves smoothly; no rapid back-and-forth.
- Both motors use the MX-28 Goal Acceleration ramp, so every move eases in and out.

Safety:
- Every setup write (speed, acceleration, start goal, torque on) is read back and verified;
  if torque-on can't be confirmed, nothing runs (writes get no reply and can be lost).
- Bow dances around DANCE_POSE, folded down like kip2 (not wherever KIP was left), clamped to the measured safe range.
- Turn: dances around home, and never turns further from it than the dance needs. If KIP isn't near home at the start,
  it dances where it is and turns at most LOST_REACH_DEG (multi-turn mode, because home sits on the 0/4095 seam).
- An overheating or overload alarm from a motor stops the dance within about 0.3 s.
- On any exit (end, alarm, Ctrl-C, SIGTERM, error): turn back home, bow back to
  DANCE_POSE, torque off (verified). A second stop signal can't cut that short.
Usage: python3 dance.py [seconds|once] [style]     (style "any": a random one each loop)
"""
import math
import random
import sys
import time

import duet
import hello_bow
from dxl_bus import DxlBus, write_verified
from motors import BOW, IDS, MULTI_TURN, TICKS_PER_DEG, TURN, Motors, catch_stop_signals, finish_first, stop_alarms
from routines import BASIC, GROOVE
from spring import Spring

# Bow motor (pitch), hand-measured 2026-12-27. Forward = HIGHER numbers here, the opposite of kip2.
UPRIGHT = 2936                  # pitch 0
HOME = 4117                     # yaw 0, hand-measured 2026-12-27. After a power cycle the same place can read 21
NEAR_HOME_DEG = 45              # started within this of home: KIP was only left a bit turned, so go home
LOST_REACH_DEG = 45             # not near home: turn at most this far, because the cable may be wound up
BOW_SAFE = (1598, 3177)         # soft limits, about 5 deg inside the hard stops (low 1541, forward 3229)
DANCE_POSE = round(UPRIGHT - 86.4 * TICKS_PER_DEG)     # folded down, where kip2 dances. KIP also rests here: with
                                                       # torque off it stays where it is left
HELLO_START = round(UPRIGHT - 94.8 * TICKS_PER_DEG)    # where kip2's recorded hello starts and ends
MAX_SPEED = {TURN: 400, BOW: 120}  # ~273 deg/s turn, ~82 deg/s bow
ACCEL = {TURN: 25, BOW: 10}        # x 8.583 deg/s^2: turn ~215 (was 60: too snappy), bow ~86 (smooth)
START_SPEED = 30                # speed cap while torque comes on
SEND_GAP_S = 0.003              # quiet time on the bus after each goal packet
ALARM_CHECK_S = 0.25            # look for motor alarms this often during a move...
ALARM_ROOM_S = 0.06             # ...unless the move ends sooner than this (two unanswered reads take ~45 ms)

# style -> (routine, turn_deg, bow_deg, beat seconds)
STYLES = {
    "basic": (BASIC, 25, 10, 0.55),
    "groove": (GROOVE, 35, 12, 0.65),    # DRAFT, will change (2026-12-27, softer than groove-approved: 45 deg, 0.45 s)
}


# The hello: kip2's recorded bow (hello_bow.py), played like kip2 plays it: 50 goals a second through the same spring,
# with the motor's own ramp off.
HELLO_DEPTH = 1.0               # 1 = the same as kip2 (116 deg, from folded down to bowing forward)
HELLO_RATE = 50
HELLO_SPRING = (25, 180, 1500)  # omega, max speed deg/s, max accel deg/s^2: kip2's FEEL["HELLO"][BOW]
HELLO_SPEED = 400               # the motor's speed cap during the hello: only a safety net
HEALTH_S = 30                   # dancing together: check the temperatures this often
LISTEN_S = 0.02                 # ask for visitors this often during a move


def middle_for(turn):
    """(the middle to dance around, whether that is home) for a KIP that is switched on at this turn position."""
    home = HOME + 4096 * round((turn - HOME) / 4096)           # home in the turn of the counter KIP is in now
    return (home, True) if abs(turn - home) <= NEAR_HOME_DEG * TICKS_PER_DEG else (turn, False)


class MotorAlarm(Exception):
    """A motor reports overheating or overload."""


def speed_for(sid, dist_ticks, seconds):
    # MX-28 speed unit 0.114 rpm = 7.78 ticks/s; never send 0 (= full speed)
    return int(max(5, min(MAX_SPEED[sid], abs(dist_ticks) / max(seconds, 0.05) / 7.78)))


def ensure_multi_turn(bus):
    """The turn motor must be in multi-turn mode (stored in the motor, so normally it already is)."""
    if (bus.read(TURN, "cw_limit"), bus.read(TURN, "ccw_limit")) == MULTI_TURN:
        return
    for name, value in (("torque_enable", 0), ("cw_limit", 4095), ("ccw_limit", 4095)):
        if not write_verified(bus, TURN, name, value):
            raise IOError(f"motor {TURN}: couldn't switch to multi-turn mode ({name} not confirmed)")
    time.sleep(0.25)


def check_alarms(bus):
    """Raises MotorAlarm if a motor reports overheating or overload."""
    for s in IDS:
        try:
            bus.read(s, "temperature", tries=1)     # any reply carries the alarm bits
        except IOError:
            pass                                    # one lost reply is normal; a dead motor fails at the health check
    if alarms := stop_alarms(bus):
        raise MotorAlarm(alarms)


def wait(bus, seconds, visitor=lambda: False):
    """Wait out a move, watching for alarms. The motors do the move by themselves, so reading here stalls nothing,
    and the wait ends on time however long the reads took. Returns True at once if a visitor arrives."""
    end = time.monotonic() + SEND_GAP_S + seconds
    time.sleep(SEND_GAP_S)
    next_check = 0
    while (left := end - time.monotonic()) > 0:
        if visitor():
            return True
        if left > ALARM_ROOM_S and time.monotonic() >= next_check:
            next_check = time.monotonic() + ALARM_CHECK_S
            check_alarms(bus)
        time.sleep(max(0.0, min(LISTEN_S, end - time.monotonic())))
    return False


def run(secs=30, style="basic", loops=None, until=lambda: False, visitor=lambda: False,
        partner=lambda: None, look=lambda: None):
    """Dance without breaks for `secs` seconds (or exactly `loops` loops), or until `until()` is true at the end of a
    loop. Style "any" picks a random one each loop. `visitor()` is asked all the time: once it's true, KIP drops
    its move, bows hello (unless a motor is hot or has an alarm) and then dances on.
    `partner()`: the clock time at which a dance together with kip2 started, or None = dance alone.
    `look()`: where a visitor is arriving (degrees from home), or None: dancing together, KIP turns to them. KeyboardInterrupt (Ctrl-C / SIGTERM)
    still ends in the rest pose with torque off, then propagates to the caller.
    Returns why KIP must rest now (too hot, or a motor alarm), "" = it's fine."""
    with DxlBus() as bus:
        ensure_multi_turn(bus)
        motors = Motors(bus)
        start = motors.positions()
        temps, why = motors.health()
        print(f"start pose {start}, temps {temps}", flush=True)
        if why:
            print(f"{why}: not dancing", flush=True)
            return why
        middle, at_home = middle_for(start[TURN])
        if not at_home:
            print(f"not near home (turn {start[TURN]}): dancing here, with small turns", flush=True)
        motors.set_limits(TURN, middle, middle)                # each loop sets its style's range
        motors.set_limits(BOW, *BOW_SAFE)
        cur, pace = dict(start), {TURN: START_SPEED}

        def move(t_off, b_off, dur, visitor=lambda: False):
            """True if a visitor cut it short."""
            goal = {TURN: motors.clamp(TURN, middle + t_off), BOW: motors.clamp(BOW, DANCE_POSE - b_off)}     # routines: + = dip
            speeds = {s: speed_for(s, goal[s] - cur[s], dur) for s in IDS}
            motors.send(goal, speeds)
            cur.update(goal)
            pace.update(speeds)
            return wait(bus, dur, visitor)

        def hello():
            """Stop turning, and make kip2's bow from wherever the body is now."""
            here = motors.positions()
            left = cur[TURN] - here[TURN]                      # stop as soon as the ramp allows, without swinging back
            stopping = (pace[TURN] * 0.684) ** 2 / (2 * ACCEL[TURN] * 8.583) * TICKS_PER_DEG
            cur[TURN] = motors.clamp(TURN, here[TURN] + math.copysign(min(abs(left), stopping), left))
            motors.write(BOW, "goal_acceleration", 0)
            omega, speed, accel = HELLO_SPRING
            spring, began, last = Spring(here[BOW], omega, speed, accel), time.monotonic(), 0.0
            while (t := time.monotonic() - began) < hello_bow.SECONDS:
                forward = HELLO_DEPTH * hello_bow.forward_deg(t) * TICKS_PER_DEG
                cur[BOW] = motors.clamp(BOW, spring.step(HELLO_START + forward, min(t - last, 0.1)))
                last = t
                motors.send(cur, {TURN: pace[TURN], BOW: HELLO_SPEED})
                time.sleep(1 / HELLO_RATE)
            motors.write(BOW, "goal_acceleration", ACCEL[BOW])

        def together():
            """Dance with kip2 (duet.py) for as long as it says so: 50 goals a second, straight from the clock.
            Returns why KIP must rest, "" = it's fine."""
            part, feels = duet.whole_part("kip1"), duet.whole_feel("kip1")
            swing = max(abs(turn) for turn, _, _ in part) * TICKS_PER_DEG
            swing = swing if at_home else min(swing, LOST_REACH_DEG * TICKS_PER_DEG)
            motors.set_limits(TURN, middle - swing, middle + swing)
            here = motors.positions()
            springs = {s: Spring(here[s]) for s in IDS}
            print("dancing together with kip2", flush=True)

            def feel(sid, omega, speed, accel):
                spring = springs[sid]
                spring.omega, spring.max_v, spring.max_a = omega, speed * TICKS_PER_DEG, accel * TICKS_PER_DEG
            for s in IDS:
                feel(s, *duet.FEEL[s])
                motors.write(s, "goal_acceleration", 0)        # the springs shape the motion, not the motors
            last = next_alarm = time.monotonic()
            next_health, bow_began, hold = last + HEALTH_S, None, 0
            why = ""
            while (start_at := partner()) is not None and time.time() < t_end:
                now = time.monotonic()
                if visitor():
                    temps, why = motors.health()
                    if why:
                        break
                    print(f"greeting a visitor, temps {temps}", flush=True)
                    turn = springs[TURN]
                    bow_began, hold = now, turn.pos + math.copysign(turn.vel ** 2 / (2 * turn.max_a), turn.vel)
                    if (yaw := look()) is not None:
                        hold = middle + yaw * TICKS_PER_DEG    # greet towards the visitor
                    feel(TURN, *duet.FEEL[TURN])               # never slow towards a visitor
                    feel(BOW, *HELLO_SPRING)
                if bow_began is not None and now - bow_began >= hello_bow.SECONDS:
                    bow_began = None                           # done: the clock says where to join the dance again

                if bow_began is not None:
                    forward = HELLO_DEPTH * hello_bow.forward_deg(now - bow_began)
                    goal = {TURN: hold, BOW: HELLO_START + forward * TICKS_PER_DEG}
                elif (yaw := look()) is not None:              # kip2 is turning to a visitor: look there too
                    goal = {TURN: middle + yaw * TICKS_PER_DEG, BOW: DANCE_POSE}
                    for s in IDS:
                        feel(s, *duet.FEEL[s])
                else:
                    i, turn_deg, dip_deg = duet.target_at(part, time.time() - start_at) or (0, 0, 0)
                    for s in IDS:
                        feel(s, *feels[i][s])
                    goal = {TURN: middle + turn_deg * TICKS_PER_DEG, BOW: DANCE_POSE - dip_deg * TICKS_PER_DEG}
                dt = min(now - last, 0.1)
                last = now
                cur.update({s: motors.clamp(s, springs[s].step(goal[s], dt)) for s in IDS})
                motors.send(cur, {s: HELLO_SPEED for s in IDS})

                if now >= next_alarm:
                    next_alarm = now + ALARM_CHECK_S
                    time.sleep(SEND_GAP_S)
                    check_alarms(bus)
                    if until():
                        break
                if now >= next_health:
                    next_health = now + HEALTH_S
                    temps, why = motors.health()
                    print(f"together, temps {temps}", flush=True)
                    if why:
                        break
                time.sleep(max(0.0, 1 / HELLO_RATE - (time.monotonic() - now)))
            time.sleep(SEND_GAP_S)
            for s in IDS:
                motors.write(s, "goal_acceleration", ACCEL[s])
            return why

        torque_is_on = False
        try:
            motors.torque_on(START_SPEED, ACCEL)               # every step verified; relaxes both if one fails
            torque_is_on = True
            print(f"torque on (verified); style {style}", flush=True)

            # glide to the dance pose first (KIP may have been left anywhere)
            move(0, 0, max(2.0, abs(DANCE_POSE - start[BOW]) / TICKS_PER_DEG / 45))

            t_end = math.inf if loops else time.time() + secs
            loop = 0
            while time.time() < t_end and (loops is None or loop < loops) and not until():
                if partner() is not None:
                    if why := together():
                        print(f"{why}: stopping", flush=True)
                        break
                    continue
                name = random.choice(list(STYLES)) if style == "any" else style
                routine, turn_deg, bow_deg, beat = STYLES[name]
                t_amp, b_amp = int(turn_deg * TICKS_PER_DEG), int(bow_deg * TICKS_PER_DEG)
                motors.set_limits(TURN, middle - t_amp, middle + t_amp)
                for tf, bf, beats in routine:
                    if time.time() >= t_end or partner() is not None:
                        break
                    if move(int(tf * t_amp), int(bf * b_amp), beats * beat, visitor):
                        temps, why = motors.health()
                        if why:
                            print(f"visitor, but {why}: not bowing", flush=True)
                            break
                        print(f"greeting a visitor, temps {temps}", flush=True)
                        hello()
                loop += 1
                temps, why = motors.health()
                print(f"loop {loop} ({name}) done, temps {temps}", flush=True)
                if why:
                    print(f"{why}: stopping", flush=True)
                    break
        except MotorAlarm as alarm:
            why = str(alarm)
            print(f"motor alarm ({why}), stopping", flush=True)
        finally:
            with finish_first():
                try:
                    if torque_is_on:
                        up = speed_for(BOW, DANCE_POSE - cur[BOW], 3)    # stopped in a bow? get back in time
                        back = speed_for(TURN, middle - cur[TURN], 3)
                        motors.send({TURN: middle, BOW: DANCE_POSE}, {TURN: max(40, back), BOW: max(30, up)})
                        time.sleep(4)
                finally:
                    where = "at rest pose" if torque_is_on else "not moved"
                    print(f"{where}, torque off (verified)" if motors.torque_off()
                          else "WARNING: torque-off not confirmed", flush=True)
        return why


def main():
    catch_stop_signals()
    arg = sys.argv[1] if len(sys.argv) > 1 else "30"
    style = sys.argv[2] if len(sys.argv) > 2 else "basic"
    if style not in (*STYLES, "any"):
        sys.exit(f"unknown style {style!r}; choose from: {', '.join(STYLES)}, any")
    try:
        if arg == "once":
            run(style=style, loops=1)
        else:
            run(float(arg), style)
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
