"""What the robots dance together, as pure data. duet.py plays it; no motors and no network here.

Two personalities:
  kip2  curious and lively: short sharp moves, quick glances to the sides, always first
  kip1  calm: big slow moves, and it answers a little late

A move is (turn_deg, bow_deg, seconds): where to be at the END of the move, and how long it takes.
  turn_deg  yaw from the middle of the dance, + = left
  bow_deg   + = dip, - = rise, from the dance pose
A song is built from lines, song(line, line, ...). A line says what each robot does at the same time: {"kip1": [moves],
"kip2": [moves]}. Whoever finishes a line first (or isn't in it) stands still until the other is done. So every line
starts together, and the two parts always last equally long.
"""
from placement import TO_PARTNER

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


def hold_at(pose, moves, wait):
    """The same moves, begun `wait` seconds late: until then, stay in `pose` (turn_deg, bow_deg)."""
    return [(*pose, wait), *moves]


def hold(moves, wait):
    """The same, for a line that begins in the middle."""
    return hold_at(STILL, moves, wait)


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
_GLANCES = [(25, 0, 0.4), (25, 0, 0.5), (-25, 0, 0.7), (-25, 0, 0.5), (0, -5, 0.4), (0, -5, 0.5)]        # left! right! up
_TICKS = [(-8, 0, 0.25), (-16, 0, 0.25), (-24, 4, 0.3), (-24, 0, 0.3), (-12, 0, 0.3), (0, 0, 0.3)]       # little sharp steps
_WIGGLE = [(-8, 0, 0.25), (8, 0, 0.3), (-8, 0, 0.3), (8, 0, 0.3), (0, 0, 0.25)]

# kip2 looks everywhere at once, while kip1 makes one big slow swing underneath.
CURIOUS_AND_CALM = song(
    {"kip2": _GLANCES + _TICKS, "kip1": hold([(-40, 5, 3.0), (-40, 5, 0.6)], 0.4)},
    {"kip2": _GLANCES + _WIGGLE, "kip1": [(40, -5, 3.8), (40, -5, 0.4)]},
    {"kip2": [(35, 5, 0.6), (35, -5, 0.6), (-35, 5, 1.0), (-35, -5, 0.6), (0, 0, 0.6)], "kip1": [(0, 12, 3.0)]},
    {"kip2": _WIGGLE + _WIGGLE, "kip1": [(0, -10, 2.6)]},
    {"kip2": [(0, -10, 0.6), (0, -10, 1.6), (0, 0, 0.6)], "kip1": [(0, -10, 1.0), (0, 0, 1.8)]},          # tall together
)

# kip2 calls, kip1 takes its time and answers with the same idea, bigger and slower. At the end kip2 can't wait.
CALL_AND_ANSWER = song(
    {"kip2": [(20, 0, 0.4), (-20, 0, 0.6), (0, 0, 0.4)]},
    {"kip1": hold([(40, 0, 1.6), (-40, 0, 2.4), (0, 0, 1.6)], 0.6)},
    {"kip2": [(0, 8, 0.5), (0, 0, 0.5), (0, 8, 0.5), (0, 0, 0.5)]},
    {"kip1": hold([(0, 14, 1.4), (0, 0, 1.4)], 0.6), "kip2": [(0, 0, 2.2), *_WIGGLE]},
    {"kip2": _TICKS + [(24, 4, 0.4), (0, 0, 0.4)], "kip1": hold([(-35, 6, 1.8), (35, 6, 2.6), (0, 0, 1.6)], 0.8)},
    both([(0, 10, 1.4), (0, 10, 0.6), (0, 0, 1.4)]),                                                      # and bow out together
)


# --- conversations: they turn to each other and take turns, without a sound ---
# In a conversation turn_deg is counted from the partner, not from home: (0, 0, 1) = look straight at the other one.
def to_partner(robot, moves):
    return [(TO_PARTNER[robot] + turn, bow, duration) for turn, bow, duration in moves]


