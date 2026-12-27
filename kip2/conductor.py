"""kip2 leads: it decides when the robots dance together, and tells kip1 when the dance starts.

The rule (the user's choice, 2026-12-27): always together, whenever kip1 is there. kip1 sends "alive" every second
while it dances. If it goes silent (resting, asleep, no Wi-Fi), kip2 dances its own dance again.
"""
LEAD_S = 2.0        # announce the start this long ahead, so the message is there in time
SILENT_S = 10       # after this long without "alive", kip1 is gone


class Conductor:
    def __init__(self, link):
        self.link = link
        self.heard = None           # when kip1's last message came (monotonic clock)
        self.start_at = None        # when the dance started, or will (clock time). None = dancing alone

    def tick(self, now, clock_time):
        """Call on every trip around the loop. Returns start_at."""
        if self.link.receive():
            self.heard = now
        here = self.heard is not None and now - self.heard < SILENT_S
        if here and self.start_at is None:
            self.start_at = clock_time + LEAD_S
            print("kip1 is here: dancing together", flush=True)
        elif not here and self.start_at is not None:
            self.start_at = None
            print("kip1 went silent: dancing alone", flush=True)
        self.link.dance_start = self.start_at       # the link repeats it every second, so a lost message doesn't matter
        return self.start_at
