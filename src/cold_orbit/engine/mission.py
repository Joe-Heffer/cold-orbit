"""Setting up a mission, objectives, side jobs and win or loss (rules O1 to O6)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..config import Config
from .events import EK, Event
from .state import CREW, GUARD, SIDES, UNIT, CrewStart, Entity, GameState, Knowledge, StaticMap
from .vision import refresh_knowledge


def default_crew(cfg: Config) -> list[CrewStart]:
    """The crew a mission starts with outside a campaign: the config's crew, unhurt, with role kit."""
    return [CrewStart(m.id, m.role, m.item, augments=tuple(m.augments)) for m in cfg.crew]


def new_game(
    smap: StaticMap, cfg: Config, seed: int = 0, crew: Sequence[CrewStart] | None = None
) -> tuple[GameState, list[Event]]:
    """The starting state for a mission, plus turn-0 events. `seed` fixes the rolls to hit (A7).

    `crew` (C1 to C3) replaces the config's crew, for a campaign: wounded members start
    wounded and kit counts override the role's. None keeps the config's crew."""
    members = default_crew(cfg) if crew is None else [m for m in crew if m.status in ("ok", "wounded")]
    if len(members) > len(smap.crew_spawns):
        raise ValueError(f"{len(members)} crew but only {len(smap.crew_spawns)} spawn squares")
    ents: dict[str, Entity] = {}
    for m, pos in zip(members, smap.crew_spawns, strict=False):
        role = cfg.roles[m.role]
        ents[m.id] = Entity(
            m.id,
            UNIT,
            pos,
            side=CREW,
            role=m.role,
            status=m.status,
            item=m.item,
            grenades=role.grenades if m.grenades is None else m.grenades,
            slow_grenades=role.slow_grenades if m.slow_grenades is None else m.slow_grenades,
            decoys=role.decoys if m.decoys is None else m.decoys,
            charges=role.charges if m.charges is None else m.charges,
            augments=tuple(m.augments),
        )
    for g in smap.guard_spawns:
        rname = g.role or cfg.guard_role
        if rname not in cfg.roles:
            raise ValueError(f"guard {g.id!r} has unknown role {rname!r}")
        grole = cfg.roles[rname]
        ents[g.id] = Entity(
            g.id,
            UNIT,
            g.pos,
            side=GUARD,
            role=rname,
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
    tx = smap.consoles.get("transmitter")
    if tx is not None and cfg.transmitter_job and cfg.transmitter_job in ents:
        # O4: the job is offered only if the map has a transmitter point and its crew member came.
        state.transmitter_job = cfg.transmitter_job
        events.append(
            Event(state.next_event_id, 0, 0, "setup", EK.JOB_OFFERED, actor=cfg.transmitter_job, pos=tx.pos)
        )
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


@dataclass
class MissionResult:
    """C4: what a finished (or abandoned) mission sends back to a campaign."""

    outcome: str | None
    reason: str | None
    objective_done: bool
    turns: int
    crew: list[CrewStart] = field(default_factory=list)  # status ok | wounded | dead
    kills: int = 0
    withdrawn: bool = False  # C8: ended early by the player; nobody is carried out
    loot: dict[str, str] = field(default_factory=dict)  # O3: cache id -> who took it
    transmitter: str | None = None  # O4: who planted the transmitter

    def side_jobs(self) -> tuple[int, bool]:
        """O5: caches carried out and whether the transmitter job counts. Each needs the
        crew member responsible to come back alive (ok or wounded), win or lose."""
        back = {c.id for c in self.crew if c.status in ("ok", "wounded")}
        return sum(1 for who in self.loot.values() if who in back), self.transmitter in back

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "reason": self.reason,
            "objective_done": self.objective_done,
            "turns": self.turns,
            "crew": [c.to_dict() for c in self.crew],
            "kills": self.kills,
            "withdrawn": self.withdrawn,
            "loot": dict(self.loot),
            "transmitter": self.transmitter,
        }


def debrief(state: GameState) -> MissionResult:
    """C4: each crew member's status and remaining kit. A unit that is gone (ejected) counts as dead."""
    crew = []
    for u in state.units(CREW, alive=False):
        status = u.status if u.status in ("ok", "wounded") else "dead"
        crew.append(
            CrewStart(u.id, u.role or "", u.item, status, u.grenades, u.slow_grenades, u.decoys, u.charges, u.augments)
        )
    kills = sum(1 for u in state.units(GUARD, alive=False) if not u.alive)
    return MissionResult(
        state.outcome,
        state.outcome_reason,
        state.objective_done,
        state.turn,
        crew,
        kills,
        loot=dict(state.loot),
        transmitter=state.transmitter,
    )
