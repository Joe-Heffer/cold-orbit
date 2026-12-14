"""Regression tests for cached invariants in vision, orbits and traffic."""

from __future__ import annotations

import math

from helpers import scenario

from cold_orbit.campaign import orbits
from cold_orbit.campaign import traffic as T
from cold_orbit.campaign.config import load_campaign
from cold_orbit.engine.state import OPTIC_LINK
from cold_orbit.engine.vision import seen_by, visible_tiles


def _all_tiles(s) -> list[tuple[int, int]]:
    return [(x, y) for y in range(s.map.height) for x in range(s.map.width)]


def _assert_visible_matches_seen_by(s, cfg, side: str) -> None:
    vis = visible_tiles(s, side, cfg.rules)
    expected = frozenset(p for p in _all_tiles(s) if seen_by(s, side, p, cfg.rules))
    assert vis == expected


def test_visible_tiles_matches_seen_by_across_haze_doors_holes_power_and_augments():
    # Two rooms joined by a door with corners for leaning, a low wall, a window,
    # a pipe, a dark side room (via circuit power off) and hull breaches.
    layout = """
    ###########
    #E..#..+1.#
    #.S.#..#..#
    #.._W..#..#
    #.G.+P.~..#
    #...#..#2.#
    ###########
    """
    s, cfg = scenario(
        layout,
        rules={"sight_range": 7, "dark_sight_range": 2, "lean": True},
        circuits={"wing": (["r3"], (5, 4))},
    )
    _assert_visible_matches_seen_by(s, cfg, "crew")
    _assert_visible_matches_seen_by(s, cfg, "guard")

    # Open both doors and verify cached LOS updates cleanly.
    s_open = s.clone()
    for did in s_open.doors:
        s_open.doors[did] = True
    _assert_visible_matches_seen_by(s_open, cfg, "crew")
    _assert_visible_matches_seen_by(s_open, cfg, "guard")

    # Add fog and dust plus optic_link on engineer e; verify asymmetric haze rules.
    s_haze = s_open.clone()
    s_haze.fog = {(2, 1), (3, 1), (8, 2)}
    s_haze.dust = {(3, 4), (5, 4)}
    s_haze.entities["e"].augments = (OPTIC_LINK,)
    _assert_visible_matches_seen_by(s_haze, cfg, "crew")
    _assert_visible_matches_seen_by(s_haze, cfg, "guard")

    # Cut circuit power (dark room) and stun one observer.
    s_dark = s_haze.clone()
    s_dark.power["wing"] = False
    s_dark.entities["g"].stunned = 1
    _assert_visible_matches_seen_by(s_dark, cfg, "crew")
    _assert_visible_matches_seen_by(s_dark, cfg, "guard")

    # Breach both an interior wall and a hull wall: interior holes let sight through;
    # hull holes do not turn exterior border tiles into passable interior air.
    s_holes = s_open.clone()
    s_holes.holes.add((4, 2))
    s_holes.holes.add((0, 2))
    _assert_visible_matches_seen_by(s_holes, cfg, "crew")
    _assert_visible_matches_seen_by(s_holes, cfg, "guard")


def test_orbits_position_cache_matches_direct_kepler_evaluation():
    cc = load_campaign()
    orbits._CC_CACHE.clear()

    def direct_local(b, day: float) -> tuple[float, float]:
        if b.orbit == 0:
            return 0.0, 0.0
        direction = -1.0 if b.retrograde else 1.0
        m = math.radians(b.phase + direction * 360.0 * day / b.period)
        e_anom = orbits.solve_kepler(m, b.eccentricity)
        x0 = b.orbit * (math.cos(e_anom) - b.eccentricity)
        y0 = b.orbit * math.sqrt(1.0 - b.eccentricity * b.eccentricity) * math.sin(e_anom)
        if not b.periapsis:
            return x0, y0
        w = math.radians(b.periapsis)
        cw, sw = math.cos(w), math.sin(w)
        return x0 * cw - y0 * sw, x0 * sw + y0 * cw

    days = (0.0, 12.5, 47.25, 183.0)
    first_pass: dict[tuple[str, float], tuple[float, float]] = {}
    for day in days:
        for bid, body in cc.bodies.items():
            # Handle multi-level parents if any.
            cur = body.parent
            px, py = 0.0, 0.0
            while cur is not None:
                dx_p, dy_p = direct_local(cc.bodies[cur], day)
                px += dx_p
                py += dy_p
                cur = cc.bodies[cur].parent
            dx, dy = direct_local(body, day)
            got = orbits.position(cc, bid, day)
            assert math.isclose(got[0], px + dx, rel_tol=0.0, abs_tol=1e-12)
            assert math.isclose(got[1], py + dy, rel_tol=0.0, abs_tol=1e-12)
            first_pass[(bid, day)] = got

    # Cached hits must match the first pass identically.
    for key, expected in first_pass.items():
        assert orbits.position(cc, key[0], key[1]) == expected


def test_flights_between_bisect_matches_linear_filter_across_boundaries():
    cc = load_campaign()
    wide = T.flights_between(cc, 7, -100.0, 120.0)
    sample_bounds = [
        (0.0, 0.0),
        (10.0, 10.0),
        (14.5, 19.25),
        (wide[0]["depart"], wide[0]["depart"]),
        (wide[0]["arrive"], wide[0]["arrive"]),
        (wide[5]["arrive"], wide[5]["arrive"] + 3.0),
    ]
    for d0, d1 in sample_bounds:
        T._CACHE.clear()
        got = [f["id"] for f in T.flights_between(cc, 7, d0, d1)]
        expected = [f["id"] for f in wide if f["depart"] <= d1 and f["arrive"] >= d0]
        assert got == expected
