"""The cached sight paths (field of view, shared sight keys, lean origins) must give
exactly what the plain square-by-square checks give. The reference functions below
are the straightforward forms of `visible_tiles` and `unit_sees_unit`, kept here only
as an oracle."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from cold_orbit.config import load_config
from cold_orbit.engine.maploader import load_map
from cold_orbit.engine.mission import new_game
from cold_orbit.engine.stance import screen_square
from cold_orbit.engine.state import CREW, CROUCH, GUARD, OPTIC_LINK, PRONE, STAND, GameState
from cold_orbit.engine.vision import (
    can_see,
    compute_visible_enemies,
    observers,
    sight_range,
    visible_tiles,
)

ROOT = Path(__file__).resolve().parent.parent
MAPS = ["cold-storage", "derelict", "hollow-vault", "relay", "repossession"]


def _ref_unit_can_see(state, viewer, p, rules, origin=None):
    return can_see(state, viewer.pos if origin is None else origin, p, rules, haze=OPTIC_LINK not in viewer.augments)


def _ref_visible_tiles(state: GameState, side: str, rules) -> frozenset:
    out = set()
    r = max(rules.sight_range, rules.dark_sight_range)
    m = state.map
    for u in observers(state, side):
        ux, uy = u.pos
        lean_pts = tuple(lp for lp in state.lean_squares(u.pos) if not state.opaque(lp)) if rules.lean else ()
        for y in range(max(0, uy - r), min(m.height, uy + r + 1)):
            for x in range(max(0, ux - r), min(m.width, ux + r + 1)):
                p = (x, y)
                if p in out:
                    continue
                if _ref_unit_can_see(state, u, p, rules):
                    out.add(p)
                elif lean_pts and max(abs(ux - x), abs(uy - y)) <= sight_range(state, u.pos, p, rules):
                    if any(_ref_unit_can_see(state, u, p, rules, origin=lp) for lp in lean_pts):
                        out.add(p)
    return frozenset(out)


def _ref_sees_from(state, viewer, origin, target, rules):
    if not _ref_unit_can_see(state, viewer, target.pos, rules, origin=origin):
        return False
    if not rules.stance:
        return True
    if target.stance == PRONE and max(abs(origin[0] - target.pos[0]), abs(origin[1] - target.pos[1])) > rules.prone_sight_range:
        return False
    return screen_square(state, target, origin) is None


def _ref_unit_sees_unit(state, viewer, target, rules):
    if _ref_sees_from(state, viewer, viewer.pos, target, rules):
        return True
    if not rules.lean or _ref_unit_can_see(state, viewer, target.pos, rules):
        return False
    dist = max(abs(viewer.pos[0] - target.pos[0]), abs(viewer.pos[1] - target.pos[1]))
    if dist > sight_range(state, viewer.pos, target.pos, rules):
        return False
    if rules.stance and target.stance == PRONE and dist > rules.prone_sight_range:
        return False
    for lp in state.lean_squares(viewer.pos):
        if not state.opaque(lp) and _ref_sees_from(state, viewer, lp, target, rules):
            return True
    return False


def _ref_visible_enemies(state, side, rules):
    other = GUARD if side == CREW else CREW
    watchers = observers(state, side)
    return {e.id for e in state.units(other) if any(_ref_unit_sees_unit(state, w, e, rules) for w in watchers)}


def _shuffle(state: GameState, rng: random.Random, haze: bool) -> None:
    """Scatter the units over open squares and vary doors, power, holes, haze, stance and augments."""
    m = state.map
    floor = [
        (x, y) for y in range(m.height) for x in range(m.width) if state.char((x, y)) in (".", "_") and not m.is_hull((x, y))
    ]
    rng.shuffle(floor)
    for e, p in zip(state.units(), floor, strict=False):
        e.pos = p
        e.stance = rng.choice((STAND, STAND, CROUCH, PRONE))
        e.augments = (OPTIC_LINK,) if rng.random() < 0.25 else ()
    for did in state.doors:
        state.doors[did] = rng.random() < 0.5
    for c in state.power:
        state.power[c] = rng.random() < 0.6
    walls = [(x, y) for y in range(m.height) for x in range(m.width) if m.tiles[y][x] == "#"]
    state.holes = set(rng.sample(walls, min(len(walls), rng.randint(0, 3))))
    state.fog = {}
    state.dust = {}
    if haze:
        for p in rng.sample(floor, min(len(floor), 12)):
            (state.fog if rng.random() < 0.5 else state.dust)[p] = 2


@pytest.mark.parametrize("name", MAPS)
@pytest.mark.parametrize("lean", [True, False])
def test_cached_sight_matches_reference(name, lean):
    base = load_config(ROOT / "config" / "default.toml")
    cfg = base.model_copy(update={"rules": base.rules.model_copy(update={"lean": lean})})
    smap = load_map(ROOT / "maps" / f"{name}.toml")
    rng = random.Random(f"{name}:{lean}")
    for trial in range(30):
        state, _ = new_game(smap, cfg, trial)
        _shuffle(state, rng, haze=trial % 2 == 1)
        for side in (CREW, GUARD):
            assert visible_tiles(state, side, cfg.rules) == _ref_visible_tiles(state, side, cfg.rules)
            assert compute_visible_enemies(state, side, cfg.rules) == _ref_visible_enemies(state, side, cfg.rules)
