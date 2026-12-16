"""Plain-text rendering of the grid, with optional ANSI colour. No dependencies."""

from __future__ import annotations

from ..engine.grid import Pos
from ..engine.state import CANISTER, CONSOLES, CRATE, CREW, DECOY, GRENADE, UNIT, Entity, GameState

RESET = "\x1b[0m"
DIM = "\x1b[2m"
BOLD = "\x1b[1m"
FG = {
    "red": "\x1b[31m",
    "green": "\x1b[32m",
    "yellow": "\x1b[33m",
    "blue": "\x1b[34m",
    "magenta": "\x1b[35m",
    "cyan": "\x1b[36m",
    "white": "\x1b[37m",
    "grey": "\x1b[90m",
}
BG = {"yellow": "\x1b[43m", "blue": "\x1b[44m", "red": "\x1b[41m", "grey": "\x1b[100m"}

LEGEND = (
    "Legend: E G S L crew (lower case = wounded)  1-6 guards  ? last known position  x body\n"
    "        # wall  + closed door  ' open door  W window  X breach  = sealed window  ^ blown wall  ~ pipe\n"
    "        V gravity  P power  K door control  C drill  $ salvage cache  T transmitter point\n"
    "        o crate  * canister  ! grenade  d decoy\n"
    "        % fog  , ice dust  : ice   noise markers are highlighted, dark rooms are dim"
)


def unit_glyph(e: Entity) -> str:
    if e.side == CREW:
        g = e.id[0].upper()
    else:
        digits = "".join(ch for ch in e.id if ch.isdigit())
        g = digits[-1:] or e.id[0]
    if e.status == "wounded":
        g = g.lower() if g.isalpha() else g
    return str(g)


def tile_glyph(s: GameState, p: Pos) -> str:
    if p in s.holes:
        return "X" if s.hull_hole(p) else "^"  # X5, X6
    c = s.map.char(p)
    if c == "+":
        return "'" if s.door_open_at(p) else "+"
    if c == "W":
        st = s.window_state_at(p)
        return {"intact": "W", "broken": "X", "sealed": "="}[st]
    if c in CONSOLES:
        return c
    if c == ".":
        if p in s.fog:
            return "%"
        if p in s.dust:
            return ","
        if p in s.ice:
            return ":"
    return c


def render(
    s: GameState,
    side: str | None = None,
    visible: frozenset | None = None,
    colour: bool = True,
    marks: dict[Pos, str] | None = None,
) -> str:
    """Render a state. With `side` and `visible`, renders that side's view:
    last known positions, noise markers and fog of war."""
    m = s.map
    know = s.knowledge.get(side) if side else None
    noise: set[Pos] = set()
    lkp: dict[Pos, str] = {}
    if know is not None:
        for mk in know.markers:
            noise |= set(mk.tiles())
        for eid, (pos, _t, _b) in know.last_known.items():
            if eid not in know.visible and eid in s.entities and s.entities[eid].side != side:
                continue
            if eid not in know.visible and eid not in s.entities:
                lkp[pos] = "?"
    ents: dict[Pos, tuple[str, str]] = {}
    order = sorted(
        (e for e in s.entities.values() if e.present),
        key=lambda e: (e.kind == UNIT and e.alive, e.kind == UNIT),
    )
    for e in order:
        if e.kind == UNIT:
            if not e.alive:
                ents[e.pos] = ("x", "grey")
            else:
                col = "green" if e.side == CREW else "red"
                if know is not None and e.side != side and e.id in know.tags and e.id not in know.visible:
                    col = "magenta"
                ents[e.pos] = (unit_glyph(e), col)
        elif e.kind == CRATE:
            ents.setdefault(e.pos, ("o", "white"))
        elif e.kind == CANISTER:
            ents.setdefault(e.pos, ("*", "cyan"))
        elif e.kind == GRENADE:
            ents[e.pos] = ("!", "yellow")
        elif e.kind == DECOY:
            ents.setdefault(e.pos, ("d", "blue"))
    lines = ["   " + "".join(str(x // 10) if x >= 10 else " " for x in range(m.width))]
    lines.append("   " + "".join(str(x % 10) for x in range(m.width)))
    for y in range(m.height):
        row = [f"{y:2d} "]
        for x in range(m.width):
            p = (x, y)
            ch = tile_glyph(s, p)
            tint: str | None = None
            if ch in ("%", ","):
                tint = "grey"
            elif ch == ":":
                tint = "cyan"
            elif ch in "VPKC":
                tint = "yellow"
            elif ch in "X=":
                tint = "red"
            elif ch == "_":
                tint = "yellow"
            if p in ents:
                ch, tint = ents[p]
            elif p in lkp:
                ch, tint = lkp[p], "magenta"
            if marks and p in marks:
                ch, tint = marks[p], "blue"
            if not colour:
                row.append(ch)
                continue
            style = ""
            if tint:
                style += FG[tint]
            if (visible is not None and p not in visible and p not in ents) or not s.lit(p):
                style += DIM
            if p in noise:
                style += BG["yellow"]
            row.append(f"{style}{ch}{RESET}" if style else ch)
        lines.append("".join(row))
    return "\n".join(lines)


def status_lines(s: GameState, side: str) -> list[str]:
    out = []
    for u in sorted(s.units(side, alive=False), key=lambda e: e.id):
        kit = []
        if u.grenades:
            kit.append(f"grenades {u.grenades}")
        if u.slow_grenades:
            kit.append(f"slow grenades {u.slow_grenades}")
        if u.decoys:
            kit.append(f"decoys {u.decoys}")
        if u.flashbangs:
            kit.append(f"flashbangs {u.flashbangs}")
        if u.item:
            kit.append(u.item.replace("_", " "))
        if u.tether:
            kit.append(f"tethered {u.tether}")
        if u.vel != (0, 0):
            kit.append(f"drifting {u.vel}")
        if u.stunned and u.alive:
            kit.insert(0, f"stunned {u.stunned}")  # F4: beats of stun left
        if u.stance != "stand" and u.alive:
            kit.insert(0, {"crouch": "crouching", "prone": "prone"}.get(u.stance, u.stance))
        out.append(f"  {unit_glyph(u)} {u.id:<4} {u.role or '':<10} {u.status:<8} at {u.pos}  " + ", ".join(kit))
    return out


def env_line(s: GameState, turn: int | None = None) -> str:
    doors = " ".join(f"{d}:{'open' if o else 'closed'}" for d, o in sorted(s.doors.items()))
    wins = " ".join(f"{w}:{st}" for w, st in sorted(s.windows.items()))
    power = " ".join(f"{c}:{'on' if on else 'off'}" for c, on in sorted(s.power.items()))
    return (
        f"Turn {turn if turn is not None else s.turn}  gravity {'on' if s.gravity else 'OFF'}  power {power}  doors {doors}  windows {wins}"
        + ("  objective DONE" if s.objective_done else "")
        + side_jobs_text(s)
    )


def side_jobs_text(s: GameState) -> str:
    """O3, O4: what is left of the side jobs, for the status line."""
    parts = []
    for c in s.map.consoles.values():
        if c.kind == "cache":
            who = s.loot.get(c.id)
            parts.append(f"{c.id}:{'carried by ' + who if who else 'untouched'}")
    if s.transmitter_job and "transmitter" in s.map.consoles:
        parts.append(f"transmitter ({s.transmitter_job}):{'planted' if s.transmitter else 'not yet'}")
    return ("  side jobs " + " ".join(parts)) if parts else ""
