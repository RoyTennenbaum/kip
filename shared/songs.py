"""What the robots dance together, as pure data. duet.py plays it; no motors and no network here.

Two personalities:
  kip2  curious and lively: short sharp moves, quick glances to the sides, always first
  kip1  calm: big slow moves, and it answers a little late

A move is (turn_deg, bow_deg, seconds): where to be at the END of the move, and how long it takes.
  turn_deg  yaw from the middle of the dance, + = left. The middle is not home but turned towards the partner (AWAY):
            facing the front is only for greeting somebody, so no song may go there
  bow_deg   + = dip, - = rise, from the dance pose
A song is built from lines, song(line, line, ...). A line says what each robot does at the same time: {"kip1": [moves],
"kip2": [moves]}. Whoever finishes a line first (or isn't in it) stands still until the other is done. So every line
starts together, and the two parts always last equally long.
"""
from placement import AWAY, TO_PARTNER

ROBOTS = ("kip1", "kip2")
STILL = (0, 0)


def seconds(moves):
    return sum(move[2] for move in moves)


def song(*lines):
    """Lines -> {"kip1": moves, "kip2": moves}, equally long."""
    parts = {robot: [] for robot in ROBOTS}
    for line in lines:
        longest = max(seconds(moves) for moves in line.values())
        for robot, part in parts.items():
            moves = line.get(robot, [])
            part += moves
            rest = longest - seconds(moves)
            if rest > 1e-6:
                turn, bow = part[-1][:2] if part else STILL
                part.append((turn, bow, rest))
    return parts


def both(moves):
    """A line in which both do the same."""
    return {robot: moves for robot in ROBOTS}


def hold(moves, wait):
    """The same moves, begun `wait` seconds late. Only for a line that begins in the middle."""
    return [(*STILL, wait), *moves]


# --- shared dances: the same moves for both ---
# Every phrase ends in a stall. They stop dead together and go on together, which only works if both really keep time.
STOP_AND_GO = song(
    both([(-30, 0, 1.0), (30, 0, 1.6), (-30, 0, 1.6), (-30, 0, 1.2)]),                        # sway... stall
    both([(0, 6, 0.8), (30, 0, 0.8), (30, 0, 1.2)]),                                         # swing through... stall
    both([(15, 8, 0.6), (0, 0, 0.6), (-15, 8, 0.6), (-30, 0, 0.6), (-30, 0, 1.6)]),            # walk across... long stall
    both([(30, -8, 1.2), (30, -8, 0.8), (0, 10, 1.2), (0, 10, 1.0), (0, -10, 1.4), (0, 0, 1.0)]),   # sweep, dip, rise tall
)

# One dance, but kip1 is always ECHO_S behind kip2, like an echo.
ECHO_S = 1.3
_CALL = [(-35, 0, 1.0), (-35, 8, 0.6), (-35, 0, 0.6), (35, 0, 1.5), (35, 8, 0.6), (35, 0, 0.6),          # look, nod, each side
         (15, -8, 0.8), (-15, -8, 0.8), (15, 0, 0.8), (-15, 0, 0.8), (0, 12, 1.2), (0, 0, 1.2)]          # sway up, deep dip
ECHO = song({"kip2": _CALL, "kip1": hold(_CALL, ECHO_S)})

# --- duets: a part of its own for each ---
# kip2 snaps to a place and freezes there. kip1 is never in a hurry, and starts LATE_S after everybody else would.
LATE_S = 1.5
_GLANCES = [(30, 0, 0.25), (30, 0, 0.65), (-30, 0, 0.45), (-30, 0, 0.65), (0, -5, 0.3), (0, -5, 0.4),
            (0, 0, 0.25)]                                                                # left! right! up
_TICKS = [(-12, 0, 0.12), (-12, 0, 0.3), (-24, 0, 0.12), (-24, 0, 0.3), (-36, 0, 0.12), (-36, 0, 0.5),   # tick, tick, tick...
          (0, 0, 0.3), (0, 0, 0.3)]                                                                      # and back
_WIGGLE = [(-10, 0, 0.15), (10, 0, 0.2), (-10, 0, 0.2), (10, 0, 0.2), (0, 0, 0.15), (0, 0, 0.3)]

# kip2 looks everywhere at once, while kip1 makes one big slow swing underneath.
CURIOUS_AND_CALM = song(
    {"kip2": _GLANCES + _TICKS, "kip1": hold([(-40, 5, 4.0)], LATE_S)},
    {"kip2": _GLANCES + _WIGGLE + _GLANCES, "kip1": [(-40, 5, 0.5), (40, -5, 6.0)]},
    {"kip2": [(40, 5, 0.4), (40, 5, 0.6), (40, -5, 0.6), (-40, -5, 0.6), (-40, -5, 0.7), (0, 0, 0.35)] + _WIGGLE,
     "kip1": [(0, 12, 4.5)]},
    {"kip2": [(0, -10, 0.6), (0, -10, 1.6), (0, 0, 0.6)], "kip1": [(0, 12, LATE_S), (0, -10, 2.5), (0, 0, 2.0)]},
)

