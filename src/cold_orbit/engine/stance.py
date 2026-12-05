"""Stance (rules B1 to B7): standing, crouching and prone.

Pure geometry over the state. Stance belongs to the entity, never to a side.
"""

from __future__ import annotations

from ..config import Rules
from .actions import Stance
from .context import Ctx
from .cover import cover_dirs
from .events import EK
from .grid import Pos, add, cheb
from .state import PRONE, STAND, Entity, GameState


def screen_square(state: GameState, unit: Entity, other: Pos) -> Pos | None:
    """B5: the low wall screening a crouched or prone `unit` from square `other`,
    or None. The wall must be orthogonally next to the unit, inside the K2 cone that
    faces `other`, and `other` must be at least two squares away. When two walls
    qualify, the lowest (x, y) is returned, so the result is fixed."""
    if unit.stance == STAND or cheb(unit.pos, other) < 2:
        return None
    found = [add(unit.pos, d) for d in cover_dirs(other, unit.pos) if state.low_wall(add(unit.pos, d))]
    return min(found) if found else None


def screened_between(state: GameState, a: Entity, b: Pos, rules: Rules) -> bool:
    """B5: true if `a` is screened from square `b` (so neither sees the other)."""
    return rules.stance and screen_square(state, a, b) is not None


def unit_sees_unit(state: GameState, viewer: Entity, target: Entity, rules: Rules) -> bool:
    """Line of sight between two units: I1 plus screening (B5) and prone (B6)."""
    from .vision import can_see

    if not can_see(state, viewer.pos, target.pos, rules):
        return False
    if not rules.stance:
        return True
    if target.stance == PRONE and cheb(viewer.pos, target.pos) > rules.prone_sight_range:
        return False
    if screen_square(state, viewer, target.pos) is not None:
        return False
    return screen_square(state, target, viewer.pos) is None


def set_stance(ctx: Ctx, e: Entity, stance: str, causes: tuple[int | None, ...] = ()) -> None:
    """B2, B3: set a stance (never toggles) and emit the change, if any."""
    if e.stance == stance:
        return
    old = e.stance
    e.stance = stance
    ctx.emit(EK.STANCE_CHANGED, actor=e.id, pos=e.pos, caused_by=causes, **{"from": old, "to": stance})


def phase_stance(ctx: Ctx) -> None:
    """B3: Stance actions take effect in phase 1."""
    if not ctx.r.stance:
        return
    for uid, act in ctx.acting(Stance):
        set_stance(ctx, ctx.s.entities[uid], act.stance, ctx.act_causes(uid))
