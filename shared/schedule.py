"""The day both robots share: dance all day, sleep at night."""
import time

SLEEP_AT, WAKE_AT = "21:00", "07:00"    # local time, HH:MM or HH:MM:SS (the learner's schedule)


def seconds_of_day(hhmm):
    parts = [int(p) for p in hhmm.split(":")] + [0]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def asleep_now(sleep_at=SLEEP_AT, wake_at=WAKE_AT):
    """Is the local time inside the sleep window? (The window may cross midnight.)"""
    t = time.localtime()
    now = t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec
    s, w = seconds_of_day(sleep_at), seconds_of_day(wake_at)
    return s <= now < w if s < w else (now >= s or now < w)
