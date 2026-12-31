"""Messages between the robots over the lab Wi-Fi: small JSON dicts in UDP packets.

UDP is "send and hope": a packet can be lost, repeated or late, and nobody tells us. So the messages are made for that:
"alive" and "dance" are sent again every second, and each hello is sent 3 times with one id (the receiver ignores repeats).
"look" (a visitor, over there) is sent 3 times too: looking the same way again changes nothing.

Usage, from a robot's main loop (nothing here ever waits, so it can't stall the motors):
    link = Link("kip1.local")
    link.tick(now)            # every trip around the loop: sends whatever is due
    link.say_hello(now)       # when a visitor arrives
    for msg in link.receive(): ...

There is no password: anything on the lab network can send these. So a message only ever says WHAT happened, never motor
numbers, and each robot decides for itself what to do, inside its own safety limits.
"""
import json
import socket
import threading
import time

PORT = 5005
ALIVE_EVERY_S = 1.0
HELLO_COPIES, HELLO_GAP_S = 3, 0.1      # spread out, so one short Wi-Fi hiccup can't lose all of them
LOOKUP_EVERY_S = 30                     # the other robot's address can change (DHCP)
LOOKUP_RETRY_S = 5
MAX_BYTES = 1024
MAX_PER_CALL = 50                       # a flood of packets can't trap us in receive()

FIELDS = {"alive": (), "hello": ("id",), "look": ("yaw",), "dance": ("start_at",)}    # known message types -> the fields each must have


class Link:
    def __init__(self, peer, port=PORT, peer_port=PORT):
        self.peer, self.peer_port = peer, peer_port
        self.addr = None                # the peer's IP address, once found
        self.next_alive = None          # when the next "alive" is due (None = right away)
        self.pending = []               # [(when due, message)]: copies still to send
        self.dance_start = None         # set this to a clock time to announce a dance, every second
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("", port))
        self.sock.setblocking(False)
        self._closed = threading.Event()
        # Looking up a name can take seconds when the other robot is off, so it happens in the background.
        threading.Thread(target=self._keep_looking_up, daemon=True).start()

    def _keep_looking_up(self):
        while not self._closed.is_set():
            try:
                self.addr = socket.getaddrinfo(self.peer, None, socket.AF_INET, socket.SOCK_DGRAM)[0][4][0]
                wait = LOOKUP_EVERY_S
            except OSError:
                wait = LOOKUP_RETRY_S   # keep the old address, if any
            self._closed.wait(wait)

    def _send(self, msg):
        if self.addr is None:
            return
        try:
            self.sock.sendto(json.dumps(msg).encode(), (self.addr, self.peer_port))
        except OSError:
            pass                        # no Wi-Fi right now: same as a lost packet

    def say_hello(self, now, yaw):
        """Tell the other robot to greet. yaw: as in say_look(), in case all of those got lost. The copies go out from tick()."""
        msg = {"type": "hello", "id": time.time_ns(), "yaw": round(yaw, 1)}       # different every time, even after a restart
        self._repeat(msg, now)

    def say_look(self, now, yaw):
        """Tell the other robot there is a visitor. yaw: in which direction, in degrees from THIS robot's home, + = left."""
        self._repeat({"type": "look", "yaw": round(yaw, 1)}, now)

    def _repeat(self, msg, now):
        self.pending += [(now + k * HELLO_GAP_S, msg) for k in range(HELLO_COPIES)]

    def tick(self, now):
        """Send whatever is due. Called from the main loop on purpose: if that loop hangs, "alive" stops too."""
        if self.next_alive is None or now >= self.next_alive:
            self._send({"type": "alive"})
            if self.dance_start is not None:
                self._send({"type": "dance", "start_at": self.dance_start})
            self.next_alive = now + ALIVE_EVERY_S
        due = [msg for when, msg in self.pending if when <= now]
        self.pending = [(when, msg) for when, msg in self.pending if when > now]
        for msg in due:
            self._send(msg)

    def receive(self):
        """All valid messages that arrived since last time (often none). Anything unexpected is ignored."""
        messages = []
        for _ in range(MAX_PER_CALL):
            try:
                data = self.sock.recv(MAX_BYTES)
            except OSError:             # includes "nothing waiting"
                break
            try:
                msg = json.loads(data)
            except (ValueError, RecursionError):
                continue
            kind = msg.get("type") if isinstance(msg, dict) else None
            if isinstance(kind, str) and kind in FIELDS and all(f in msg for f in FIELDS[kind]):
                messages.append(msg)
        return messages

    def close(self):
        self._closed.set()
        self.sock.close()
