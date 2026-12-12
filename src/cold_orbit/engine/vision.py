"""Line of sight, darkness and what each side knows."""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from ..config import Rules
from .events import EK
from .grid import Pos, line, square_block
from .stance import unit_sees_unit
from .state import (
    DOOR,
    OPTIC_LINK,
    PIPE,
    SIDES,
    WALL,
    WINDOW,
    Entity,
    GameState,
    NoiseMarker,
    StaticMap,
    other,
)


def sight_range(state: GameState, a: Pos, b: Pos, rules: Rules) -> int:
    if state.all_lit() or (state.lit(a) and state.lit(b)):
        return rules.sight_range
    return rules.dark_sight_range


def _ray_clear_static(
    smap: StaticMap,
    open_doors: frozenset[Pos],
    interior_holes: frozenset[Pos],
    pts: tuple[Pos, ...],
) -> bool:
    if len(pts) <= 2:
        return True
    tiles = smap.tiles
    w, h = smap.width, smap.height
    for p in pts[1:-1]:
        if interior_holes and p in interior_holes:
            continue
        x, y = p
        if not (0 <= x < w and 0 <= y < h):
            return False
        c = tiles[y][x]
        if c == WALL or c == PIPE or c == WINDOW:
            return False
        if c == DOOR and p not in open_doors:
            return False
    return True


@lru_cache(maxsize=65536)
def _los_clear_cached(
    smap: StaticMap,
    doors_key: tuple[bool, ...],
    holes_key: frozenset[Pos],
    a: Pos,
    b: Pos,
) -> bool:
    open_doors = frozenset(
        smap.doors[did] for did, is_open in zip(smap.door_ids, doors_key, strict=True) if is_open
    )
    interior_holes = frozenset(p for p in holes_key if not smap.is_hull(p)) if holes_key else frozenset()
    return _ray_clear_static(smap, open_doors, interior_holes, line(a, b)) or _ray_clear_static(
        smap, open_doors, interior_holes, line(b, a)
    )


def _clear(state: GameState, pts: tuple[Pos, ...]) -> bool:
    if len(pts) <= 2:
        return True
    m = state.map
    tiles = m.tiles
    w, h = m.width, m.height
    holes = state.holes
    doors = state.doors
    door_at = m.door_at
    fog = state.fog
    dust = state.dust
    for p in pts[1:-1]:
        if fog and p in fog:
            return False
        if dust and p in dust:
            return False
        if holes and p in holes and not m.is_hull(p):
            continue
        x, y = p
        if not (0 <= x < w and 0 <= y < h):
            return False
        c = tiles[y][x]
        if c == WALL or c == PIPE or c == WINDOW:
            return False
        if c == DOOR and not doors[door_at[p]]:
            return False
    return True


def can_see(state: GameState, a: Pos, b: Pos, rules: Rules, haze: bool = True) -> bool:
    """Symmetric line of sight: can_see(a, b) == can_see(b, a).

    `haze=False` ignores fog, smoke and dust (U3: an optic link sees through them)."""
    if a == b:
        return True
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    d = dx if dx >= 0 else -dx
    ay = dy if dy >= 0 else -dy
    if ay > d:
        d = ay
    limit = rules.sight_range if (state.all_lit() or (state.lit(a) and state.lit(b))) else rules.dark_sight_range
    if d > limit:
        return False
    fog = state.fog if haze else None
    dust = state.dust if haze else None
    if not fog and not dust:
        if d <= 1:
            return True
        if b < a:
            a, b = b, a
        return _los_clear_cached(state.map, state.doors_key(), state.holes_key(), a, b)
    if d > 1 and ((fog and (a in fog or b in fog)) or (dust and (a in dust or b in dust))):
        return False
    return _clear(state, line(a, b)) or _clear(state, line(b, a))


def unit_can_see(state: GameState, viewer: Entity, p: Pos, rules: Rules, origin: Pos | None = None) -> bool:
    """I1, U3: what one unit sees. An optic link sees through fog, smoke and dust, so
    sight is no longer symmetric: a unit with one in smoke sees out, nobody sees in."""
    return can_see(state, viewer.pos if origin is None else origin, p, rules, haze=OPTIC_LINK not in viewer.augments)


