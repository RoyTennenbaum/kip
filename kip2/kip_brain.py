"""KIP's behaviour: dance -> notice a person -> turn to them -> hello -> dance.

Run on the Pi:  ~/robot/.venv/bin/python -u ~/robot/kip_brain.py [seconds]
Stop: Ctrl+C or  pkill -f kip_brain.py   (KIP settles and relaxes).

Structure (lessons 15-16):
  PERCEPTION process   camera -> detector -> where is the person (as a turn-motor position)
  STATE MACHINE        decides WHAT each motor should aim for, depending on the state
  SPRINGS + 50 Hz loop decide HOW to get there smoothly, so every state change is a glide

States                 turn motor aims at          bow motor aims at        leave when
  DANCING              dance, turned from home     dance around upright     person steady 0.5 s AND greeting armed
  TURNING              the person                  upright                  facing them (3 deg), or 3 s
  HELLO                person (LIVE) + recorded    recorded bow             gesture finished -> DANCING, disarm
                       turn offsets
While kip1 is there, DANCING is the shared dance (duet.py, conductor.py), otherwise kip2's own (dance.py).
It dances turned towards kip1 (placement.py): facing the front is only for greeting somebody (the user, 2026-12-31).
Greeting re-arms only after the view has been empty for EMPTY_GAP seconds (the learner's choice).

Around that, class Kip runs the day: waking up, cooling down, sleeping, stopping. However it ends (time up, a stop
signal, an error), both motors end up relaxed. If a motor stops answering or won't switch on, the program relaxes
the motors and exits with an error, and systemd starts it again 10 s later.
"""
import argparse
import json
import time
from pathlib import Path

import dance
import duet
from conductor import Conductor
from dxl_bus import DxlBus
from kip_link import Link
from motors import BOW, COOL_C, TICKS_PER_DEG, TURN, Motors, catch_stop_signals, finish_first
from placement import AWAY
from schedule import SLEEP_AT, WAKE_AT, asleep_now
from spring import Spring
from stamped import stamp_output
from vision.perception import Perception, load_model

RATE = 50
NOTICE_AFTER = 0.5        # seconds a person must be seen before KIP reacts (learner's choice)
DROPOUT = 1.25            # a gap in detections shorter than this still counts as "seen" (one missed look: 2 per second)
LOOK_JITTER = 0.1         # two looks in a row can be this much less than 0.5 s apart, and still count as NOTICE_AFTER
EMPTY_GAP = 2.0           # seconds of empty view before KIP will greet again (learner's choice)
HOME = 2076               # turn motor when KIP faces home (yaw 0), hand-measured 2026-12-27
MIDDLE = HOME + round(AWAY["kip2"] * TICKS_PER_DEG)     # the middle of every dance: away from the front
FACING_DEG = 3.0          # "facing them" when within this many degrees
TURN_TIMEOUT = 3.0        # don't turn for longer than this before greeting
TEMP_EVERY = 46           # seconds between temperature checks: made between two dance moves, where a stall hardly shows
TEMP_GAP_WAIT = 10        # after waiting this long for such a gap, any moment of dancing will do
TEMP_LATEST = 75          # ...and never later than this, whatever KIP is doing
TEMP_RETRY = (5, 20)      # the same two times after a failed check
TEMP_FAILS = 3            # give up after this many failed checks in a row
HELLO = Path(__file__).resolve().parent / "data" / "gestures" / "hello.json"
MOTOR_SPEED = 400         # the motors' own speed cap: only a safety net, the springs shape the motion
NO_RAMP = {TURN: 0, BOW: 0}   # no acceleration ramp in the motors, for the same reason

