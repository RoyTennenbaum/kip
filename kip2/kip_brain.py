"""KIP's behaviour: dance -> notice a person -> turn to them -> hello -> dance.

Run on the Pi:  ~/robot/.venv/bin/python -u ~/robot/kip_brain.py [seconds]
Stop: Ctrl+C or  pkill -f kip_brain.py   (KIP settles and relaxes).

Structure (lessons 15-16):
  PERCEPTION process   camera -> detector -> where is the person (as a turn-motor position)
  STATE MACHINE        decides WHAT each motor should aim for, depending on the state
  SPRINGS + 50 Hz loop decide HOW to get there smoothly, so every state change is a glide

States                 turn motor aims at          bow motor aims at        leave when
  DANCING              dance around facing         dance around upright     person steady 0.5 s AND greeting armed
  TURNING              the person                  upright                  facing them (3 deg), or 2.5 s
  HELLO                person (LIVE) + recorded    recorded bow             gesture finished -> DANCING, disarm
                       turn offsets
Greeting re-arms only after the view has been empty for EMPTY_GAP seconds (the learner's choice).
"""
import argparse
import json
import signal
import time
from pathlib import Path

import dance
from dxl_bus import DxlBus
from motors import BOW, TICKS_PER_DEG, TURN, Motors, catch_stop_signals
from perception import Perception, load_model
from spring import Spring

RATE = 50
NOTICE_AFTER = 0.5        # seconds a person must be seen before KIP reacts (learner's choice)
DROPOUT = 0.3             # a gap in detections shorter than this still counts as "seen"
EMPTY_GAP = 5.0           # seconds of empty view before KIP will greet again (learner's choice)
FACING_DEG = 3.0          # "facing them" when within this many degrees
TURN_TIMEOUT = 2.5        # don't turn for longer than this before greeting
SLEEP_AT, WAKE_AT = "21:00", "07:00"   # the learner's schedule: dance all day, sleep at night
MAX_TEMP = 65             # rest (torque off) at this temperature...
COOL_TEMP = 55            # ...and resume once both motors are back down to this
HELLO = Path(__file__).with_name("gestures") / "hello.json"
MOTOR_SPEED = 400         # the motors' own speed cap: only a safety net, the springs shape the motion
NO_RAMP = {TURN: 0, BOW: 0}   # no acceleration ramp in the motors, for the same reason

# spring settings per state and motor: (omega, max speed deg/s, max accel deg/s^2)
FEEL = {
    "DANCING": {TURN: (25, 80, 500), BOW: (25, 60, 400)},
    "TURNING": {TURN: (8, 90, 300),  BOW: (8, 60, 300)},
    # while greeting, the turn motor keeps following the person smoothly (see perception.py),
    # and the bow motor plays the recorded gesture faithfully
    "HELLO":   {TURN: (8, 90, 300),  BOW: (25, 180, 1500)},
}
STILL_THERE = 1.0         # while greeting, follow the person if seen within this many seconds


