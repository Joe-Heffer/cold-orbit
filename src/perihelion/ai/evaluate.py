"""Heuristic score of a state change from the crew's point of view."""

from __future__ import annotations

from ..engine.state import CREW, GUARD, GameState
from ..engine.vision import can_see
from .paths import distance_field, goal_squares

W = {
    "guard_killed": 10.0,
    "guard_wounded": 4.0,
    "crew_killed": -14.0,
    "crew_wounded": -6.0,
    "objective": 40.0,
    "win": 200.0,
    "loss": -200.0,
    "lead_distance": -1.2,
    "mean_distance": -0.3,
    "exposed": -1.5,
    "venting_zone": -3.0,
    "vacuum": -8.0,
}


def _harm(state: GameState, side: str) -> tuple[int, int]:
    dead = wounded = 0
    for u in state.units(side, alive=False):
        if u.status in ("dead", "gone"):
            dead += 1
        elif u.status == "wounded":
            wounded += 1
    return dead, wounded


def progress(state: GameState) -> float:
    crew = state.units(CREW)
    if not crew:
        return 0.0
    field = distance_field(state, goal_squares(state))
    ds = [field.get(u.pos, 40) for u in crew]
    lead = min(ds) if not state.objective_done else max(ds)
    return W["lead_distance"] * lead + W["mean_distance"] * sum(ds) / len(ds)


def score(before: GameState, after: GameState, rules) -> float:
    gd0, gw0 = _harm(before, GUARD)
    gd1, gw1 = _harm(after, GUARD)
    cd0, cw0 = _harm(before, CREW)
    cd1, cw1 = _harm(after, CREW)
    v = 0.0
    v += W["guard_killed"] * (gd1 - gd0) + W["guard_wounded"] * (gw1 - gw0 + (gd1 - gd0))
    v += W["crew_killed"] * (cd1 - cd0) + W["crew_wounded"] * (cw1 - cw0 + (cd1 - cd0))
    if after.objective_done and not before.objective_done:
        v += W["objective"]
    if after.outcome == "crew_win":
        v += W["win"]
    elif after.outcome == "guard_win":
        v += W["loss"]
    v += progress(after)
    breached = set()
    for zone, breaches in after.air_zones():
        if breaches:
            breached |= zone
    for c in after.units(CREW):
        if after.pressure.get(c.pos, 1.0) <= 0:
            v += W["vacuum"]
        elif c.pos in breached:
            v += W["venting_zone"]
    guards = after.units(GUARD)
    for c in after.units(CREW):
        if any(can_see(after, g.pos, c.pos, rules) and abs(g.pos[0] - c.pos[0]) + abs(g.pos[1] - c.pos[1]) <= 12 for g in guards):
            v += W["exposed"]
    return v
