"""The shared dance timeline: used by BOTH robots, so they agree on where they are in a dance.

A routine is a list of moves (turn_frac, bow_frac, beats), the same format as dance.py:
  - turn_frac, bow_frac: where to BE at the END of this move, as a fraction of the robot's
    own range (-1 .. 1). Each robot turns fractions into its own motor numbers.
  - beats: how long the move lasts, in beats. beat_s = seconds per beat (0.65 for groove).

Move i starts when move i-1 ends. The routine loops forever: after the last move, move 0 again.

No motors, no network here: pure arithmetic, so it can be tested on the laptop.
"""


def routine_seconds(routine, beat_s):
    """Length of one loop of the routine, in seconds."""
    return sum(beats for _, _, beats in routine) * beat_s


def pose_at(routine, beat_s, t):
    """Where should a robot be, t seconds after the dance started?

    Returns (loop, i, turn_frac, bow_frac, seconds_left), where
      loop          which repetition we're in (0 = first time through)
      i             index of the move happening at time t
      turn_frac,    the TARGET of that move (where to be when it ends)
      bow_frac
      seconds_left  time until move i ends (0 < seconds_left <= that move's length)

    t < 0 means the dance hasn't started yet: return None.
    A time exactly on a boundary belongs to the NEXT move (t = 0 is move 0, not the end of
    the previous loop).

    How each robot will use it:
      kip1: when i changes, send the goal (turn_frac, bow_frac) with a speed that arrives
             in seconds_left. Because t comes from the clock, it never drifts.
      kip2: feed (turn_frac, bow_frac) to its springs every 1/50 s.
    """
    if t < 0:
        return None
    loop, into_loop = divmod(t, routine_seconds(routine, beat_s))
    end = 0
    for i, (turn_frac, bow_frac, beats) in enumerate(routine):
        end += beats * beat_s             # when does this move end, in seconds?
        if into_loop < end:   # are we still inside this move?
            return loop, i, turn_frac, bow_frac, end - into_loop   # seconds left in this move
    raise ValueError(f"no move found at t={t}")     # only if rounding ever pushes us past the last move
