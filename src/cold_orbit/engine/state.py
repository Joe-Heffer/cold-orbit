"""Game state as plain data.

`StaticMap` never changes during a mission and is shared between states.
`GameState` holds everything that changes. The engine always works on a clone,
so callers never see a state mutate.
"""

from __future__ import annotations

import operator
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from .grid import DIRS4, DIRS8, Pos, add, line

CREW = "crew"
GUARD = "guard"
SIDES = (CREW, GUARD)
DIRS4_SORTED: tuple[Pos, ...] = ((-1, 0), (0, -1), (0, 1), (1, 0))

WALL = "#"
FLOOR = "."
DOOR = "+"
WINDOW = "W"
PIPE = "~"
LOW_WALL = "_"  # K5: blocks movement, not sight or shots; gives cover
FULL_COVER = frozenset({WALL, PIPE, WINDOW})  # K1, plus closed doors
CONSOLES = {"V": "gravity", "P": "power", "K": "doors", "C": "drill", "$": "cache", "T": "transmitter"}

UNIT = "unit"
CRATE = "crate"
GRENADE = "grenade"
DECOY = "decoy"
CANISTER = "canister"
CHARGE = "charge"  # X2: a breach charge stuck to a wall; never moves
SOLID_KINDS = frozenset({UNIT, CRATE, CANISTER})

# B1, B2: stances and the gait that sets each one.
STAND = "stand"
CROUCH = "crouch"
PRONE = "prone"
STANCES = (STAND, CROUCH, PRONE)
GAITS = ("run", "sneak", "crawl")
GAIT_STANCE = {"run": STAND, "sneak": CROUCH, "crawl": PRONE}

# U1 to U4: augments. They belong to the entity, never to a side.
MAG_BOOTS = "mag_boots"
AIR_TANK = "air_tank"
OPTIC_LINK = "optic_link"
WIRED_REFLEXES = "wired_reflexes"


def other(side: str) -> str:
    return GUARD if side == CREW else CREW


@dataclass(frozen=True, slots=True)
class Console:
    id: str
    kind: str  # gravity | power | doors | drill | cache | transmitter
    pos: Pos
    circuit: str | None = None


