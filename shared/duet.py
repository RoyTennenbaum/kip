"""Dancing together: what each robot dances, and where it should be at any moment. Used by BOTH robots.

Both know the same SETLIST and the same start time, and each looks at its own clock. So they stay together without
talking about every move, and errors never add up.

The songs are in songs.py: one part per robot, the same for both or completely different, but always equally long.
"""
from choreography import pose_at
from motors import BOW, TURN
from songs import CALL_AND_ANSWER, CURIOUS_AND_CALM, ECHO, SECRET, STOP_AND_GO, WILD_IDEA

# Spring settings while dancing together: (omega, max speed deg/s, max accel deg/s^2). The same on both robots, so both
# lag equally: their characters are in the moves, not here. About as soft as kip1's draft groove.
# Accel must be at least omega * speed / 4, or KIP overshoots.
FEEL = {TURN: (10, 90, 250), BOW: (8, 40, 100)}


# In order, then from the top again.
SETLIST = [
    ("stop and go", STOP_AND_GO),
    ("curious and calm", CURIOUS_AND_CALM),
    ("wild idea", WILD_IDEA),            # a conversation
    ("echo", ECHO),
    ("call and answer", CALL_AND_ANSWER),
    ("secret", SECRET),                  # a conversation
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
