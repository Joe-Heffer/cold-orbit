"""Build small scenarios from inline ASCII for tests."""

from __future__ import annotations

from collections import deque

from cold_orbit.config import Config, default_config
from cold_orbit.engine.actions import Plan
from cold_orbit.engine.maploader import parse_map
from cold_orbit.engine.mission import new_game
from cold_orbit.engine.resolve import resolve_turn
from cold_orbit.engine.state import CONSOLES, GameState

ROLE_OF = {"E": "engineer", "G": "gunner", "S": "scout", "L": "leader"}


def _rooms(rows: list[str]) -> dict[str, tuple[int, int]]:
    seen: set = set()
    seeds = {}
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if (x, y) in seen or not (ch in ".o*" or ch in CONSOLES or ch.isalnum()) or ch in "W":
                continue
            if ch == "#" or ch == "+" or ch == "~":
                continue
            q = deque([(x, y)])
            seen.add((x, y))
            comp = [(x, y)]
            while q:
                cx, cy = q.popleft()
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= ny < len(rows) and 0 <= nx < len(rows[ny]) and (nx, ny) not in seen:
                        c = rows[ny][nx]
                        if c not in "#+~W":
                            seen.add((nx, ny))
                            q.append((nx, ny))
                            comp.append((nx, ny))
            floor = [p for p in comp if rows[p[1]][p[0]] not in CONSOLES and rows[p[1]][p[0]] != "_"]
            seeds[f"r{len(seeds) + 1}"] = floor[0]
    return seeds


def scenario(
    layout: str,
    rules: dict | None = None,
    circuits: dict | None = None,
    cfg: Config | None = None,
    seed: int = 0,
) -> tuple[GameState, Config]:
    """Crew are capital letters E G S L (engineer, gunner, scout, leader), with ids
    e, g, s, l. Guards are digits 1-9 with ids g1..g9. Other characters follow the map key."""
    state, c, _source = scenario_with_source(layout, rules, circuits, cfg, seed)
    return state, c


def scenario_with_source(
    layout: str,
    rules: dict | None = None,
    circuits: dict | None = None,
    cfg: Config | None = None,
    seed: int = 0,
) -> tuple[GameState, Config, str]:
    """As `scenario`, and also return the map source, so a replay can rebuild the start.
    Crew are capital letters E G S L (engineer, gunner, scout, leader), with ids
    e, g, s, l. Guards are digits 1-9 with ids g1..g9. Other characters follow the map key."""
    rows = [r for r in layout.strip("\n").split("\n")]
    rows = [r.strip() for r in rows]
    crew = []
    guards = []
    clean = []
    for y, row in enumerate(rows):
        out = []
        for x, ch in enumerate(row):
            if ch in ROLE_OF:
                crew.append((ch, (x, y)))
                out.append(".")
            elif ch.isdigit():
                guards.append((f"g{ch}", (x, y)))
                out.append(".")
            else:
                out.append(ch)
        clean.append("".join(out))
    crew.sort()
    rooms = _rooms(clean)
    lines = [
        'name = "test"',
        'extraction_room = "r1"',
        "crew_spawns = [" + ", ".join(f"[{p[0]}, {p[1]}]" for _, p in crew) + "]",
        'layout = """',
        *clean,
        '"""',
        "[rooms]",
        *[f"{k} = [{v[0]}, {v[1]}]" for k, v in rooms.items()],
    ]
    for cname, (room_names, console) in (circuits or {}).items():
        lines.append(f"[circuits.{cname}]")
        lines.append("rooms = [" + ", ".join(f'"{r}"' for r in room_names) + "]")
        lines.append(f"console = [{console[0]}, {console[1]}]")
    for gid, p in guards:
        lines += ["[[guards]]", f'id = "{gid}"', f"pos = [{p[0]}, {p[1]}]"]
    source = "\n".join(lines) + "\n"
    smap = parse_map(source)
    base = cfg or default_config()
    data = base.model_dump()
    data["crew"] = [
        {"id": ch.lower(), "role": ROLE_OF[ch], "item": {"E": "breach_seal", "G": "tether", "S": "smoke", "L": "medical_foam"}[ch]}
        for ch, _ in crew
    ]
    data["transmitter_job"] = None
    # Scenario tests check the S, W and K rules exactly, so shots always hit
    # and units share symmetric 2-HP / neutral-aim baselines unless a test
    # passes an explicit cfg or overrides rules.
    if cfg is None:
        data["roles"] = {
            name: {**role, "hp": 2, "aim_offset": 0.0}
            for name, role in data["roles"].items()
        }
    data["rules"] = {**data["rules"], "accuracy": False, **(rules or {})}
    c = Config.model_validate(data)
    state, _ = new_game(smap, c, seed)
    return state, c, source


def run(state: GameState, cfg: Config, crew: Plan | None = None, guard: Plan | None = None):
    return resolve_turn(state, {"crew": crew or {}, "guard": guard or {}}, cfg)


def kinds(events) -> list[str]:
    return [e.kind.value for e in events]
