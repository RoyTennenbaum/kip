"""KIP's USB webcam, always handing out the NEWEST frame.

Why a thread? A webcam keeps capturing whether or not you read from it, and the driver
queues a few frames. If your loop is slower than the camera (the detector takes ~0.1 s,
the camera delivers a frame every ~0.033 s), reading "the next frame" gives you an old one
that waited in the queue, and the robot reacts to the past. A background thread reads
continuously, so the queue stays empty. It only DECODES a picture (JPEG -> pixels) when get() asks
for one: decoding all 30 a second and using 5 kept the Pi needlessly warm.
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
        self.frame, self.stamp = None, 0.0
        self.wanted, self.ready = threading.Event(), threading.Event()
        self.running = True
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()
        while self.frame is None:                      # wait for the first frame
            self.get()

    def _reader(self):
        while self.running:
            if not self.cap.grab():                    # take the next picture off the queue, without decoding it
                time.sleep(0.01)
                continue
            stamp = time.time()
            if self.wanted.is_set():
                ok, frame = self.cap.retrieve()        # decode it
                if ok:
                    self.frame, self.stamp = frame, stamp
                    self.wanted.clear()
                    self.ready.set()

    def get(self):
        """The next frame (BGR, as OpenCV stores colours) and the time it was captured. For one caller at a time.
        If the camera stops delivering, the last frame again after 1 s."""
        self.ready.clear()
        self.wanted.set()
        self.ready.wait(timeout=1)
        return self.frame, self.stamp

    def close(self):
        self.running = False
        self.thread.join(timeout=1)
        self.cap.release()
