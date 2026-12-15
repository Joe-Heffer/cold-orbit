"""Stance (rules B1 to B7): standing, crouching and prone.

Stance belongs to the entity, never to a side. How stance limits sight (B5, B6)
lives in `vision`.
"""

from __future__ import annotations

from typing import Any

from .actions import Stance
from .context import Ctx
from .events import EK
from .state import Entity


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
