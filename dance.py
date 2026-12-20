#!/usr/bin/env python3
"""KIP dances: expressive moves that don't rock the base.

Styles:
  basic  - sway, nods, look left/right with a bob, wiggle, dip (turn +-25 deg, bow +-10 deg)
  groove - "huh?" look, turn hits, groove step, freeze + surprise, two-way head roll,
           robot ticks, shimmy, sweep + rise + deep bow finale (turn +-45 deg, bow +-12 deg)

Stability rules (learned on video 2026-12-03: fast bow reversals rock the base):
- The TURN joint (ID 1, yaw) does the big, punchy moves: it barely tips the base.
- The BOW joint (ID 2, pitch) moves smoothly; no rapid back-and-forth.
- Both motors use the MX-28 Goal Acceleration ramp, so every move eases in and out.

Safety:
- Every setup write (speed, acceleration, start goal, torque on) is read back and verified;
  if torque-on can't be confirmed, nothing runs (writes get no reply and can be lost).
- Bow dances around UPRIGHT (not wherever KIP was left), clamped to the measured safe range.
- Turn: clamped to +-turn_deg around where KIP faces at start (multi-turn mode, because KIP's
  home sits on the motor's 0/4095 seam).
- On any exit (end, Ctrl-C, SIGTERM, error): turn back to start, bow to a slight lean-back
  rest, torque off (verified).
Usage: python3 dance.py [seconds|once] [style]
"""
import math
import signal
import sys
import time

from dxl_bus import DxlBus, write_verified

TURN, BOW = 1, 2
TICKS_PER_DEG = 4096 / 360
UPRIGHT = 3002                  # bow motor when KIP stands straight (forward bow = lower numbers)
REST_BACK = 3150                # end pose: slight lean back, settles there safely with torque off
BOW_SAFE = (1591, 3179)         # hand-measured bow range
MAX_SPEED = {TURN: 400, BOW: 120}  # ~273 deg/s turn, ~82 deg/s bow
ACCEL = {TURN: 60, BOW: 10}        # x 8.583 deg/s^2: turn ~515 (snappy), bow ~86 (smooth)
TEMP_STOP = 65                  # deg C


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def speed_for(sid, dist_ticks, seconds):
    # MX-28 speed unit 0.114 rpm = 7.78 ticks/s; never send 0 (= full speed)
    return int(clamp(abs(dist_ticks) / max(seconds, 0.05) / 7.78, 5, MAX_SPEED[sid]))


def sync_goals(bus, goals):
    """goals: {id: (position, speed)} -> one SYNC_WRITE to Goal Position + Moving Speed."""
    params = [30, 4]
    for sid, (pos, spd) in goals.items():
        pos &= 0xFFFF                     # multi-turn goals may be negative (two's complement)
        params += [sid, pos & 0xFF, pos >> 8, spd & 0xFF, spd >> 8]
    bus._send(0xFE, 0x83, params)
    time.sleep(0.003)


def signed(v):
    return v - 0x10000 if v >= 0x8000 else v


# Moves: (turn fraction, bow fraction, beats). Bow: + = lean forward/down, - = lean back/up.
BASIC = [
    (-1, 0, 1), (1, 0, 2), (-1, 0, 2), (0, 0, 1),                                   # sway
    (0, 1, 0.5), (0, -0.6, 0.5), (0, 1, 0.5), (0, -0.6, 0.5), (0, 0, 1),            # nod twice
    (-0.8, 0.5, 1), (-0.8, -0.5, 0.5), (-0.8, 0.5, 0.5),                            # look left, bob
    (0.8, 0.5, 1.5), (0.8, -0.5, 0.5), (0.8, 0.5, 0.5),                             # look right, bob
    (-0.3, 0, 0.25), (0.3, 0, 0.25), (-0.3, 0, 0.25), (0.3, 0, 0.25), (0, 0, 0.5),  # wiggle
    (0, 1, 1), (0, -1, 1.5), (0, 0, 1),                                             # dip and back
]


def _ellipse(steps=10, beats_per_step=0.4, turn_frac=0.9, bow_frac=0.5):
    """Head roll: turn and bow trace an ellipse together."""
    return [(turn_frac * math.cos(2 * math.pi * i / steps), bow_frac * math.sin(2 * math.pi * i / steps),
             beats_per_step) for i in range(1, steps + 1)]


