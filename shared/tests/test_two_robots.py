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
sys.path[:0] = [str(ROOT / "shared"), str(ROOT / "shared" / "tests")]
import fake_motors                               # noqa: E402  first: it replaces serial and lgpio
import duet                                      # noqa: E402
from placement import AWAY, seen_from_kip1             # noqa: E402

VISITS = ((9, 11), (20, 22))                     # when somebody stands in front of kip2, in seconds from the start
SECONDS = 32
VISITOR = 1900                                   # where they stand, as a kip2 turn position: 15 deg to the right
KIP1_HOME, KIP2_HOME = 21, 2076                  # in ticks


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
    """Runs in its own process, like on its own Pi. Its last output line: when it greeted, its turn goals, and
    when the dance began (kip2 only).
    clock: the clock time at `start`. A laptop's clock can jump (WSL: by a second), so both use a steady one."""
    time.time = lambda: clock + time.monotonic() - start
    sys.path[:0] = [str(ROOT / name), str(ROOT / "shared"), str(ROOT / "shared" / "tests")]
    from kip_link import Link
    greeted, yaw, links = [], [], []

    def link(peer):
        links.append(Link("127.0.0.1", port=port, peer_port=peer_port))
        return links[-1]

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
            target, seen = VISITOR, 0.0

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
    began = links[0].dance_start                 # only kip2 announces it
    print(json.dumps([greeted, yaw, began and began - clock]))


def lag(yaw, middle, robot, began, a, b):
    """How many seconds a robot's turn goals are behind its own part between a and b, and how far off (degrees)."""
    part = duet.whole_part(robot)
    turns = [(t, (turn - middle) * 360 / 4096) for t, turn in yaw if a < t < b]
    off = {late: max(abs(turn - duet.target_at(part, t - began - late / 100)[1]) for t, turn in turns)
           for late in range(0, 100, 2)}
    best = min(off, key=off.get)
    return best / 100, off[best], max(turn for _, turn in turns) - min(turn for _, turn in turns)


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
    (greeted1, yaw1, _), (greeted2, yaw2, began) = (json.loads(out.splitlines()[-1]) for out in (out1, out2))
    print("kip2 said hello at", [round(t, 2) for t in greeted2], "s; kip1 bowed at", [round(t, 2) for t in greeted1], "s")
    assert len(greeted1) == len(greeted2) == len(VISITS), out1 + out2
    assert all(abs(a - b) < 0.25 for a, b in zip(greeted1, greeted2)), "both should bow together"
    there = seen_from_kip1((VISITOR - KIP2_HOME) * 360 / 4096)
    for when in greeted1:
        looks = [(turn - KIP1_HOME) * 360 / 4096 for t, turn in yaw1 if when < t < when + 2]
        assert max(abs(look - there) for look in looks) < 3, "kip1 should bow towards the visitor"
    for a, b in ((6, 9.3), (18, 20.3), (29, 32)):            # before, between and after the hellos, once both have joined
        late1, off1, moved1 = lag(yaw1, KIP1_HOME + AWAY["kip1"] * 4096 / 360, "kip1", began, a, b)
        late2, off2, moved2 = lag(yaw2, KIP2_HOME + AWAY["kip2"] * 4096 / 360, "kip2", began, a, b)
        print(f"{a}-{b} s: kip1 / kip2 turned {moved1:.0f} / {moved2:.0f} deg, {late1:.2f} / {late2:.2f} s after the clock, "
              f"at most {off1:.1f} / {off2:.1f} deg off")
        assert max(off1, off2) < 7 and max(moved1, moved2) > 10, "each should dance its own part"
        if b - began < sum(m[2] for m in duet.SETLIST[0][1]["kip1"]):       # still in the first song: the same moves
            assert abs(late1 - late2) <= 0.1, "and both by the same clock"
    print("OK")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        robot(sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5]))
    else:
        main()
