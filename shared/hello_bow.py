"""The hello bow as pure data: how far KIP has moved forward from the start of the hello, in degrees, RATE times a second.

This is the bow taught to kip2 by hand (kip2/data/gestures/hello.json), so that kip1 can make the same one. kip2 plays
its own recording. If kip2 is taught a new hello, update this too (test_brain.py compares them).
It starts folded down (pitch -95 deg), rises through upright and ends in a forward bow (pitch +21 deg, as far as kip2's
stored motor limit lets it go). Below 0 = slightly lower than the start.
"""
RATE = 25
FORWARD_DEG = [
    0, 0.1, 0.3, 0.9, 2.1, 4.3, 7.4, 11.6, 16.7, 22.5, 28.7, 34.9, 40.9, 46.4,
    51.5, 56.1, 60.2, 64.1, 67.7, 71, 74.1, 76.8, 79.4, 81.7, 83.8, 85.4, 86.6, 87.7,
    88.6, 89.6, 90.8, 92.2, 94, 96.2, 98.7, 101.2, 103.5, 105.8, 107.9, 110, 111.9, 113.9,
    116, 116, 116, 116, 116, 116, 116, 116, 114.9, 112.4, 109.3, 105.9, 102.3, 98.6,
    95.2, 92.3, 90.1, 88.7, 88, 87.9, 87.9, 87.8, 87.8, 87.5, 87.1, 86.4, 85.2, 83.6,
    81.6, 79.2, 76.6, 73.7, 70.5, 67, 63.3, 59.3, 55.3, 51.3, 47.4, 43.6, 39.9, 36.5,
    33.1, 29.8, 26.6, 23.3, 20, 16.6, 13, 9.6, 6.3, 3.3, 0.6, -1.7, -3.6, -4.8,
    -5.5, -5.7, -5.7,
]
SECONDS = (len(FORWARD_DEG) - 1) / RATE


def forward_deg(t):
    """Degrees forward, t seconds into the bow."""
    x = max(0.0, min(t * RATE, len(FORWARD_DEG) - 1))
    i = min(int(x), len(FORWARD_DEG) - 2)
    return FORWARD_DEG[i] + (FORWARD_DEG[i + 1] - FORWARD_DEG[i]) * (x - i)
