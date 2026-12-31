"""Run on the laptop:  python3 shared/tests/test_kip_link.py   (two links talking inside this computer; prints OK)."""
import socket
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "shared"), str(ROOT / "kip1")]

from follower import Follower
from kip_link import MAX_PER_CALL, Link


def pair():
    """(kip2's link, kip1's link), each knowing the other's port."""
    kip2, kip1 = Link("127.0.0.1", port=0), Link("127.0.0.1", port=0)
    kip2.peer_port, kip1.peer_port = kip1.sock.getsockname()[1], kip2.sock.getsockname()[1]
    end = time.monotonic() + 2
    while (kip1.addr is None or kip2.addr is None) and time.monotonic() < end:
        time.sleep(0.01)
    return kip2, kip1


def arrived(link):
    time.sleep(0.05)
    return link.receive()


def test_alive_once_a_second():
    kip2, kip1 = pair()
    for k in range(60):                 # 3 pretend seconds, 20 times a second
        kip2.tick(100 + k / 20)
    assert arrived(kip1) == [{"type": "alive"}] * 3
    assert kip1.receive() == []


def test_hello_three_copies_one_greeting():
    kip2, kip1 = pair()
    f, greetings, hellos = Follower(), 0, []
    for visitor in range(2):
        start = 100 + visitor * 5
        kip2.say_hello(start, 5)
        for k in range(20):
            kip2.tick(start + k / 20)
        for m in arrived(kip1):
            greetings += f.on_message(m, start + 1)
            hellos += [m["id"]] if m["type"] == "hello" else []
    assert len(hellos) == 6 and len(set(hellos)) == 2, hellos
    assert greetings == 2, greetings


def test_look_and_hello_dont_push_each_other_out():
    kip2, kip1 = pair()
    kip2.say_look(100, 12.34)
    kip2.say_hello(100.05, 12)
    for k in range(20):
        kip2.tick(100 + k / 20)
    got = [m for m in arrived(kip1) if m["type"] != "alive"]
    assert [m["type"] for m in got].count("look") == 3 == [m["type"] for m in got].count("hello") and got[0]["yaw"] == 12.3


def test_junk_is_ignored():
    kip2, kip1 = pair()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for junk in (b"", b"hi", b"\xff\xfe", b"[1]", b"5", b"null", b"{}", b'{"type": ["hello"]}', b'{"type": "hello"}',
                 b'{"type": "dance"}', b"[" * 1000, b"x" * 5000):
        s.sendto(junk, ("127.0.0.1", kip2.peer_port))
    s.sendto(b'{"type": "hello", "id": 1}', ("127.0.0.1", kip2.peer_port))
    assert arrived(kip1) == [{"type": "hello", "id": 1}]


def test_a_flood_doesnt_trap_receive():
    kip2, kip1 = pair()
    for _ in range(MAX_PER_CALL + 10):
        kip2._send({"type": "alive"})
    assert len(arrived(kip1)) == MAX_PER_CALL


def test_unknown_robot_doesnt_wait_or_crash():
    start = time.monotonic()
    link = Link("no-such-robot.invalid", port=0)
    link.say_hello(100, 0)
    link.tick(100)
    assert link.receive() == []
    assert time.monotonic() - start < 0.5
    link.close()


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print("ok  ", name)
print("OK")
