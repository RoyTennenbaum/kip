"""Run on the laptop:  python3 shared/tests/test_two_robots.py   (about 25 s; prints OK).

The shared hello from end to end: both robots' real programs run at the same time, in real time, and talk through
real network messages. Only the motors, the camera and the visitor are pretend.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VISITS = ((5, 7), (16, 18))                     # when somebody stands in front of kip2, in seconds from the start
SECONDS = 24


def robot(name, start, port, peer_port):
    """Runs in its own process, like on its own Pi. Its last output line: when it greeted."""
    sys.path[:0] = [str(ROOT / name), str(ROOT / "shared"), str(ROOT / "shared" / "tests")]
    import fake_motors                          # first: it replaces serial and lgpio
    from kip_link import Link
    greeted = []

    def link(peer):
        return Link("127.0.0.1", port=port, peer_port=peer_port)

    if name == "kip1":
        import dance
        import kip_idle
        fake_motors.kip1_motors()
        deep, real_write = dance.UPRIGHT - int(dance.HELLO[0][0] * 4096 / 360), fake_motors.FakeSerial.write

        def spy(serial, pkt):
            real_write(serial, pkt)
            if pkt[4] == 0x83 and pkt[13] | pkt[14] << 8 == deep:
                greeted.append(time.monotonic() - start)
        fake_motors.FakeSerial.write = spy
        kip_idle.Link, kip_idle.asleep_now, kip_idle.BOOT_DELAY_S = link, lambda: False, 0
        kip_idle.main()                         # until it gets the stop signal
        greeted = greeted[::2]                  # each bow sends its deep goal twice: down, hold
    else:
        sys.modules["vision.camera"] = types.SimpleNamespace(Camera=None)
        sys.modules["vision.person_detector"] = types.SimpleNamespace(PersonDetector=None)
        import kip_brain
        fake_motors.kip2_motors(2000, 2100)

        class Eyes:
            target, seen = 2300, 0.0

            def __init__(self, to_motor, turn):
                pass

            def start(self):
                pass

            def close(self):
                pass

            @property
            def last_seen(self):
                if any(a < time.monotonic() - start < b for a, b in VISITS):
                    self.seen = time.time()
                return self.seen
        real_enter = kip_brain.Brain.enter

        def enter(brain, state):
            real_enter(brain, state)
            if state == "HELLO":
                greeted.append(time.monotonic() - start)
        kip_brain.Link, kip_brain.Perception, kip_brain.Brain.enter = link, Eyes, enter
        now = time.time()                       # sleep hours that are not now
        sleep_at, wake_at = (time.strftime("%H:%M", time.localtime(now + h * 3600)) for h in (10, 12))
        sys.argv = ["kip_brain.py", str(SECONDS), "--sleep-at", sleep_at, "--wake-at", wake_at]
        kip_brain.main()
    sys.stdout = sys.__stdout__
    print(json.dumps(greeted))


def main():
    socks = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2)]
    for s in socks:
        s.bind(("", 0))
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    start = time.monotonic()
    kip1, kip2 = (subprocess.Popen([sys.executable, "-u", __file__, name, str(start), str(a), str(b)],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                  for name, a, b in (("kip1", *ports), ("kip2", *ports[::-1])))
    try:
        out2 = kip2.communicate(timeout=SECONDS + 15)[0]
        kip1.send_signal(signal.SIGTERM)
        out1 = kip1.communicate(timeout=15)[0]
    finally:
        for p in (kip1, kip2):
            if p.poll() is None:
                p.kill()
    assert kip1.returncode == kip2.returncode == 0, out1 + out2
    greeted1, greeted2 = (json.loads(out.splitlines()[-1]) for out in (out1, out2))
    print("kip2 said hello at", [round(t, 1) for t in greeted2], "s; kip1 bowed at", [round(t, 1) for t in greeted1], "s")
    assert len(greeted1) == len(greeted2) == len(VISITS), out1 + out2
    assert all(abs(a - b) < 2 for a, b in zip(greeted1, greeted2)), "the greetings (4 s long) should mostly overlap"
    print("OK")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        robot(sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
    else:
        main()
