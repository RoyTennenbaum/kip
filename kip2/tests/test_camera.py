"""Run on the laptop:  python3 kip2/tests/test_camera.py   (prints OK).

The real camera.py with a pretend webcam: 30 pictures a second, numbered. Not covered: the real camera driver.
"""
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "kip2"), str(ROOT / "shared"), str(ROOT / "shared" / "tests")]


class FakeCapture:
    def __init__(self, *_):
        self.grabbed = self.decoded = 0
        self.dead = False

    def set(self, *_):
        pass

    def isOpened(self):
        return True

    def grab(self):
        time.sleep(1 / 30)
        self.grabbed += not self.dead
        return not self.dead

    def retrieve(self):
        self.decoded += 1
        return True, self.grabbed

    def release(self):
        self.released = True


sys.modules["cv2"] = types.SimpleNamespace(VideoCapture=FakeCapture, CAP_V4L2=0, CAP_PROP_FOURCC=1,
                                           CAP_PROP_FRAME_WIDTH=2, CAP_PROP_FRAME_HEIGHT=3,
                                           VideoWriter_fourcc=lambda *_: 0)
from fake_motors import run_tests                                 # noqa: E402
from vision.camera import Camera                                  # noqa: E402


def test_fresh_frames_and_only_the_used_ones_are_decoded():
    cam = Camera()
    for _ in range(5):
        time.sleep(0.2)
        before, asked = cam.cap.grabbed, time.time()
        frame, stamp = cam.get()
        assert frame > before and stamp >= asked - 0.005 and time.time() - asked < 0.1
    assert cam.cap.grabbed > 25 and cam.cap.decoded == 6          # the first one + 5
    cam.close()
    assert cam.cap.released and not cam.thread.is_alive()


def test_a_camera_that_stops_doesnt_hang():
    cam = Camera()
    old, stamp = cam.get()
    cam.cap.dead = True
    time.sleep(0.05)
    asked = time.time()
    again, stamp2 = cam.get()
    assert time.time() - asked < 1.2 and again >= old and stamp2 < asked
    cam.close()


if __name__ == "__main__":
    run_tests(globals())
