"""KIP turns to face the nearest person the camera sees, smoothly.

Run on the Pi:  ~/robot/.venv/bin/python ~/robot/follow_person.py [seconds] [--log NAME]
Stop: Ctrl+C or  pkill -f follow_person.py  (KIP stops where it is and relaxes).

Two loops, deliberately separate:

  PERCEPTION process (~15 Hz, jumpy, 3 CPU cores):  camera -> detector -> calibration -> TARGET
      The target only changes when the person moves more than HYSTERESIS_DEG, so detector
      jitter while you stand still doesn't reach the motor.

  CONTROL loop (50 Hz, smooth, its own core):  a critically damped "spring" pulls KIP's head
      toward TARGET, with limits on speed and acceleration, and streams a small goal step every
      20 ms. Motion never waits for a detection, so it doesn't stop-and-go between detections.
      It only SENDS to the motor; reading back (for logs) is rare, because a lost reply stalls
      the loop for ~50 ms.

Version 1 sent the motor a new goal only when a detection moved the target past a dead zone:
the motor jumped ~2 deg, stopped, and waited (stopped 35-45% of the time while the person
walked). See lesson 15.
It's OPEN-LOOP pointing: the camera is fixed, so KIP's own motion doesn't change what it sees.
"""
import argparse
import json
import math
import multiprocessing as mp
import signal
import time
from pathlib import Path

from dynamixel_sdk import PacketHandler, COMM_SUCCESS

from camera import Camera
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL
from person_detector import PersonDetector

TURN = 1
ADDR_CW, ADDR_CCW, ADDR_TORQUE, ADDR_GOAL, ADDR_SPEED, ADDR_POSITION = 6, 8, 24, 30, 32, 36
ADDR_GOAL_ACCEL = 73
TICKS_PER_DEG = 4096 / 360
FRAME_W = 640

CONTROL_HZ = 50
OMEGA = 8.0              # spring stiffness (rad/s): higher = snappier, lower = lazier
MAX_SPEED_DEG = 90.0     # software speed limit, deg/s
MAX_ACCEL_DEG = 300.0    # software acceleration limit, deg/s^2 (keeps KIP from rocking)
HYSTERESIS_DEG = 1.5     # ignore target changes smaller than this (detector jitter)
MOTOR_SPEED_CAP = 400    # the motor's own speed cap (~46 rpm): only a safety net now


def load_model(path=Path.home() / "robot" / "pointing_calibration.json"):
    """pixel x -> motor position, from the calibration you recorded."""
    cal = json.loads(path.read_text())
    p = cal["params"]
    if cal["model"] == "line":
        return lambda x: p["a"] * x + p["b"]
    return lambda x: p["m0"] + p["sign"] * TICKS_PER_DEG * math.degrees(math.atan((x - FRAME_W / 2) / p["f"]))


class TurnMotor:
    def __init__(self):
        self.port = ButterPortHandler()
        self.port.openPort()
        self.port.setBaudRate(BAUD)
        self.pkt = PacketHandler(PROTOCOL)
        self.low, self.high = self.read(ADDR_CW), self.read(ADDR_CCW)
        self.original_accel = self.read(ADDR_GOAL_ACCEL, 1)

    def read(self, addr, size=2):
        fn = self.pkt.read2ByteTxRx if size == 2 else self.pkt.read1ByteTxRx
        for _ in range(5):
            v, r, _ = fn(self.port, TURN, addr)
            if r == COMM_SUCCESS:
                return v
            time.sleep(0.005)
        raise RuntimeError("turn motor didn't answer")

    def write(self, addr, value, size=2):
        tx = self.pkt.write2ByteTxOnly if size == 2 else self.pkt.write1ByteTxOnly
        for _ in range(5):
            tx(self.port, TURN, addr, value)
            try:
                if self.read(addr, size) == value:
                    return
            except RuntimeError:
                pass
        raise RuntimeError(f"turn motor didn't take {value} at {addr}")

    def start(self):
        self.write(ADDR_SPEED, MOTOR_SPEED_CAP)
        self.write(ADDR_GOAL_ACCEL, 0, 1)            # no motor-side ramp: our spring shapes the motion
        here = self.read(ADDR_POSITION)
        self.write(ADDR_GOAL, here)
        self.write(ADDR_TORQUE, 1, 1)
        return here

    def go(self, position):
        """Stream a goal (no read-back: one is sent every 20 ms, a lost one doesn't matter)."""
        position = int(round(max(self.low, min(self.high, position))))
        self.pkt.write2ByteTxOnly(self.port, TURN, ADDR_GOAL, position)
        return position

    def stop(self):
        for addr, value, size in ((ADDR_TORQUE, 0, 1), (ADDR_GOAL_ACCEL, self.original_accel, 1)):
            try:
                self.write(addr, value, size)
            except RuntimeError as err:
                print(f"WARNING: {err} - check the turn motor by hand", flush=True)
        self.port.release()


