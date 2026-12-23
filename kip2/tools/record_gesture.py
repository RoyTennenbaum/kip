"""Teach KIP a gesture by moving it with your hands (kinesthetic teaching).

Run in your own terminal:
    ssh -t kip6@192.168.56.208 'cd ~/robot && .venv/bin/python -m tools.record_gesture hello'

1. Torque is off. Put KIP in the pose it should START the gesture from, facing the person.
2. Press Enter, perform the gesture with your hands, press Enter again to stop.
3. KIP replays it once. Then: s = save, r = replay again, a = record again, q = quit without saving.

Saved to ~/robot/data/gestures/<name>.json:
  turn motor: relative to the start (so the gesture can be aimed at any person),
  body motor: absolute (its posture is part of the gesture).
"""
import json
import select
import sys
import threading
import time
from pathlib import Path

import numpy as np

from dxl_bus import DxlBus
from motors import BOW, TICKS_PER_DEG, TURN, Motors

RATE = 50
SMOOTH = 5                         # moving average over 5 samples (0.1 s): removes hand tremor
STILL_TICKS = 6                    # trim stillness at the start/end (movement under ~0.5 deg)
NAME = sys.argv[1] if len(sys.argv) > 1 else "hello"
OUT = Path(__file__).resolve().parents[1] / "data" / "gestures" / f"{NAME}.json"


def record(motors):
    input("\nPut KIP in its START pose (facing the person). Press Enter to start recording...")
    samples, stop = [], threading.Event()
    threading.Thread(target=lambda: (input(), stop.set()), daemon=True).start()
    print("RECORDING - move KIP through the gesture, then press Enter.")
    next_t = time.time()
    while not stop.is_set():
        p = motors.positions()
        samples.append((p[TURN], p[BOW]))
        print(f"\r  {len(samples) / RATE:4.1f} s   turn {p[TURN]:4d}   body {p[BOW]:4d}   ", end="", flush=True)
        next_t += 1 / RATE
        time.sleep(max(0, next_t - time.time()))
    print()
    return np.array(samples, dtype=float)


def clean(raw):
    """Smooth the hand tremor, then trim the still parts before and after the motion."""
    kernel = np.ones(SMOOTH) / SMOOTH
    smooth = np.column_stack([np.convolve(np.pad(raw[:, k], SMOOTH // 2, mode="edge"), kernel, "valid")
                              for k in range(2)])
    moved = np.abs(smooth - smooth[0]).max(axis=1) > STILL_TICKS
    if not moved.any():
        return None
    first = max(0, np.argmax(moved) - 5)
    last_moving = len(moved) - 1 - np.argmax((np.abs(smooth - smooth[-1]).max(axis=1) > STILL_TICKS)[::-1])
    return smooth[first: min(len(smooth), last_moving + 6)]


def replay(motors, frames):
    """Glide to the start pose, then play the frames at 50 Hz."""
    motors.torque_on(speed=400, accel={TURN: 0, BOW: 0})     # kip_brain plays gestures this way too
    here = motors.positions()
    start = frames[0]
    for k in range(1, 51):                                    # 1 s ease to the start pose
        a = 0.5 - 0.5 * np.cos(np.pi * k / 50)
        motors.send({TURN: here[TURN] + a * (start[0] - here[TURN]), BOW: here[BOW] + a * (start[1] - here[BOW])})
        time.sleep(1 / RATE)
    next_t = time.time()
    for f in frames:
        motors.send({TURN: f[0], BOW: f[1]})
        next_t += 1 / RATE
        time.sleep(max(0, next_t - time.time()))
    time.sleep(0.3)
    motors.torque_off()


def main():
    bus = DxlBus()
    motors = Motors(bus)
    try:
        motors.torque_off()
        frames = None
        while True:
            raw = record(motors)
            frames = clean(raw)
            if frames is None:
                print("No movement recorded. Try again.")
                continue
            span = (frames.max(axis=0) - frames.min(axis=0)) / TICKS_PER_DEG
            print(f"Recorded {len(frames) / RATE:.1f} s of motion (turn moved {span[0]:.0f} deg, body {span[1]:.0f} deg). "
                  f"Replaying - stand clear...")
            time.sleep(1.5)
            replay(motors, frames)
            choice = ""
            while choice not in ("s", "r", "a", "q"):
                choice = input("s = save, r = replay again, a = record again, q = quit: ").strip().lower()[:1]
                if choice == "r":
                    replay(motors, frames)
                    choice = ""
            if choice == "a":
                continue
            if choice == "s":
                OUT.parent.mkdir(exist_ok=True)
                OUT.write_text(json.dumps({
                    "name": NAME, "rate": RATE, "recorded_at": time.strftime("%Y-%m-%d %H:%M"),
                    "turn_offsets": [round(float(f[0] - frames[0][0]), 1) for f in frames],
                    "body_positions": [round(float(f[1]), 1) for f in frames],
                }))
                print(f"Saved {len(frames)} frames to {OUT}")
            break
    finally:
        motors.torque_off()
        bus.close()


if __name__ == "__main__":
    main()
