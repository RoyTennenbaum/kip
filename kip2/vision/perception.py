"""KIP's eyes: camera -> person detector -> where the nearest person is, as a turn-motor position.

The target only changes when the person moves more than HYSTERESIS_DEG, so detector jitter while they stand still
doesn't reach the motor. It's OPEN-LOOP pointing: the camera is fixed, so KIP's own motion doesn't change what it sees.
"""
import json
import math
import multiprocessing as mp
import signal
import time
from pathlib import Path

from motors import TICKS_PER_DEG
from vision.camera import Camera
from vision.person_detector import PersonDetector

FRAME_W = 640
# Searches for people per second. They are what heats the Pi: non-stop on 4 cores it reached 86 C and slowed itself down.
LOOKS_PER_S = 5          # while somebody is in view, or was less than STAY_ALERT_S ago
QUIET_LOOKS_PER_S = 2    # while nobody is: a visitor is noticed at most 0.3 s later
STAY_ALERT_S = 3
DETECTOR_THREADS = 2     # processor cores for the detector: leaves the others free for the 50 Hz motion
HYSTERESIS_DEG = 1.5     # ignore target changes smaller than this (detector jitter)
CALIBRATION = Path(__file__).resolve().parents[1] / "data" / "pointing_calibration.json"


def load_model(path=CALIBRATION):
    """pixel x -> motor position, from the calibration made by calibrate_pointing.py."""
    cal = json.loads(path.read_text())
    p = cal["params"]
    if cal["model"] == "line":
        return lambda x: p["a"] * x + p["b"]
    return lambda x: p["m0"] + p["sign"] * TICKS_PER_DEG * math.degrees(math.atan((x - FRAME_W / 2) / p["f"]))


class Perception:
    """Camera + detector in a SEPARATE PROCESS, sharing a few numbers with the control loop.

    Why a process and not a thread: Python's GIL lets only one thread run Python code at a
    time. As a thread, each ~60 ms detection could hold up the 50 Hz control loop (measured:
    ticks up to 231 ms late, and the motor stopped while waiting). A process has its own
    interpreter and its own core, so the control loop keeps its rhythm.
    """

    def __init__(self, to_motor, start_target, hysteresis_deg=HYSTERESIS_DEG, threads=DETECTOR_THREADS):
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
                started = time.monotonic()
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
                alert = time.time() - self._last_seen.value < STAY_ALERT_S
                pace = 1 / (LOOKS_PER_S if alert else QUIET_LOOKS_PER_S)
                self._stop.wait(max(0.0, pace - (time.monotonic() - started)))                # rest until the next look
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
        if self._proc.pid is None:                                # never started
            return
        self._stop.set()
        self._proc.join(timeout=2)
        if self._proc.is_alive():                                 # stuck, e.g. in the camera driver
            self._proc.kill()                                     # not terminate(): the process ignores SIGTERM
            self._proc.join(timeout=1)