@dataclass(frozen=True, slots=True)
class GuardSpawn:
    id: str
    pos: Pos
    patrol: tuple[Pos, ...] = ()
    role: str | None = None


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
    flank_spawns: tuple[Pos, ...] = ()  # S7: optional alternate entry unlocked by clean orbital skim
    source: str = ""  # original TOML text, kept for replays
    door_at: dict[Pos, str] = field(default_factory=dict)
    window_at: dict[Pos, str] = field(default_factory=dict)
    pipe_at: dict[Pos, str] = field(default_factory=dict)
    console_at: dict[Pos, Console] = field(default_factory=dict)
    circuit_of_room: dict[str, str] = field(default_factory=dict)
    floor_tiles: tuple[Pos, ...] = ()
    low_walls: frozenset[Pos] = frozenset()
    air_seeds: tuple[Pos, ...] = ()
    door_ids: tuple[str, ...] = ()
    window_ids: tuple[str, ...] = ()
    _doors_getter: Callable[[dict[str, bool]], tuple[bool, ...]] | None = field(
        default=None, repr=False, compare=False
    )
    lean_candidates_static: dict[Pos, tuple[Pos, ...]] = field(
        default_factory=dict, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        door_at = {p: k for k, p in self.doors.items()}
        window_at = {p: k for k, p in self.windows.items()}
        pipe_at = {p: k for k, p in self.pipes.items()}
        console_at = {c.pos: c for c in self.consoles.values()}
        cor = {}
        for c, rooms in self.circuits.items():
            for r in rooms:
                cor[r] = c
        floors: list[Pos] = []
        lows: list[Pos] = []
        seeds: list[Pos] = []
        for y, row in enumerate(self.tiles):
            for x, ch in enumerate(row):
                p = (x, y)
                if ch == FLOOR:
                    floors.append(p)
                    seeds.append(p)
                elif ch == DOOR or p in console_at:
                    seeds.append(p)
                elif ch == LOW_WALL:
                    lows.append(p)
        door_ids = tuple(self.doors)
        doors_getter = operator.itemgetter(*door_ids) if len(door_ids) >= 2 else None
        lean_cands: dict[Pos, tuple[Pos, ...]] = {}
        wall_like = (WALL, PIPE, WINDOW)
        w, h = self.width, self.height
        tiles = self.tiles
        for y in range(h):
            for x in range(w):
                has_wall = False
                for dx, dy in DIRS4_SORTED:
                    nx, ny = x + dx, y + dy
                    ch = tiles[ny][nx] if (0 <= nx < w and 0 <= ny < h) else WALL
                    if ch in wall_like:
                        has_wall = True
                        break
                if not has_wall:
                    continue
                cands = []
                for dx, dy in DIRS4_SORTED:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and tiles[ny][nx] not in wall_like:
                        cands.append((nx, ny))
                if cands:
                    lean_cands[(x, y)] = tuple(cands)
        object.__setattr__(self, "door_at", door_at)
        object.__setattr__(self, "window_at", window_at)
        object.__setattr__(self, "pipe_at", pipe_at)
        object.__setattr__(self, "console_at", console_at)
        object.__setattr__(self, "circuit_of_room", cor)
        object.__setattr__(self, "floor_tiles", tuple(floors))
        object.__setattr__(self, "low_walls", frozenset(lows))
        object.__setattr__(self, "air_seeds", tuple(seeds))
        object.__setattr__(self, "door_ids", door_ids)
        object.__setattr__(self, "window_ids", tuple(self.windows))
        object.__setattr__(self, "_doors_getter", doors_getter)
        object.__setattr__(self, "lean_candidates_static", lean_cands)

    def __hash__(self) -> int:
        return id(self)

    def in_bounds(self, p: Pos) -> bool:
        return 0 <= p[0] < self.width and 0 <= p[1] < self.height

    def char(self, p: Pos) -> str:
        x, y = p
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.tiles[y][x]
        return WALL

    def all_positions(self) -> Iterator[Pos]:
        for y in range(self.height):
            for x in range(self.width):
                yield (x, y)

    def is_hull(self, p: Pos) -> bool:
        """X6: a square on the map edge, with space beyond it."""
        x, y = p
        w, h = self.width, self.height
        return 0 <= x < w and 0 <= y < h and (x == 0 or y == 0 or x == w - 1 or y == h - 1)

    def floor_positions(self) -> list[Pos]:
        return list(self.floor_tiles)


@dataclass(frozen=True, slots=True)
class CrewStart:
    """C1 to C3: one crew member as a campaign roster sends them into a mission.

    Kit counts of None take the role's defaults; status is ok or wounded. `name` is the
    roster name, carried into replays for presentation only: no rule reads it."""

    id: str
    role: str
    item: str | None = None
    status: str = "ok"
    grenades: int | None = None
    slow_grenades: int | None = None
    decoys: int | None = None
    charges: int | None = None
    augments: tuple[str, ...] = ()  # U1 to U4
    sealed: bool = False  # V6: vacuum-rated chassis (frame or salvaged bionic)
    flashbangs: int | None = None  # F1
    name: str = ""  # presentation only
    weapon: str | None = None  # E3: None takes the role's weapon

    def to_dict(self) -> dict[str, Any]:
        d = {f: getattr(self, f) for f in self.__slots__}
        d["augments"] = list(self.augments)
        return d

    @staticmethod
    def from_dict(d: dict[str, Any]) -> CrewStart:
        d = dict(d)
        d["augments"] = tuple(d.get("augments") or ())
        return CrewStart(**d)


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
    charges: int = 0  # X1: breach charges carried
    fuse: int = -1  # absolute beat on which a grenade detonates
    emit: int = 0  # beats of noise left for a decoy
    owner: str | None = None
    flight: Pos | None = None  # aim square of a grenade thrown this beat
    motion_cause: int | None = None
    patrol: tuple[Pos, ...] = ()
    pinned: bool = False  # K4: loses AP next turn
    stance: str = STAND  # B1: stand | crouch | prone
    vacuum_beats: int = 0  # V3: consecutive beats spent in vacuum (buffer up to rules.suit_air)
    hp: int = 2  # H1: remaining hits before dying
    max_hp: int = 2  # H1: starting hits for this role
    augments: tuple[str, ...] = ()  # U1 to U4: fitted for good, never used up
    sealed: bool = False  # V6: immune to V3 vacuum asphyxiation; still subject to V2 vent pull
    flashbangs: int = 0  # F1: flashbangs carried
    flash: bool = False  # F1: this grenade is a flashbang
    stunned: int = 0  # F4: beats of stun left, counting the current beat (0: not stunned)
    exposed: bool = False  # K4: pinned last turn; a covered hit this turn wounds
    weapon: str | None = None  # E3: the gun a unit carries (None: its role's)

    def clone(self) -> Entity:
        return Entity(
            self.id,
            self.kind,
            self.pos,
            self.side,
            self.role,
            self.status,
            self.vel,
            self.tether,
            self.item,
            self.grenades,
            self.slow_grenades,
            self.decoys,
            self.charges,
            self.fuse,
            self.emit,
            self.owner,
            self.flight,
            self.motion_cause,
            self.patrol,
            self.pinned,
            self.stance,
            self.vacuum_beats,
            self.hp,
            self.max_hp,
            self.augments,
            self.sealed,
            self.flashbangs,
            self.flash,
            self.stunned,
            self.exposed,
            self.weapon,
        )

    def walks(self, gravity: bool) -> bool:
        """P5, U1: walks step by step (gravity, a tether or mag boots) rather than pushing off."""
        return gravity or self.tether > 0 or MAG_BOOTS in self.augments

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
        d["augments"] = list(self.augments)
        return d

    @staticmethod
    def from_dict(d: dict[str, Any]) -> Entity:
        d = dict(d)
        d["pos"] = tuple(d["pos"])
        d["vel"] = tuple(d["vel"])
        d["flight"] = tuple(d["flight"]) if d.get("flight") else None
        d["patrol"] = tuple(tuple(p) for p in d.get("patrol", ()))
        d["augments"] = tuple(d.get("augments") or ())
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
    # I9: emptied caches this side has noticed -> (suspicion marker, last turn it is laid again)
    suspicions: dict[str, tuple[NoiseMarker, int]] = field(default_factory=dict)

    def clone(self) -> Knowledge:
        return Knowledge(
            set(self.visible),
            dict(self.last_known),
            list(self.markers),
            dict(self.tags),
            set(self.known_dead),
            dict(self.suspicions),
        )


@lru_cache(maxsize=512)
def _air_zones_cached(
    smap: StaticMap,
    doors_key: tuple[bool, ...],
    broken_windows_key: tuple[bool, ...],
    holes_key: frozenset[Pos],
) -> tuple[tuple[frozenset[Pos], tuple[str, ...]], ...]:
    open_doors = {smap.doors[did] for did, is_open in zip(smap.door_ids, doors_key, strict=True) if is_open}
    broken_windows = {
        smap.windows[wid]: wid for wid, broken in zip(smap.window_ids, broken_windows_key, strict=True) if broken
    }
    interior_holes = {p for p in holes_key if not smap.is_hull(p)}
    hull_holes = holes_key - interior_holes
    tiles = smap.tiles
    w, h = smap.width, smap.height

    def is_air(p: Pos) -> bool:
        x, y = p
        if not (0 <= x < w and 0 <= y < h):
            return False
        if p in interior_holes:
            return True
        c = tiles[y][x]
        if c == FLOOR or c == LOW_WALL or c in CONSOLES:
            return True
        return c == DOOR and p in open_doors

    seeds = smap.air_seeds if not interior_holes else (*smap.air_seeds, *sorted(interior_holes))
    seen: set[Pos] = set()
    zones: list[tuple[frozenset[Pos], tuple[str, ...]]] = []
    for p in seeds:
        if p in seen or not is_air(p):
            continue
        comp: list[Pos] = []
        breaches: set[str] = set()
        q = deque([p])
        seen.add(p)
        while q:
            cx, cy = q.popleft()
            comp.append((cx, cy))
            for dx, dy in DIRS4:
                n = (cx + dx, cy + dy)
                if n in seen:
                    continue
                if is_air(n):
                    seen.add(n)
                    q.append(n)
                elif n in broken_windows:
                    breaches.add(broken_windows[n])
                elif n in hull_holes:
                    breaches.add(f"hole:{n[0]},{n[1]}")
        zones.append((frozenset(comp), tuple(sorted(breaches))))
    return tuple(zones)


@lru_cache(maxsize=512)
def _air_graph_cached(
    smap: StaticMap,
    doors_key: tuple[bool, ...],
    holes_key: frozenset[Pos],
) -> dict[Pos, tuple[Pos, ...]]:
    """8-way adjacency over air tiles for sound propagation, cached per door/hole layout."""
    open_doors = {smap.doors[did] for did, is_open in zip(smap.door_ids, doors_key, strict=True) if is_open}
    interior_holes = {p for p in holes_key if not smap.is_hull(p)}
    tiles = smap.tiles
    air: set[Pos] = set(interior_holes)
    for y, row in enumerate(tiles):
        for x, c in enumerate(row):
            if c == FLOOR or c == LOW_WALL or c in CONSOLES or (c == DOOR and (x, y) in open_doors):
                air.add((x, y))
    graph: dict[Pos, tuple[Pos, ...]] = {}
    for cx, cy in air:
        nbrs = []
        for dx, dy in DIRS8:
            n = (cx + dx, cy + dy)
            if n in air:
                nbrs.append(n)
        graph[(cx, cy)] = tuple(nbrs)
    return graph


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
    holes: set[Pos] = field(default_factory=set)  # X4: walls blown open by breach charges
    loot: dict[str, str] = field(default_factory=dict)  # O3: cache id -> crew member carrying it
    transmitter_job: str | None = None  # O4: crew member offered the transmitter job (None: no job)
    transmitter: str | None = None  # O4: who planted the transmitter
    exterior: str = "vacuum"  # S10: vacuum | dust | fog (inward breach atmosphere)
    dark_exterior: bool = False  # S10: >15 AU outer dark (no exterior ambient light)
    turn_limit: int = 0  # O7: turns this mission allows (0: not set, use rules.max_turns; 0 there means no limit)
    defend: bool = False  # O8: a defence mission: the crew hold the helm (the C console) against boarders
    helm_taken: bool = False  # O8: a boarder has worked the helm

    # ----- copying -------------------------------------------------------
    def clone(self) -> GameState:
        return GameState(
            map=self.map,
            turn=self.turn,
            entities={k: v.clone() for k, v in self.entities.items()},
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
            holes=set(self.holes),
            loot=dict(self.loot),
            transmitter_job=self.transmitter_job,
            transmitter=self.transmitter,
            exterior=self.exterior,
            dark_exterior=self.dark_exterior,
            turn_limit=self.turn_limit,
            defend=self.defend,
            helm_taken=self.helm_taken,
        )

    # ----- cache keys ----------------------------------------------------
    def doors_key(self) -> tuple[bool, ...]:
        if (getter := self.map._doors_getter) is not None:
            return getter(self.doors)
        if self.map.door_ids:
            return (self.doors[self.map.door_ids[0]],)
        return ()

    def broken_windows_key(self) -> tuple[bool, ...]:
        wins = self.windows
        return tuple(wins[w] == "broken" for w in self.map.window_ids)

    def holes_key(self) -> frozenset[Pos]:
        return frozenset(self.holes) if self.holes else frozenset()

    def has_breaches(self) -> bool:
        """True if any window is broken or any outer hull wall is blown open."""
        if any(st == "broken" for st in self.windows.values()):
            return True
        return bool(self.holes) and any(self.map.is_hull(h) for h in self.holes)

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

    def all_lit(self) -> bool:
        return False not in self.power.values()

    def lit(self, p: Pos) -> bool:
        if False not in self.power.values():
            return True
        room = self.map.room_of.get(p)
        if room is None:
            return True
        c = self.map.circuit_of_room.get(room)
        return True if c is None else self.power.get(c, True)

    def char(self, p: Pos) -> str:
        """The map character, with interior holes read as floor (X5)."""
        m = self.map
        if self.holes and p in self.holes and not m.is_hull(p):
            return FLOOR
        x, y = p
        if 0 <= x < m.width and 0 <= y < m.height:
            return m.tiles[y][x]
        return WALL

    def hull_hole(self, p: Pos) -> bool:
        """X6: a blown hole in the outer hull, a breach like a broken window."""
        return bool(self.holes) and p in self.holes and self.map.is_hull(p)

    def door_open_at(self, p: Pos) -> bool:
        return self.doors[self.map.door_at[p]]

    def window_state_at(self, p: Pos) -> str:
        return self.windows[self.map.window_at[p]]

    def blocks_move(self, p: Pos, allow_breach: bool = False) -> bool:
        c = self.char(p)
        if c == FLOOR:
            return False
        if c == DOOR:
            return not self.doors[self.map.door_at[p]]
        if c == WINDOW:
            return not (allow_breach and self.windows[self.map.window_at[p]] == "broken")
        if self.hull_hole(p):
            return not allow_breach
        return True  # wall, pipe, console

    def opaque(self, p: Pos) -> bool:
        """Blocks sight when the square lies between viewer and target."""
        c = self.char(p)
        if c == WALL or c == PIPE or c == WINDOW:
            return True
        if c == DOOR and not self.doors[self.map.door_at[p]]:
            return True
        return (bool(self.fog) and p in self.fog) or (bool(self.dust) and p in self.dust)

    def blocks_effect(self, p: Pos) -> bool:
        """Blocks shots and blasts (fog and dust do not)."""
        c = self.char(p)
        if c == WALL or c == PIPE or c == WINDOW:
            return True
        return c == DOOR and not self.doors[self.map.door_at[p]]

    def fire_line(self, a: Pos, b: Pos) -> tuple[Pos, ...]:
        """S1: the squares a shot from `a` to `b` passes, both ends included. Like sight,
        a shot takes whichever of the two Bresenham lines between the squares is clear:
        `line(a, b)` unless a wall, pipe, window or closed door stands strictly between
        the ends on it while the reverse line is clear. Units never change the choice."""
        fwd = line(a, b)
        if not any(self.blocks_effect(p) for p in fwd[1:-1]):
            return fwd
        rev = line(b, a)
        if any(self.blocks_effect(p) for p in rev[1:-1]):
            return fwd
        return rev[::-1]

    def air_tile(self, p: Pos) -> bool:
        """Square that holds air (part of an air zone)."""
        c = self.char(p)
        if c == FLOOR or c == LOW_WALL or c in CONSOLES:
            return True
        return c == DOOR and self.doors[self.map.door_at[p]]

    def low_wall(self, p: Pos) -> bool:
        """A low wall tile (`_`)."""
        return self.char(p) == LOW_WALL

    def low_cover(self, p: Pos) -> bool:
        """B5: waist-high cover (low wall, console, or standing crate) that a unit
        can shoot over and that screens a crouched or prone unit behind it."""
        c = self.char(p)
        if c == LOW_WALL or c in CONSOLES:
            return True
        return any(e.kind == CRATE and e.solid for e in self.entities_at(p))

    def lean_squares(self, pos: Pos) -> tuple[Pos, ...]:
        """Y1, Y2: open squares orthogonally next to `pos` that a unit beside a wall
        (or a pipe or window in one) can lean into to peek, shoot, or watch round a corner or doorway."""
        if not self.holes and self.map.in_bounds(pos):
            cands = self.map.lean_candidates_static.get(pos)
            if not cands:
                return ()
            door_at = self.map.door_at
            doors = self.doors
            out = []
            for p in cands:
                did = door_at.get(p)
                if did is not None and not doors[did]:
                    continue
                if self.solid_at(p) is not None:
                    continue
                out.append(p)
            return tuple(out)
        px, py = pos
        if not any(self.char((px + dx, py + dy)) in (WALL, PIPE, WINDOW) for dx, dy in DIRS4_SORTED):
            return ()
        out = []
        w, h = self.map.width, self.map.height
        for dx, dy in DIRS4_SORTED:
            p = (px + dx, py + dy)
            if not (0 <= p[0] < w and 0 <= p[1] < h) or self.blocks_effect(p):
                continue
            if self.solid_at(p) is not None:
                continue
            out.append(p)
        return tuple(out)

    def door_frame(self, p: Pos) -> bool:
        """Y4: a wall square orthogonally next to a door square (open or closed)."""
        return self.char(p) == WALL and any(self.char(add(p, d)) == DOOR for d in DIRS4)

    def in_doorway(self, p: Pos) -> bool:
        """Y4 analysis: a square orthogonally next to a door frame, where a unit is
        tucked into a doorway. Used only to tag shot events, not by any rule."""
        return any(self.door_frame(add(p, d)) for d in DIRS4)

    def gives_cover(self, p: Pos) -> bool:
        """K1: low walls, consoles, standing crates and canisters, walls, pipes,
        windows and closed doors give cover to a unit next to them."""
        c = self.char(p)
        if c == LOW_WALL or c in CONSOLES or c in FULL_COVER:
            return True
        if c == DOOR and not self.doors[self.map.door_at[p]]:
            return True
        return any(e.kind in (CRATE, CANISTER) and e.solid for e in self.entities_at(p))

    def is_breach(self, p: Pos) -> bool:
        m = self.map
        x, y = p
        if 0 <= x < m.width and 0 <= y < m.height and m.tiles[y][x] == WINDOW:
            return self.windows[m.window_at[p]] == "broken"
        return self.hull_hole(p)

    def breach_id(self, p: Pos) -> str:
        """Window id for a broken window, `hole:x,y` for a hull hole (X6)."""
        w = self.map.window_at.get(p)
        return w if w is not None else f"hole:{p[0]},{p[1]}"

    @staticmethod
    def breach_cause_key(bid: str) -> str:
        """Key in `causes` of the event that opened a breach."""
        return bid if bid.startswith("hole:") else f"window:{bid}"

    def breach_pos(self, bid: str) -> Pos:
        if bid.startswith("hole:"):
            x, y = bid[5:].split(",")
            return (int(x), int(y))
        return self.map.windows[bid]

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

    # ----- air zones & adjacency -----------------------------------------
    def air_zones(self) -> tuple[tuple[frozenset[Pos], tuple[str, ...]], ...]:
        """Connected air squares and the breaches each zone touches, cached per door/breach/hole layout."""
        return _air_zones_cached(self.map, self.doors_key(), self.broken_windows_key(), self.holes_key())

    def air_graph(self) -> dict[Pos, tuple[Pos, ...]]:
        """8-way adjacency over open air tiles, cached per door/hole layout."""
        return _air_graph_cached(self.map, self.doors_key(), self.holes_key())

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
