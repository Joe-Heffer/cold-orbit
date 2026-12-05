"""Game state as plain data.

`StaticMap` never changes during a mission and is shared between states.
`GameState` holds everything that changes. The engine always works on a clone,
so callers never see a state mutate.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from typing import Any

from .grid import DIRS4, DIRS8, Pos, add

CREW = "crew"
GUARD = "guard"
SIDES = (CREW, GUARD)

WALL = "#"
FLOOR = "."
DOOR = "+"
WINDOW = "W"
PIPE = "~"
LOW_WALL = "_"  # K5: blocks movement, not sight or shots; gives cover
FULL_COVER = frozenset({WALL, PIPE, WINDOW})  # K1, plus closed doors
CONSOLES = {"V": "gravity", "P": "power", "K": "doors", "C": "drill"}

UNIT = "unit"
CRATE = "crate"
GRENADE = "grenade"
DECOY = "decoy"
CANISTER = "canister"
SOLID_KINDS = frozenset({UNIT, CRATE, CANISTER})

# B1, B2: stances and the gait that sets each one.
STAND = "stand"
CROUCH = "crouch"
PRONE = "prone"
STANCES = (STAND, CROUCH, PRONE)
GAITS = ("run", "sneak", "crawl")
GAIT_STANCE = {"run": STAND, "sneak": CROUCH, "crawl": PRONE}


def other(side: str) -> str:
    return GUARD if side == CREW else CREW


@dataclass(frozen=True, slots=True)
class Console:
    id: str
    kind: str  # gravity | power | doors | drill
    pos: Pos
    circuit: str | None = None


@dataclass(frozen=True, slots=True)
class GuardSpawn:
    id: str
    pos: Pos
    patrol: tuple[Pos, ...] = ()


@dataclass(frozen=True)
class StaticMap:
    name: str
    width: int
    height: int
    tiles: tuple[str, ...]
    room_of: dict[Pos, str]
    rooms: dict[str, frozenset[Pos]]
    doors: dict[str, Pos]
    windows: dict[str, Pos]
    pipes: dict[str, Pos]
    consoles: dict[str, Console]
    circuits: dict[str, frozenset[str]]  # circuit id -> rooms it powers
    extraction_room: str
    crew_spawns: tuple[Pos, ...]
    guard_spawns: tuple[GuardSpawn, ...]
    objects: tuple[tuple[str, str, Pos], ...]  # (id, kind, pos)
    source: str = ""  # original TOML text, kept for replays
    door_at: dict[Pos, str] = field(default_factory=dict)
    window_at: dict[Pos, str] = field(default_factory=dict)
    pipe_at: dict[Pos, str] = field(default_factory=dict)
    console_at: dict[Pos, Console] = field(default_factory=dict)
    circuit_of_room: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "door_at", {p: k for k, p in self.doors.items()})
        object.__setattr__(self, "window_at", {p: k for k, p in self.windows.items()})
        object.__setattr__(self, "pipe_at", {p: k for k, p in self.pipes.items()})
        object.__setattr__(self, "console_at", {c.pos: c for c in self.consoles.values()})
        cor = {}
        for c, rooms in self.circuits.items():
            for r in rooms:
                cor[r] = c
        object.__setattr__(self, "circuit_of_room", cor)

    def __hash__(self) -> int:
        return id(self)

    def in_bounds(self, p: Pos) -> bool:
        return 0 <= p[0] < self.width and 0 <= p[1] < self.height

    def char(self, p: Pos) -> str:
        if not self.in_bounds(p):
            return WALL
        return self.tiles[p[1]][p[0]]

    def all_positions(self) -> Iterator[Pos]:
        for y in range(self.height):
            for x in range(self.width):
                yield (x, y)

    def floor_positions(self) -> list[Pos]:
        return [p for p in self.all_positions() if self.char(p) == FLOOR]


@dataclass(slots=True)
class Entity:
    id: str
    kind: str
    pos: Pos
    side: str | None = None
    role: str | None = None
    status: str = "ok"  # ok | wounded | dead | gone
    vel: Pos = (0, 0)
    tether: int = 0
    item: str | None = None
    grenades: int = 0
    slow_grenades: int = 0
    decoys: int = 0
    fuse: int = -1  # absolute beat on which a grenade detonates
    emit: int = 0  # beats of noise left for a decoy
    owner: str | None = None
    flight: Pos | None = None  # aim square of a grenade thrown this beat
    motion_cause: int | None = None
    patrol: tuple[Pos, ...] = ()
    pinned: bool = False  # K4: loses AP next turn
    stance: str = STAND  # B1: stand | crouch | prone

    @property
    def solid(self) -> bool:
        return self.kind in SOLID_KINDS and self.status not in ("dead", "gone")

    @property
    def alive(self) -> bool:
        return self.kind == UNIT and self.status in ("ok", "wounded")

    @property
    def present(self) -> bool:
        return self.status != "gone"

    def to_dict(self) -> dict[str, Any]:
        d = {f: getattr(self, f) for f in self.__slots__}
        d["pos"] = list(self.pos)
        d["vel"] = list(self.vel)
        d["flight"] = list(self.flight) if self.flight else None
        d["patrol"] = [list(p) for p in self.patrol]
        return d

    @staticmethod
    def from_dict(d: dict[str, Any]) -> Entity:
        d = dict(d)
        d["pos"] = tuple(d["pos"])
        d["vel"] = tuple(d["vel"])
        d["flight"] = tuple(d["flight"]) if d.get("flight") else None
        d["patrol"] = tuple(tuple(p) for p in d.get("patrol", ()))
        return Entity(**d)


@dataclass(slots=True)
class NoiseMarker:
    area: tuple[int, int, int, int]  # x0, y0, x1, y1 inclusive
    noise: str
    turn: int
    beat: int

    def contains(self, p: Pos) -> bool:
        x0, y0, x1, y1 = self.area
        return x0 <= p[0] <= x1 and y0 <= p[1] <= y1

    def centre(self) -> Pos:
        x0, y0, x1, y1 = self.area
        return ((x0 + x1) // 2, (y0 + y1) // 2)

    def tiles(self) -> Iterator[Pos]:
        x0, y0, x1, y1 = self.area
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                yield (x, y)


@dataclass(slots=True)
class Knowledge:
    """What one side knows. Part of the state so views are deterministic."""

    visible: set[str] = field(default_factory=set)  # enemy ids in sight now
    last_known: dict[str, tuple[Pos, int, int]] = field(default_factory=dict)
    markers: list[NoiseMarker] = field(default_factory=list)  # heard during the last turn
    tags: dict[str, int] = field(default_factory=dict)  # enemy id -> last turn the tag lasts
    known_dead: set[str] = field(default_factory=set)

    def clone(self) -> Knowledge:
        return Knowledge(
            set(self.visible),
            dict(self.last_known),
            list(self.markers),
            dict(self.tags),
            set(self.known_dead),
        )


@dataclass(slots=True)
class GameState:
    map: StaticMap
    turn: int
    entities: dict[str, Entity]
    doors: dict[str, bool]  # id -> open
    windows: dict[str, str]  # id -> intact | broken | sealed
    pipes: dict[str, bool]  # id -> broken
    gravity: bool
    power: dict[str, bool]  # circuit -> on
    pressure: dict[Pos, float]
    fog: dict[Pos, int]  # tile -> beats left
    ice: set[Pos]
    dust: dict[Pos, int]
    objective_done: bool = False
    outcome: str | None = None  # crew_win | guard_win
    outcome_reason: str | None = None
    next_event_id: int = 1
    causes: dict[str, int] = field(default_factory=dict)  # environment key -> event id
    knowledge: dict[str, Knowledge] = field(default_factory=dict)
    seed: int = 0  # A7, A8: fixes the rolls to hit; views redact it

    # ----- copying -------------------------------------------------------
    def clone(self) -> GameState:
        return GameState(
            map=self.map,
            turn=self.turn,
            entities={k: replace(v) for k, v in self.entities.items()},
            doors=dict(self.doors),
            windows=dict(self.windows),
            pipes=dict(self.pipes),
            gravity=self.gravity,
            power=dict(self.power),
            pressure=dict(self.pressure),
            fog=dict(self.fog),
            ice=set(self.ice),
            dust=dict(self.dust),
            objective_done=self.objective_done,
            outcome=self.outcome,
            outcome_reason=self.outcome_reason,
            next_event_id=self.next_event_id,
            causes=dict(self.causes),
            knowledge={k: v.clone() for k, v in self.knowledge.items()},
            seed=self.seed,
        )

    # ----- queries -------------------------------------------------------
    def units(self, side: str | None = None, alive: bool = True) -> list[Entity]:
        out = []
        for e in self.entities.values():
            if e.kind != UNIT:
                continue
            if side is not None and e.side != side:
                continue
            if alive and not e.alive:
                continue
            out.append(e)
        return out

    def solid_at(self, p: Pos) -> Entity | None:
        for e in self.entities.values():
            if e.pos == p and e.solid:
                return e
        return None

    def entities_at(self, p: Pos) -> list[Entity]:
        return [e for e in self.entities.values() if e.pos == p and e.present and e.status != "dead"]

    def occupancy(self) -> dict[Pos, str]:
        return {e.pos: e.id for e in self.entities.values() if e.solid}

    def lit(self, p: Pos) -> bool:
        room = self.map.room_of.get(p)
        if room is None:
            return True
        c = self.map.circuit_of_room.get(room)
        return True if c is None else self.power.get(c, True)

    def door_open_at(self, p: Pos) -> bool:
        return self.doors[self.map.door_at[p]]

    def window_state_at(self, p: Pos) -> str:
        return self.windows[self.map.window_at[p]]

    def blocks_move(self, p: Pos, allow_breach: bool = False) -> bool:
        c = self.map.char(p)
        if c == FLOOR:
            return False
        if c == DOOR:
            return not self.door_open_at(p)
        if c == WINDOW:
            return not (allow_breach and self.window_state_at(p) == "broken")
        return True  # wall, pipe, console

    def opaque(self, p: Pos) -> bool:
        """Blocks sight when the square lies between viewer and target."""
        c = self.map.char(p)
        if c in (WALL, PIPE, WINDOW):
            return True
        if c == DOOR and not self.door_open_at(p):
            return True
        return p in self.fog or p in self.dust

    def blocks_effect(self, p: Pos) -> bool:
        """Blocks shots and blasts (fog and dust do not)."""
        c = self.map.char(p)
        if c in (WALL, PIPE, WINDOW):
            return True
        return c == DOOR and not self.door_open_at(p)

    def air_tile(self, p: Pos) -> bool:
        """Square that holds air (part of an air zone)."""
        c = self.map.char(p)
        if c == FLOOR or c == LOW_WALL or c in CONSOLES:
            return True
        return c == DOOR and self.door_open_at(p)

    def low_wall(self, p: Pos) -> bool:
        """B5: a low wall square, the only thing that screens a crouched or prone unit."""
        return self.map.char(p) == LOW_WALL

    def gives_cover(self, p: Pos) -> bool:
        """K1: low walls, consoles, standing crates and canisters, walls, pipes,
        windows and closed doors give cover to a unit next to them."""
        c = self.map.char(p)
        if c == LOW_WALL or c in CONSOLES or c in FULL_COVER:
            return True
        if c == DOOR and not self.door_open_at(p):
            return True
        return any(e.kind in (CRATE, CANISTER) and e.solid for e in self.entities_at(p))

    def is_breach(self, p: Pos) -> bool:
        return self.map.char(p) == WINDOW and self.window_state_at(p) == "broken"

    def can_step(self, a: Pos, b: Pos, allow_breach: bool = False) -> bool:
        """Whether a single 8-way step from a to b is open (ignoring entities).
        A diagonal step may not cut a blocked corner."""
        if self.blocks_move(b, allow_breach):
            return False
        dx, dy = b[0] - a[0], b[1] - a[1]
        if dx and dy:
            if self.blocks_move((a[0] + dx, a[1]), allow_breach) or self.blocks_move(
                (a[0], a[1] + dy), allow_breach
            ):
                return False
        return True

    # ----- air zones -----------------------------------------------------
    def air_zones(self) -> list[tuple[frozenset[Pos], list[str]]]:
        """Connected air squares and the broken windows each zone touches."""
        seen: set[Pos] = set()
        zones = []
        for p in self.pressure:
            if p in seen or not self.air_tile(p):
                continue
            comp = []
            breaches: set[str] = set()
            q = deque([p])
            seen.add(p)
            while q:
                c = q.popleft()
                comp.append(c)
                for d in DIRS4:
                    n = add(c, d)
                    if n in seen:
                        continue
                    if self.air_tile(n):
                        seen.add(n)
                        q.append(n)
                    elif self.is_breach(n):
                        breaches.add(self.map.window_at[n])
            zones.append((frozenset(comp), sorted(breaches)))
        return zones

    def has_air(self, p: Pos) -> bool:
        return self.pressure.get(p, 0.0) > 0.0

    def support_adjacent(self, p: Pos, ignore: str | None = None) -> bool:
        """Something solid to push off from (zero-g movement)."""
        for d in DIRS8:
            n = add(p, d)
            if self.blocks_move(n):
                return True
            s = self.solid_at(n)
            if s is not None and s.id != ignore:
                return True
        return False


def neighbours8(p: Pos) -> Iterable[Pos]:
    return (add(p, d) for d in DIRS8)
