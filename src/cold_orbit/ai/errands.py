"""Errands: multi-turn jobs for one crew member (walk to a console and switch it, walk
to a wall and blow it). A one-turn search cannot value the walk, because the switch or
the hole pays off a turn or two later. The planner offers each errand as a candidate,
and its evaluator keeps the unit on the errand in the follow-up turns it rolls out, so
the payoff is scored against the detour (issue #151, `docs/tuning-log.md`)."""

from __future__ import annotations

from dataclasses import dataclass

from ..engine.abilities import has_ability
from ..engine.actions import (
    Interact,
    Move,
    Plan,
    PlantCharge,
    charge_requirement,
    interact_requirement,
    unit_ap,
)
from ..engine.grid import DIRS4, Pos, add, cheb
from ..engine.state import CHARGE, GameState
from ..engine.view import SideView
from .options import reachable
from .paths import distance_field, goal_squares, path_to


@dataclass(frozen=True, slots=True)
class Errand:
    """Set `feature` to `value` (a switch), or plant a charge on `wall` (feature left empty)."""

    feature: str = ""
    value: str = ""
    wall: Pos | None = None

    @property
    def text(self) -> str:
        return f"charge {self.wall}" if self.wall else f"{self.feature} {self.value}"


def errand_done(s: GameState, er: Errand) -> bool:
    if er.wall is not None:
        return er.wall in s.holes or any(
            x.kind == CHARGE and x.present and x.pos == er.wall for x in s.entities.values()
        )
    if er.feature == "gravity":
        return s.gravity == (er.value == "on")
    circ = er.feature.split(":", 1)[1]
    return s.power.get(circ, True) == (er.value == "on")


def _action(er: Errand):
    return PlantCharge(er.wall) if er.wall is not None else Interact(er.feature, er.value)


def _can_do(view: SideView, uid: str, er: Errand, at: Pos) -> bool:
    s = view.state
    if er.wall is not None:
        return charge_requirement(s, er.wall, at) is None
    return interact_requirement(s, s.entities[uid], er.feature, er.value, at, view.cfg) is None


def _stands(view: SideView, uid: str, er: Errand, radius: int) -> tuple[Pos, ...]:
    """Floor squares from which the unit could do the errand."""
    s = view.state
    if er.wall is not None:
        return tuple(add(er.wall, d) for d in DIRS4 if s.air_tile(add(er.wall, d)) and charge_requirement(s, er.wall, add(er.wall, d)) is None)
    con = s.map.consoles[er.feature].pos
    return tuple(
        p
        for p in s.map.floor_positions()
        if cheb(p, con) <= radius and _can_do(view, uid, er, p)
    )


def unit_errands(view: SideView, uid: str, limit: int) -> list[Errand]:
    """Errands open to `uid`: flip the gravity switch or a power panel (engineer), and
    blow an interior wall that is a shortcut of more than `shortcut` squares towards the
    goal (anyone with a charge). Nearest first."""
    s = view.state
    cfg = view.cfg
    e = s.entities[uid]
    out: list[Errand] = []
    if has_ability(e, "control", cfg):
        if "gravity" in s.map.consoles:
            out.append(Errand("gravity", "off" if s.gravity else "on"))
        for cid in sorted(s.map.consoles):
            if cid.startswith("power:"):
                on = s.power.get(cid.split(":", 1)[1], True)
                out.append(Errand(cid, "off" if on else "on"))
    if e.charges and has_ability(e, "breach_charge", cfg):
        goal = distance_field(s, goal_squares(s))
        for w in sorted(set(s.map.floor_positions())):
            for d in DIRS4:
                wall = add(w, d)
                beyond = add(wall, d)
                if (
                    s.map.in_bounds(wall)
                    and not s.map.is_hull(wall)
                    and s.map.in_bounds(beyond)
                    and s.air_tile(beyond)
                    and charge_requirement(s, wall, w) is None
                    and goal.get(beyond, 999) + 4 < goal.get(w, 999)
                ):
                    out.append(Errand(wall=wall))
        out = list(dict.fromkeys(out))
    here = e.pos
    ranked = []
    for er in out:
        stands = _stands(view, uid, er, 8)
        if not stands:
            continue
        dist = distance_field(s, stands).get(here)
        if dist is not None:
            ranked.append((dist, er.text, er))
    ranked.sort(key=lambda t: (t[0], t[1]))
    return [er for _d, _t, er in ranked[:limit]]


def errand_slots(view: SideView, uid: str, er: Errand) -> tuple | None:
    """One turn of the errand: walk towards the nearest square it can be done from and,
    once there with AP to spare, do it. None if the unit cannot make progress."""
    s = view.state
    cfg = view.cfg
    beats = cfg.rules.beats
    u = s.entities[uid]
    ap = min(unit_ap(u, cfg), beats)
    if ap <= 0 or errand_done(s, er):
        return None
    stands = _stands(view, uid, er, 8)
    if not stands:
        return None
    field = distance_field(s, stands)
    slots: list = [None] * beats
    at = u.pos
    walks = u.walks(s.gravity)
    blockers = {e.pos for e in s.units(view.side) if e.id != uid}
    for b in range(ap):
        if _can_do(view, uid, er, at):
            slots[b] = _action(er)
            if er.wall is not None and b + 1 < ap:
                slots[b + 1] = _step_clear(view, at, er.wall, blockers)
            return tuple(slots)
        if not walks and b > 0:
            break
        parent = reachable(view, at)
        dests = [p for p in parent if p != at and p not in blockers]
        if not dests:
            break
        best = min(dests, key=lambda p: (field.get(p, 999), len(path_to(parent, p)), p))
        if field.get(best, 999) >= field.get(at, 999):
            break
        slots[b] = Move(tuple(path_to(parent, best)))
        at = best if walks else at
    return tuple(slots) if any(a is not None for a in slots) else None


def _step_clear(view: SideView, at: Pos, wall: Pos, blockers: set[Pos]) -> Move | None:
    """X4: after planting, a move out of the coming blast (the nearest square clear of it)."""
    radius = view.cfg.rules.blast_radius
    parent = reachable(view, at)
    clear = [p for p in parent if p != at and p not in blockers and cheb(p, wall) > radius]
    if not clear:
        return None
    best = min(clear, key=lambda p: (len(path_to(parent, p)), p))
    return Move(tuple(path_to(parent, best)))


def apply_errands(view: SideView, plan: Plan, errands: dict[str, Errand]) -> Plan:
    """`plan` with each unit that still has an unfinished errand following it."""
    out = dict(plan)
    for uid, er in errands.items():
        u = view.state.entities.get(uid)
        if u is None or not u.alive:
            continue
        slots = errand_slots(view, uid, er)
        if slots is not None:
            out[uid] = slots
    return out
