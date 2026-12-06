"""Shared campaign resolution context and small state-mutation helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import CampaignConfig
from .events import CK, CampaignEvent
from .rng import pick, roll
from .state import CampaignState, CrewMember


class CampaignError(ValueError):
    """An action the rules do not allow in this state."""


@dataclass(slots=True)
class Ctx:
    s: CampaignState
    cc: CampaignConfig
    events: list[CampaignEvent] = field(default_factory=list)

    def emit(self, kind: CK, text: str = "", caused_by: tuple[int, ...] | int | None = None, **data: Any) -> int:
        s = self.s
        cb = () if caused_by is None else (caused_by,) if isinstance(caused_by, int) else tuple(caused_by)
        ev = CampaignEvent(s.next_event_id, s.day, kind, text, data, cb)
        s.next_event_id += 1
        self.events.append(ev)
        return ev.id

    def stat(self, key: str, n: int = 1) -> None:
        self.s.stats[key] = self.s.stats.get(key, 0) + n


def member(s: CampaignState, cid: str) -> CrewMember | None:
    return next((m for m in s.crew if m.id == cid), None)


def credits(ctx: Ctx, n: int, cause: int | None, source: str = "") -> None:
    ctx.s.credits += n
    if n > 0 and source:
        ctx.stat(f"income:{source}", n)
    ctx.emit(CK.CREDITS, f"{n:+d} cr.", caused_by=cause, delta=n)


def rep(ctx: Ctx, faction: str | None, n: int, cause: int | None) -> None:
    s, r = ctx.s, ctx.cc.rules
    if faction is None or n == 0:
        return
    before = s.rep.get(faction, 0)
    s.rep[faction] = max(r.rep_min, min(r.rep_max, before + n))
    d = s.rep[faction] - before
    if d:
        ctx.emit(CK.REP, f"{ctx.cc.factions[faction].short} {d:+d}.", caused_by=cause, faction=faction, delta=d)


def wound(ctx: Ctx, cause: int, i: int) -> None:
    """E6, C2: a fit crew member is wounded; with none fit, a wounded one dies."""
    s, r = ctx.s, ctx.cc.rules
    fit = [m for m in s.crew if m.status == "ok"]
    pool = fit or [m for m in s.crew if m.status == "wounded"]
    if not pool:
        return
    m = pick(s.seed, pool, None, "wound", s.legs, s.next_event_id, i)
    if m.status == "ok":
        m.status, m.heal_day = "wounded", s.day + r.heal_days
        ctx.stat("wounds")
        ctx.emit(CK.WOUNDED, f"{m.name} is wounded.", caused_by=cause, crew=m.id)
    else:
        m.status, m.heal_day = "dead", None
        ctx.stat("deaths")
        ev = ctx.emit(CK.KILLED, f"{m.name} is dead.", caused_by=cause, crew=m.id)
        if not s.living():
            over(ctx, "campaign_loss", "the whole crew is dead", ev)


def mission_seed(s: CampaignState, *keys: object) -> int:
    return int(roll(s.seed, "mission", *keys) * 2**31)


def over(ctx: Ctx, outcome: str, reason: str, cause: int | None) -> None:
    s = ctx.s
    s.outcome, s.outcome_reason = outcome, reason
    s.encounter = None
    ctx.emit(CK.OVER, reason, caused_by=cause, outcome=outcome)
