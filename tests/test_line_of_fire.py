"""S1: shots take whichever line between shooter and aim is clear, as sight does,
so two units that can shoot each other one way can always shoot back."""

from __future__ import annotations

import random

from helpers import run, scenario

from cold_orbit.engine.actions import Shoot
from cold_orbit.engine.combat import trace_line
from cold_orbit.engine.grid import line
from cold_orbit.engine.vision import can_see

# Hollow Vault's dock, hall and vault (first human playtest, seed 2137131732):
# the suppressor at (10, 2) could hit the leader at (4, 7) through both doors,
# but the leader's shot back stopped on the wall at (7, 4).
HOLLOW = """
##################
#....#.......#...#
#....#....1..#...#
#....#.......#...#
#....###+#####...#
#....#.......#...#
#....+.......+...#
#...L#.......#...#
#....#########...#
##################
"""


def test_hollow_vault_return_fire():
    s, cfg = scenario(HOLLOW)
    assert any(s.blocks_effect(p) for p in line((4, 7), (10, 2))[1:-1])  # the old one-way line
    assert not any(s.blocks_effect(p) for p in line((10, 2), (4, 7))[1:-1])

    squares, stop = trace_line(s, "l", [((4, 7), (10, 2))], cfg.rules.shot_range)
    assert stop == ("unit", "g1")
    squares_back, stop_back = trace_line(s, "g1", [((10, 2), (4, 7))], cfg.rules.shot_range)
    assert stop_back == ("unit", "l")
    assert squares[:-1] == squares_back[:-1][::-1]  # the same squares, walked the other way

    s2, ev = run(s, cfg, crew={"l": (Shoot((10, 2)), None, None)})
    shot = next(e for e in ev if e.kind.value == "shot")
    assert shot.data["end"] == (10, 2)
    assert s2.entities["g1"].status in ("wounded", "dead")


def test_fire_line_keeps_the_straight_line_when_clear():
    s, _ = scenario(HOLLOW)
    assert s.fire_line((6, 5), (12, 7)) == line((6, 5), (12, 7))
    assert s.fire_line((4, 7), (10, 2)) == line((10, 2), (4, 7))[::-1]


def test_shot_lines_are_symmetric_where_sight_is():
    """Property: between any two open squares in range, a shot is clear one way
    exactly when it is clear the other way, and never when sight is blocked."""
    s, cfg = scenario(HOLLOW)
    r = cfg.rules
    opens = [
        (x, y)
        for y in range(s.map.height)
        for x in range(s.map.width)
        if not s.blocks_effect((x, y)) and s.char((x, y)) == "."
    ]
    rng = random.Random(7)
    for _ in range(600):
        a, b = rng.sample(opens, 2)

        def clear(p, q):
            return not any(s.blocks_effect(t) for t in s.fire_line(p, q)[1:-1])

        assert clear(a, b) == clear(b, a)
        if clear(a, b) and max(abs(a[0] - b[0]), abs(a[1] - b[1])) <= r.sight_range:
            assert can_see(s, a, b, r, haze=False)


# Hollow Vault's dock wall with the coolant pipe at (5, 5) and the door at (5, 6).
# In both playtests the engineer at (4, 5) aimed at a guard in the hall and broke
# the pipe instead, filling the only way out with fog and ice.
PIPE_DOCK = """
##############
#....#########
#...E~...._..#
#....+...1...#
#....#.......#
##############
"""


def test_lean_round_a_pipe_instead_of_breaking_it():
    s, cfg = scenario(PIPE_DOCK)
    assert s.fire_line((4, 2), (9, 3))[1] == (5, 2)  # the straight line runs into the pipe
    s2, ev = run(s, cfg, crew={"e": (Shoot((9, 3)), None, None)})
    shot = next(x for x in ev if x.kind.value == "shot")
    assert shot.data["lean"] == (4, 3)
    assert shot.data["end"] == (9, 3)
    assert "pipe_broken" not in [x.kind.value for x in ev]
    assert s2.entities["g1"].status in ("wounded", "dead")


def test_aiming_at_the_pipe_still_breaks_it():
    s, cfg = scenario(PIPE_DOCK)
    _, ev = run(s, cfg, crew={"e": (Shoot((5, 2)), None, None)})
    assert "pipe_broken" in [x.kind.value for x in ev]
    assert "lean" not in next(x for x in ev if x.kind.value == "shot").data
