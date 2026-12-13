"""Load mission maps from TOML.

A map is an ASCII layout plus a few named lists. See `maps/repossession.toml`.

Layout characters:
  #  wall              .  floor            +  sealable door (starts open)
  W  window            ~  coolant pipe (in a wall)
  _  low wall (cover; blocks movement, not sight or shots)
  V  gravity switch    P  power panel      K  door control    C  drill console
  $  salvage cache (O3; any number, ids cache1, cache2, ...)
  T  transmitter point (O4; at most one)
  o  crate (floor)     *  ice-dust canister (floor)
"""

from __future__ import annotations

import tomllib
from collections import deque
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .grid import DIRS4, Pos, add, to_pos
from .state import (
    CONSOLES,
    DOOR,
    FLOOR,
    LOW_WALL,
    PIPE,
    WALL,
    WINDOW,
    Console,
    GuardSpawn,
    StaticMap,
)

OBJECT_CHARS = {"o": "crate", "*": "canister"}


class MapError(ValueError):
    pass


class _Guard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    pos: tuple[int, int]
    patrol: list[tuple[int, int]] = Field(default_factory=list)
    role: str | None = None


class _Circuit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rooms: list[str]
    console: tuple[int, int] | None = None


class _MapFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    description: str = ""
    width: int | None = None
    height: int | None = None
    layout: str
    extraction_room: str
    rooms: dict[str, tuple[int, int]]
    circuits: dict[str, _Circuit] = Field(default_factory=dict)
    crew_spawns: list[tuple[int, int]]
    flank_spawns: list[tuple[int, int]] = Field(default_factory=list)
    guards: list[_Guard] = Field(default_factory=list)


def load_map(path: str | Path) -> StaticMap:
    text = Path(path).read_text(encoding="utf-8")
    return parse_map(text)