class Spring:
    """Critically damped spring with speed and acceleration limits (all in motor ticks).

    Each tick: accel = omega^2 * (target - pos) - 2 * omega * vel   (pull toward target, with
    exactly enough damping to arrive without overshooting), then clamp accel and speed.
    """

    def __init__(self, pos, omega=OMEGA, max_speed=MAX_SPEED_DEG, max_accel=MAX_ACCEL_DEG):
        self.pos, self.vel = float(pos), 0.0
        self.omega = omega
        self.max_v = max_speed * TICKS_PER_DEG
        self.max_a = max_accel * TICKS_PER_DEG

    def step(self, target, dt):
        accel = self.omega ** 2 * (target - self.pos) - 2 * self.omega * self.vel
        accel = max(-self.max_a, min(self.max_a, accel))
        self.vel = max(-self.max_v, min(self.max_v, self.vel + accel * dt))
        self.pos += self.vel * dt
        return self.pos


class Perception:
    """Camera + detector in a SEPARATE PROCESS, sharing a few numbers with the control loop.

    Why a process and not a thread: Python's GIL lets only one thread run Python code at a
    time. As a thread, each ~60 ms detection could hold up the 50 Hz control loop (measured:
    ticks up to 231 ms late, and the motor stopped while waiting). A process has its own
    interpreter and its own core, so the control loop keeps its rhythm.
    """

    def __init__(self, to_motor, start_target, hysteresis_deg=HYSTERESIS_DEG, threads=4):
        self.threads = threads
        self._target = mp.Value("d", float(start_target), lock=False)
        self._x = mp.Value("d", -1.0, lock=False)                 # -1 = nobody in view
        self._last_seen = mp.Value("d", 0.0, lock=False)
        self._age = mp.Value("d", 0.0, lock=False)
        self._stop = mp.Event()
        self._proc = mp.Process(target=self._run, args=(to_motor, hysteresis_deg * TICKS_PER_DEG), daemon=True)

    def start(self):
        self._proc.start()

    def _run(self, to_motor, hysteresis):                         # runs in the child process
        signal.signal(signal.SIGINT, signal.SIG_IGN)              # the parent handles stopping
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        cam, detector = Camera(), PersonDetector(threads=self.threads)
        try:
            while not self._stop.is_set():
                frame, stamp = cam.get()
                people = detector.detect(frame)
                self._age.value = time.time() - stamp
                if people:
                    self._x.value = people[0].center_x            # nearest = biggest box
                    wanted = to_motor(people[0].center_x)
                    if abs(wanted - self._target.value) > hysteresis:
                        self._target.value = wanted
                    self._last_seen.value = time.time()
                else:
                    self._x.value = -1.0
        finally:
            cam.close()

    @property
    def target(self):
        return self._target.value

    @property
    def x(self):
        return None if self._x.value < 0 else self._x.value

    @property
    def last_seen(self):
        return self._last_seen.value

    @property
    def frame_age(self):
        return self._age.value

    def close(self):
        self._stop.set()
        self._proc.join(timeout=2)
        if self._proc.is_alive():
            self._proc.terminate()


