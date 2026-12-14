"""Stance (rules B1 to B7): standing, crouching and prone.

Pure geometry over the state. Stance belongs to the entity, never to a side.
"""

from __future__ import annotations

from typing import Any

from ..config import Rules
from . import vision
from .actions import Stance
from .context import Ctx
from .cover import cover_dirs
from .events import EK
from .grid import Pos, add, cheb
from .state import PRONE, STAND, Entity, GameState


def screen_square(state: GameState, unit: Entity, other: Pos) -> Pos | None:
    """B5: the low cover (low wall, crate, or console) screening a crouched or prone
    `unit` from square `other`, or None. The cover must be orthogonally next to the
    unit, inside the K2 cone that faces `other`, and `other` must be at least two
    squares away. When two squares qualify, the lowest (x, y) is returned.
    F6: a stunned unit keeps no screen."""
    if unit.stance == STAND or unit.stunned or cheb(unit.pos, other) < 2:
        return None
    found = [add(unit.pos, d) for d in cover_dirs(other, unit.pos) if state.low_cover(add(unit.pos, d))]
    return min(found) if found else None


def screened_between(state: GameState, a: Entity, b: Pos, rules: Rules) -> bool:
    """B5: true if `a` is screened from square `b` (so neither sees the other)."""
    return rules.stance and screen_square(state, a, b) is not None


def _sees_from(
    state: GameState,
    viewer: Entity,
    origin: Pos,
    target: Entity,
    rules: Rules,
    keys=None,
    clear: bool | None = None,
) -> bool:
    """`clear` is the line-of-sight result from `origin`, when the caller already has it."""
    if clear is None:
        clear = vision.unit_can_see(state, viewer, target.pos, rules, origin=origin, keys=keys)
    if not clear:
        return False
    if not rules.stance:
        return True
    if target.stance == PRONE and cheb(origin, target.pos) > rules.prone_sight_range:
        return False
    return screen_square(state, target, origin) is None


def unit_sees_unit(
    state: GameState, viewer: Entity, target: Entity, rules: Rules, keys=None, leans: dict | None = None
) -> bool:
    """Line of sight between two units: I1 plus screening (B5), prone (B6), peeking round corners (Y3) and optic links (U3).

    `keys` (from `vision.sight_keys`) and `leans` (a dict filled with `vision.lean_origins`
    by square) save recomputing them when checking many pairs on one unchanged state."""
    vpos = viewer.pos
    tpos = target.pos
    dx = vpos[0] - tpos[0]
    dy = vpos[1] - tpos[1]
    dist = max(dx if dx >= 0 else -dx, dy if dy >= 0 else -dy)
    if dist > vision.sight_range(state, vpos, tpos, rules):
        return False
    if rules.stance and target.stance == PRONE and dist > rules.prone_sight_range:
        return False
    direct = vision.unit_can_see(state, viewer, tpos, rules, keys=keys)
    if _sees_from(state, viewer, vpos, target, rules, keys, clear=direct):
        return True
    if not rules.lean or direct:
        return False
    if leans is None:
        origins = vision.lean_origins(state, vpos)
    else:
        cached = leans.get(vpos)
        if cached is None:
            cached = leans[vpos] = vision.lean_origins(state, vpos)
        origins = cached
    for lp in origins:
        if _sees_from(state, viewer, lp, target, rules, keys):
            return True
    return False


def set_stance(ctx: Ctx, e: Entity, stance: str, causes: tuple[int | None, ...] = ()) -> None:
    """B2, B3: set a stance (never toggles) and emit the change, if any."""
    if e.stance == stance:
        return
    old = e.stance
    e.stance = stance
    extra: dict[str, Any] = {"from": old, "to": stance}
    ctx.emit(EK.STANCE_CHANGED, actor=e.id, pos=e.pos, caused_by=causes, **extra)


def phase_stance(ctx: Ctx) -> None:
    """B3: Stance actions take effect in phase 1."""
    if not ctx.r.stance:
        return
    for uid, act in ctx.acting(Stance):
        set_stance(ctx, ctx.s.entities[uid], act.stance, ctx.act_causes(uid))