def parse_map(text: str) -> StaticMap:
    data = _MapFile.model_validate(tomllib.loads(text))
    rows = [r for r in data.layout.strip("\n").split("\n")]
    rows = [r.rstrip() for r in rows]
    width = max(len(r) for r in rows)
    height = len(rows)
    if any(len(r) != width for r in rows):
        bad = [i for i, r in enumerate(rows) if len(r) != width]
        raise MapError(f"layout rows must all be {width} wide; rows {bad} differ")
    if data.width is not None and data.width != width:
        raise MapError(f"layout is {width} wide but the map says {data.width}")
    if data.height is not None and data.height != height:
        raise MapError(f"layout is {height} tall but the map says {data.height}")

    objects: list[tuple[str, str, Pos]] = []
    counters: dict[str, int] = {}
    clean_rows = []
    for y, row in enumerate(rows):
        out = []
        for x, ch in enumerate(row):
            if ch in OBJECT_CHARS:
                kind = OBJECT_CHARS[ch]
                counters[kind] = counters.get(kind, 0) + 1
                objects.append((f"{kind}{counters[kind]}", kind, (x, y)))
                ch = FLOOR
            if ch not in (WALL, FLOOR, DOOR, WINDOW, PIPE, LOW_WALL) and ch not in CONSOLES:
                raise MapError(f"unknown layout character {ch!r} at {(x, y)}")
            out.append(ch)
        clean_rows.append("".join(out))
    tiles = tuple(clean_rows)

    def char(p: Pos) -> str:
        x, y = p
        if 0 <= x < width and 0 <= y < height:
            return tiles[y][x]
        return WALL

    # Edges must be closed.
    for x in range(width):
        for y in (0, height - 1):
            if char((x, y)) in (FLOOR, DOOR, LOW_WALL) or char((x, y)) in CONSOLES:
                raise MapError(f"open square on the map edge at {(x, y)}")
    for y in range(height):
        for x in (0, width - 1):
            if char((x, y)) in (FLOOR, DOOR, LOW_WALL) or char((x, y)) in CONSOLES:
                raise MapError(f"open square on the map edge at {(x, y)}")

    # Named features, numbered in reading order.
    doors: dict[str, Pos] = {}
    windows: dict[str, Pos] = {}
    pipes: dict[str, Pos] = {}
    console_list: list[tuple[str, Pos]] = []
    for y in range(height):
        for x in range(width):
            c = tiles[y][x]
            if c == DOOR:
                doors[f"D{len(doors) + 1}"] = (x, y)
            elif c == WINDOW:
                windows[f"W{len(windows) + 1}"] = (x, y)
            elif c == PIPE:
                pipes[f"pipe{len(pipes) + 1}"] = (x, y)
            elif c in CONSOLES:
                console_list.append((CONSOLES[c], (x, y)))

    # Rooms: flood fill from each seed over floor, low walls and consoles, stopping at walls and doors.
    room_of: dict[Pos, str] = {}
    rooms: dict[str, frozenset[Pos]] = {}
    for name, seed in data.rooms.items():
        seed = to_pos(seed)
        if char(seed) != FLOOR:
            raise MapError(f"room {name!r} seed {seed} is not a floor square")
        if seed in room_of:
            raise MapError(f"room {name!r} seed {seed} is already inside room {room_of[seed]!r}")
        comp = set()
        q = deque([seed])
        comp.add(seed)
        while q:
            cur = q.popleft()
            for d in DIRS4:
                n = add(cur, d)
                if n not in comp and (char(n) in (FLOOR, LOW_WALL) or char(n) in CONSOLES):
                    comp.add(n)
                    q.append(n)
        for p in comp:
            room_of[p] = name
        rooms[name] = frozenset(comp)
    orphans = [
        (x, y)
        for y in range(height)
        for x in range(width)
        if (tiles[y][x] in (FLOOR, LOW_WALL) or tiles[y][x] in CONSOLES) and (x, y) not in room_of
    ]
    if orphans:
        raise MapError(f"floor squares outside any room (add a room seed): {orphans[:5]}")
    if data.extraction_room not in rooms:
        raise MapError(f"extraction room {data.extraction_room!r} is not a room")

    # Consoles. Power consoles belong to the circuit that names them.
    consoles: dict[str, Console] = {}
    circuits: dict[str, frozenset[str]] = {}
    for cname, cdef in data.circuits.items():
        for r in cdef.rooms:
            if r not in rooms:
                raise MapError(f"circuit {cname!r} names unknown room {r!r}")
        circuits[cname] = frozenset(cdef.rooms)
    power_by_pos = {to_pos(c.console): n for n, c in data.circuits.items() if c.console}
    for kind, pos in console_list:
        if kind == "power":
            circ = power_by_pos.get(pos)
            if circ is None:
                raise MapError(f"power panel at {pos} is not the console of any circuit")
            cid = f"power:{circ}"
            consoles[cid] = Console(cid, kind, pos, circ)
        elif kind == "cache":
            cid = f"cache{sum(1 for c in consoles.values() if c.kind == 'cache') + 1}"
            consoles[cid] = Console(cid, kind, pos)
        else:
            if kind in consoles:
                raise MapError(f"more than one {kind} console")
            consoles[kind] = Console(kind, kind, pos)
    for cpos, cname in power_by_pos.items():
        if char(cpos) != "P":
            raise MapError(f"circuit {cname!r} console {cpos} is not a P square")

    for did, p in doors.items():
        sides = {room_of.get(add(p, d)) for d in DIRS4} - {None}
        if len(sides) < 2:
            raise MapError(f"door {did} at {p} does not join two rooms")
    for wid, p in windows.items():
        if not any(room_of.get(add(p, d)) for d in DIRS4):
            raise MapError(f"window {wid} at {p} does not face a room")

    crew_spawns = tuple(to_pos(p) for p in data.crew_spawns)
    flank_spawns = tuple(to_pos(p) for p in data.flank_spawns)
    for p in crew_spawns + flank_spawns:
        if char(p) != FLOOR:
            raise MapError(f"crew spawn {p} is not floor")
    guards = []
    for g in data.guards:
        if char(to_pos(g.pos)) != FLOOR:
            raise MapError(f"guard {g.id} spawn {g.pos} is not floor")
        for p in g.patrol:
            if char(to_pos(p)) != FLOOR:
                raise MapError(f"guard {g.id} patrol point {p} is not floor")
        guards.append(GuardSpawn(g.id, to_pos(g.pos), tuple(to_pos(p) for p in g.patrol), g.role))
    occupied = [p for p in crew_spawns] + [g.pos for g in guards] + [o[2] for o in objects]
    if len(set(occupied)) != len(occupied):
        raise MapError("two spawns or objects share a square")

    smap = StaticMap(
        name=data.name,
        width=width,
        height=height,
        tiles=tiles,
        room_of=room_of,
        rooms=rooms,
        doors=doors,
        windows=windows,
        pipes=pipes,
        consoles=consoles,
        circuits=circuits,
        extraction_room=data.extraction_room,
        crew_spawns=crew_spawns,
        guard_spawns=tuple(guards),
        objects=tuple(objects),
        flank_spawns=flank_spawns,
        source=text,
    )
    _check_reachable(smap)
    return smap


def _check_reachable(m: StaticMap) -> None:
    """The drill console must be reachable from the crew spawns with all doors open."""
    if not m.crew_spawns or "drill" not in m.consoles:
        return
    start = m.crew_spawns[0]
    seen = {start}
    q = deque([start])
    while q:
        c = q.popleft()
        for d in DIRS4:
            n = add(c, d)
            if n not in seen and m.char(n) in (FLOOR, DOOR):
                seen.add(n)
                q.append(n)
    drill = m.consoles["drill"].pos
    if not any(add(drill, d) in seen for d in DIRS4):
        raise MapError("the drill console cannot be reached from the crew spawn")
