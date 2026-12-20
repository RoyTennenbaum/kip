"""Calibrate pointing: which turn-motor position makes KIP face a person seen at pixel x?

Run in your own terminal, holding the laptop:
    ssh -t kip6@192.168.56.208 'cd ~/robot && .venv/bin/python calibrate_pointing.py'

Stand where the camera sees ALL of you (not cut off at the frame edge). Use the keys to turn
KIP until it faces you, then press Enter to record. Do this at 3-5 spots from the left edge of
the camera's view to the right edge. Press q to finish: two models are fitted and compared,
and the better one is saved to ~/robot/pointing_calibration.json.

Keys:  a / d  turn ~3 deg     A / D  turn ~10 deg     Enter  record     u  undo last     q  finish
"""
import json
import math
import select
import statistics
import sys
import termios
import time
import tty
from collections import deque
from pathlib import Path

import numpy as np
from dynamixel_sdk import PacketHandler, COMM_SUCCESS

from camera import Camera
from dxl_bus import ButterPortHandler, BAUD, PROTOCOL
from person_detector import PersonDetector

TURN = 1                                   # motor 1 turns KIP left-right (identify_joints.py)
ADDR_CW, ADDR_CCW, ADDR_TORQUE, ADDR_GOAL, ADDR_SPEED, ADDR_POSITION = 6, 8, 24, 30, 32, 36
TICKS_PER_DEG = 4096 / 360
FRAME_W = 640
OUT = Path.home() / "robot" / "pointing_calibration.json"

port = ButterPortHandler()
port.openPort()
port.setBaudRate(BAUD)
pkt = PacketHandler(PROTOCOL)


def read(addr, size=2):
    fn = pkt.read2ByteTxRx if size == 2 else pkt.read1ByteTxRx
    for _ in range(5):
        v, r, _ = fn(port, TURN, addr)
        if r == COMM_SUCCESS:
            return v
        time.sleep(0.02)
    raise RuntimeError("turn motor didn't answer")


def write(addr, value, size=2):
    tx = pkt.write2ByteTxOnly if size == 2 else pkt.write1ByteTxOnly
    for _ in range(5):
        tx(port, TURN, addr, value)
        if read(addr, size) == value:
            return
    raise RuntimeError(f"turn motor didn't take {value} at {addr}")


def fit_models(xs, ms):
    """Two candidate models for motor = f(pixel x). Returns {name: (params, rms_degrees, predict)}."""
    xs, ms = np.array(xs, float), np.array(ms, float)
    models = {}
    # Model A, a straight line: motor = a*x + b. Ignores lens geometry.
    a, b = np.polyfit(xs, ms, 1)
    models["line"] = ({"a": a, "b": b}, lambda x, a=a, b=b: a * x + b)
    # Model B, the pinhole camera: a person at pixel x is atan((x - cx)/f) away from the camera's
    # straight-ahead direction, where f is the focal length in pixels. KIP then turns that angle:
    #   motor = m0 + sign * TICKS_PER_DEG * degrees(atan((x - cx) / f)),  cx = frame centre.
    # Unknowns: m0 (motor position facing straight ahead) and f. Search f, solve m0 exactly.
    sign = 1.0 if a > 0 else -1.0
    best = None
    for f in np.arange(150, 2000, 2.0):
        g = sign * TICKS_PER_DEG * np.degrees(np.arctan((xs - FRAME_W / 2) / f))
        m0 = float(np.mean(ms - g))
        err = float(np.sqrt(np.mean((ms - (m0 + g)) ** 2)))
        if best is None or err < best[0]:
            best = (err, f, m0)
    _, f, m0 = best
    models["pinhole"] = ({"m0": m0, "f": f, "sign": sign},
                         lambda x, f=f, m0=m0, s=sign: m0 + s * TICKS_PER_DEG * math.degrees(math.atan((x - FRAME_W / 2) / f)))
    out = {}
    for name, (params, predict) in models.items():
        rms = math.sqrt(statistics.mean((predict(x) - m) ** 2 for x, m in zip(xs, ms))) / TICKS_PER_DEG
        out[name] = (params, rms, predict)
    return out


def key():
    """One key press if available, else None (terminal is in raw mode)."""
    if select.select([sys.stdin], [], [], 0)[0]:
        return sys.stdin.read(1)
    return None


cam, detector = Camera(), PersonDetector()
low, high = read(ADDR_CW), read(ADDR_CCW)
goal = read(ADDR_POSITION)
write(ADDR_SPEED, 60)
write(ADDR_GOAL, goal)
write(ADDR_TORQUE, 1, 1)
recent = deque(maxlen=15)                  # person x over the last ~1 s
points = []                                # (pixel x, motor position)
print(__doc__.split("\n\n")[2])
print("\nKeys:  a/d ~3 deg   A/D ~10 deg   Enter record   u undo   q finish\n")

old = termios.tcgetattr(sys.stdin)
tty.setcbreak(sys.stdin.fileno())
try:
    while True:
        frame, _ = cam.get()
        people = detector.detect(frame)
        recent.append(people[0].center_x if people else None)
        k = key()
        if k in ("a", "d", "A", "D"):
            step = 34 if k in "ad" else 114
            goal = max(low, min(high, goal + (step if k.lower() == "d" else -step)))
            write(ADDR_GOAL, goal)
        elif k in ("\n", "\r"):
            seen = [x for x in recent if x is not None]
            if len(seen) < 5:
                print("\r  not recorded: I can't see you steadily, step fully into view          ")
            else:
                x = statistics.median(seen)
                pos = read(ADDR_POSITION)
                points.append((x, pos))
                print(f"\r  point {len(points)} recorded: you at x={x:.0f} px, motor at {pos}          ")
        elif k == "u" and points:
            print(f"\r  removed point {len(points)}: {points.pop()}                              ")
        elif k == "q":
            break
        who = f"you at x={people[0].center_x:3.0f} (score {people[0].score:.2f})" if people else "nobody seen      "
        print(f"\r  {who} | motor {read(ADDR_POSITION):4d} | points {len(points)}   ", end="", flush=True)
finally:
    termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old)
    write(ADDR_SPEED, 40)
    pkt.write1ByteTxOnly(port, TURN, ADDR_TORQUE, 0)
    cam.close()
    port.release()

print("\n")
if len(points) < 3:
    sys.exit(f"Only {len(points)} points: need at least 3 to compare models. Nothing saved.")

xs, ms = zip(*points)
results = fit_models(xs, ms)
print("Points (pixel x -> motor):", ", ".join(f"{x:.0f}->{m}" for x, m in points))
for name, (params, rms, _) in results.items():
    shown = ", ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in params.items())
    print(f"  {name:8s} error {rms:5.2f} deg (RMS)   {shown}")
best = min(results, key=lambda n: results[n][1])
params, rms, _ = results[best]
if "f" in results["pinhole"][0]:
    f = results["pinhole"][0]["f"]
    print(f"  pinhole focal length {f:.0f} px -> horizontal field of view about "
          f"{2 * math.degrees(math.atan(FRAME_W / 2 / f)):.0f} deg")
OUT.write_text(json.dumps({"model": best, "params": params, "rms_deg": rms, "points": points,
                           "all": {n: {"params": p, "rms_deg": r} for n, (p, r, _) in results.items()},
                           "measured_at": time.strftime("%Y-%m-%d %H:%M")}, indent=2))
print(f"\nBetter model: {best} ({rms:.2f} deg). Saved to {OUT}")