def says(robot, moves, listener=()):
    """A line in which `robot` talks and the other one listens: it looks at the speaker, and may nod along."""
    other = ROBOTS[1 - ROBOTS.index(robot)]
    return {robot: to_partner(robot, moves), other: to_partner(other, listener)}


_YES = [(0, 6, 0.4), (0, 0, 0.4), (0, 6, 0.4), (0, 0, 0.4)]                                        # kip2: quick nods
_SLOW_YES = [(0, 12, 1.0), (0, 0, 1.2)]                                                            # kip1: one big nod
_SLOW_NO = [(10, 0, 0.9), (-10, 0, 1.5), (10, 0, 1.5), (0, 0, 0.9)]
_CHATTER = [(-8, 0, 0.3), (6, -4, 0.35), (-6, 0, 0.35), (8, 4, 0.4), (0, 0, 0.3)]
_LAUGH = [(-6, -4, 0.3), (6, 0, 0.3), (-6, -4, 0.3), (6, 0, 0.3), (0, 0, 0.3)]
_TO_THE_ROOM = both([(0, 0, 2.0), (0, 0, 0.6), (0, 10, 1.2), (0, 10, 0.4), (0, 0, 1.2)])             # to the front, and bow

# kip2 has a wild idea. kip1 thinks about it, says no, and is talked into it.
WILD_IDEA = song(
    {"kip2": to_partner("kip2", [(0, 0, 1.4), *_YES]), "kip1": hold(to_partner("kip1", [(0, 0, 2.4)]), 0.8)},      # "hey!"
    says("kip2", _CHATTER + _CHATTER, listener=[(0, 0, 1.2), (0, 5, 0.9), (0, 0, 0.9)]),
    says("kip2", [(0, -10, 0.7), (0, -10, 0.8)]),                                                  # "...well?" stretches up
    says("kip1", [(0, 0, 1.2), *_SLOW_NO]),                                                        # thinks. No.
    says("kip2", [(0, 10, 1.0), (0, 10, 0.6), (0, 0, 0.7), *_CHATTER, *_YES]),                                  # sinks... tries again
    says("kip1", [(0, 0, 0.8), *_SLOW_YES], listener=[(0, 0, 2.2), *_LAUGH]),                      # oh, all right. Joy!
    _TO_THE_ROOM,
)

# kip1 has a secret. kip2 is looking everywhere else, then can't keep still, and gives it away to the room.
SECRET = song(
    {"kip1": to_partner("kip1", [(0, 0, 2.6)]), "kip2": [(-25, 0, 0.6), (-25, 0, 0.6), (-10, -5, 0.4), (-10, -5, 0.6)]},
    {"kip1": to_partner("kip1", _SLOW_YES), "kip2": hold_at((-10, -5), to_partner("kip2", [(0, 0, 1.5)]), 0.5)},   # "me?"
    says("kip1", [(0, 12, 1.4), (-6, 12, 1.2), (6, 12, 1.4), (0, 12, 0.9)], listener=[(0, 0, 0.6), (0, 12, 1.0)]),  # heads low
    says("kip1", [(0, 12, 1.0), (0, 0, 1.4)], listener=[(0, -12, 1.4), (0, -12, 1.0)]),             # kip2 shoots up: "no!"
    says("kip2", [(0, 0, 0.8), *_CHATTER, *_LAUGH], listener=[(0, 0, 1.6), (0, 6, 0.8), (0, 0, 0.8)]),
    {"kip2": [(0, 0, 1.3), *_CHATTER, (0, 0, 0.4)], "kip1": to_partner("kip1", [(0, 0, 1.6), *_SLOW_NO[1:]])},      # it tells!
    {"kip2": to_partner("kip2", [(0, 0, 1.4), (0, 8, 0.7), (0, 0, 0.7)])},                          # caught: "sorry"
    _TO_THE_ROOM,
)
