"""Run on the laptop:  python3 shared/tests/test_duet.py   (prints OK). The shared dance itself: no motors, no network."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "kip2"), str(ROOT / "shared"), str(ROOT / "shared" / "tests")]

from fake_motors import run_tests                                 # noqa: E402  first: it replaces serial and lgpio

import duet                                                       # noqa: E402
from conductor import LEAD_S, SILENT_S, Conductor                 # noqa: E402
from motors import BOW, TICKS_PER_DEG, TURN                       # noqa: E402
from spring import Spring                                         # noqa: E402


def test_both_parts_of_a_song_last_equally_long():
    for name, parts in duet.SETLIST:
        seconds = {robot: sum(m[2] for m in part) for robot, part in parts.items()}
        assert set(parts) == {"kip1", "kip2"} and abs(seconds["kip1"] - seconds["kip2"]) < 1e-6, (name, seconds)


def test_parts_are_safe_and_end_in_the_middle():
    for name, parts in duet.SETLIST:
        for robot, part in parts.items():
            assert part[-1][:2] == (0, 0), f"{name}, {robot}: the next song starts from the middle"
            assert all(abs(turn) <= 45 and abs(bow) <= 19 and seconds > 0 for turn, bow, seconds in part), (name, robot)


def test_target_glides_from_move_to_move():
    part = [(10, 0, 1), (30, 4, 2), (0, 0, 1)]
    assert duet.target_at(part, -0.1) is None
    for t, want in ((0.5, (0, 5, 0)), (1, (1, 10, 0)), (2, (1, 20, 2)), (3.5, (2, 15, 2)), (4.5, (0, 5, 0))):
        assert all(abs(a - b) < 1e-9 for a, b in zip(duet.target_at(part, t), want)), (t, duet.target_at(part, t))


def test_the_springs_follow_softly():
    part = duet.whole_part("kip1")
    for axis, sid in ((1, TURN), (2, BOW)):
        omega, speed, accel = duet.FEEL[sid]
        assert accel >= omega * speed / 4, "it would overshoot"
        spring, reached = Spring(0, omega, speed, accel), []
        for k in range(50 * 60):
            reached.append(spring.step(duet.target_at(part, k / 50)[axis] * TICKS_PER_DEG, 0.02) / TICKS_PER_DEG)
        biggest = max(abs(m[axis - 1]) for m in part)
        assert 0.8 * biggest < max(map(abs, reached)) < biggest + 2, (sid, max(map(abs, reached)))


def test_conductor():
    class Link:
        mail, dance_start = [], None

        def receive(self):
            return self.mail
    link = Link()
    boss = Conductor(link)
    assert boss.tick(0, 1000) is None and link.dance_start is None          # nobody there
    link.mail = [{"type": "alive"}]
    assert boss.tick(1, 1001) == 1001 + LEAD_S == link.dance_start
    assert boss.tick(2, 1002) == 1001 + LEAD_S                              # the start never moves
    link.mail = []
    assert boss.tick(2 + SILENT_S - 1, 1011) is not None and boss.tick(2 + SILENT_S, 1012) is None is link.dance_start


if __name__ == "__main__":
    run_tests(globals())
