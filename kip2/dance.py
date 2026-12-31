"""KIP's dance as plain functions: time -> offsets (motor ticks) from the middle of the dance.

80 bpm, everything fades in and out. Motor 1 = turn, motor 2 = bow.
Turning spins KIP in place, so it gets big swings (up to ~49 deg). The bow joint shifts
KIP's weight (the learner saw the fast dance nearly tip it), so its swings stay small (~19 deg).
"""
import math

BEAT = 0.75                          # 80 beats per minute
TURN_SCALE = 1.0                     # multiply all turn swings (the learner's dial: 0.5 calm .. 1.2 lively)
MAX_SWING = {1: 560, 2: 220}         # ticks: turn ~49 deg, bow ~19 deg


def wave(t, amplitude, beats, phase=0.0):
    return amplitude * math.sin(2 * math.pi * t / (beats * BEAT) + phase)


def breathe(t):  return {1: wave(t, 120, 8), 2: wave(t, 60, 4)}            # slow drift + rise and fall
def nod(t):      return {1: wave(t, 160, 4), 2: wave(t, 100, 2)}           # nods while turning a little
def sway(t):     return {1: wave(t, 500, 8), 2: wave(t, -70, 8)}           # big slow side to side (~44 deg)
def look(t):     return {1: wave(t, 450, 8) + wave(t, 90, 2), 2: wave(t, 50, 4)}   # look around, with a bounce
def spin(t):     return {1: 520 * math.sin(math.pi * min(t / (8 * BEAT), 1.0)) * math.sin(2 * math.pi * t / (8 * BEAT)),
                         2: wave(t, 40, 2)}                                # a wide turn out and back
def bow(t):      return {1: 0, 2: 160 * math.sin(math.pi * min(t / (4 * BEAT), 1.0))}


ROUTINE = [("breathe", breathe, 8), ("nod", nod, 8), ("sway", sway, 16), ("look", look, 16),
           ("spin", spin, 8), ("nod", nod, 4), ("bow", bow, 4)]           # durations in beats
LOOP_SECONDS = sum(beats for _, _, beats in ROUTINE) * BEAT                 # 48 s


def fade(t, length, edge=0.6):
    return min(1.0, t / edge, (length - t) / edge) if length > 2 * edge else 1.0


def offsets(t):
    """Offsets for time t (seconds) into the looping routine, plus the move's name."""
    t %= LOOP_SECONDS
    for name, move, beats in ROUTINE:
        length = beats * BEAT
        if t < length:
            k = 1.0 if name == "bow" else fade(t, length)
            raw = move(t)
            raw[1] *= TURN_SCALE
            return name, {i: max(-MAX_SWING[i], min(MAX_SWING[i], k * raw[i])) for i in (1, 2)}
        t -= length
    return "rest", {1: 0.0, 2: 0.0}
