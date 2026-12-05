"""Heuristic score of a state change from the crew's point of view."""

from __future__ import annotations

from ..engine.cover import covered
from ..engine.events import COMBO_KINDS
from ..engine.stance import unit_sees_unit
from ..engine.state import CREW, GUARD, GameState
from .paths import distance_field, goal_squares

W = {
    "guard_killed": 10.0,
    "guard_wounded": 4.0,
    "crew_killed": -14.0,
    "crew_wounded": -6.0,
    "guard_pinned": 1.0,  # K4: a pin costs the unit 1 AP next turn
    "crew_pinned": -1.5,
    "objective": 40.0,
    "win": 200.0,
    "loss": -200.0,
    "lead_distance": -1.2,
    "mean_distance": -0.3,
    "exposed": -1.5,  # halved when the crew member is in cover from every guard that sees it (K2)
    "venting_zone": -3.0,
    "vacuum": -8.0,
    "environment": 0.0,  # per crew-caused environment change or ability (saboteur style)
    "trick": 0.0,  # per use of one named event kind (trick hunter)
}


def _scaled(**factors: float) -> dict[str, float]:
    return {k: v * factors.get(k, 1.0) for k, v in W.items()}


# Play styles: the same search with different priorities. The point is to see
# whether the game rewards more than one way of playing, not to find the best weights.
PROFILES: dict[str, dict[str, float]] = {
    "balanced": dict(W),
    "cautious": _scaled(crew_killed=2, crew_wounded=2, exposed=2, guard_killed=0.5, guard_wounded=0.5),
    "aggressive": _scaled(guard_killed=2, guard_wounded=2, exposed=0.3),
    "saboteur": {**W, "environment": 3.0},
    "rusher": _scaled(lead_distance=3, mean_distance=3, guard_killed=0, guard_wounded=0, exposed=0.5),
}


def _harm(state: GameState, side: str) -> tuple[int, int]:
    dead = wounded = 0
    for u in state.units(side, alive=False):
        if u.status in ("dead", "gone"):
            dead += 1
        elif u.status == "wounded":
            wounded += 1
    return dead, wounded


def progress(state: GameState, w: dict[str, float] = W) -> float:
    crew = state.units(CREW)
    if not crew:
        return 0.0
    field = distance_field(state, goal_squares(state))
    ds = [field.get(u.pos, 40) for u in crew]
    lead = min(ds) if not state.objective_done else max(ds)
    return w["lead_distance"] * lead + w["mean_distance"] * sum(ds) / len(ds)


def score(before: GameState, after: GameState, rules, w: dict[str, float] = W, events=None, trick: str | None = None) -> float:
    gd0, gw0 = _harm(before, GUARD)
    gd1, gw1 = _harm(after, GUARD)
    cd0, cw0 = _harm(before, CREW)
    cd1, cw1 = _harm(after, CREW)
    v = 0.0
    v += w["guard_killed"] * (gd1 - gd0) + w["guard_wounded"] * (gw1 - gw0 + (gd1 - gd0))
    v += w["crew_killed"] * (cd1 - cd0) + w["crew_wounded"] * (cw1 - cw0 + (cd1 - cd0))
    v += w["guard_pinned"] * sum(1 for u in after.units(GUARD) if u.pinned)
    v += w["crew_pinned"] * sum(1 for u in after.units(CREW) if u.pinned)
    if after.objective_done and not before.objective_done:
        v += w["objective"]
    if after.outcome == "crew_win":
        v += w["win"]
    elif after.outcome == "guard_win":
        v += w["loss"]
    v += progress(after, w)
    breached = set()
    for zone, breaches in after.air_zones():
        if breaches:
            breached |= zone
    for c in after.units(CREW):
        if after.pressure.get(c.pos, 1.0) <= 0:
            v += w["vacuum"]
        elif c.pos in breached:
            v += w["venting_zone"]
    guards = after.units(GUARD)
    for c in after.units(CREW):
        seen_by = [
            g for g in guards
            if unit_sees_unit(after, g, c, rules) and abs(g.pos[0] - c.pos[0]) + abs(g.pos[1] - c.pos[1]) <= 12
        ]
        if seen_by:
            safe = rules.cover and all(covered(after, g.pos, c.pos) is not None for g in seen_by)
            v += w["exposed"] * (0.5 if safe else 1.0)
    if events and (w["environment"] or (trick and w["trick"])):
        crew_ids = {u.id for u in after.units(CREW, alive=False)}
        for e in events:
            actor = e.actor
            if e.actor and (e.actor.startswith("grenade.") or e.actor.startswith("decoy.")):
                actor = e.actor.split(".")[1]
            if actor not in crew_ids:
                continue
            if e.kind in COMBO_KINDS:
                v += w["environment"]
            if trick and e.kind.value == trick:
                v += w["trick"]
    return v
