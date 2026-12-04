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
from .engine.events import Event
from .engine.mission import new_game
from .engine.resolve import resolve_turn
from .engine.state import CREW, GUARD, GameState, StaticMap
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


def play_game(
    smap: StaticMap,
    cfg: Config,
    crew: Policy,
    guard: Policy,
    seed: int = 0,
    measure: bool = True,
    on_turn=None,
) -> tuple[GameState, GameRecord]:
    state, setup = new_game(smap, cfg)
    rec = GameRecord(smap.name, smap.source, cfg, {CREW: crew.name, GUARD: guard.name}, seed, setup)
    rec.unit_sides = {u.id: u.side for u in state.units(alive=False)}
    while not state.outcome:
        cv = make_view(state, CREW, cfg)
        gv = make_view(state, GUARD, cfg)
        t0 = time.perf_counter()
        cp = crew.plan(cv)
        t1 = time.perf_counter()
        gp = guard.plan(gv)
        meta: dict[str, Any] = {"plan_seconds": {CREW: round(t1 - t0, 3), GUARD: round(time.perf_counter() - t1, 3)}}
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
        turn = state.turn
        state, events = resolve_turn(state, {CREW: cp, GUARD: gp}, cfg)
        rec.turns.append(TurnRecord(turn, {CREW: cp, GUARD: gp}, events, meta))
        if on_turn:
            on_turn(state, rec.turns[-1])
    rec.outcome = state.outcome
    rec.outcome_reason = state.outcome_reason
    return state, rec
