"""Path finding on a side's known map. Deterministic tie-breaks."""

from __future__ import annotations

from collections import deque
from functools import lru_cache

from ..engine.grid import DIRS8, Pos, add
from ..engine.state import GameState, StaticMap


def bfs(s: GameState, start: Pos, blockers: frozenset[Pos] | set[Pos] = frozenset(), limit: int = 999) -> dict[Pos, Pos | None]:
    """Breadth-first search from start over squares a walker can enter. Returns parents."""
    parent: dict[Pos, Pos | None] = {start: None}
    depth = {start: 0}
    q = deque([start])
    while q:
        c = q.popleft()
        if depth[c] >= limit:
            continue
        for d in DIRS8:
            n = add(c, d)
            if n in parent or n in blockers or not s.can_step(c, n):
                continue
            parent[n] = c
            depth[n] = depth[c] + 1
            q.append(n)
    return parent


def path_to(parent: dict[Pos, Pos | None], goal: Pos) -> list[Pos]:
    if goal not in parent:
        return []
    out = []
    c: Pos | None = goal
    while c is not None and parent[c] is not None:
        out.append(c)
        c = parent[c]
    out.reverse()
    return out


def find_path(s: GameState, start: Pos, goal: Pos, blockers: frozenset[Pos] | set[Pos] = frozenset(), near: bool = False) -> list[Pos]:
    """Shortest walking path from start to goal (or to a square next to it if `near`)."""
    parent = bfs(s, start, blockers)
    if not near:
        return path_to(parent, goal)
    best = None
    for d in DIRS8:
        n = add(goal, d)
        if n in parent:
            p = path_to(parent, n)
            if best is None or len(p) < len(best):
                best = p
    if start in [add(goal, d) for d in DIRS8]:
        return []
    return best or []


@lru_cache(maxsize=256)
def _field(
    smap: StaticMap,
    doors: tuple[bool, ...],
    targets: tuple[Pos, ...],
    holes: frozenset[Pos] = frozenset(),
) -> dict[Pos, int]:
    open_doors = {smap.doors[did] for did, o in zip(smap.door_ids, doors, strict=True) if o}
    gaps = {h for h in holes if not smap.is_hull(h)}  # X5: interior holes are floor

    def passable(p: Pos) -> bool:
        c = smap.char(p)
        return c == "." or (c == "+" and p in open_doors) or p in gaps

    dist = {t: 0 for t in targets if passable(t)}
    q = deque(dist)
    while q:
        c = q.popleft()
        for d in DIRS8:
            n = add(c, d)
            if n in dist or not passable(n):
                continue
            dist[n] = dist[c] + 1
            q.append(n)
    return dist


def distance_field(s: GameState, targets: tuple[Pos, ...]) -> dict[Pos, int]:
    """Walking distance (ignoring units) to the nearest target, cached per door and hole layout."""
    return _field(s.map, s.doors_key(), tuple(sorted(targets)), s.holes_key())


def goal_squares(s: GameState) -> tuple[Pos, ...]:
    """Where the crew needs to be: next to the drill, then inside the dock."""
    if not s.objective_done and "drill" in s.map.consoles:
        c = s.map.consoles["drill"].pos
        return tuple(add(c, d) for d in DIRS8 if s.map.char(add(c, d)) == ".")
    return _dock_inside(s.map, tuple(sorted(s.holes)))


@lru_cache(maxsize=64)
def _dock_inside(smap: StaticMap, holes: tuple[Pos, ...]) -> tuple[Pos, ...]:
    """The dock squares not next to any way in (door or hole), or the whole dock if none.
    Crew who stop just inside a door block a team-mate in the doorway, whose only step
    into the room may be the occupied square, so the goal is a step further in."""
    dock = smap.rooms[smap.extraction_room]
    ways_in = list(smap.doors.values()) + [h for h in holes if not smap.is_hull(h)]
    inside = tuple(sorted(p for p in dock if all(max(abs(p[0] - w[0]), abs(p[1] - w[1])) >= 2 for w in ways_in)))
    return inside or tuple(sorted(dock))


def side_squares(s: GameState, uid: str) -> tuple[Pos, ...]:
    """O3, O4: where crew member `uid` could take an open side job: next to a cache nobody
    has taken, or next to the transmitter point if the job is theirs and not yet done."""
    out: list[Pos] = []
    for c in s.map.consoles.values():
        if (c.kind == "cache" and c.id not in s.loot) or (c.kind == "transmitter" and s.transmitter is None and s.transmitter_job == uid):
            out.extend(add(c.pos, d) for d in DIRS8 if s.map.char(add(c.pos, d)) == ".")
    return tuple(out)