class Brain:
    def __init__(self, motors, eyes, hello):
        self.motors, self.eyes, self.hello = motors, eyes, hello
        here = motors.positions()
        low, high = motors.limits[BOW]
        upright = hello["body_positions"][0]                       # the pose the learner started the hello from
        swing = dance.MAX_SWING[BOW]
        self.upright = max(low + swing, min(high - swing, upright))
        self.springs = {TURN: Spring(here[TURN]), BOW: Spring(here[BOW])}
        self.facing = float(here[TURN])                            # where the dance is centred
        self.armed = True                                          # may greet the next person
        self.seen_since = None                                     # start of the current sighting
        self.enter("DANCING")

    def enter(self, state):
        self.state, self.t0 = state, time.time()
        for motor_id, s in self.springs.items():
            omega, v, a = FEEL[state][motor_id]
            s.omega, s.max_v, s.max_a = omega, v * TICKS_PER_DEG, a * TICKS_PER_DEG
        if state == "DANCING":
            self.facing = self.springs[TURN].pos                     # dance wherever KIP is now facing
        if state == "HELLO":
            self.aim = self.springs[TURN].pos                        # greet toward where it's facing
            self.greetings = getattr(self, "greetings", 0) + 1
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  greeting #{self.greetings}", flush=True)
        print(f"{time.strftime('%H:%M:%S')}  -> {state}"
              + ("" if state != "DANCING" else f"   (greeting {'armed' if self.armed else 'off until the view is empty 5 s'})"),
              flush=True)

    def person_steady(self, now):
        """True once a person has been seen for NOTICE_AFTER seconds (short dropouts allowed)."""
        seen = now - self.eyes.last_seen < DROPOUT
        if not seen:
            self.seen_since = None
        elif self.seen_since is None:
            self.seen_since = now
        return seen and now - self.seen_since >= NOTICE_AFTER

    def targets(self, now):
        """The state machine: decide the targets, and when to switch state."""
        t = now - self.t0
        if now - self.eyes.last_seen > EMPTY_GAP and not self.armed:
            self.armed = True
            print(f"{time.strftime('%H:%M:%S')}     view empty for {EMPTY_GAP:.0f} s: greeting armed", flush=True)
        steady = self.person_steady(now)

        if self.state == "DANCING":
            if self.armed and steady:
                self.enter("TURNING")
                return self.targets(now)
            _, off = dance.offsets(t)
            return {TURN: self.facing + off[TURN], BOW: self.upright + off[BOW]}

        if self.state == "TURNING":
            goal = self.eyes.target
            near = abs(self.springs[TURN].pos - goal) < FACING_DEG * TICKS_PER_DEG
            if (near and t > 0.3) or t > TURN_TIMEOUT:
                self.enter("HELLO")
                return self.targets(now)
            return {TURN: goal, BOW: self.upright}

        if self.state == "HELLO":
            i = int(t * self.hello["rate"])
            if i >= len(self.hello["body_positions"]):
                self.armed = False
                self.enter("DANCING")
                return self.targets(now)
            if now - self.eyes.last_seen < STILL_THERE:
                self.aim = self.eyes.target                          # keep looking at the person, live
            return {TURN: self.aim + self.hello["turn_offsets"][i], BOW: self.hello["body_positions"][i]}

    def tick(self, now, dt):
        goal = self.targets(now)
        self.motors.send({i: self.springs[i].step(goal[i], dt) for i in (TURN, BOW)})


def settle(motors, brain, seconds=1.5):
    """Glide gently to upright, facing where KIP is now (before relaxing the motors)."""
    for s in brain.springs.values():
        s.omega, s.max_v, s.max_a = 6, 40 * TICKS_PER_DEG, 200 * TICKS_PER_DEG
    rest = {TURN: brain.springs[TURN].pos, BOW: brain.upright}
    for _ in range(int(seconds * RATE)):
        motors.send({i: brain.springs[i].step(rest[i], 1 / RATE) for i in (TURN, BOW)})
        time.sleep(1 / RATE)


def seconds_of_day(hhmm):
    parts = [int(p) for p in hhmm.split(":")] + [0]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def asleep_now(sleep_at, wake_at):
    """Is the local time inside the sleep window? (The window may cross midnight.)"""
    t = time.localtime()
    now = t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec
    s, w = seconds_of_day(sleep_at), seconds_of_day(wake_at)
    return s <= now < w if s < w else (now >= s or now < w)


def glide(motors, brain, goal, seconds, omega=3.0, speed=20, accel=60):
    """Slow, soft move of both motors to a goal pose (for falling asleep and waking up)."""
    for s in brain.springs.values():
        s.omega, s.max_v, s.max_a = omega, speed * TICKS_PER_DEG, accel * TICKS_PER_DEG
    for _ in range(int(seconds * RATE)):
        motors.send({i: brain.springs[i].step(goal[i], 1 / RATE) for i in (TURN, BOW)})
        time.sleep(1 / RATE)


def sleep_pose(motors, brain):
    low, _ = motors.limits[BOW]
    return {TURN: brain.springs[TURN].pos, BOW: max(low + 50, brain.upright - 450)}   # a ~40 deg bow