# kip2 calls, kip1 takes its time and answers with the same idea, bigger and slower. kip2 can't wait for the end.
CALL_AND_ANSWER = song(
    {"kip2": [(30, 0, 0.25), (30, 0, 0.3), (-30, 0, 0.45), (-30, 0, 0.3), (0, 0, 0.25)]},
    {"kip1": hold([(40, 0, 2.2), (-40, 0, 4.0), (0, 0, 2.2)], LATE_S), "kip2": [(0, 0, 6.5), *_WIGGLE]},
    {"kip2": [(0, 8, 0.4), (0, 0, 0.4), (0, 8, 0.4), (0, 0, 0.4)]},
    {"kip1": hold([(0, 14, 2.2), (0, 0, 2.2)], LATE_S), "kip2": [(0, 0, 3.0), *_GLANCES[:4], (0, 0, 0.3)]},
    both([(0, 10, 1.4), (0, 10, 0.6), (0, 0, 1.4)]),                                 # and bow out together
)


# --- conversations: they turn to each other and take turns, without a sound ---
# In a conversation turn_deg is counted from the partner, not from the middle of the dance: (0, 0, 1) = look straight at the other one.
def to_partner(robot, moves):
    return [(TO_PARTNER[robot] - AWAY[robot] + turn, bow, duration) for turn, bow, duration in moves]


def says(robot, moves, listener=()):
    """A line in which `robot` talks and the other one listens: it looks at the speaker, and may nod along."""
    other = ROBOTS[1 - ROBOTS.index(robot)]
    return {robot: to_partner(robot, moves), other: to_partner(other, listener)}


_YES = [(0, 7, 0.35), (0, 0, 0.35), (0, 7, 0.35), (0, 0, 0.35)]                       # kip2: quick nods
_SLOW_YES = [(0, 14, 1.8), (0, 0, 2.0)]                                             # kip1: one big nod
_SLOW_NO = [(10, 0, 1.2), (-10, 0, 2.2), (10, 0, 2.2), (0, 0, 1.2)]
_CHATTER = [(-10, 0, 0.15), (-10, 0, 0.2), (8, 0, 0.15), (8, 0, 0.25), (-6, 0, 0.15), (10, 0, 0.15), (10, 0, 0.3), (0, 0, 0.15)]
_LAUGH = [(-8, 0, 0.15), (8, 0, 0.15)] * 3 + [(0, 0, 0.15), (0, 0, 0.3)]
_BOW_TO_EACH_OTHER = {robot: to_partner(robot, [(0, 0, 1.0), (0, 10, 1.2), (0, 10, 0.4), (0, 0, 1.2)]) + [(*STILL, 1.2)]
                      for robot in ROBOTS}
_FURTHER_AWAY = 1 if AWAY["kip2"] > 0 else -1                                       # kip2: + or - turns its back to the front

# kip2 has a wild idea. kip1 thinks about it, says no, and is talked into it.
WILD_IDEA = song(
    {"kip2": to_partner("kip2", [(0, 0, 0.7), (0, 0, 0.3), *_YES]),                 # "hey!"
     "kip1": hold(to_partner("kip1", [(0, 0, 3.2)]), LATE_S)},
    says("kip2", _CHATTER + _CHATTER),
    says("kip2", [(0, -10, 0.6), (0, -10, 0.8)]),                                   # "...well?" stretches up
    says("kip1", [(0, 0, LATE_S), *_SLOW_NO]),                                      # thinks. No.
    says("kip2", [(0, 10, 1.0), (0, 10, 0.6), (0, 0, 0.6), *_CHATTER, *_YES]),      # sinks... tries again
    says("kip1", [(0, 0, LATE_S), *_SLOW_YES], listener=[(0, 0, 4.2), *_LAUGH]),    # oh, all right. Joy!
    _BOW_TO_EACH_OTHER,
)

# kip1 has a secret. kip2 is looking everywhere else, then can't keep still, and tells it to the wall behind them.
SECRET = song(
    {"kip1": to_partner("kip1", [(0, 0, 3.6)]), "kip2": _GLANCES},
    {"kip1": to_partner("kip1", _SLOW_YES), "kip2": hold(to_partner("kip2", [(0, 0, 0.7)]), 0.5)},      # "me?"
    says("kip1", [(0, 12, 2.0), (-6, 12, 1.6), (6, 12, 2.0), (0, 12, 1.2)], listener=[(0, 0, 0.4), (0, 12, 0.8)]),  # heads low
    says("kip1", [(0, 12, 1.0), (0, 0, 2.0)], listener=[(0, -12, 1.2), (0, -12, 1.0)]),                    # kip2 shoots up: "no!"
    says("kip2", [(0, 0, 0.7), *_CHATTER, *_LAUGH]),
    {"kip2": [(turn + 35 * _FURTHER_AWAY, bow, duration) for turn, bow, duration in [(0, 0, 0.7), *_CHATTER, (0, 0, 0.4)]],
     "kip1": to_partner("kip1", [(0, 0, LATE_S), *_SLOW_NO[1:]])},   # it tells!
    {"kip2": to_partner("kip2", [(0, 0, 0.7), (0, 8, 0.5), (0, 0, 0.5)])},                                  # caught: "sorry"
    _BOW_TO_EACH_OTHER,
)
