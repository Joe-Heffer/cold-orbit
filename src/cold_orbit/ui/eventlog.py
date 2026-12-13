"""Which events a side gets to see during playback."""

from __future__ import annotations

from ..engine.events import EK, Event, describe
from ..engine.state import UNIT, GameState

GLOBAL = {EK.GRAVITY_CHANGED, EK.POWER_CHANGED, EK.WALL_BREACHED, EK.MISSION_END, EK.OBJECTIVE, EK.JOB_OFFERED}
HIDDEN = {EK.NOISE}


def visible_to(ev: Event, side: str | None, state: GameState, tiles: frozenset) -> bool:
    if side is None:
        return ev.kind not in HIDDEN
    if ev.kind in HIDDEN:
        return False
    if ev.kind in (EK.HEARD, EK.SPOTTED, EK.LOST_SIGHT, EK.CACHE_NOTICED):
        return ev.data.get("side") == side
    if ev.kind in GLOBAL:
        return True
    own = {u.id for u in state.units(side, alive=False)}
    if ev.actor in own or ev.target in own:
        return True
    if ev.actor and any(ev.actor.startswith(p) and ev.actor.split(".")[1] in own for p in ("grenade.", "decoy.", "charge.")):
        return True
    # B5, B6: an enemy on a visible square can still be hidden by its stance.
    who = state.entities.get(ev.actor or ev.target or "")
    k = state.knowledge.get(side)
    if who is not None and who.kind == UNIT and who.alive and k is not None and who.id not in k.visible:
        return False
    return ev.pos is not None and ev.pos in tiles


def side_text(ev: Event, side: str | None) -> str:
    if ev.kind == EK.HEARD and side is not None:
        x0, y0, x1, y1 = ev.data["area"]
        where = f"({x0},{y0})" if (x0, y0) == (x1, y1) else f"({x0},{y0})–({x1},{y1})"
        return f"heard {ev.data.get('noise')} near {where}"
    return describe(ev)


def dodged_shot_ids(events, side_of: dict[str, str]) -> dict[int, str]:
    """S2: plain and banked shots aimed at a square that an enemy of the shooter walked
    off in the same beat (a dodge), as {shot event id: shooter's side}. Reads events
    only: a MOVED event's `from` is the mover's square at the start of phase 2."""
    left: dict[tuple[int, int], dict[tuple, set[str]]] = {}
    for e in events:
        if e.kind == EK.MOVED and e.actor and "from" in e.data:
            sq = tuple(e.data["from"])
            left.setdefault((e.turn, e.beat), {}).setdefault(sq, set()).add(e.actor)
    out: dict[int, str] = {}
    for e in events:
        if e.kind not in (EK.SHOT, EK.BANK_SHOT) or "aim" not in e.data:
            continue
        side = side_of.get(e.actor or "")
        movers = left.get((e.turn, e.beat), {}).get(tuple(e.data["aim"]), set())
        if side and any(side_of.get(m) not in (None, side) for m in movers):
            out[e.id] = side
    return out
