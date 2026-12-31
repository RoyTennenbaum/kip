"""Where the two robots stand. Moved them? Change it here, and deploy to BOTH.

They stand side by side, both homes facing the same way: kip1 is on kip2's left (the user, 2026-12-31).
Angles are yaw from home, + = the robot's own left.
"""
import math

KIP1_SIDE = 1               # +1: kip1 is on kip2's left, -1: on its right
SPACING_M = 0.5             # between the two robots (estimated, not measured)
VISITOR_M = 1.5             # how far away a visitor usually stands (estimated)
FACING_DEG = 75             # turned this far, they look at each other and still a little to the front

AWAY_DEG = 60               # the middle of every dance, turned from home towards the partner. The front is kept for hellos
                            # (the user, 2026-12-31). Swings are up to 49 deg, so they stay clear of the front, and end
                            # at most 109 deg from home: inside kip2's limit on its left (+140), but NOT on its right (-91)

TO_PARTNER = {"kip2": KIP1_SIDE * FACING_DEG, "kip1": -KIP1_SIDE * FACING_DEG}
AWAY = {"kip2": KIP1_SIDE * AWAY_DEG, "kip1": -KIP1_SIDE * AWAY_DEG}


def seen_from_kip1(yaw):
    """kip2 sees a visitor in this direction: where should kip1 look? (It stands elsewhere, so not the same way.)"""
    front, left = VISITOR_M * math.cos(math.radians(yaw)), VISITOR_M * math.sin(math.radians(yaw))
    return math.degrees(math.atan2(left - KIP1_SIDE * SPACING_M, front))
