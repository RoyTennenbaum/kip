"""kip1's rules for messages from kip2. No motors, no network: only decisions, so it can be tested on the laptop.

Messages are small dicts. kip2 sends:
  {"type": "alive"}            once a second: "I'm still here"
  {"type": "hello", "id": 7}   "greet the visitor!" Sent 3 times with the SAME id, because Wi-Fi can lose messages.
                               The next visitor gets a different id.
`now` is always the current time in seconds.
"""

SILENT_S = 10       # after this many seconds without any message, kip2 is gone (it sends "alive" once a second)


class Follower:
    def __init__(self):
        self.last_heard = None      # when the last message arrived (None = never)
        self.last_hello_id = None   # id of the last hello we greeted for (None = none yet)

    def on_message(self, msg, now):
        """A message just arrived. Return True if kip1 should greet now, otherwise False."""
        self.last_heard = now                    # what time is it now?
        if msg["type"] == "hello" and msg["id"] != self.last_hello_id:   # a hello we haven't greeted for?
            self.last_hello_id = msg["id"]              # remember this one
            return True
        return False

    def kip2_is_here(self, now):
        """True if we heard from kip2 recently. False if it has been silent too long, or we never heard from it."""
        if self.last_heard is None:
            return False
        return now - self.last_heard < SILENT_S
