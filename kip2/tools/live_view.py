"""Live view of KIP's camera, with the person detector's boxes, in a web browser.

Run on the Pi:  cd ~/robot && .venv/bin/python -m tools.live_view [minutes]   (default 10, then it stops)
Open:           http://192.168.56.208:8080
Stop early:     Ctrl+C or  pkill -f tools.live_view
Don't run it together with kip_brain.py: only one program can use the camera.
Anyone on the same Wi-Fi can open the page while it runs, which is why it stops by itself.
"""
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2

from vision.camera import Camera
from vision.person_detector import PersonDetector, draw

MINUTES = float(sys.argv[1]) if len(sys.argv) > 1 else 10
PORT = 8080
PAGE = b"""<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<title>KIP live view</title><style>body{margin:0;background:#111;color:#ddd;font:14px sans-serif;text-align:center}
img{width:100%;max-width:960px;display:block;margin:0 auto}p{margin:8px}</style></head>
<body><img src="/stream"><p>KIP's camera, with what the person detector sees (score &ge; 0.3 shown; KIP reacts at 0.5).</p></body></html>"""

cam, detector = Camera(), PersonDetector(score_threshold=0.3, threads=3)
latest = {"jpeg": None}
lock = threading.Condition()


def worker():
    t_last, fps = time.time(), 0.0
    while True:
        frame, _ = cam.get()
        people = detector.detect(frame)
        out = draw(frame, people)
        now = time.time()
        fps = 0.9 * fps + 0.1 / max(1e-3, now - t_last)
        t_last = now
        strong = sum(p.score >= 0.5 for p in people)
        cv2.putText(out, f"{fps:4.1f} fps | people >= 0.5: {strong} | boxes shown >= 0.3",
                    (8, 470), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
        ok, jpg = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 75])
        with lock:
            latest["jpeg"] = jpg.tobytes()
            lock.notify_all()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE)
        elif self.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            try:
                while True:
                    with lock:
                        lock.wait(timeout=1)
                        jpg = latest["jpeg"]
                    if jpg:
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
            except (BrokenPipeError, ConnectionResetError):
                pass
        else:
            self.send_error(404)


threading.Thread(target=worker, daemon=True).start()
server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
threading.Timer(MINUTES * 60, server.shutdown).start()
print(f"Live view on http://192.168.56.208:{PORT} for {MINUTES:.0f} minutes", flush=True)
try:
    server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    cam.close()
    print("Live view stopped.", flush=True)
