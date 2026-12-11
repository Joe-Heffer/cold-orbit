"""Heuristic score of a state change from the crew's point of view."""

from __future__ import annotations

from ..engine.cover import covered
from ..engine.events import COMBO_KINDS, EK
from ..engine.stance import unit_sees_unit
from ..engine.state import CREW, GUARD, GameState
from .paths import distance_field, goal_squares, side_squares

W = {
    "guard_killed": 10.0,
    "guard_wounded": 4.0,
    "crew_killed": -14.0,
    "crew_wounded": -6.0,
    "guard_pinned": 1.0,  # K4: a pin costs the unit 1 AP next turn
    "crew_pinned": -1.5,
    # F4: per unit stunned this turn. A stun costs the unit up to `flash_beats` beats and
    # its cover; the one-turn search sees little of that because sampled guards forget
    # where the crew was, so without this the crew bot never flashes a room (issue #87).
    "guard_stunned": 4.0,
    "crew_stunned": -4.0,
    "objective": 40.0,
    # O3, O4: side jobs. The default crew ignores them, so the tuning panel's numbers do
    # not move; the looter profile chases them (2026-12-07 in docs/tuning-log.md).
    "loot": 0.0,  # O3: per cache held by a living crew member (lost again if the carrier dies)
    "transmitter": 0.0,  # O4: transmitter planted by a living crew member
    "side_distance": 0.0,  # O3, O4: per square between the crew and the nearest open side job (looter)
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
    # Greedy for side jobs: walks to every cache and the transmitter point. Measures what greed costs.
    "looter": {**W, "loot": 60.0, "transmitter": 40.0, "side_distance": -3.0},
}


def _harm(units) -> tuple[int, int]:
    dead = wounded = 0
    for u in units:
        if u.status in ("dead", "gone"):
            dead += 1
        elif u.status == "wounded":
            wounded += 1
    return dead, wounded


def progress(state: GameState, w: dict[str, float] = W, crew=None) -> float:
    crew = state.units(CREW) if crew is None else crew
    if not crew:
        return 0.0
    field = distance_field(state, goal_squares(state))
    ds = [field.get(u.pos, 40) for u in crew]
    lead = min(ds) if not state.objective_done else max(ds)
    return w["lead_distance"] * lead + w["mean_distance"] * sum(ds) / len(ds)


def wants_side_jobs(w: dict[str, float] | None) -> bool:
    """Whether a crew with these weights cares about side jobs (O3, O4) at all."""
    return bool(w) and any(w[k] for k in ("loot", "transmitter", "side_distance"))


def side_value(state: GameState, w: dict[str, float] = W, crew=None) -> float:
    """O3, O4: side jobs count only while the crew member responsible is alive (O5)."""
    if not (w["loot"] or w["transmitter"] or w["side_distance"]):
        return 0.0
    if not state.loot and state.transmitter is None and not w["side_distance"]:
        return 0.0
    crew = state.units(CREW) if crew is None else crew
    alive = {u.id for u in crew}
    v = w["loot"] * sum(1 for who in state.loot.values() if who in alive)
    if state.transmitter in alive:
        v += w["transmitter"]
    if w["side_distance"]:
        ds = [
            distance_field(state, sq).get(u.pos, 40)
            for u in crew
            if (sq := side_squares(state, u.id))
        ]
        if ds:
            v += w["side_distance"] * min(ds)
    return v


def score(before: GameState, after: GameState, rules, w: dict[str, float] = W, events=None, trick: str | None = None) -> float:
    gd0, gw0 = _harm(before.units(GUARD, alive=False))
    cd0, cw0 = _harm(before.units(CREW, alive=False))
    guards_all = after.units(GUARD, alive=False)
    crew_all = after.units(CREW, alive=False)
    gd1, gw1 = _harm(guards_all)
    cd1, cw1 = _harm(crew_all)
    guards = [u for u in guards_all if u.alive]
    crew = [u for u in crew_all if u.alive]

    v = 0.0
    v += w["guard_killed"] * (gd1 - gd0) + w["guard_wounded"] * (gw1 - gw0 + (gd1 - gd0))
    v += w["crew_killed"] * (cd1 - cd0) + w["crew_wounded"] * (cw1 - cw0 + (cd1 - cd0))
    v += w["guard_pinned"] * sum(1 for u in guards if u.pinned)
    v += w["crew_pinned"] * sum(1 for u in crew if u.pinned)
    if after.objective_done and not before.objective_done:
        v += w["objective"]
    if after.outcome == "crew_win":
        v += w["win"]
    elif after.outcome == "guard_win":
        v += w["loss"]
    v += progress(after, w, crew)
    v += side_value(after, w, crew) - side_value(before, w)
    breached: set = set()
    if after.has_breaches():
        for zone, breaches in after.air_zones():
            if breaches:
                breached |= zone
    for c in crew:
        if after.pressure.get(c.pos, 1.0) <= 0:
            buffered = rules.suit_air > 0 and c.vacuum_beats < rules.suit_air
            v += w["vacuum"] * (0.5 if buffered else 1.0)
        elif breached and c.pos in breached:
            v += w["venting_zone"]
    for c in crew:
        cx, cy = c.pos
        seen_by = [
            g for g in guards
            if abs(g.pos[0] - cx) + abs(g.pos[1] - cy) <= 12 and unit_sees_unit(after, g, c, rules)
        ]
        if seen_by:
            safe = rules.cover and all(covered(after, g.pos, c.pos) is not None for g in seen_by)
            v += w["exposed"] * (0.5 if safe else 1.0)
    if events and (w["guard_stunned"] or w["crew_stunned"]):
        for e in events:
            if e.kind == EK.STUNNED:
                u = after.entities.get(e.target)
                if u is not None:
                    v += w["guard_stunned"] if u.side == GUARD else w["crew_stunned"]
    if events and (w["environment"] or (trick and w["trick"])):
        crew_ids = {u.id for u in crew_all}
        for e in events:
            actor = e.actor
            if e.actor and (e.actor.startswith("grenade.") or e.actor.startswith("decoy.") or e.actor.startswith("charge.")):
                actor = e.actor.split(".")[1]
            if actor not in crew_ids:
                continue
            if e.kind in COMBO_KINDS:
                v += w["environment"]
            if trick and e.kind.value == trick:
                v += w["trick"]
    return v
