"""Setting up a mission, objectives and win or loss (rules O1, O2)."""

from __future__ import annotations

from ..config import Config
from .events import EK, Event
from .state import CREW, GUARD, SIDES, UNIT, Entity, GameState, Knowledge, StaticMap
from .vision import refresh_knowledge


def new_game(smap: StaticMap, cfg: Config, seed: int = 0) -> tuple[GameState, list[Event]]:
    """The starting state for a mission, plus turn-0 events. `seed` fixes the rolls to hit (A7)."""
    if len(cfg.crew) > len(smap.crew_spawns):
        raise ValueError(f"{len(cfg.crew)} crew but only {len(smap.crew_spawns)} spawn squares")
    ents: dict[str, Entity] = {}
    for m, pos in zip(cfg.crew, smap.crew_spawns, strict=False):
        role = cfg.roles[m.role]
        ents[m.id] = Entity(
            m.id,
            UNIT,
            pos,
            side=CREW,
            role=m.role,
            item=m.item,
            grenades=role.grenades,
            slow_grenades=role.slow_grenades,
            decoys=role.decoys,
            charges=role.charges,
        )
    grole = cfg.roles[cfg.guard_role]
    for g in smap.guard_spawns:
        ents[g.id] = Entity(
            g.id,
            UNIT,
            g.pos,
            side=GUARD,
            role=cfg.guard_role,
            grenades=grole.grenades,
            slow_grenades=grole.slow_grenades,
            decoys=grole.decoys,
            charges=grole.charges,
            patrol=g.patrol,
        )
    for oid, kind, pos in smap.objects:
        ents[oid] = Entity(oid, kind, pos)
    pressure = {}
    for p in smap.all_positions():
        c = smap.char(p)
        if c in (".", "+") or p in smap.console_at:
            pressure[p] = 1.0
    state = GameState(
        map=smap,
        turn=1,
        entities=ents,
        doors={d: True for d in smap.doors},
        windows={w: "intact" for w in smap.windows},
        pipes={p: False for p in smap.pipes},
        gravity=True,
        power={c: True for c in smap.circuits},
        pressure=pressure,
        fog={},
        ice=set(),
        dust={},
        knowledge={s: Knowledge() for s in SIDES},
        seed=seed,
    )
    refresh_knowledge(state, cfg.rules)
    events: list[Event] = []
    if cfg.transmitter_job and cfg.transmitter_job in ents:
        events.append(Event(state.next_event_id, 0, 0, "setup", EK.JOB_OFFERED, actor=cfg.transmitter_job))
        state.next_event_id += 1
    return state, events


def crew_extracted(state: GameState) -> bool:
    alive = state.units(CREW)
    if not alive or not state.objective_done:
        return False
    room = state.map.rooms[state.map.extraction_room]
    return all(u.pos in room for u in alive)


def check_beat_end(state: GameState) -> tuple[str, str] | None:
    if not state.units(CREW):
        return ("guard_win", "crew eliminated")
    return None


def check_turn_end(state: GameState, cfg: Config) -> tuple[str, str] | None:
    r = check_beat_end(state)
    if r:
        return r
    if crew_extracted(state):
        return ("crew_win", "objective complete and crew extracted")
    if state.turn >= cfg.rules.max_turns:
        return ("guard_win", "out of time")
    return None