GROOVE = (
    # 1. "huh?": quick look left, look right, then rise up tall
    [(-0.6, 0, 0.75), (0.6, 0, 0.75), (0, -0.6, 1.5)]
    # 2. turn hits on the beat with a small head accent each time
    + [(-0.8, 0.3, 0.5), (-0.8, 0, 0.5), (0.8, 0.3, 1), (0.8, 0, 0.5)] * 2
    # 3. groove step: body swings side to side, head bobs with it
    + [(-0.6, 0.35, 0.75), (0.6, 0, 0.75)] * 4
    # 4. freeze... then a surprised snap to the right, lean back, hold
    + [(0, 0, 0.75), (0, 0, 1.5), (1, -0.5, 0.6), (1, -0.5, 1)]
    # 5. head roll one way, then the other
    + _ellipse() + [(t, -b, d) for t, b, d in _ellipse()]
    # 6. robot: ticking turn steps with tiny pauses, left to right
    + [(-0.25 * k, 0, 0.3) for k in range(1, 5)] + [(-1, 0, 0.4)]
    + [(-1 + 0.5 * k, 0.1 * (k % 2), 0.3) for k in range(1, 5)] + [(1, 0, 0.4)]
    # 7. shimmy (turn only, so the base stays put)
    + [(-0.2, 0, 0.25), (0.2, 0, 0.25)] * 6
    # 8. finale: fast sweep across the floor, rise up proud, deep bow, back up
    + [(-1, 0.6, 1.25), (1, 0.6, 2), (0, -0.6, 1.5), (0, -0.6, 0.5), (0, 1, 1.75), (0, 1, 1), (0, 0, 1.75)]
)

# style -> (routine, turn_deg, bow_deg, beat seconds)
STYLES = {
    "basic": (BASIC, 25, 10, 0.55),
    "groove": (GROOVE, 45, 12, 0.45),
}


def stop_on_sigterm():
    def handler(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, signal.default_int_handler)


def run(secs=30, style="basic", loops=None):
    """Dance for `secs` seconds (or exactly `loops` loops). KeyboardInterrupt (Ctrl-C / SIGTERM)
    still ends in the rest pose with torque off, then propagates to the caller."""
    routine, turn_deg, bow_deg, beat = STYLES[style]
    with DxlBus() as bus:
        if (bus.read(TURN, "cw_limit"), bus.read(TURN, "ccw_limit")) != (4095, 4095):
            bus.write(TURN, "torque_enable", 0)
            bus.write(TURN, "cw_limit", 4095)
            bus.write(TURN, "ccw_limit", 4095)
            time.sleep(0.25)

        start = {s: signed(bus.read(s, "present_position")) for s in (TURN, BOW)}
        temps = {s: bus.read(s, "temperature") for s in (TURN, BOW)}
        print(f"start pose {start}, temps {temps}", flush=True)
        if max(temps.values()) >= TEMP_STOP:
            print("too hot, not dancing")
            return
        t_amp, b_amp = int(turn_deg * TICKS_PER_DEG), int(bow_deg * TICKS_PER_DEG)
        t_c, b_c = start[TURN], UPRIGHT
        cur = dict(start)

        def move(t_off, b_off, dur):
            tg = clamp(t_c + t_off, t_c - t_amp, t_c + t_amp)
            bg = clamp(b_c + b_off, *BOW_SAFE)
            sync_goals(bus, {TURN: (tg, speed_for(TURN, tg - cur[TURN], dur)),
                             BOW: (bg, speed_for(BOW, bg - cur[BOW], dur))})
            cur[TURN], cur[BOW] = tg, bg
            time.sleep(dur)

        try:
            for s in (TURN, BOW):                          # safe torque-on, every step verified
                ok = (write_verified(bus, s, "moving_speed", 30)
                      and write_verified(bus, s, "goal_acceleration", ACCEL[s])
                      and write_verified(bus, s, "goal_position", start[s] & 0xFFFF)
                      and write_verified(bus, s, "torque_enable", 1))
                if not ok:
                    raise IOError(f"motor {s}: torque-on not confirmed, not moving")
            print(f"torque on (verified); style {style}", flush=True)

            # rise smoothly to upright first (KIP may have been left folded far forward)
            rise_s = max(2.0, abs(UPRIGHT - start[BOW]) / TICKS_PER_DEG / 45)
            move(0, 0, rise_s)

            t_end = math.inf if loops else time.time() + secs
            loop = 0
            while time.time() < t_end and (loops is None or loop < loops):
                for tf, bf, beats in routine:
                    if time.time() >= t_end:
                        break
                    move(int(tf * t_amp), int(bf * b_amp), beats * beat)
                loop += 1
                temps = {s: bus.read(s, "temperature") for s in (TURN, BOW)}
                print(f"loop {loop} done, temps {temps}", flush=True)
                if max(temps.values()) >= TEMP_STOP:
                    print("getting hot, stopping")
                    break
        finally:
            try:
                sync_goals(bus, {TURN: (start[TURN], 40), BOW: (REST_BACK, 30)})
                time.sleep(4)
            finally:
                ok = {s: write_verified(bus, s, "torque_enable", 0) for s in (TURN, BOW)}
                print("at rest pose, torque off (verified)" if all(ok.values())
                      else f"WARNING: torque-off not confirmed: {ok}", flush=True)


def main():
    stop_on_sigterm()
    arg = sys.argv[1] if len(sys.argv) > 1 else "30"
    style = sys.argv[2] if len(sys.argv) > 2 else "basic"
    if style not in STYLES:
        sys.exit(f"unknown style {style!r}; choose from: {', '.join(STYLES)}")
    try:
        if arg == "once":
            run(style=style, loops=1)
        else:
            run(float(arg), style)
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
