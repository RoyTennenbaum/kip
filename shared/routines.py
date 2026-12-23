"""The dances as pure data, for BOTH robots: lists of moves (turn_frac, bow_frac, beats), see choreography.py.

Each robot scales the fractions to its own degrees and beat length (kip1: STYLES in its dance.py).

Which way is bow +? UNCONFIRMED: the dances were written with + = lean forward/down, but on both robots the code ADDS
the fraction to the motor position, and forward is LOWER numbers, so + probably leans back. The "bow", "dip" and "rise"
comments below may be the wrong way round. Watch a robot before relying on either. Don't flip the signs: groove was
approved exactly as it moves now.
"""
import math

BASIC = [
    (-1, 0, 1), (1, 0, 2), (-1, 0, 2), (0, 0, 1),                                   # sway
    (0, 1, 0.5), (0, -0.6, 0.5), (0, 1, 0.5), (0, -0.6, 0.5), (0, 0, 1),            # nod twice
    (-0.8, 0.5, 1), (-0.8, -0.5, 0.5), (-0.8, 0.5, 0.5),                            # look left, bob
    (0.8, 0.5, 1.5), (0.8, -0.5, 0.5), (0.8, 0.5, 0.5),                             # look right, bob
    (-0.3, 0, 0.25), (0.3, 0, 0.25), (-0.3, 0, 0.25), (0.3, 0, 0.25), (0, 0, 0.5),  # wiggle
    (0, 1, 1), (0, -1, 1.5), (0, 0, 1),                                             # dip and back
]


def _ellipse(steps=10, beats_per_step=0.4, turn_frac=0.9, bow_frac=0.5):
    """Head roll: turn and bow trace an ellipse together."""
    return [(turn_frac * math.cos(2 * math.pi * i / steps), bow_frac * math.sin(2 * math.pi * i / steps),
             beats_per_step) for i in range(1, steps + 1)]


GROOVE = (
    # 1. "huh?": quick look left, look right, then rise up tall
    [(-0.6, 0, 0.75), (0.6, 0, 0.75), (0, -0.6, 1.5)]
    # 2. turn hits on the beat with a small head accent each time
    + [(-0.8, 0.3, 0.5), (-0.8, 0, 0.5), (0.8, 0.3, 1), (0.8, 0, 0.5)] * 2
    # 3. groove step: body swings side to side, head bobs with it
    + [(-0.6, 0.35, 0.75), (0.6, 0, 0.75)] * 4
    # 4. freeze... then a surprised snap to the right, lean back, hold
    + [(0, 0, 0.75), (0, 0, 1.5), (1, -0.5, 0.6), (1, -0.5, 1)]
    # 5. head roll one way, then the other
    + _ellipse() + [(t, -b, d) for t, b, d in _ellipse()]
    # 6. robot: ticking turn steps with tiny pauses, left to right
    + [(-0.25 * k, 0, 0.3) for k in range(1, 5)] + [(-1, 0, 0.4)]
    + [(-1 + 0.5 * k, 0.1 * (k % 2), 0.3) for k in range(1, 5)] + [(1, 0, 0.4)]
    # 7. shimmy (turn only, so the base stays put)
    + [(-0.2, 0, 0.25), (0.2, 0, 0.25)] * 6
    # 8. finale: fast sweep across the floor, rise up proud, deep bow, back up
    + [(-1, 0.6, 1.25), (1, 0.6, 2), (0, -0.6, 1.5), (0, -0.6, 0.5), (0, 1, 1.75), (0, 1, 1), (0, 0, 1.75)]
)
