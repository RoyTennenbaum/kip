"""kip1's rules for messages from kip2. No motors, no network: only decisions, so it can be tested on the laptop.

Messages are small dicts. kip2 sends:
  {"type": "alive"}            once a second: "I'm still here"
  {"type": "hello", "id": 7}   "greet the visitor!" Sent 3 times with the SAME id, because Wi-Fi can lose messages.
                               The next visitor gets a different id. It may also have a "yaw", like "look".
  {"type": "dance", "start_at": 1798380000.0}   once a second while they dance together: the clock time it started
  {"type": "look", "yaw": 20.0}  "a visitor, over there!" As kip2 turns to them, just before the hello. Degrees from kip2's
                               home, + = left. Sent 3 times.
`now` is always the current time in seconds.
"""

import time

from placement import seen_from_kip1

LOOK_S = 3.5        # look at the visitor for this long, unless the hello comes first (kip2 needs at most 3 s to turn)
SILENT_S = 10       # after this many seconds without any message, kip2 is gone (it sends "alive" once a second)



def is_clock_time(value):
    """Anything on the lab network can send messages, so check that it's a time from the last days, or very soon."""
    return type(value) in (int, float) and -7 * 86400 < value - time.time() < 60


def is_direction(value):
    return type(value) in (int, float) and -180 <= value <= 180         # false for nan too


class Follower:
    def __init__(self):
        self.last_heard = None      # when the last message arrived (None = never)
        self.last_hello_id = None   # id of the last hello we greeted for (None = none yet)
        self.start_at = None        # when the shared dance started, by the clock
        self.look, self.looked_at = None, None      # where the visitor is, seen from kip1, and when kip2 said so
        self.last_dance = None      # when kip2 last said so (None = never)

    def on_message(self, msg, now):
        """A message just arrived. Return True if kip1 should greet now, otherwise False."""
        self.last_heard = now                    # what time is it now?
        if msg["type"] == "hello" and msg["id"] != self.last_hello_id:   # a hello we haven't greeted for?
            self.last_hello_id = msg["id"]              # remember this one
            yaw = msg.get("yaw")                        # the "look" may have been lost, and a hello is always to the front
            if is_direction(yaw):
                self.look = seen_from_kip1(yaw)
            elif self.look_yaw(now) is None:
                self.look = seen_from_kip1(0)
            self.looked_at = now
            return True
        if msg["type"] == "dance" and is_clock_time(msg["start_at"]):
            self.start_at, self.last_dance = msg["start_at"], now
        if msg["type"] == "look" and is_direction(msg["yaw"]):
            self.look, self.looked_at = seen_from_kip1(msg["yaw"]), now
        return False

    def look_yaw(self, now):
        """Where to look for a visitor who is just arriving (degrees from kip1's home, + = left), or None."""
        return self.look if self.looked_at is not None and now - self.looked_at < LOOK_S else None

    def dance_start(self, now):
        """When the shared dance started (clock time), or None = dance alone: kip2 stopped saying so."""
        if self.last_dance is None or now - self.last_dance >= SILENT_S:
            return None
        return self.start_at

    def kip2_is_here(self, now):
        """True if we heard from kip2 recently. False if it has been silent too long, or we never heard from it."""
        if self.last_heard is None:
            return False
        return now - self.last_heard < SILENT_S
