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
- Bow dances around UPRIGHT (not wherever KIP was left), clamped to the measured safe range.
- Turn: clamped to +-turn_deg around where KIP faces at start (multi-turn mode, because KIP's
  home sits on the motor's 0/4095 seam).
- An overheating or overload alarm from a motor stops the dance within about 0.3 s.
- On any exit (end, alarm, Ctrl-C, SIGTERM, error): turn back to start, bow to a slight lean-back
  rest, torque off (verified). A second stop signal can't cut that short.
Usage: python3 dance.py [seconds|once] [style]     (style "any": a random one each loop)
"""
import math
import random
import sys
import time

from dxl_bus import DxlBus, write_verified
from motors import BOW, IDS, MULTI_TURN, TICKS_PER_DEG, TURN, Motors, catch_stop_signals, finish_first, stop_alarms
from routines import BASIC, GROOVE

UPRIGHT = 3002                  # bow motor when KIP stands straight (forward bow = lower numbers)
REST_BACK = 3150                # end pose: slight lean back, settles there safely with torque off
BOW_SAFE = (1591, 3179)         # hand-measured bow range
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


# The hello: one slow, deep bow, as (degrees forward of upright, seconds). About 4 s, like kip2's hello.
HELLO = ((25, 1.5), (25, 1.0), (0, 1.5))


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


def wait(bus, seconds):
    """Wait out a move, watching for alarms. The motors do the move by themselves, so reading here stalls nothing,
    and the wait ends on time however long the reads took."""
    end = time.monotonic() + SEND_GAP_S + seconds
    time.sleep(SEND_GAP_S)
    while (left := end - time.monotonic()) > 0:
        if left > ALARM_ROOM_S:
            for s in IDS:
                try:
                    bus.read(s, "temperature", tries=1)     # any reply carries the alarm bits
                except IOError:
                    pass                                    # one lost reply is normal; a dead motor fails at loop end
            if alarms := stop_alarms(bus):
                raise MotorAlarm(alarms)
        time.sleep(max(0.0, min(ALARM_CHECK_S, end - time.monotonic())))


def run(secs=30, style="basic", loops=None, until=lambda: False, visitor=lambda: False):
    """Dance without breaks for `secs` seconds (or exactly `loops` loops), or until `until()` is true at the end of a
    loop. Style "any" picks a random one each loop. `visitor()` is asked between moves: if true, KIP bows hello
    (unless a motor is hot or has an alarm) and then dances on. KeyboardInterrupt (Ctrl-C / SIGTERM)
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
        motors.set_limits(TURN, start[TURN], start[TURN])      # each loop sets its style's range
        motors.set_limits(BOW, *BOW_SAFE)
        cur = dict(start)

        def move(t_off, b_off, dur):
            goal = {TURN: motors.clamp(TURN, start[TURN] + t_off), BOW: motors.clamp(BOW, UPRIGHT + b_off)}
            motors.send(goal, {s: speed_for(s, goal[s] - cur[s], dur) for s in IDS})
            cur.update(goal)
            wait(bus, dur)

        torque_is_on = False
        try:
            motors.torque_on(START_SPEED, ACCEL)               # every step verified; relaxes both if one fails
            torque_is_on = True
            print(f"torque on (verified); style {style}", flush=True)

            # rise smoothly to upright first (KIP may have been left folded far forward)
            move(0, 0, max(2.0, abs(UPRIGHT - start[BOW]) / TICKS_PER_DEG / 45))

            t_end = math.inf if loops else time.time() + secs
            loop = 0
            while time.time() < t_end and (loops is None or loop < loops) and not until():
                name = random.choice(list(STYLES)) if style == "any" else style
                routine, turn_deg, bow_deg, beat = STYLES[name]
                t_amp, b_amp = int(turn_deg * TICKS_PER_DEG), int(bow_deg * TICKS_PER_DEG)
                motors.set_limits(TURN, start[TURN] - t_amp, start[TURN] + t_amp)
                for tf, bf, beats in routine:
                    if time.time() >= t_end:
                        break
                    if visitor():
                        temps, why = motors.health()
                        if why:
                            print(f"visitor, but {why}: not bowing", flush=True)
                            break
                        print(f"greeting a visitor, temps {temps}", flush=True)
                        for degrees, seconds in HELLO:         # forward = LOWER numbers
                            move(0, -int(degrees * TICKS_PER_DEG), seconds)
                    move(int(tf * t_amp), int(bf * b_amp), beats * beat)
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
                        motors.send({TURN: start[TURN], BOW: REST_BACK}, {TURN: 40, BOW: 30})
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
