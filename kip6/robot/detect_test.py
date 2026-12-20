"""Run the person detector on KIP's camera for a while and report how it does.

Run on the Pi:  ~/robot/.venv/bin/python ~/robot/detect_test.py [seconds]
Prints once a second: camera fps, detector fps, time per detection, people seen.
Saves annotated pictures to ~/robot/snapshots/: the first frame, and the frame with
the most confident person.
"""
import statistics
import sys
import time
from pathlib import Path

import cv2

from camera import Camera
from person_detector import PersonDetector, draw

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 20
OUT = Path.home() / "robot" / "snapshots"
OUT.mkdir(exist_ok=True)

cam = Camera()
detector = PersonDetector()
times, best = [], (0.0, None, None)
start = last_report = time.time()
cam_count0, frames = cam.count, 0

try:
    while time.time() - start < SECONDS:
        frame, stamp = cam.get()
        t0 = time.perf_counter()
        people = detector.detect(frame)
        times.append((time.perf_counter() - t0) * 1000)
        frames += 1
        if frames == 1:
            cv2.imwrite(str(OUT / "first.jpg"), draw(frame, people))
        if people and people[0].score > best[0]:
            best = (people[0].score, frame, people)
        if time.time() - last_report >= 1:
            dt = time.time() - last_report
            seen = ", ".join(f"{p.score:.2f}@x{p.center_x:.0f}" for p in people) or "nobody"
            print(f"camera {(cam.count - cam_count0) / dt:4.1f} fps | detector {frames / dt:4.1f} fps | "
                  f"{statistics.mean(times[-frames:]):5.0f} ms/frame | age {1000 * (time.time() - stamp):4.0f} ms "
                  f"| {seen}", flush=True)
            last_report, cam_count0, frames = time.time(), cam.count, 0
finally:
    cam.close()

print(f"\nDetection time: median {statistics.median(times):.0f} ms, "
      f"slowest {max(times):.0f} ms over {len(times)} frames")
if best[1] is not None:
    cv2.imwrite(str(OUT / "best.jpg"), draw(best[1], best[2]))
    print(f"Most confident person: {best[0]:.2f} (saved snapshots/best.jpg)")
else:
    print("No person seen above the threshold.")
