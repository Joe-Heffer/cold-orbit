"""Line of sight, darkness and what each side knows."""

from __future__ import annotations

from ..config import Rules
from .events import EK
from .grid import Pos, cheb, line
from .stance import screen_square, unit_sees_unit
from .state import SIDES, GameState, other


def sight_range(state: GameState, a: Pos, b: Pos, rules: Rules) -> int:
    if state.lit(a) and state.lit(b):
        return rules.sight_range
    return rules.dark_sight_range


def _clear(state: GameState, pts: tuple[Pos, ...]) -> bool:
    for p in pts[1:-1]:
        if state.opaque(p):
            return False
    return True


def can_see(state: GameState, a: Pos, b: Pos, rules: Rules) -> bool:
    """Symmetric line of sight: can_see(a, b) == can_see(b, a)."""
    if a == b:
        return True
    d = cheb(a, b)
    if d > sight_range(state, a, b, rules):
        return False
    if d > 1 and (a in state.fog or a in state.dust or b in state.fog or b in state.dust):
        return False
    return _clear(state, line(a, b)) or _clear(state, line(b, a))


def visible_tiles(state: GameState, side: str, rules: Rules) -> frozenset[Pos]:
    """Squares any living unit of `side` can see. Enemy units on these squares may
    still be hidden by stance (B5, B6); see `compute_visible_enemies`."""
    out: set[Pos] = set()
    r = max(rules.sight_range, rules.dark_sight_range)
    m = state.map
    for u in state.units(side):
        ux, uy = u.pos
        for y in range(max(0, uy - r), min(m.height, uy + r + 1)):
            for x in range(max(0, ux - r), min(m.width, ux + r + 1)):
                p = (x, y)
                if p in out:
                    continue
                if can_see(state, u.pos, p, rules):
                    if rules.stance and screen_square(state, u, p) is not None:
                        continue  # B5: a screened unit cannot see past its low wall
                    out.add(p)
    return frozenset(out)


def seen_by(state: GameState, side: str, pos: Pos, rules: Rules) -> bool:
    return any(can_see(state, u.pos, pos, rules) for u in state.units(side))


def compute_visible_enemies(state: GameState, side: str, rules: Rules) -> set[str]:
    out = set()
    watchers = state.units(side)
    for e in state.units(other(side)):
        if any(unit_sees_unit(state, w, e, rules) for w in watchers):
            out.add(e.id)
    return out


def refresh_knowledge(state: GameState, rules: Rules, emit=None, beat: int = 0) -> None:
    """Update each side's visible set and last known positions.

    `emit(kind, target, pos, side)` is called for sightings when given."""
    for side in SIDES:
        k = state.knowledge[side]
        now = compute_visible_enemies(state, side, rules)
        for eid in sorted(now - k.visible):
            if emit:
                emit(EK.SPOTTED, eid, state.entities[eid].pos, side)
        for eid in sorted(k.visible - now):
            e = state.entities[eid]
            if not e.alive:
                continue
            if emit:
                last = k.last_known.get(eid, (e.pos, state.turn, beat))[0]
                emit(EK.LOST_SIGHT, eid, last, side)
        for eid in now:
            k.last_known[eid] = (state.entities[eid].pos, state.turn, beat)
        # deaths seen happen in sight; a body seen counts as known dead
        for e in state.units(other(side), alive=False):
            if e.id in k.known_dead:
                continue
            if e.status == "gone" and e.id in k.visible:
                k.known_dead.add(e.id)
            elif e.status == "dead" and seen_by(state, side, e.pos, rules):
                k.known_dead.add(e.id)
        for eid in list(k.last_known):
            if eid in k.known_dead:
                del k.last_known[eid]
        k.visible = now
