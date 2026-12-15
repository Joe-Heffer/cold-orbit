"""Line of sight, darkness and what each side knows."""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from ..config import Rules
from .cover import cover_dirs
from .events import EK
from .grid import Pos, add, cheb, line, square_block
from .state import (
    DOOR,
    OPTIC_LINK,
    PIPE,
    PRONE,
    SIDES,
    STAND,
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


@lru_cache(maxsize=512)
def _open_and_holes(
    smap: StaticMap,
    doors_key: tuple[bool, ...],
    holes_key: frozenset[Pos],
) -> tuple[frozenset[Pos], frozenset[Pos]]:
    open_doors = frozenset(
        smap.doors[did] for did, is_open in zip(smap.door_ids, doors_key, strict=True) if is_open
    )
    interior_holes = frozenset(p for p in holes_key if not smap.is_hull(p)) if holes_key else frozenset()
    return open_doors, interior_holes


@lru_cache(maxsize=65536)
def _los_clear_cached(
    smap: StaticMap,
    doors_key: tuple[bool, ...],
    holes_key: frozenset[Pos],
    a: Pos,
    b: Pos,
) -> bool:
    open_doors, interior_holes = _open_and_holes(smap, doors_key, holes_key)
    return _ray_clear_static(smap, open_doors, interior_holes, line(a, b)) or _ray_clear_static(
        smap, open_doors, interior_holes, line(b, a)
    )


@lru_cache(maxsize=4096)
def _los_tiles_from(
    smap: StaticMap,
    doors_key: tuple[bool, ...],
    holes_key: frozenset[Pos],
    origin: Pos,
    radius: int,
) -> frozenset[Pos]:
    open_doors, interior_holes = _open_and_holes(smap, doors_key, holes_key)
    ox, oy = origin
    w, h = smap.width, smap.height
    y0 = max(0, oy - radius)
    y1 = min(h, oy + radius + 1)
    x0 = max(0, ox - radius)
    x1 = min(w, ox + radius + 1)
    out: set[Pos] = set()
    for y in range(y0, y1):
        dy = oy - y
        if dy < 0:
            dy = -dy
        for x in range(x0, x1):
            dx = ox - x
            if dx < 0:
                dx = -dx
            p = (x, y)
            if dx <= 1 and dy <= 1:
                out.add(p)
            elif _ray_clear_static(smap, open_doors, interior_holes, line(origin, p)) or _ray_clear_static(
                smap, open_doors, interior_holes, line(p, origin)
            ):
                out.add(p)
    return frozenset(out)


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


SightKeys = tuple[tuple[bool, ...], frozenset[Pos], bool]


def sight_keys(state: GameState) -> SightKeys:
    """The door and hole keys that static line of sight depends on, and whether every
    circuit is powered. Build them once and pass them as `keys` when making many sight
    checks on one unchanged state."""
    return state.doors_key(), state.holes_key(), state.all_lit()


@lru_cache(maxsize=16384)
def _fov_static(
    smap: StaticMap,
    doors_key: tuple[bool, ...],
    holes_key: frozenset[Pos],
    origin: Pos,
    r: int,
) -> tuple[tuple[Pos, int], ...]:
    """Every in-bounds square within Chebyshev `r` of `origin` with clear static sight
    (walls, pipes, windows, closed doors and holes; no haze, no light), paired with its
    distance. The same test as `_los_clear_cached`, made once per square."""
    ox, oy = origin
    out = []
    for y in range(max(0, oy - r), min(smap.height, oy + r + 1)):
        for x in range(max(0, ox - r), min(smap.width, ox + r + 1)):
            p = (x, y)
            d = max(abs(ox - x), abs(oy - y))
            if d <= 1:
                out.append((p, d))
                continue
            a, b = (p, origin) if p < origin else (origin, p)
            if _los_clear_cached(smap, doors_key, holes_key, a, b):
                out.append((p, d))
    return tuple(out)


def can_see(
    state: GameState, a: Pos, b: Pos, rules: Rules, haze: bool = True, keys: SightKeys | None = None
) -> bool:
    """Symmetric line of sight: can_see(a, b) == can_see(b, a).

    `haze=False` ignores fog, smoke and dust (U3: an optic link sees through them).
    `keys` (from `sight_keys`) saves rebuilding the door and hole keys on each call."""
    if a == b:
        return True
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    d = dx if dx >= 0 else -dx
    ay = dy if dy >= 0 else -dy
    if ay > d:
        d = ay
    all_lit = keys[2] if keys is not None else state.all_lit()
    limit = rules.sight_range if (all_lit or (state.lit(a) and state.lit(b))) else rules.dark_sight_range
    if d > limit:
        return False
    fog = state.fog if haze else None
    dust = state.dust if haze else None
    if not fog and not dust:
        if d <= 1:
            return True
        if b < a:
            a, b = b, a
        if keys is None:
            return _los_clear_cached(state.map, state.doors_key(), state.holes_key(), a, b)
        return _los_clear_cached(state.map, keys[0], keys[1], a, b)
    if d > 1 and ((fog and (a in fog or b in fog)) or (dust and (a in dust or b in dust))):
        return False
    return _clear(state, line(a, b)) or _clear(state, line(b, a))


def unit_can_see(
    state: GameState,
    viewer: Entity,
    p: Pos,
    rules: Rules,
    origin: Pos | None = None,
    keys: SightKeys | None = None,
) -> bool:
    """I1, U3: what one unit sees. An optic link sees through fog, smoke and dust, so
    sight is no longer symmetric: a unit with one in smoke sees out, nobody sees in."""
    return can_see(
        state, viewer.pos if origin is None else origin, p, rules, haze=OPTIC_LINK not in viewer.augments, keys=keys
    )


def lean_origins(state: GameState, pos: Pos) -> tuple[Pos, ...]:
    """Y1 to Y3: the squares a unit at `pos` can peek from (lean squares that do not block sight)."""
    return tuple(lp for lp in state.lean_squares(pos) if not state.opaque(lp))


def observers(state: GameState, side: str) -> list[Entity]:
    """Living units of `side` that can see. F5: a stunned unit sees nothing."""
    return [u for u in state.units(side) if not u.stunned]


def visible_tiles(state: GameState, side: str, rules: Rules) -> frozenset[Pos]:
    """Squares any living unit of `side` can see (including peeking round corners, Y3).
    Peeking never extends sight range beyond `sight_range` from the unit's own square.
    Enemy units on these squares may still be hidden by stance (B5, B6); see `compute_visible_enemies`."""
    out: set[Pos] = set()
    keys = sight_keys(state)
    hazy = bool(state.fog) or bool(state.dust)
    for u in observers(state, side):
        lean_pts = lean_origins(state, u.pos) if rules.lean else ()
        if hazy and OPTIC_LINK not in u.augments:
            _unit_tiles_hazy(state, u, lean_pts, rules, keys, out)
        else:
            _unit_tiles_clear(state, u.pos, lean_pts, rules, keys, out)
    return frozenset(out)


def _lit_test(state: GameState, keys: SightKeys) -> Callable[[Pos], bool] | None:
    """None when every circuit is powered (all squares lit), else `state.lit`."""
    return None if keys[2] else state.lit


def _in_light_range(lit: Callable[[Pos], bool] | None, lit_a: bool, b: Pos, d: int, rules: Rules) -> bool:
    """The range test of `can_see` (`sight_range`) for squares `d` apart, one of them lit as `lit_a`."""
    if lit is None or (lit_a and lit(b)):
        return d <= rules.sight_range
    return d <= rules.dark_sight_range


def _unit_tiles_clear(
    state: GameState, pos: Pos, lean_pts: tuple[Pos, ...], rules: Rules, keys: SightKeys, out: set[Pos]
) -> None:
    """`visible_tiles` for one unit whose sight no haze blocks (none on the map, or an
    optic link): read from the cached static field of view, then apply light and range."""
    r = max(rules.sight_range, rules.dark_sight_range)
    m = state.map
    dk, hk, _ = keys
    lit = _lit_test(state, keys)
    lit_u = True if lit is None else lit(pos)
    for p, d in _fov_static(m, dk, hk, pos, r):
        if _in_light_range(lit, lit_u, p, d, rules):
            out.add(p)
    for lp in lean_pts:
        lit_l = True if lit is None else lit(lp)
        lx, ly = lp
        for p, _ in _fov_static(m, dk, hk, lp, r):
            if p in out:
                continue
            # Y3: peeking never reaches beyond the unit's own sight range
            d_own = max(abs(pos[0] - p[0]), abs(pos[1] - p[1]))
            if not _in_light_range(lit, lit_u, p, d_own, rules):
                continue
            d = max(abs(lx - p[0]), abs(ly - p[1]))
            if _in_light_range(lit, lit_l, p, d, rules):
                out.add(p)


def _unit_tiles_hazy(
    state: GameState, u: Entity, lean_pts: tuple[Pos, ...], rules: Rules, keys: SightKeys, out: set[Pos]
) -> None:
    """`visible_tiles` for one unit whose sight fog, smoke or dust may block: square by
    square. Haze only ever blocks more, so only squares in the static field of view of
    the unit (or of a square it leans into) need the full test."""
    r = max(rules.sight_range, rules.dark_sight_range)
    m = state.map
    dk, hk, _ = keys
    ux, uy = u.pos
    direct = {p for p, _ in _fov_static(m, dk, hk, u.pos, r)}
    leans = [(lp, {p for p, _ in _fov_static(m, dk, hk, lp, r)}) for lp in lean_pts]
    for y in range(max(0, uy - r), min(m.height, uy + r + 1)):
        for x in range(max(0, ux - r), min(m.width, ux + r + 1)):
            p = (x, y)
            if p in out:
                continue
            if p in direct and unit_can_see(state, u, p, rules, keys=keys):
                out.add(p)
            elif leans and max(abs(ux - x), abs(uy - y)) <= sight_range(state, u.pos, p, rules):
                if any(p in fov and unit_can_see(state, u, p, rules, origin=lp, keys=keys) for lp, fov in leans):
                    out.add(p)


def first_seer(
    state: GameState, side: str, pos: Pos, rules: Rules, keys: SightKeys | None = None
) -> Entity | None:
    """The first unit of `side` (in id order) that can see `pos`, peeking included (Y3)."""
    if keys is None:
        keys = sight_keys(state)
    for u in sorted(observers(state, side), key=lambda e: e.id):
        if unit_can_see(state, u, pos, rules, keys=keys):
            return u
        if rules.lean and max(abs(u.pos[0] - pos[0]), abs(u.pos[1] - pos[1])) <= sight_range(state, u.pos, pos, rules):
            for lp in state.lean_squares(u.pos):
                if not state.opaque(lp) and unit_can_see(state, u, pos, rules, origin=lp, keys=keys):
                    return u
    return None


def seen_by(state: GameState, side: str, pos: Pos, rules: Rules, keys: SightKeys | None = None) -> bool:
    return first_seer(state, side, pos, rules, keys) is not None


def notice_caches(state: GameState, rules: Rules, beat: int, emit: Callable[..., int]) -> None:
    """I9: a side that sees a salvage cache emptied by a unit of the other side grows
    suspicious, as if it had heard a noise there. Read from the loot state and sight
    only, so it works the same for either side. `emit(actor, target, pos, side, cause)`."""
    if not rules.cache_alert or not state.loot:
        return
    keys = sight_keys(state)
    for side in SIDES:
        k = state.knowledge[side]
        for cid in sorted(state.loot):
            if cid in k.suspicions:
                continue
            taker = state.entities.get(state.loot[cid])
            if taker is not None and taker.side == side:
                continue  # a side knows what it emptied itself
            pos = state.map.consoles[cid].pos
            seer = first_seer(state, side, pos, rules, keys)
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


# ----- stance and sight (B5, B6, Y3) -----


def screen_square(state: GameState, unit: Entity, other: Pos) -> Pos | None:
    """B5: the low cover (low wall, crate, or console) screening a crouched or prone
    `unit` from square `other`, or None. The cover must be orthogonally next to the
    unit, inside the K2 cone that faces `other`, and `other` must be at least two
    squares away. When two squares qualify, the lowest (x, y) is returned.
    F6: a stunned unit keeps no screen."""
    if unit.stance == STAND or unit.stunned or cheb(unit.pos, other) < 2:
        return None
    found = [add(unit.pos, d) for d in cover_dirs(other, unit.pos) if state.low_cover(add(unit.pos, d))]
    return min(found) if found else None


def screened_between(state: GameState, a: Entity, b: Pos, rules: Rules) -> bool:
    """B5: true if `a` is screened from square `b` (so neither sees the other)."""
    return rules.stance and screen_square(state, a, b) is not None


def _sees_from(
    state: GameState,
    viewer: Entity,
    origin: Pos,
    target: Entity,
    rules: Rules,
    keys=None,
    clear: bool | None = None,
) -> bool:
    """`clear` is the line-of-sight result from `origin`, when the caller already has it."""
    if clear is None:
        clear = unit_can_see(state, viewer, target.pos, rules, origin=origin, keys=keys)
    if not clear:
        return False
    if not rules.stance:
        return True
    if target.stance == PRONE and cheb(origin, target.pos) > rules.prone_sight_range:
        return False
    return screen_square(state, target, origin) is None


def unit_sees_unit(
    state: GameState, viewer: Entity, target: Entity, rules: Rules, keys=None, leans: dict | None = None
) -> bool:
    """Line of sight between two units: I1 plus screening (B5), prone (B6), peeking round corners (Y3) and optic links (U3).

    `keys` (from `sight_keys`) and `leans` (a dict filled with `lean_origins`
    by square) save recomputing them when checking many pairs on one unchanged state."""
    vpos = viewer.pos
    tpos = target.pos
    dx = vpos[0] - tpos[0]
    dy = vpos[1] - tpos[1]
    dist = max(dx if dx >= 0 else -dx, dy if dy >= 0 else -dy)
    if dist > sight_range(state, vpos, tpos, rules):
        return False
    if rules.stance and target.stance == PRONE and dist > rules.prone_sight_range:
        return False
    direct = unit_can_see(state, viewer, tpos, rules, keys=keys)
    if _sees_from(state, viewer, vpos, target, rules, keys, clear=direct):
        return True
    if not rules.lean or direct:
        return False
    if leans is None:
        origins = lean_origins(state, vpos)
    else:
        cached = leans.get(vpos)
        if cached is None:
            cached = leans[vpos] = lean_origins(state, vpos)
        origins = cached
    for lp in origins:
        if _sees_from(state, viewer, lp, target, rules, keys):
            return True
    return False


def compute_visible_enemies(state: GameState, side: str, rules: Rules, keys: SightKeys | None = None) -> set[str]:
    out = set()
    if keys is None:
        keys = sight_keys(state)
    watchers = observers(state, side)
    leans: dict[Pos, tuple[Pos, ...]] = {}
    for e in state.units(other(side)):
        if any(unit_sees_unit(state, w, e, rules, keys, leans) for w in watchers):
            out.add(e.id)
    return out


def refresh_knowledge(state: GameState, rules: Rules, emit=None, beat: int = 0) -> None:
    """Update each side's visible set and last known positions.

    `emit(kind, target, pos, side)` is called for sightings when given. F5: stunned
    units see nothing."""
    keys = sight_keys(state)
    for side in SIDES:
        k = state.knowledge[side]
        now = compute_visible_enemies(state, side, rules, keys)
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
            elif e.status == "dead" and seen_by(state, side, e.pos, rules, keys):
                k.known_dead.add(e.id)
        for eid in list(k.last_known):
            if eid in k.known_dead:
                del k.last_known[eid]
        k.visible = now
