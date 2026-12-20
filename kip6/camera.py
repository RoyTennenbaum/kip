"""KIP's USB webcam, always handing out the NEWEST frame.

Why a thread? A webcam keeps capturing whether or not you read from it, and the driver
queues a few frames. If your loop is slower than the camera (the detector takes ~0.1 s,
the camera delivers a frame every ~0.033 s), reading "the next frame" gives you an old one
that waited in the queue, and the robot reacts to the past. A background thread reads
continuously and keeps only the latest frame, so get() is always as fresh as possible.
"""
import threading
import time

import cv2


class Camera:
    def __init__(self, device=0, width=640, height=480):
        self.cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # compressed = higher fps over USB
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        if not self.cap.isOpened():
            raise RuntimeError(f"can't open camera {device}")
        self.frame, self.stamp, self.count = None, 0.0, 0
        self.lock = threading.Lock()
        self.running = True
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()
        while self.frame is None:                      # wait for the first frame
            time.sleep(0.01)

    def _reader(self):
        while self.running:
            ok, frame = self.cap.read()
            if ok:
                with self.lock:
                    self.frame, self.stamp = frame, time.time()
                    self.count += 1

    def get(self):
        """Newest frame (BGR, as OpenCV stores colours) and the time it was captured."""
        with self.lock:
            return self.frame.copy(), self.stamp

    def close(self):
        self.running = False
        self.thread.join(timeout=1)
        self.cap.release()
