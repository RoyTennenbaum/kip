"""kip1's rules for messages from kip2. No motors, no network: only decisions, so it can be tested on the laptop.

Messages are small dicts. kip2 sends:
  {"type": "alive"}            once a second: "I'm still here"
  {"type": "hello", "id": 7}   "greet the visitor!" Sent 3 times with the SAME id, because Wi-Fi can lose messages.
                               The next visitor gets a different id.
  {"type": "dance", "start_at": 1798380000.0}   once a second while they dance together: the clock time it started
`now` is always the current time in seconds.
"""

import time

SILENT_S = 10       # after this many seconds without any message, kip2 is gone (it sends "alive" once a second)



def is_clock_time(value):
    """Anything on the lab network can send messages, so check that it's a time from the last days, or very soon."""
    return type(value) in (int, float) and -7 * 86400 < value - time.time() < 60


class Follower:
    def __init__(self):
        self.last_heard = None      # when the last message arrived (None = never)
        self.last_hello_id = None   # id of the last hello we greeted for (None = none yet)
        self.start_at = None        # when the shared dance started, by the clock
        self.last_dance = None      # when kip2 last said so (None = never)

    def on_message(self, msg, now):
        """A message just arrived. Return True if kip1 should greet now, otherwise False."""
        self.last_heard = now                    # what time is it now?
        if msg["type"] == "hello" and msg["id"] != self.last_hello_id:   # a hello we haven't greeted for?
            self.last_hello_id = msg["id"]              # remember this one
            return True
        if msg["type"] == "dance" and is_clock_time(msg["start_at"]):
            self.start_at, self.last_dance = msg["start_at"], now
        return False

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
