"""Run one mission from start to finish with two policies, recording everything."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import __version__
from .ai.belief import predictability
from .ai.evaluate import score
from .ai.options import count_unit_plans
from .ai.paths import distance_field, goal_squares
from .ai.policy import Policy
from .config import ITEMS, KIT_FIELDS, Config
from .engine.actions import Plan, validate_plan
from .engine.events import Event
from .engine.mission import new_game
from .engine.resolve import resolve_turn
from .engine.state import CREW, GUARD, CrewStart, GameState, StaticMap
from .engine.view import SideView, make_view
from .engine.weapons import weapon_catalogue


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


BOT_STALL_TURNS = 200  # simulation safety stop only; not a rule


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


def timing_probe(state: GameState, plans: dict[str, Plan], cfg: Config) -> dict[str, int]:
    """Move each crew action to every other free beat of its unit, re-resolve the
    turn against the same guard plan and count the actions whose beat changed the
    result. Answers: does timing matter, or would any beat do?"""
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
    on_turn: Callable[[GameState, TurnRecord], None] | None = None,
    probe_every: int = 0,
    crew_start: list[CrewStart] | None = None,
    env: dict[str, Any] | None = None,
) -> tuple[GameState, GameRecord]:
    state, setup = new_game(smap, cfg, seed, crew_start, env=env)
    rec = GameRecord(smap.name, smap.source, cfg, {CREW: crew.name, GUARD: guard.name}, seed, setup)
    rec.crew_start = crew_start
    rec.unit_sides = {u.id: u.side for u in state.units(alive=False) if u.side is not None}
    while not state.outcome:
        if state.turn >= BOT_STALL_TURNS:  # missions have no turn limit, so stop bots that never finish
            state.outcome, state.outcome_reason = "guard_win", "out of time: the bots stalled"
            break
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
        state, events = resolve_turn(state, {CREW: cp, GUARD: gp}, cfg)
        meta.update(state_features(state))
        rec.turns.append(TurnRecord(turn, {CREW: cp, GUARD: gp}, events, meta))
        if on_turn:
            on_turn(state, rec.turns[-1])
    rec.outcome = state.outcome
    rec.outcome_reason = state.outcome_reason
    return state, rec


# ----- skirmish loadouts ---------------------------------------------------------------
def loadout_menu(cfg: Config) -> dict[str, Any]:
    """What the skirmish loadout screen offers: the config's crew with their default
    loadouts, the weapons, the escape items and the kit capacity (E1 to E3)."""
    crew = [
        {
            "id": m.id,
            "role": m.role,
            "weapon": m.weapon or cfg.roles[m.role].weapon,
            "item": m.item,
            "kit": cfg.crew_kit(m),
        }
        for m in cfg.crew
    ]
    return {
        "crew": crew,
        "weapons": weapon_catalogue(cfg),
        "items": list(ITEMS),
        "kit_size": cfg.rules.kit_size.model_dump(),
        "kit_capacity": cfg.rules.kit_capacity,
    }


def skirmish_crew(cfg: Config, picks: list[dict[str, Any]]) -> list[CrewStart]:
    """The config's crew with the loadouts picked for them; refuses one that breaks E1 or E3."""
    by_id = {p.get("id"): p for p in picks}
    out = []
    for m in cfg.crew:
        p = by_id.get(m.id) or {}
        kit: dict[str, int] = {**cfg.crew_kit(m), **{k: int(v) for k, v in (p.get("kit") or {}).items() if k in KIT_FIELDS}}
        if any(n < 0 for n in kit.values()):
            raise ValueError(f"{m.id}: kit cannot be negative")
        if cfg.rules.kit_load(kit) > cfg.rules.kit_capacity:
            raise ValueError(f"{m.id}: kit over capacity {cfg.rules.kit_capacity}")
        weapon = p.get("weapon") or m.weapon or cfg.roles[m.role].weapon
        if weapon not in cfg.weapons:
            raise ValueError(f"{m.id}: unknown weapon {weapon!r}")
        item = p.get("item", m.item)
        if item is not None and item not in ITEMS:
            raise ValueError(f"{m.id}: unknown escape item {item!r}")
        out.append(CrewStart(m.id, m.role, item, augments=tuple(m.augments), weapon=weapon, **kit))  # type: ignore[arg-type]
    return out
