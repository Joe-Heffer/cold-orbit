"""Setting up a mission, objectives, side jobs and win or loss (rules O1 to O6)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..config import Config
from .events import EK, Event
from .routes import turn_limit
from .state import (
    CREW,
    GUARD,
    SIDES,
    UNIT,
    CrewStart,
    Entity,
    GameState,
    Knowledge,
    NoiseMarker,
    StaticMap,
)
from .vision import refresh_knowledge


def default_crew(cfg: Config) -> list[CrewStart]:
    """The crew a mission starts with outside a campaign: the config's crew, unhurt, with
    the loadout each `[[crew]]` entry gives (E1) or its role's kit."""
    return [
        CrewStart(
            m.id,
            m.role,
            m.item,
            grenades=m.grenades,
            slow_grenades=m.slow_grenades,
            decoys=m.decoys,
            charges=m.charges,
            augments=tuple(m.augments),
            flashbangs=m.flashbangs,
            weapon=m.weapon,
        )
        for m in cfg.crew
    ]


def new_game(
    smap: StaticMap,
    cfg: Config,
    seed: int = 0,
    crew: Sequence[CrewStart] | None = None,
    env: dict[str, Any] | None = None,
) -> tuple[GameState, list[Event]]:
    """The starting state for a mission, plus turn-0 events. `seed` fixes the rolls to hit (A7).

    `crew` (C1 to C3) replaces the config's crew, for a campaign: wounded members start
    wounded and kit counts override the role's. `env` (S10) applies planetary world physics
    and orbital recon overrides (gravity, exterior, unpressurised, frames, entry, pre_noise)."""
    env = env or {}
    members = default_crew(cfg) if crew is None else [m for m in crew if m.status in ("ok", "wounded")]
    spawns = smap.flank_spawns if env.get("entry") == "flank" and smap.flank_spawns else smap.crew_spawns
    if len(members) > len(spawns):
        raise ValueError(f"{len(members)} crew but only {len(spawns)} spawn squares")
    ents: dict[str, Entity] = {}
    for m, pos in zip(members, spawns, strict=False):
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
            flashbangs=role.flashbangs if m.flashbangs is None else m.flashbangs,
            hp=1 if m.status == "wounded" else role.hp,
            max_hp=role.hp,
            augments=tuple(m.augments),
            sealed=m.sealed,
            weapon=m.weapon or role.weapon,
        )
    use_frames = bool(env.get("frames"))
    for g in smap.guard_spawns:
        rname = g.role or cfg.guard_role
        if use_frames:
            rname = "frame_breacher" if rname == "breacher" else "frame"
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
            flashbangs=grole.flashbangs,
            patrol=g.patrol,
            hp=grole.hp,
            max_hp=grole.hp,
            weapon=grole.weapon,
        )
    for oid, kind, pos in smap.objects:
        ents[oid] = Entity(oid, kind, pos)
    start_pressure = 0.0 if env.get("unpressurised") else 1.0
    pressure = {}
    for p in smap.all_positions():
        c = smap.char(p)
        if c in (".", "+") or p in smap.console_at:
            pressure[p] = start_pressure
    state = GameState(
        map=smap,
        turn=1,
        entities=ents,
        doors=dict.fromkeys(smap.doors, True),
        windows=dict.fromkeys(smap.windows, "intact"),
        pipes=dict.fromkeys(smap.pipes, False),
        gravity=bool(env.get("gravity", True)),
        power=dict.fromkeys(smap.circuits, True),
        pressure=pressure,
        fog={},
        ice=set(),
        dust={},
        knowledge={s: Knowledge() for s in SIDES},
        seed=seed,
        exterior=str(env.get("exterior", "vacuum")),
        dark_exterior=bool(env.get("dark_exterior", False)),
        defend=bool(env.get("defend", False)),
    )
    refresh_knowledge(state, cfg.rules)
    state.turn_limit = turn_limit(state, cfg, env)
    if env.get("pre_noise"):
        cell = cfg.rules.noise_cell
        seen_areas: set[tuple[int, int, int, int]] = set()
        for unit in state.units(GUARD):
            x0 = (unit.pos[0] // cell) * cell
            y0 = (unit.pos[1] // cell) * cell
            area = (x0, y0, min(smap.width - 1, x0 + cell - 1), min(smap.height - 1, y0 + cell - 1))
            if area not in seen_areas:
                seen_areas.add(area)
                state.knowledge[CREW].markers.append(NoiseMarker(area=area, noise="recon", turn=0, beat=0))
    events: list[Event] = []
    tx = smap.consoles.get("transmitter")
    if tx is not None and cfg.transmitter_job and cfg.transmitter_job in ents:
        # O4: the job is offered only if the map has a transmitter point and its crew member came.
        state.transmitter_job = cfg.transmitter_job
        events.append(Event(state.next_event_id, 0, 0, "setup", EK.JOB_OFFERED, actor=cfg.transmitter_job, pos=tx.pos))
        state.next_event_id += 1
    return state, events


def crew_extracted(state: GameState, extraction: bool = True) -> bool:
    """O2: the crew have done what wins. Without `extraction`, completing the objective is enough."""
    alive = state.units(CREW)
    if not alive or not state.objective_done:
        return False
    if not extraction:
        return True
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
    if state.defend:
        return check_defence_end(state, cfg)
    if crew_extracted(state, cfg.rules.extraction):
        if not cfg.rules.extraction:
            return ("crew_win", "objective complete")
        return ("crew_win", "objective complete and crew extracted")
    limit = state.turn_limit or cfg.rules.max_turns
    if limit and state.turn >= limit:
        # Say which half of O2 was missing, so a player knows what they left undone.
        if not state.objective_done:
            return ("guard_win", "out of time: the objective console was never started")
        return ("guard_win", "out of time: not every survivor got back to the dock")
    return None


def check_defence_end(state: GameState, cfg: Config) -> tuple[str, str] | None:
    """O8: a defence mission ends when a boarder has taken the helm, every boarder is down,
    or the crew have held out for the turn limit, checked in that order."""
    if state.helm_taken:
        return ("guard_win", "the boarders took the helm")
    if not state.units(GUARD):
        return ("crew_win", "boarders repelled")
    limit = state.turn_limit or cfg.rules.defend_turns
    if state.turn >= limit:
        return ("crew_win", "held the helm until the boarders gave up")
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
    intel_gathered: bool = False  # S8: transmitter / intel bonus gathered during mission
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
            "intel_gathered": self.intel_gathered,
        }


def debrief(state: GameState) -> MissionResult:
    """C4: each crew member's status and remaining kit. A unit that is gone (ejected) counts as dead."""
    crew = []
    for u in state.units(CREW, alive=False):
        status = u.status if u.status in ("ok", "wounded") else "dead"
        crew.append(
            CrewStart(
                u.id,
                u.role or "",
                u.item,
                status,
                u.grenades,
                u.slow_grenades,
                u.decoys,
                u.charges,
                u.augments,
                sealed=u.sealed,
                flashbangs=u.flashbangs,
            )
        )
    kills = sum(1 for u in state.units(GUARD, alive=False) if not u.alive)
    intel = bool(state.objective_done and any(u.alive and u.role == "scout" for u in state.units(CREW, alive=False)))
    return MissionResult(
        state.outcome,
        state.outcome_reason,
        state.objective_done,
        state.turn,
        crew,
        kills,
        intel_gathered=intel,
        loot=dict(state.loot),
        transmitter=state.transmitter,
    )