def observers(state: GameState, side: str) -> list[Entity]:
    """Living units of `side` that can see. F5: a stunned unit sees nothing."""
    return [u for u in state.units(side) if not u.stunned]


def visible_tiles(state: GameState, side: str, rules: Rules) -> frozenset[Pos]:
    """Squares any living unit of `side` can see (including peeking round corners, Y3).
    Peeking never extends sight range beyond `sight_range` from the unit's own square.
    Enemy units on these squares may still be hidden by stance (B5, B6); see `compute_visible_enemies`."""
    out: set[Pos] = set()
    r = max(rules.sight_range, rules.dark_sight_range)
    m = state.map
    w, h = m.width, m.height
    for u in observers(state, side):
        ux, uy = u.pos
        lean_pts = tuple(lp for lp in state.lean_squares(u.pos) if not state.opaque(lp)) if rules.lean else ()
        y0 = max(0, uy - r)
        y1 = min(h, uy + r + 1)
        x0 = max(0, ux - r)
        x1 = min(w, ux + r + 1)
        for y in range(y0, y1):
            for x in range(x0, x1):
                p = (x, y)
                if p in out:
                    continue
                if unit_can_see(state, u, p, rules):
                    out.add(p)
                elif lean_pts and max(abs(ux - x), abs(uy - y)) <= sight_range(state, u.pos, p, rules):
                    if any(unit_can_see(state, u, p, rules, origin=lp) for lp in lean_pts):
                        out.add(p)
    return frozenset(out)


def first_seer(state: GameState, side: str, pos: Pos, rules: Rules) -> Entity | None:
    """The first unit of `side` (in id order) that can see `pos`, peeking included (Y3)."""
    for u in sorted(observers(state, side), key=lambda e: e.id):
        if unit_can_see(state, u, pos, rules):
            return u
        if rules.lean and max(abs(u.pos[0] - pos[0]), abs(u.pos[1] - pos[1])) <= sight_range(state, u.pos, pos, rules):
            for lp in state.lean_squares(u.pos):
                if not state.opaque(lp) and unit_can_see(state, u, pos, rules, origin=lp):
                    return u
    return None


def seen_by(state: GameState, side: str, pos: Pos, rules: Rules) -> bool:
    return first_seer(state, side, pos, rules) is not None


def notice_caches(state: GameState, rules: Rules, beat: int, emit: Callable[..., int]) -> None:
    """I9: a side that sees a salvage cache emptied by a unit of the other side grows
    suspicious, as if it had heard a noise there. Read from the loot state and sight
    only, so it works the same for either side. `emit(actor, target, pos, side, cause)`."""
    if not rules.cache_alert or not state.loot:
        return
    for side in SIDES:
        k = state.knowledge[side]
        for cid in sorted(state.loot):
            if cid in k.suspicions:
                continue
            taker = state.entities.get(state.loot[cid])
            if taker is not None and taker.side == side:
                continue  # a side knows what it emptied itself
            pos = state.map.consoles[cid].pos
            seer = first_seer(state, side, pos, rules)
            if seer is None:
                continue
            marker = NoiseMarker(square_block(pos, rules.cache_alert_cell), "cache_empty", state.turn, beat)
            k.markers.append(marker)
            k.suspicions[cid] = (marker, state.turn + rules.cache_alert_turns - 1)
            emit(seer.id, cid, pos, side, state.causes.get(f"cache:{cid}"))


def relay_suspicions(state: GameState) -> None:
    """I9: at the start of a turn, lay again each suspicion that still lasts."""
    for k in state.knowledge.values():
        for cid in sorted(k.suspicions):
            marker, until = k.suspicions[cid]
            if until >= state.turn:
                k.markers.append(marker)


def compute_visible_enemies(state: GameState, side: str, rules: Rules) -> set[str]:
    out = set()
    watchers = observers(state, side)
    for e in state.units(other(side)):
        if any(unit_sees_unit(state, w, e, rules) for w in watchers):
            out.add(e.id)
    return out


def refresh_knowledge(state: GameState, rules: Rules, emit=None, beat: int = 0) -> None:
    """Update each side's visible set and last known positions.

    `emit(kind, target, pos, side)` is called for sightings when given. F5: stunned
    units see nothing."""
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
