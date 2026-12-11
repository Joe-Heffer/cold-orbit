"""Run one mission from start to finish with two policies, recording everything."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

from . import __version__
from .ai.belief import predictability
from .ai.options import count_unit_plans
from .ai.policy import Policy
from .config import Config
from .engine.actions import Plan, validate_plan
from .engine.events import EK, Event
from .engine.mission import new_game
from .engine.resolve import resolve_turn
from .engine.state import CREW, GUARD, CrewStart, GameState, StaticMap
from .engine.view import SideView, make_view


@dataclass
class TurnRecord:
    turn: int
    plans: dict[str, Plan]
    events: list[Event]
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class GameRecord:
    map_name: str
    map_source: str
    cfg: Config
    policies: dict[str, str]
    seed: int
    setup_events: list[Event]
    turns: list[TurnRecord] = field(default_factory=list)
    outcome: str | None = None
    outcome_reason: str | None = None
    engine_version: str = __version__
    unit_sides: dict[str, str] = field(default_factory=dict)
    crew_start: list[CrewStart] | None = None  # C1: set when a campaign roster started the mission

    @property
    def events(self) -> list[Event]:
        out = list(self.setup_events)
        for t in self.turns:
            out.extend(t.events)
        return out


def measure_turn(state: GameState, crew_view: SideView) -> dict[str, Any]:
    """Branching factor and predictability of hidden guards for this turn."""
    log_b = 0.0
    for u in crew_view.state.units(CREW):
        log_b += math.log10(max(1, count_unit_plans(crew_view, u.id)))
    pred = predictability(crew_view, state)
    return {
        "branching_log10": round(log_b, 3),
        "hidden_guards": len(pred),
        "pred_p_true": [round(p, 5) for _, p, _, _ in pred],
        "pred_baseline": [round(b, 5) for _, _, b, _ in pred],
        "pred_top5": [bool(t) for _, _, _, t in pred],
    }


def crew_knowledge(state: GameState, crew_view: SideView) -> dict[str, Any]:
    """What the crew knew when planning, plus true guard squares (for analysis only;
    no policy ever sees this record)."""
    k = crew_view.knowledge
    return {
        "known_visible": sorted(k.visible),
        "known_tags": sorted(t for t, until in k.tags.items() if until >= state.turn),
        "known_lkp": [[p[0], p[1], t] for _eid, (p, t, _b) in sorted(k.last_known.items())],
        "known_markers": [list(m.area) for m in k.markers],
        "guard_pos": {g.id: list(g.pos) for g in state.units(GUARD)},
    }


def state_features(state: GameState) -> dict[str, Any]:
    """A few numbers describing the position after a turn, for tension traces."""
    from .ai.paths import distance_field, goal_squares

    crew = state.units(CREW)
    field = distance_field(state, goal_squares(state))
    ds = [field.get(u.pos, 40) for u in crew]
    return {
        "crew_alive": len(crew),
        "crew_wounded": sum(1 for u in crew if u.status == "wounded"),
        "guards_alive": len(state.units(GUARD)),
        "objective": int(state.objective_done),
        "turn_limit": state.turn_limit,
        "goal_dist": (max(ds) if state.objective_done else min(ds)) if ds else None,
    }


def room_entries(before: GameState, after: GameState, events: list[Event]) -> dict[str, int]:
    """F1 analysis: crew members who end the turn in another room (through a door or a
    breach) that held a living guard at the start of the turn, and how many of those
    rooms a crew flashbang had stunned a guard in that turn. Reads full state, so it is
    for analysis only; no policy ever sees it."""
    room_of = before.map.room_of

    def side(uid: str | None) -> str | None:
        e = before.entities.get(uid) if uid else None
        return e.side if e is not None else None

    def thrower(grenade: str | None) -> str | None:
        parts = (grenade or "").split(".")  # grenade.<thrower>.t<turn>b<beat>
        return parts[1] if len(parts) > 2 else None

    held = {room_of.get(g.pos) for g in before.units(GUARD)} - {None}
    crew_flashes = {e.id for e in events if e.kind == EK.FLASHED and side(thrower(e.actor)) == CREW}
    flashed = {
        room_of.get(e.pos)
        for e in events
        if e.kind == EK.STUNNED and side(e.target) == GUARD and crew_flashes.intersection(e.caused_by)
    }
    entries = flashed_entries = 0
    for u in before.units(CREW):
        a, b = room_of.get(u.pos), room_of.get(after.entities[u.id].pos)
        if a is None or b is None or a == b or b not in held:
            continue
        entries += 1
        flashed_entries += int(b in flashed)
    return {"room_entries": entries, "flashed_entries": flashed_entries}


def timing_probe(state: GameState, plans: dict[str, Plan], cfg: Config) -> dict[str, int]:
    """Move each crew action to every other free beat of its unit, re-resolve the
    turn against the same guard plan and count the actions whose beat changed the
    result. Answers: does timing matter, or would any beat do?"""
    from .ai.evaluate import score

    base_after, _ = resolve_turn(state, plans, cfg)
    base = score(state, base_after, cfg.rules)
    tried = mattered = 0
    crew_plan = plans[CREW]
    for uid, slots in sorted(crew_plan.items()):
        for b, act in enumerate(slots):
            if act is None:
                continue
            deltas = []
            for nb in range(len(slots)):
                if slots[nb] is not None:
                    continue
                alt = list(slots)
                alt[nb], alt[b] = act, None
                trial = {**crew_plan, uid: tuple(alt)}
                if validate_plan(state, CREW, trial, cfg):
                    continue
                after, _ = resolve_turn(state, {CREW: trial, GUARD: plans[GUARD]}, cfg)
                deltas.append(abs(score(state, after, cfg.rules) - base))
            if deltas:
                tried += 1
                mattered += int(max(deltas) >= 1.0)
    return {"timing_tried": tried, "timing_mattered": mattered}


def play_game(
    smap: StaticMap,
    cfg: Config,
    crew: Policy,
    guard: Policy,
    seed: int = 0,
    measure: bool = True,
    on_turn=None,
    probe_every: int = 0,
    crew_start: list[CrewStart] | None = None,
    env: dict[str, Any] | None = None,
) -> tuple[GameState, GameRecord]:
    state, setup = new_game(smap, cfg, seed, crew_start, env=env)
    rec = GameRecord(smap.name, smap.source, cfg, {CREW: crew.name, GUARD: guard.name}, seed, setup)
    rec.crew_start = crew_start
    rec.unit_sides = {u.id: u.side for u in state.units(alive=False)}
    while not state.outcome:
        gv = make_view(state, GUARD, cfg)
        t0 = time.perf_counter()
        gp = guard.plan(gv)
        t1 = time.perf_counter()
        cv = make_view(state, CREW, cfg, enemy_plan=gp if cfg.rules.telegraph else None)
        cp = crew.plan(cv)
        t2 = time.perf_counter()
        meta: dict[str, Any] = {"plan_seconds": {CREW: round(t2 - t1, 3), GUARD: round(t1 - t0, 3)}}
        for side, view, plan in ((CREW, cv, cp), (GUARD, gv, gp)):
            errs = validate_plan(view.state, side, plan, cfg)
            if errs:
                meta.setdefault("invalid", {})[side] = errs
                bad = {e.split(":")[0].split(" ")[0] for e in errs}
                for uid in bad:
                    if uid in plan:
                        plan[uid] = (None,) * cfg.rules.beats
        if measure:
            meta.update(measure_turn(state, cv))
        meta.update(crew_knowledge(state, cv))
        if probe_every and state.turn % probe_every == 1 % probe_every:
            meta.update(timing_probe(state, {CREW: cp, GUARD: gp}, cfg))
        turn = state.turn
        before = state
        state, events = resolve_turn(state, {CREW: cp, GUARD: gp}, cfg)
        meta.update(state_features(state))
        meta.update(room_entries(before, state, events))
        rec.turns.append(TurnRecord(turn, {CREW: cp, GUARD: gp}, events, meta))
        if on_turn:
            on_turn(state, rec.turns[-1])
    rec.outcome = state.outcome
    rec.outcome_reason = state.outcome_reason
    return state, rec