def stop_on_sigterm(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="KIP turns to face the nearest person, smoothly.")
    ap.add_argument("seconds", nargs="?", type=float, default=float("inf"))
    ap.add_argument("--omega", type=float, default=OMEGA, help="spring stiffness, rad/s")
    ap.add_argument("--max-speed", type=float, default=MAX_SPEED_DEG, help="deg/s")
    ap.add_argument("--max-accel", type=float, default=MAX_ACCEL_DEG, help="deg/s^2")
    ap.add_argument("--hysteresis", type=float, default=HYSTERESIS_DEG, help="deg")
    ap.add_argument("--log", help="write every control tick to ~/robot/logs/<name>.csv")
    ap.add_argument("--detector-threads", type=int, default=3,
                    help="CPU cores the detector may use (3 leaves one core for the control loop)")
    ap.add_argument("--read-every", type=int, default=0,
                    help="when logging, read the motor position every N ticks (0 = never). Reading every "
                         "tick made ~9%% of ticks late: a lost reply costs ~50 ms (lesson 15)")
    args = ap.parse_args()
    signal.signal(signal.SIGTERM, stop_on_sigterm)
    signal.signal(signal.SIGINT, signal.default_int_handler)

    motor = TurnMotor()
    here = motor.start()
    spring = Spring(here, args.omega, args.max_speed, args.max_accel)
    eyes = Perception(load_model(), here, args.hysteresis, args.detector_threads)
    eyes.start()
    log = None
    if args.log:
        (Path.home() / "robot" / "logs").mkdir(exist_ok=True)
        log = open(Path.home() / "robot" / "logs" / f"{args.log}.csv", "w")
        log.write("t,frame_age,x,target,commanded,present,ms_go,ms_read\n")
    print(f"omega {args.omega}, max speed {args.max_speed} deg/s, max accel {args.max_accel} deg/s^2, "
          f"hysteresis {args.hysteresis} deg", flush=True)

    dt = 1.0 / CONTROL_HZ
    start = last_print = next_tick = last_tick = time.time()
    try:
        while time.time() - start < args.seconds:
            now = time.time()
            elapsed = min(now - last_tick, 0.1)       # real time since last tick, so a late tick doesn't lag
            last_tick = now
            t0 = time.perf_counter()
            commanded = motor.go(spring.step(eyes.target, elapsed if elapsed > 0 else dt))
            ms_go = 1000 * (time.perf_counter() - t0)
            if log:
                t0, present = time.perf_counter(), ""
                tick_no = getattr(motor, "tick_no", 0) + 1
                motor.tick_no = tick_no
                if args.read_every and tick_no % args.read_every == 0:
                    try:
                        present = motor.read(ADDR_POSITION)
                    except RuntimeError:
                        pass
                ms_read = 1000 * (time.perf_counter() - t0)
                x = f"{eyes.x:.0f}" if eyes.x is not None else ""
                tgt = f"{eyes.target:.0f}" if eyes.x is not None else ""
                log.write(f"{now - start:.3f},{eyes.frame_age:.3f},{x},{tgt},{commanded},{present},"
                          f"{ms_go:.1f},{ms_read:.1f}\n")
            if time.time() - last_print >= 0.5:
                seen = f"person x={eyes.x:3.0f}" if eyes.x is not None else "nobody     "
                print(f"{time.time() - start:5.1f}s  {seen} | target {eyes.target:4.0f} | head {spring.pos:4.0f} "
                      f"| speed {spring.vel / TICKS_PER_DEG:5.1f} deg/s", flush=True)
                last_print = time.time()
            next_tick += dt                                       # fixed 50 Hz rhythm
            time.sleep(max(0.0, next_tick - time.time()))
    except KeyboardInterrupt:
        print("Stopping...", flush=True)
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        eyes.close()
        motor.stop()
        if log:
            log.close()
