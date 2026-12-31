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
- Turn: dances turned away from home (placement.py) and faces the front only to greet. It never turns further than the dance
  and the greeting need. If KIP is somewhere else at the start, it dances where it is and turns at most LOST_REACH_DEG (multi-turn mode, because home sits on the 0/4095 seam).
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
from placement import AWAY
from routines import BASIC, GROOVE
from spring import Spring

# Bow motor (pitch), hand-measured 2026-12-27. Forward = HIGHER numbers here, the opposite of kip2.
UPRIGHT = 2936                  # pitch 0
HOME = 4117                     # yaw 0, hand-measured 2026-12-27. After a power cycle the same place can read 21
NEAR_DEG = 45                   # started within this of home, of the dance, or between: KIP knows where home is
FRONT_REACH_DEG = 60            # a visitor is never further from home than this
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


def home_for(turn):
    """Where home is for a KIP that is switched on at this turn position. None = it could be anywhere."""
    home = HOME + 4096 * round((turn - HOME) / 4096)           # home in the turn of the counter KIP is in now
    low, high = min(0, AWAY["kip1"]) - NEAR_DEG, max(0, AWAY["kip1"]) + NEAR_DEG
    return home if low <= (turn - home) / TICKS_PER_DEG <= high else None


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
    `look()`: where a visitor is arriving (degrees from home), or None. KIP turns to them, and greets when visitor() says so. KeyboardInterrupt (Ctrl-C / SIGTERM)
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
        home = home_for(start[TURN])
        lost = home is None
        if lost:
            home = middle = start[TURN]
            print(f"not near home (turn {start[TURN]}): dancing here, with small turns", flush=True)
        else:
            middle = home + round(AWAY["kip1"] * TICKS_PER_DEG)

        def set_reach(swing_deg):
            """Turn limits: this far to each side of the middle of the dance, and the front, for greeting."""
            if lost:
                low = high = middle
                swing_deg = min(swing_deg, LOST_REACH_DEG)
            else:
                low, high = home - FRONT_REACH_DEG * TICKS_PER_DEG, home + FRONT_REACH_DEG * TICKS_PER_DEG
            swing = swing_deg * TICKS_PER_DEG
            motors.set_limits(TURN, round(min(low, middle - swing)), round(max(high, middle + swing)))
        set_reach(0)                                           # each loop sets its style's range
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

        def together(greet=False):
            """Everything that needs both motors led by the clock, 50 goals a second: dancing with kip2 (duet.py) for as long
            as it says so, and greeting a visitor, also when KIP dances alone. greet: a visitor is here already.
            Ends back at the middle of the dance. Returns why KIP must rest, "" = it's fine."""
            part, feels = duet.whole_part("kip1"), duet.whole_feel("kip1")
            set_reach(max(abs(turn) for turn, _, _ in part))
            here = motors.positions()
            springs = {s: Spring(here[s]) for s in IDS}
            left = (cur[TURN] - here[TURN]) / TICKS_PER_DEG    # still turning? then go on from that speed, without a jolt
            if abs(left) > 2:
                speed = min(pace[TURN] * 0.684, duet.FEEL[TURN][1], math.sqrt(2 * ACCEL[TURN] * 8.583 * abs(left)))
                springs[TURN].vel = math.copysign(speed * TICKS_PER_DEG, left)
            if partner() is not None:
                print("dancing together with kip2", flush=True)

            def feel(sid, omega, speed, accel):
                spring = springs[sid]
                spring.omega, spring.max_v, spring.max_a = omega, speed * TICKS_PER_DEG, accel * TICKS_PER_DEG

            def back():
                """At the middle of the dance, so that a solo dance can go on from here."""
                return (abs(springs[TURN].pos - middle) < 2 * TICKS_PER_DEG
                        and abs(springs[BOW].pos - DANCE_POSE) < 2 * TICKS_PER_DEG)
            for s in IDS:
                feel(s, *duet.FEEL[s])
                motors.write(s, "goal_acceleration", 0)        # the springs shape the motion, not the motors
            last = next_alarm = time.monotonic()
            next_health, bow_began, front, why = last + HEALTH_S, None, home, ""
            while time.time() < t_end:
                now, start_at, yaw = time.monotonic(), partner(), look()
                if visitor() or greet:
                    greet = False
                    temps, why = motors.health()
                    if why:
                        break
                    print(f"greeting a visitor, temps {temps}", flush=True)
                    yaw, bow_began = look(), now
                    front = home + (yaw or 0) * TICKS_PER_DEG  # to the visitor, or at least to the front
                if bow_began is not None and now - bow_began >= hello_bow.SECONDS:
                    bow_began = None                           # done: the clock says where to join the dance again

                if bow_began is not None:
                    forward = HELLO_DEPTH * hello_bow.forward_deg(now - bow_began)
                    goal = {TURN: front, BOW: HELLO_START + forward * TICKS_PER_DEG}
                    how = {TURN: duet.FEEL[TURN], BOW: HELLO_SPRING}              # never slow towards a visitor
                elif yaw is not None:                          # kip2 is turning to a visitor: look there too
                    goal, how = {TURN: home + yaw * TICKS_PER_DEG, BOW: DANCE_POSE}, duet.FEEL
                elif start_at is not None:
                    i, turn_deg, dip_deg = duet.target_at(part, time.time() - start_at) or (0, 0, 0)
                    goal = {TURN: middle + turn_deg * TICKS_PER_DEG, BOW: DANCE_POSE - dip_deg * TICKS_PER_DEG}
                    how = feels[i]
                elif back():
                    break
                else:
                    goal, how = {TURN: middle, BOW: DANCE_POSE}, duet.FEEL
                for s in IDS:
                    feel(s, *how[s])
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
            furthest = max(abs(DANCE_POSE - start[BOW]), abs(middle - start[TURN]))
            move(0, 0, max(2.0, furthest / TICKS_PER_DEG / 45))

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
                set_reach(turn_deg)
                greet = [False]

                def someone():
                    """A visitor to greet now, or one that kip2 is just turning to."""
                    greet[0] = visitor()
                    return greet[0] or look() is not None
                for tf, bf, beats in routine:
                    if time.time() >= t_end or partner() is not None:
                        break
                    if move(int(tf * t_amp), int(bf * b_amp), beats * beat, someone):
                        if together(greet[0]):                 # why KIP must rest: found again just below
                            break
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
                        back = speed_for(TURN, home - cur[TURN], 3)      # home, so the next start knows where it is
                        motors.send({TURN: home, BOW: DANCE_POSE}, {TURN: max(40, back), BOW: max(30, up)})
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