def wait_until_cool(motors):
    """Torque off and wait (checking every 30 s) until both motors are at or below COOL_TEMP."""
    motors.torque_off()
    while True:
        try:
            temps = motors.temperatures()
        except IOError:
            temps = None
        if temps and max(temps.values()) <= COOL_TEMP:
            print(f"{time.strftime('%H:%M:%S')}     cooled to {temps} C: waking up", flush=True)
            return
        print(f"{time.strftime('%H:%M:%S')}     resting to cool down: {temps} C (resume at {COOL_TEMP} C)", flush=True)
        time.sleep(30)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="KIP: dance, notice, turn, hello.")
    ap.add_argument("seconds", nargs="?", type=float, default=float("inf"))
    ap.add_argument("--sleep-at", default=SLEEP_AT, help="HH:MM[:SS] local time to fall asleep")
    ap.add_argument("--wake-at", default=WAKE_AT, help="HH:MM[:SS] local time to wake up")
    args = ap.parse_args()
    catch_stop_signals()

    hello = json.loads(HELLO.read_text())
    bus = DxlBus()
    motors = Motors(bus)
    if asleep_now(args.sleep_at, args.wake_at):                 # e.g. the Pi rebooted at night
        motors.torque_off()
        print(f"{time.strftime('%H:%M:%S')}  started during sleep hours: sleeping until {args.wake_at}", flush=True)
        while asleep_now(args.sleep_at, args.wake_at):
            time.sleep(30)
    temps = motors.temperatures()
    if max(temps.values()) >= MAX_TEMP:
        print(f"Motors too warm at start {temps} C.", flush=True)
        wait_until_cool(motors)
    here = motors.torque_on(MOTOR_SPEED, NO_RAMP)
    eyes = Perception(load_model(), here[TURN])
    eyes.start()
    brain = Brain(motors, eyes, hello)
    print(f"KIP is awake. Temperatures {temps} C. Hello gesture {len(hello['body_positions']) / hello['rate']:.1f} s.",
          flush=True)
    start = last = next_tick = time.time()
    dance_loops = 0
    try:
        while time.time() - start < args.seconds:
            now = time.time()
            if asleep_now(args.sleep_at, args.wake_at):
                # --- fall asleep: settle, bow slowly into a resting pose, relax; eyes off for the night ---
                print(f"{time.strftime('%H:%M:%S')}  -> SLEEPING until {args.wake_at}", flush=True)
                settle(motors, brain)
                glide(motors, brain, sleep_pose(motors, brain), seconds=4)
                eyes.close()
                motors.torque_off()
                while asleep_now(args.sleep_at, args.wake_at) and time.time() - start < args.seconds:
                    time.sleep(min(30, max(1, args.seconds - (time.time() - start))))
                if time.time() - start >= args.seconds:
                    break
                # --- wake up: torque on where it lies, straighten up slowly, eyes on, dance ---
                print(f"{time.strftime('%H:%M:%S')}  waking up", flush=True)
                here = motors.torque_on(MOTOR_SPEED, NO_RAMP)
                for i in (TURN, BOW):
                    brain.springs[i].pos, brain.springs[i].vel = float(here[i]), 0.0
                glide(motors, brain, {TURN: here[TURN], BOW: brain.upright}, seconds=4)
                eyes = Perception(load_model(), brain.springs[TURN].pos)
                eyes.start()
                brain.eyes, brain.armed = eyes, True
                brain.enter("DANCING")
                dance_loops, last, next_tick = 0, time.time(), time.time()
                continue
            brain.tick(now, min(now - last, 0.1) or 1 / RATE)
            last = now
            # check temperatures only between dance loops (a read can stall the loop ~50 ms)
            if brain.state == "DANCING" and int((now - brain.t0) // dance.LOOP_SECONDS) > dance_loops:
                dance_loops = int((now - brain.t0) // dance.LOOP_SECONDS)
                try:
                    temps = motors.temperatures()
                    print(f"{time.strftime('%H:%M:%S')}     temperatures {temps} C", flush=True)
                    if max(temps.values()) >= MAX_TEMP:
                        print(f"{time.strftime('%H:%M:%S')}     motors warm {temps} C: resting", flush=True)
                        settle(motors, brain)
                        wait_until_cool(motors)
                        here = motors.torque_on(MOTOR_SPEED, NO_RAMP)
                        for i in (TURN, BOW):
                            brain.springs[i].pos, brain.springs[i].vel = float(here[i]), 0.0
                        brain.enter("DANCING")
                        dance_loops, last, next_tick = 0, time.time(), time.time()
                        continue
                except IOError:
                    pass
            if brain.state != "DANCING":
                dance_loops = 0
            next_tick += 1 / RATE
            time.sleep(max(0.0, next_tick - time.time()))
    except KeyboardInterrupt:
        print("Stopping...", flush=True)
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        eyes.close()
        try:                                                     # settle gently before relaxing
            settle(motors, brain)
        except Exception as err:                                  # noqa: BLE001 - still relax the motors
            print(f"warning while settling: {err}", flush=True)
        motors.torque_off()
        bus.close()
        print("KIP relaxed.", flush=True)