# dancing with kip1, the settings come from duet.py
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
    def __init__(self, motors, eyes, hello, link):
        self.link = link                                           # to kip1
        self.motors, self.eyes, self.hello = motors, eyes, hello
        here = motors.positions()
        low, high = motors.limits[BOW]
        upright = hello["body_positions"][0]                       # the pose the learner started the hello from
        swing = dance.MAX_SWING[BOW]
        self.upright = max(low + swing, min(high - swing, upright))
        self.springs = {TURN: Spring(here[TURN]), BOW: Spring(here[BOW])}
        self.feels = duet.whole_feel("kip2")
        self.part, self.start_at = duet.whole_part("kip2"), None   # start_at: of the dance with kip1, None = alone
        self.armed = True                                          # may greet the next person
        self.seen_since = None                                     # start of the current sighting
        self.enter("DANCING")

    def enter(self, state):
        self.state, self.t0 = state, time.time()
        self.move, self.between_moves = None, False                 # between_moves: True on the tick a new move starts
        self.joining = state == "DANCING"                           # still gliding back into the dance
        self.feel(state)
        if state == "TURNING":                                       # kip1 looks at the visitor too
            self.link.say_look(time.monotonic(), (self.eyes.target - HOME) / TICKS_PER_DEG)
        if state == "HELLO":                                         # kip1 reacts at once, so both bow together
            self.link.say_hello(time.monotonic(), (self.eyes.target - HOME) / TICKS_PER_DEG)
        if state == "HELLO":
            self.aim = self.springs[TURN].pos                        # greet toward where it's facing
            self.greetings = getattr(self, "greetings", 0) + 1
            print(f"greeting #{self.greetings}", flush=True)
        print(f"-> {state}"
              + ("" if state != "DANCING" else f"   (greeting {'armed' if self.armed else 'off until the view is empty'})"),
              flush=True)

    def feel(self, name):
        self.set_springs(FEEL[name])

    def set_springs(self, feel):
        for motor_id, s in self.springs.items():
            omega, v, a = feel[motor_id]
            s.omega, s.max_v, s.max_a = omega, v * TICKS_PER_DEG, a * TICKS_PER_DEG

    def dance_move(self, now, t):
        """(which move, {motor: offset}): with kip1 straight from the clock, alone from when this dance began."""
        target = None if self.start_at is None else duet.target_at(self.part, now - self.start_at)
        if target is not None and self.joining:                      # a long way back from a visitor: glide, don't snap
            self.joining = abs(MIDDLE + target[1] * TICKS_PER_DEG - self.springs[TURN].pos) > 5 * TICKS_PER_DEG
        self.set_springs(FEEL["DANCING"] if target is None else duet.FEEL if self.joining else self.feels[target[0]])
        if target is None:
            return dance.offsets(t)
        move, turn_deg, dip_deg = target
        return move, {TURN: turn_deg * TICKS_PER_DEG, BOW: dip_deg * TICKS_PER_DEG}     # dip = higher numbers on kip2

    def person_steady(self, now):
        """True once a person has really been seen over NOTICE_AFTER seconds (short dropouts allowed)."""
        seen = now - self.eyes.last_seen < DROPOUT
        if not seen:
            self.seen_since = None
        elif self.seen_since is None:
            self.seen_since = self.eyes.last_seen
        return seen and self.eyes.last_seen - self.seen_since >= NOTICE_AFTER - LOOK_JITTER

    def targets(self, now):
        """The state machine: decide the targets, and when to switch state."""
        t = now - self.t0
        if now - self.eyes.last_seen > EMPTY_GAP and not self.armed:
            self.armed = True
            print(f"   view empty for {EMPTY_GAP:.0f} s: greeting armed", flush=True)
        steady = self.person_steady(now)

        if self.state == "DANCING":
            if self.armed and steady:
                self.enter("TURNING")
                return self.targets(now)
            move, off = self.dance_move(now, t)
            self.between_moves = self.move is not None and move != self.move
            self.move = move
            return {TURN: MIDDLE + off[TURN], BOW: self.upright + off[BOW]}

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


def log(text):
    print(text, flush=True)             # stamp_output() adds the date and time


