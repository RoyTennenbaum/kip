"""Dancing together: what each robot dances, and where it should be at any moment. Used by BOTH robots.

Both know the same SETLIST and the same start time, and each looks at its own clock. So they stay together without
talking about every move, and errors never add up.

The songs are in songs.py: one part per robot, the same for both or completely different, but always equally long.
"""
from choreography import pose_at
from motors import BOW, TURN
from songs import CALL_AND_ANSWER, CURIOUS_AND_CALM, ECHO, SECRET, STOP_AND_GO, WILD_IDEA

# Spring settings while dancing the same moves, and between songs: (omega, max speed deg/s, max accel deg/s^2). The same on both robots, so both
# lag equally. About as soft as kip1's draft groove.
# Accel must be at least omega * speed / 4, or KIP overshoots.
FEEL = {TURN: (10, 90, 250), BOW: (8, 40, 100)}
# In a song with a part for each, the springs have a character too: kip2 snaps, kip1 drifts after its target.
CHARACTER = {"kip2": {TURN: (22, 160, 900), BOW: (12, 40, 150)},
             "kip1": {TURN: (5, 60, 120), BOW: (5, 30, 60)}}
SAME_FEEL = ("stop and go", "echo")          # both make the same moves here, so they must lag equally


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


def whole_feel(robot):
    """The spring settings for each move of whole_part(robot)."""
    return [FEEL if name in SAME_FEEL else CHARACTER[robot] for name, parts in SETLIST for _ in parts[robot]]


def target_at(part, t):
    """Where to be, t seconds after the start: (index of the move, turn_deg, bow_deg). None = not started yet."""
    pose = pose_at(part, 1, t)                      # beat_s = 1: a part is already in seconds
    if pose is None:
        return None
    _, i, turn, bow, seconds_left = pose
    turn_before, bow_before, _ = part[i - 1]        # where this move begins = where the one before it ended
    done = 1 - seconds_left / part[i][2]            # how much of this move is behind us, 0 .. 1
    return i, turn_before + (turn - turn_before) * done, bow_before + (bow - bow_before) * done
