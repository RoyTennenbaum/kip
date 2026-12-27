"""Dancing together: what each robot dances, and where it should be at any moment. Used by BOTH robots.

Both know the same SETLIST and the same start time, and each looks at its own clock. So they stay together without
talking about every move, and errors never add up.

Each song has one part per robot. The parts can be the same or completely different (that's where personality goes:
other moves, bigger swings, a pause before answering), as long as they last equally long: test_duet.py checks that.
A part is a list of moves (turn_deg, bow_deg, seconds): where to be at the END of the move, and how long it takes.
  turn_deg  yaw from the middle of the dance, + = left
  bow_deg   + = dip, - = rise, from the dance pose
"""
from choreography import pose_at
from motors import BOW, TURN
from routines import BASIC, GROOVE

# Spring settings while dancing together: (omega, max speed deg/s, max accel deg/s^2). The same on both robots, so both
# lag equally. About as soft as kip1's draft groove. Accel must be at least omega * speed / 4, or KIP overshoots.
FEEL = {TURN: (10, 90, 250), BOW: (8, 40, 100)}


def scaled(routine, turn_deg, bow_deg, beat_s):
    """A routine in fractions and beats -> a part in degrees and seconds."""
    return [(turn * turn_deg, bow * bow_deg, beats * beat_s) for turn, bow, beats in routine]


# In order, then from the top again. Both robots still have the same part everywhere: the real duets come later.
SETLIST = [
    ("groove", {"kip1": scaled(GROOVE, 35, 12, 0.65), "kip2": scaled(GROOVE, 35, 12, 0.65)}),
    ("basic", {"kip1": scaled(BASIC, 25, 10, 0.55), "kip2": scaled(BASIC, 25, 10, 0.55)}),
]


def whole_part(robot):
    """This robot's moves for the whole setlist, one after the other."""
    return [move for _, parts in SETLIST for move in parts[robot]]


def target_at(part, t):
    """Where to be, t seconds after the start: (index of the move, turn_deg, bow_deg). None = not started yet."""
    pose = pose_at(part, 1, t)                      # beat_s = 1: a part is already in seconds
    if pose is None:
        return None
    _, i, turn, bow, seconds_left = pose
    turn_before, bow_before, _ = part[i - 1]        # where this move begins = where the one before it ended
    done = 1 - seconds_left / part[i][2]            # how much of this move is behind us, 0 .. 1
    return i, turn_before + (turn - turn_before) * done, bow_before + (bow - bow_before) * done
