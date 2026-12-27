"""Run on the laptop:  python3 shared/tests/test_two_robots.py   (about 30 s; prints OK).

The shared dance and hello from end to end: both robots' real programs run at the same time, in real time, and talk through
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
VISITS = ((9, 11), (20, 22))                     # when somebody stands in front of kip2, in seconds from the start
SECONDS = 31


def watch(serial, at, hello_start, sign, greeted, yaw, start):
    """Note each time the bow goal passes 30 degrees forward of where the hello starts. `at`: where the bow goal
    sits in this robot's packets. `sign`: +1 if forward is higher numbers."""
    real_write, deep = serial.write, [False]

    def write(self, pkt):
        real_write(self, pkt)
        if pkt[4] == 0x83:
            turn = pkt[8] | pkt[9] << 8
            yaw.append((round(time.monotonic() - start, 3), turn - (turn >> 15 << 16)))
            now_deep = sign * ((pkt[at] | pkt[at + 1] << 8) - hello_start) * 360 / 4096 > 30
            if now_deep and not deep[0]:
                greeted.append(time.monotonic() - start)
            deep[0] = now_deep
    serial.write = write


def robot(name, start, port, peer_port, clock):
    """Runs in its own process, like on its own Pi. Its last output line: when it greeted, and its turn goals.
    clock: the clock time at `start`. A laptop's clock can jump (WSL: by a second), so both use a steady one."""
    time.time = lambda: clock + time.monotonic() - start
    sys.path[:0] = [str(ROOT / name), str(ROOT / "shared"), str(ROOT / "shared" / "tests")]
    import fake_motors                          # first: it replaces serial and lgpio
    from kip_link import Link
    greeted, yaw = [], []

    def link(peer):
        return Link("127.0.0.1", port=port, peer_port=peer_port)

    if name == "kip1":
        import dance
        import kip_idle
        fake_motors.kip1_motors()
        watch(fake_motors.FakeSerial, 13, dance.HELLO_START, 1, greeted, yaw, start)
        kip_idle.Link, kip_idle.asleep_now, kip_idle.BOOT_DELAY_S = link, lambda: False, 0
        kip_idle.main()                         # until it gets the stop signal
    else:
        sys.modules["vision.camera"] = types.SimpleNamespace(Camera=None)
        sys.modules["vision.person_detector"] = types.SimpleNamespace(PersonDetector=None)
        import kip_brain
        fake_motors.kip2_motors(2000, 2100)
        hello_start = json.loads(kip_brain.HELLO.read_text())["body_positions"][0]
        watch(fake_motors.FakeSerial, 11, hello_start, -1, greeted, yaw, start)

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
        kip_brain.Link, kip_brain.Perception = link, Eyes
        now = time.time()                       # sleep hours that are not now
        sleep_at, wake_at = (time.strftime("%H:%M", time.localtime(now + h * 3600)) for h in (10, 12))
        sys.argv = ["kip_brain.py", str(SECONDS), "--sleep-at", sleep_at, "--wake-at", wake_at]
        kip_brain.main()
    sys.stdout = sys.__stdout__
    print(json.dumps([greeted, yaw]))


def main():
    socks = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2)]
    for s in socks:
        s.bind(("", 0))
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    start, clock = time.monotonic(), time.time()
    kip1, kip2 = (subprocess.Popen([sys.executable, "-u", __file__, name, str(start), str(a), str(b),
                                    str(clock)],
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
    (greeted1, yaw1), (greeted2, yaw2) = (json.loads(out.splitlines()[-1]) for out in (out1, out2))
    print("kip2 said hello at", [round(t, 2) for t in greeted2], "s; kip1 bowed at", [round(t, 2) for t in greeted1], "s")
    assert len(greeted1) == len(greeted2) == len(VISITS), out1 + out2
    assert all(abs(a - b) < 0.25 for a, b in zip(greeted1, greeted2)), "both should bow together"
    for a, b in ((6, 9.3), (16.5, 20.3), (27.3, 31)):            # before, between and after the hellos, once both have joined
        apart = [turn - min(yaw2, key=lambda y: abs(y[0] - t))[1] for t, turn in yaw1 if a < t < b]
        spread = (max(apart) - min(apart)) * 360 / 4096            # each has its own middle, so only changes count
        moved = max(turn for t, turn in yaw1 if a < t < b) - min(turn for t, turn in yaw1 if a < t < b)
        print(f"{a}-{b} s: kip1 turned {moved * 360 / 4096:.0f} deg, the robots differed by at most {spread:.1f} deg")
        assert spread < 4 < moved * 360 / 4096, "both should make the same moves at the same time"
    print("OK")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        robot(sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5]))
    else:
        main()
