"""Walkable colony bases (docs/browser-build.md, "Colony bases").

Presentation only: a base is a layout the crew walk round when docked, with points that
open the dock panels. Walking changes no campaign rule; every service still runs through
the docked campaign actions in `station.py`.

Layout characters (a subset of the tactical map key, `engine/maploader.py`):
  #  wall      .  floor      +  door      W  window      ~  pipe in a wall
  _  low wall (planters, railings)        o  crate       k  kiosk or counter
Walls, windows, pipes, low walls, crates and kiosks block walking; doors do not.
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import Base, BasePoint, CampaignConfig
    from .state import CampaignState

TILES = set("#.+W~_ok")
WALLISH = set("#W~")
PASSABLE = set(".+")
# Which dock panel each station service is used from.
SERVICE_PANEL = {
    "fuel": "ship",
    "repair": "ship",
    "shipyard": "ship",
    "market": "market",
    "contracts": "jobs",
    "medbay": "crew",
    "hire": "crew",
    "outfitter": "crew",
    "clinic": "chrome",
}


def rows(base: Base) -> list[str]:
    return [r.rstrip() for r in base.layout.strip("\n").split("\n")]


def _passable(grid: list[str], p: tuple[int, int]) -> bool:
    x, y = p
    return 0 <= y < len(grid) and 0 <= x < len(grid[y]) and grid[y][x] in PASSABLE


def reachable(grid: list[str], start: tuple[int, int]) -> set[tuple[int, int]]:
    seen = {start}
    todo = deque([start])
    while todo:
        x, y = todo.popleft()
        for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if q not in seen and _passable(grid, q):
                seen.add(q)
                todo.append(q)
    return seen


def check_base(base: Base) -> None:
    """Raise ValueError unless the layout is closed and every point, NPC neighbour and the
    spawn can be reached on foot."""
    grid = rows(base)
    w = len(grid[0])
    if any(len(r) != w for r in grid):
        raise ValueError(f"base {base.name}: layout rows must all be {w} wide")
    for y, r in enumerate(grid):
        for x, ch in enumerate(r):
            if ch not in TILES:
                raise ValueError(f"base {base.name}: unknown layout character {ch!r} at {(x, y)}")
            edge = x in (0, w - 1) or y in (0, len(grid) - 1)
            if edge and ch not in WALLISH:
                raise ValueError(f"base {base.name}: open square on the edge at {(x, y)}")
    if not _passable(grid, base.spawn):
        raise ValueError(f"base {base.name}: spawn is not floor")
    reach = reachable(grid, base.spawn)
    for pid, pt in base.points.items():
        if pt.pos not in reach or grid[pt.pos[1]][pt.pos[0]] != ".":
            raise ValueError(f"base {base.name}: point {pid} cannot be reached")
    for n in base.npcs:
        x, y = n.pos
        if grid[y][x] != "." or not any(q in reach for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))):
            raise ValueError(f"base {base.name}: {n.name} cannot be reached")
    if not any(pt.panel == "ship" and not pt.needs for pt in base.points.values()):
        raise ValueError(f"base {base.name}: needs a berth (a ship point with no needs)")


def visible_points(base: Base, services: tuple[str, ...] | list[str]) -> dict[str, BasePoint]:
    """The points a station with these services shows: those that need nothing, and those
    that need any service the station offers."""
    have = set(services)
    return {pid: pt for pid, pt in base.points.items() if not pt.needs or have & set(pt.needs)}


def _rooms(grid: list[str], names: dict[tuple[int, int], str]) -> tuple[list[list[str | None]], list[str]]:
    """Flood-fill the floor into rooms bounded by walls, windows and doors; each room takes
    the id of the first point inside it, or `hall` and a number."""
    h, w = len(grid), len(grid[0])
    out: list[list[str | None]] = [[None] * w for _ in range(h)]
    order: list[str] = []
    halls = 0
    for y in range(h):
        for x in range(w):
            if out[y][x] is not None or grid[y][x] in WALLISH or grid[y][x] == "+":
                continue
            cells = []
            todo = deque([(x, y)])
            seen = {(x, y)}
            while todo:
                cx, cy = todo.popleft()
                cells.append((cx, cy))
                for q in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    qx, qy = q
                    if q in seen or not (0 <= qx < w and 0 <= qy < h):
                        continue
                    if grid[qy][qx] in WALLISH or grid[qy][qx] == "+":
                        continue
                    seen.add(q)
                    todo.append(q)
            named = sorted((c[1], c[0], names[c]) for c in cells if c in names)
            if named:
                rid = named[0][2]
            else:
                halls += 1
                rid = f"hall{halls}"
            order.append(rid)
            for cx, cy in cells:
                out[cy][cx] = rid
    return out, order


def base_info(s: CampaignState, cc: CampaignConfig) -> dict[str, Any]:
    """The docked station's base for the page: layout, rooms, points and people."""
    from .economy import docking_refused
    from .traffic import docked_crew

    if s.station is None:
        raise ValueError("not docked")
    st = cc.stations[s.station]
    if st.base is None:
        raise ValueError(f"{st.name} has no base to walk")
    base = cc.bases[st.base]
    grid = rows(base)
    refused = docking_refused(s, cc, s.station)
    pts = visible_points(base, () if refused else st.services)
    room_grid, rooms = _rooms(grid, {pt.pos: pid for pid, pt in base.points.items()})
    spawn_room = room_grid[base.spawn[1]][base.spawn[0]]
    tiles = ["".join("." if ch in "ok" else ch for ch in r) for r in grid]
    objects = [
        {"kind": "kiosk" if ch == "k" else "crate", "pos": [x, y]}
        for y, r in enumerate(grid)
        for x, ch in enumerate(r)
        if ch in "ok"
    ]
    doors = {f"d{i + 1}": [x, y] for i, (x, y) in enumerate((x, y) for y, r in enumerate(grid) for x, ch in enumerate(r) if ch == "+")}
    return {
        "station": s.station,
        "day": s.day,
        "name": st.name,
        "base": st.base,
        "title": base.name,
        "text": base.text,
        "faction": st.faction,
        "refused": refused,
        "width": len(grid[0]),
        "height": len(grid),
        "static": tiles,
        "blocked": ["".join("1" if ch not in PASSABLE else "0" for ch in r) for r in grid],
        "room_grid": room_grid,
        "rooms": rooms,
        "extraction_room": spawn_room,
        "doors": doors,
        "objects": objects,
        "spawn": list(base.spawn),
        "points": {
            pid: {"pos": list(pt.pos), "label": pt.label, "panel": pt.panel, "colour": pt.colour, "text": pt.text}
            for pid, pt in pts.items()
        },
        "npcs": [
            {"pos": list(n.pos), "name": n.name, "colour": n.colour, "lines": list(n.lines), "wander": n.wander}
            for n in base.npcs
        ],
        "crowd": [  # W4: crews of craft in port today, walking about
            {**p, "colour": cc.factions[p["faction"]].colour if p["faction"] else (cc.traffic.independent_colour if cc.traffic else "")}
            for p in docked_crew(cc, s.seed, s.station, s.day)
        ],
    }
