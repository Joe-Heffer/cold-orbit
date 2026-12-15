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
from dataclasses import dataclass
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


@dataclass(frozen=True)
class _Layout:
    """The cleaned layout: object characters already replaced by floor."""

    tiles: tuple[str, ...]
    width: int
    height: int

    def char(self, p: Pos) -> str:
        x, y = p
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.tiles[y][x]
        return WALL

    def squares(self) -> list[Pos]:
        """Every square in reading order."""
        return [(x, y) for y in range(self.height) for x in range(self.width)]


def _is_open(c: str) -> bool:
    """Floor, low wall or console: squares that belong to a room."""
    return c in (FLOOR, LOW_WALL) or c in CONSOLES


def parse_map(text: str) -> StaticMap:
    data = _MapFile.model_validate(tomllib.loads(text))
    lay, objects = _read_layout(data)
    _check_closed_edges(lay)
    doors, windows, pipes, console_list = _named_features(lay)
    room_of, rooms = _flood_rooms(lay, data)
    consoles, circuits = _consoles(lay, data, rooms, console_list)
    _check_openings(doors, windows, room_of)
    crew_spawns, flank_spawns, guards = _spawns(lay, data, objects)

    smap = StaticMap(
        name=data.name,
        width=lay.width,
        height=lay.height,
        tiles=lay.tiles,
        room_of=room_of,
        rooms=rooms,
        doors=doors,
        windows=windows,
        pipes=pipes,
        consoles=consoles,
        circuits=circuits,
        extraction_room=data.extraction_room,
        crew_spawns=crew_spawns,
        guard_spawns=guards,
        objects=tuple(objects),
        flank_spawns=flank_spawns,
        source=text,
    )
    _check_reachable(smap)
    return smap


def _read_layout(data: _MapFile) -> tuple[_Layout, list[tuple[str, str, Pos]]]:
    """Check the layout's shape and characters, and lift loose objects off it (numbered
    in reading order, ids crate1, crate2, ...)."""
    rows = [r.rstrip() for r in data.layout.strip("\n").split("\n")]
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
    return _Layout(tuple(clean_rows), width, height), objects


def _check_closed_edges(lay: _Layout) -> None:
    """Edges must be closed: top and bottom rows first, then left and right columns."""
    w, h = lay.width, lay.height
    edge = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
    for p in edge:
        if lay.char(p) == DOOR or _is_open(lay.char(p)):
            raise MapError(f"open square on the map edge at {p}")


def _named_features(lay: _Layout) -> tuple[dict[str, Pos], dict[str, Pos], dict[str, Pos], list[tuple[str, Pos]]]:
    """Doors, windows, pipes and consoles, numbered in reading order."""
    doors: dict[str, Pos] = {}
    windows: dict[str, Pos] = {}
    pipes: dict[str, Pos] = {}
    console_list: list[tuple[str, Pos]] = []
    for p in lay.squares():
        c = lay.char(p)
        if c == DOOR:
            doors[f"D{len(doors) + 1}"] = p
        elif c == WINDOW:
            windows[f"W{len(windows) + 1}"] = p
        elif c == PIPE:
            pipes[f"pipe{len(pipes) + 1}"] = p
        elif c in CONSOLES:
            console_list.append((CONSOLES[c], p))
    return doors, windows, pipes, console_list


def _flood_rooms(lay: _Layout, data: _MapFile) -> tuple[dict[Pos, str], dict[str, frozenset[Pos]]]:
    """Rooms: flood fill from each seed over floor, low walls and consoles, stopping at
    walls and doors. Every such square must end up in a room."""
    room_of: dict[Pos, str] = {}
    rooms: dict[str, frozenset[Pos]] = {}
    for name, raw_seed in data.rooms.items():
        seed = to_pos(raw_seed)
        if lay.char(seed) != FLOOR:
            raise MapError(f"room {name!r} seed {seed} is not a floor square")
        if seed in room_of:
            raise MapError(f"room {name!r} seed {seed} is already inside room {room_of[seed]!r}")
        comp = {seed}
        q = deque([seed])
        while q:
            cur = q.popleft()
            for d in DIRS4:
                n = add(cur, d)
                if n not in comp and _is_open(lay.char(n)):
                    comp.add(n)
                    q.append(n)
        for p in comp:
            room_of[p] = name
        rooms[name] = frozenset(comp)
    orphans = [p for p in lay.squares() if _is_open(lay.char(p)) and p not in room_of]
    if orphans:
        raise MapError(f"floor squares outside any room (add a room seed): {orphans[:5]}")
    if data.extraction_room not in rooms:
        raise MapError(f"extraction room {data.extraction_room!r} is not a room")
    return room_of, rooms


def _consoles(
    lay: _Layout, data: _MapFile, rooms: dict[str, frozenset[Pos]], console_list: list[tuple[str, Pos]]
) -> tuple[dict[str, Console], dict[str, frozenset[str]]]:
    """Consoles and power circuits. Power consoles belong to the circuit that names them."""
    circuits = _circuits(data, rooms)
    consoles: dict[str, Console] = {}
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
        if lay.char(cpos) != "P":
            raise MapError(f"circuit {cname!r} console {cpos} is not a P square")
    return consoles, circuits


def _circuits(data: _MapFile, rooms: dict[str, frozenset[Pos]]) -> dict[str, frozenset[str]]:
    circuits: dict[str, frozenset[str]] = {}
    for cname, cdef in data.circuits.items():
        for r in cdef.rooms:
            if r not in rooms:
                raise MapError(f"circuit {cname!r} names unknown room {r!r}")
        circuits[cname] = frozenset(cdef.rooms)
    return circuits


def _check_openings(doors: dict[str, Pos], windows: dict[str, Pos], room_of: dict[Pos, str]) -> None:
    """Each door joins two rooms; each window faces at least one."""
    for did, p in doors.items():
        sides = {room_of.get(add(p, d)) for d in DIRS4} - {None}
        if len(sides) < 2:
            raise MapError(f"door {did} at {p} does not join two rooms")
    for wid, p in windows.items():
        if not any(room_of.get(add(p, d)) for d in DIRS4):
            raise MapError(f"window {wid} at {p} does not face a room")


def _spawns(
    lay: _Layout, data: _MapFile, objects: list[tuple[str, str, Pos]]
) -> tuple[tuple[Pos, ...], tuple[Pos, ...], tuple[GuardSpawn, ...]]:
    """Crew, flank and guard spawns (with patrols): all on floor, none sharing a square
    with each other or with a loose object."""
    crew_spawns = tuple(to_pos(p) for p in data.crew_spawns)
    flank_spawns = tuple(to_pos(p) for p in data.flank_spawns)
    for p in crew_spawns + flank_spawns:
        if lay.char(p) != FLOOR:
            raise MapError(f"crew spawn {p} is not floor")
    guards = []
    for g in data.guards:
        if lay.char(to_pos(g.pos)) != FLOOR:
            raise MapError(f"guard {g.id} spawn {g.pos} is not floor")
        for p in g.patrol:
            if lay.char(to_pos(p)) != FLOOR:
                raise MapError(f"guard {g.id} patrol point {p} is not floor")
        guards.append(GuardSpawn(g.id, to_pos(g.pos), tuple(to_pos(p) for p in g.patrol), g.role))
    occupied = list(crew_spawns) + [g.pos for g in guards] + [o[2] for o in objects]
    if len(set(occupied)) != len(occupied):
        raise MapError("two spawns or objects share a square")
    return crew_spawns, flank_spawns, tuple(guards)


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
