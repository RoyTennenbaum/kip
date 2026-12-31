"""Run on the laptop:  python3 shared/tests/test_duet.py   (prints OK). The shared dance itself: no motors, no network."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "kip2"), str(ROOT / "shared"), str(ROOT / "shared" / "tests")]

from fake_motors import run_tests                                 # noqa: E402  first: it replaces serial and lgpio

import duet                                                       # noqa: E402
from conductor import LEAD_S, SILENT_S, Conductor                 # noqa: E402
from motors import BOW, TICKS_PER_DEG, TURN                       # noqa: E402
from placement import AWAY, TO_PARTNER                                  # noqa: E402
from songs import ECHO_S, song                                 # noqa: E402
from spring import Spring                                         # noqa: E402

TALKS = ("wild idea", "secret")


def test_both_parts_of_a_song_last_equally_long():
    for name, parts in duet.SETLIST:
        seconds = {robot: sum(m[2] for m in part) for robot, part in parts.items()}
        assert set(parts) == {"kip1", "kip2"} and abs(seconds["kip1"] - seconds["kip2"]) < 1e-6, (name, seconds)


def test_parts_are_safe_and_end_in_the_middle():
    for name, parts in duet.SETLIST:
        for robot, part in parts.items():
            assert part[-1][:2] == (0, 0), f"{name}, {robot}: the next song starts from the middle"
            assert all(abs(turn) <= 45 and abs(bow) <= 19 and seconds > 0 for turn, bow, seconds in part), (name, robot)


def test_conversations_face_each_other_and_take_turns():
    songs = dict(duet.SETLIST)
    assert TO_PARTNER["kip2"] == 75 and TO_PARTNER["kip1"] == -75, "kip1 stands on kip2's left"
    for name in TALKS:
        for robot, part in songs[name].items():
            facing = sum(m[2] for m in part if abs(AWAY[robot] + m[0] - TO_PARTNER[robot]) <= 10) / sum(m[2] for m in part)
            assert facing > 0.5, (name, robot, facing)


def test_no_song_goes_to_the_front():
    for robot in ("kip1", "kip2"):
        part, side = duet.whole_part(robot), 1 if AWAY[robot] > 0 else -1
        away = [side * (AWAY[robot] + m[0]) for m in part]
        assert min(away) >= 20 and max(away) <= 120, (robot, min(away), max(away))
    assert -91 < AWAY["kip2"] - 49 and AWAY["kip2"] + 49 < 140, "kip2's stored limits, with the swings of its own dance"


def test_moves_are_slow_enough_to_follow_and_not_to_rock():
    for robot in ("kip1", "kip2"):
        part = duet.whole_part(robot)
        for before, move in zip(part[-1:] + part, part):
            turn, bow = (abs(move[k] - before[k]) / move[2] for k in (0, 1))
            assert turn <= {"kip1": 50, "kip2": 155}[robot] and bow <= 20.001, (robot, before, move, turn, bow)


def test_the_characters():
    """kip2 is quicker than kip1 in the duets, and the shared dances are the same for both."""
    songs = dict(duet.SETLIST)
    assert songs["stop and go"]["kip1"] == songs["stop and go"]["kip2"]
    for t in range(12):
        early, late = (duet.target_at(songs["echo"][robot], t + wait) for robot, wait in (("kip2", 0), ("kip1", ECHO_S)))
        assert all(abs(a - b) < 1e-6 for a, b in zip(early[1:], late[1:])), (t, early, late)
    for name in ("curious and calm", "call and answer", *TALKS):
        moving = {robot: [m[2] for before, m in zip(part, part[1:]) if m[:2] != before[:2]]
                  for robot, part in songs[name].items()}
        assert sum(moving["kip2"]) / len(moving["kip2"]) < 0.35 * sum(moving["kip1"]) / len(moving["kip1"]), name


def test_the_shorter_part_of_a_line_waits():
    parts = song({"kip2": [(10, 0, 1)]}, {"kip2": [(0, 0, 1)], "kip1": [(5, 5, 3)]})
    assert parts == {"kip2": [(10, 0, 1), (0, 0, 1), (0, 0, 2)], "kip1": [(0, 0, 1), (5, 5, 3)]}


def test_target_glides_from_move_to_move():
    part = [(10, 0, 1), (30, 4, 2), (0, 0, 1)]
    assert duet.target_at(part, -0.1) is None
    for t, want in ((0.5, (0, 5, 0)), (1, (1, 10, 0)), (2, (1, 20, 2)), (3.5, (2, 15, 2)), (4.5, (0, 5, 0))):
        assert all(abs(a - b) < 1e-9 for a, b in zip(duet.target_at(part, t), want)), (t, duet.target_at(part, t))


def test_the_springs_follow():
    for robot in ("kip1", "kip2"):
        part, feels = duet.whole_part(robot), duet.whole_feel(robot)
        for axis, sid in ((1, TURN), (2, BOW)):
            spring, reached = Spring(0), []
            for k in range(round(50 * sum(m[2] for m in part))):
                target = duet.target_at(part, k / 50)
                omega, speed, accel = feels[target[0]][sid]
                assert accel >= omega * speed / 4, "it would overshoot"
                spring.omega, spring.max_v, spring.max_a = omega, speed * TICKS_PER_DEG, accel * TICKS_PER_DEG
                reached.append(spring.step(target[axis] * TICKS_PER_DEG, 0.02) / TICKS_PER_DEG)
            biggest = max(abs(m[axis - 1]) for m in part)
            assert 0.8 * biggest < max(map(abs, reached)) < biggest + 2, (robot, sid, max(map(abs, reached)))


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