class Kip:
    """KIP's day around the Brain. `awake` means torque is on: goals are only ever sent while it's True."""
    def __init__(self, motors, hello, to_motor, sleep_at, wake_at, link):
        self.motors, self.hello, self.to_motor, self.link = motors, hello, to_motor, link
        self.conductor = Conductor(link)
        self.sleep_at, self.wake_at = sleep_at, wake_at
        self.brain = self.eyes = None
        self.awake = False
        self.failed_checks = 0

    def is_night(self):
        return asleep_now(self.sleep_at, self.wake_at)

    # --- waking up and relaxing ---
    def wake_up(self, straighten_s=0):
        """Torque on where KIP lies, eyes open, dance. Raises IOError if the motors don't switch on."""
        here = self.motors.torque_on(MOTOR_SPEED, NO_RAMP)
        self.awake = True
        if self.brain:
            for i, spring in self.brain.springs.items():
                spring.pos, spring.vel = float(here[i]), 0.0
            if straighten_s:
                self.glide({TURN: here[TURN], BOW: self.brain.upright}, straighten_s)
        if self.eyes is None:
            self.eyes = Perception(self.to_motor, self.brain.springs[TURN].pos if self.brain else here[TURN])
            self.eyes.start()
            if self.brain:
                self.brain.eyes, self.brain.armed = self.eyes, True
        if self.brain:
            self.brain.enter("DANCING")
        else:
            self.brain = Brain(self.motors, self.eyes, self.hello, self.link)
        self.next_check(TEMP_EVERY, TEMP_LATEST)

    def relax(self):
        self.awake = False
        self.motors.torque_off()

    def close_eyes(self):
        if self.eyes:
            self.eyes.close()
            self.eyes = None

    def glide(self, goal, seconds, omega=3.0, speed=20, accel=60):
        """Slow, soft move of both motors to a goal pose."""
        for s in self.brain.springs.values():
            s.omega, s.max_v, s.max_a = omega, speed * TICKS_PER_DEG, accel * TICKS_PER_DEG
        for _ in range(int(seconds * RATE)):
            self.motors.send({i: self.brain.springs[i].step(goal[i], 1 / RATE) for i in (TURN, BOW)})
            time.sleep(1 / RATE)

    def settle(self):
        """Glide to upright, facing where KIP is now (before relaxing the motors)."""
        self.glide({TURN: self.brain.springs[TURN].pos, BOW: self.brain.upright}, 1.5, omega=6, speed=40, accel=200)

    def shut_down(self):
        """End relaxed, whatever happened. Takes about 6 s at worst (kip.service allows 15)."""
        try:
            self.close_eyes()
        except Exception as err:                                  # noqa: BLE001 - still relax the motors
            print(f"warning while closing the camera: {err}", flush=True)
        try:
            if self.awake and self.brain:                         # already relaxed (asleep, cooling)? then don't move
                self.settle()
        except Exception as err:                                  # noqa: BLE001 - still relax the motors
            print(f"warning while settling: {err}", flush=True)
        finally:
            self.relax()
        print("KIP relaxed.", flush=True)

    # --- temperature ---
    def next_check(self, earliest, latest):
        now = time.time()
        self.check_from, self.check_by = now + earliest, now + latest

    def check_due(self, now):
        """Reading can stall the loop for tens of ms, so wait for a good moment, but not forever."""
        if now < self.check_from:
            return False
        dancing = self.brain.state == "DANCING" and now >= self.check_from + TEMP_GAP_WAIT
        return self.brain.between_moves or dancing or now >= self.check_by

    def too_hot(self):
        try:
            temps, why = self.motors.health()
        except IOError as err:
            self.failed_checks += 1
            log(f"   temperature check failed ({self.failed_checks} in a row): {err}")
            if self.failed_checks >= TEMP_FAILS:
                raise                                             # can't tell if it's overheating: don't keep dancing
            self.next_check(*TEMP_RETRY)
            return False
        self.failed_checks = 0
        self.next_check(TEMP_EVERY, TEMP_LATEST)
        log(f"   temperatures {temps} C")
        if why:
            log(f"   {why}: resting")
        return bool(why)

    def wait_until_cool(self):
        """Stay relaxed, checking every 30 s, until both motors are under COOL_C with no alarm."""
        self.relax()
        while True:
            try:
                temps, why = self.motors.health(resting=True)
                if not why:
                    log(f"   cooled to {temps} C: waking up")
                    return
                log(f"   {why}: resting until under {COOL_C} C with no alarm")
            except IOError as err:
                log(f"   resting to cool down, but can't read the temperature: {err}")
            time.sleep(30)

    # --- the day ---
    def start(self):
        if self.is_night():                                       # e.g. the Pi rebooted at night
            self.relax()
            log(f"started during sleep hours: sleeping until {self.wake_at}")
            while self.is_night():
                time.sleep(30)
        temps, why = self.motors.health()
        if why:
            log(f"{why} at start")
            self.wait_until_cool()
        self.wake_up()
        print(f"KIP is awake. Temperatures {temps} C. "
              f"Hello gesture {len(self.hello['body_positions']) / self.hello['rate']:.1f} s.", flush=True)

    def fall_asleep(self):
        """Settle, bow slowly (~40 deg) into a resting pose, relax; eyes off for the night."""
        log(f"-> SLEEPING until {self.wake_at}")
        self.settle()
        low, _ = self.motors.limits[BOW]
        self.glide({TURN: self.brain.springs[TURN].pos, BOW: max(low + 50, self.brain.upright - 450)}, 4)
        self.close_eyes()
        self.relax()

    def run(self, seconds):
        self.start()
        start = last = next_tick = time.time()
        while time.time() - start < seconds:
            now = time.time()
            if self.is_night():
                self.fall_asleep()
                while self.is_night() and time.time() - start < seconds:
                    time.sleep(min(30, max(1, seconds - (time.time() - start))))
                if time.time() - start >= seconds:
                    break
                log("waking up")
                self.wake_up(straighten_s=4)
                last = next_tick = time.time()
                continue
            self.link.tick(time.monotonic())                      # sends whatever is due to kip1; never waits
            self.brain.start_at = self.conductor.tick(time.monotonic(), now)
            self.brain.tick(now, min(now - last, 0.1) or 1 / RATE)
            last = now
            if self.check_due(now) and self.too_hot():
                self.settle()
                self.wait_until_cool()
                self.wake_up()
                last = next_tick = time.time()
                continue
            next_tick += 1 / RATE
            time.sleep(max(0.0, next_tick - time.time()))


def main():
    ap = argparse.ArgumentParser(description="KIP: dance, notice, turn, hello.")
    ap.add_argument("seconds", nargs="?", type=float, default=float("inf"))
    ap.add_argument("--sleep-at", default=SLEEP_AT, help="HH:MM[:SS] local time to fall asleep")
    ap.add_argument("--wake-at", default=WAKE_AT, help="HH:MM[:SS] local time to wake up")
    args = ap.parse_args()
    stamp_output()
    hello, to_motor = json.loads(HELLO.read_text()), load_model()   # a broken file fails here, before torque is on
    catch_stop_signals()
    try:
        with DxlBus() as bus:
            kip = Kip(Motors(bus), hello, to_motor, args.sleep_at, args.wake_at, Link("kip1.local"))
            try:
                kip.run(args.seconds)
            except KeyboardInterrupt:
                print("Stopping...", flush=True)
            finally:
                with finish_first():                              # a second stop signal can't cut this short
                    kip.shut_down()
    except KeyboardInterrupt:
        pass                                                      # that second signal, or a stop before the start


if __name__ == "__main__":
    main()
