"""Greedy crew: start from a sensible advance plan, then improve one unit at a
time, scoring each candidate by simulating the turn against guards placed by
sampling the crew's belief (determinisation)."""

from __future__ import annotations

import random

from ..config import Config
from ..engine.actions import (
    Aim,
    Command,
    Interact,
    Move,
    Plan,
    Shoot,
    Throw,
    costs_ap,
    interact_requirement,
    unit_ap,
    validate_plan,
)
from ..engine.grid import cheb
from ..engine.resolve import resolve_turn
from ..engine.state import GameState
from ..engine.view import SideView, make_view
from .belief import determinise
from .evaluate import W, score, wants_side_jobs
from .guards import GuardAI
from .options import can_flash, enemy_targets, flash_aims, reachable, unit_options
from .paths import distance_field, goal_squares, path_to


def advance_plan(view: SideView) -> Plan:
    """Everyone heads for the current goal; whoever is next to the drill starts it."""
    s = view.state
    cfg = view.cfg
    r = cfg.rules
    beats = r.beats
    field = distance_field(s, goal_squares(s))
    out: Plan = {}
    claimed: set = set()
    for u in sorted(s.units(view.side), key=lambda e: e.id):
        slots: list = [None] * beats
        if not s.objective_done and interact_requirement(s, u, "drill", "start", u.pos, cfg) is None:
            slots[0] = Interact("drill", "start")
            out[u.id] = tuple(slots)
            continue
        at = u.pos
        for b in range(min(unit_ap(u, cfg), 2)):
            if field.get(at, 99) == 0:
                break
            parent = reachable(view, at)
            dests = [p for p in parent if p != at and p not in claimed]
            if not dests:
                break
            best = min(dests, key=lambda p: (field.get(p, 99), len(path_to(parent, p)), p))
            if field.get(best, 99) >= field.get(at, 99):
                break
            path = path_to(parent, best)
            slots[b] = Move(tuple(path))
            at = best
            if not s.gravity:
                break
        claimed.add(at)
        out[u.id] = tuple(slots)
    if validate_plan(s, view.side, out, cfg):
        return {u.id: (None,) * beats for u in s.units(view.side)}
    return out


class _Evaluator:
    """Scores a crew plan by simulating it in sampled worlds against the guard script.

    With `lookahead`, each world plays one further turn (the crew advance, the guards
    re-plan) and that turn's score is added with weight `discount`, so payoffs that
    land a turn later (gravity, power, slow grenades) become visible."""

    def __init__(
        self,
        view: SideView,
        rng: random.Random,
        worlds: int,
        cfg: Config,
        weights: dict | None = None,
        trick: str | None = None,
        lookahead: int = 0,
        discount: float = 0.6,
    ):
        self.cfg = cfg
        self.w = weights or W
        self.trick = trick
        self.lookahead = lookahead
        self.discount = discount
        self.worlds: list[tuple[GameState, Plan, int]] = []
        for _ in range(worlds):
            w = determinise(view, rng)
            gseed = rng.randrange(1 << 30)
            gp = GuardAI(gseed, cfg).plan(make_view(w, "guard", cfg))
            self.worlds.append((w, gp, gseed))
        self.calls = 0

    def __call__(self, plan: Plan) -> float:
        total = 0.0
        for w, gp, gseed in self.worlds:
            after, events = resolve_turn(w, {"crew": plan, "guard": gp}, self.cfg)
            v = score(w, after, self.cfg.rules, self.w, events, self.trick)
            self.calls += 1
            state = after
            factor = 1.0
            for _ in range(self.lookahead):
                if state.outcome:
                    break
                factor *= self.discount
                cp = advance_plan(make_view(state, "crew", self.cfg))
                gp2 = GuardAI(gseed + state.turn, self.cfg).plan(make_view(state, "guard", self.cfg))
                nxt, ev2 = resolve_turn(state, {"crew": cp, "guard": gp2}, self.cfg)
                v += factor * score(state, nxt, self.cfg.rules, self.w, ev2, self.trick)
                self.calls += 1
                state = nxt
            total += v
        return total / max(1, len(self.worlds))


def unit_candidates(
    view: SideView, uid: str, rng: random.Random, k: int, plan: Plan, side_jobs: bool = False
) -> list[tuple]:
    s = view.state
    cfg = view.cfg
    beats = cfg.rules.beats
    u = s.entities[uid]
    ap = min(unit_ap(u, cfg), beats)
    if ap <= 0:
        return []
    opts = unit_options(view, uid, u.pos, rng, side_jobs=side_jobs)
    out: list[tuple] = []
    seen = set()

    def add(slots):
        key = repr(slots)
        if key not in seen:
            seen.add(key)
            out.append(tuple(slots))

    add([None] * beats)
    for _ in range(k * 3):
        if len(out) >= k:
            break
        slots: list = [None] * beats
        n = rng.randint(1, ap)
        bs = sorted(rng.sample(range(beats), n))
        at = u.pos
        for b in bs:
            choices = opts if at == u.pos else unit_options(view, uid, at, rng, max_moves=3, side_jobs=side_jobs)
            if not choices:
                break
            a = rng.choice(choices)
            slots[b] = a
            if isinstance(a, Move) and u.walks(s.gravity):
                at = a.path[-1]
        add(slots)
    # A4: a steadied shot at a known enemy beyond short range (aim, then fire).
    r = cfg.rules
    if r.accuracy and ap >= 2 and beats >= 2:
        far = [t for t in enemy_targets(view) if r.aim_short_range < cheb(u.pos, t) <= r.shot_range]
        for t in sorted(far, key=lambda p: (cheb(u.pos, p), p))[:2]:
            slots = [None] * beats
            slots[0], slots[1] = Aim(), Shoot(t)
            add(slots)
    if ap >= 1 and can_flash(view, u):
        for slots in flash_entries(view, uid, ap):
            add(slots)
    # leader commands built from the current plan
    if any(isinstance(o, Command) for o in opts) or cfg.roles[u.role].abilities.count("command"):
        for ally, sl in sorted(plan.items()):
            if ally == uid:
                continue
            for fb in range(2, beats + 1):
                for tb in range(2, beats + 1):
                    if fb == tb or not costs_ap(sl[fb - 1]) or sl[tb - 1] is not None:
                        continue
                    for cond in ("enemy_seen", "ally_wounded"):
                        slots = [None] * beats
                        slots[0] = Command(ally, fb, tb, cond)
                        add(slots)
    return out


def flash_entries(view: SideView, uid: str, ap: int) -> list[list]:
    """F1: flash a room, then go in. A flashbang on beat 1 into the room beyond an open
    door or a breach, at a known or believed guard, followed by a move into that room
    (towards the guard or the goal) or a shot while the guards are stunned (F4, F6).
    Beside a closed door, the door is opened on beat 1 and the flash follows on beat 2,
    leaving the storm to the others."""
    s = view.state
    cfg = view.cfg
    r = cfg.rules
    beats = r.beats
    u = s.entities[uid]
    at = u.pos
    out: list[list] = []
    aims = flash_aims(view, uid, at)
    if aims:
        parent = reachable(view, at)
        goal = distance_field(s, goal_squares(s))
        visible = set(enemy_targets(view))
        for aim, land, enemy in aims:
            throw = Throw(aim, flash=True)
            out.append([throw] + [None] * (beats - 1))
            if ap < 2 or beats < 2:
                continue
            room = s.map.room_of.get(land)
            inside = [p for p in parent if p != at and s.map.room_of.get(p) == room]
            dests = []
            if inside:
                dests.append(min(inside, key=lambda p: (cheb(p, enemy), len(path_to(parent, p)), p)))
                dests.append(min(inside, key=lambda p: (goal.get(p, 999), p)))
            for d in dict.fromkeys(dests):
                out.append([throw, Move(tuple(path_to(parent, d)))] + [None] * (beats - 2))
            if enemy in visible and cheb(at, enemy) <= r.shot_range:
                out.append([throw, Shoot(enemy)] + [None] * (beats - 2))
    if ap >= 2 and beats >= 2:
        for did, dp in sorted(s.map.doors.items()):
            if s.doors[did] or interact_requirement(s, u, did, "open", at, cfg) is not None or cheb(at, dp) > 1:
                continue
            opened = s.clone()
            opened.doors[did] = True
            for aim, _land, _enemy in flash_aims(view, uid, at, opened, limit=1):
                out.append([Interact(did, "open"), Throw(aim, flash=True)] + [None] * (beats - 2))
    return out


def _hold_back(slots: tuple) -> tuple:
    """Delay a beat-1 move by one beat so the unit waits round the corner while a
    flashbang goes off (F2: a flash stuns the crew's own stack too)."""
    if not isinstance(slots[0], Move) or len(slots) < 2 or slots[-1] is not None:
        return slots
    return (None, *slots[:-1])


def flash_storm_plans(view: SideView, plan: Plan) -> list[Plan]:
    """F1: joint plans that flash a room before the stack goes in. Each flash-capable
    unit takes one of its `flash_entries`; everyone else's beat-1 move is held back a
    beat, so nobody stands in the doorway or the flash when it goes off."""
    s = view.state
    cfg = view.cfg
    out: list[Plan] = []
    for u in sorted(s.units(view.side), key=lambda e: e.id):
        ap = min(unit_ap(u, cfg), cfg.rules.beats)
        if ap < 1 or not can_flash(view, u):
            continue
        held = {uid: (sl if uid == u.id else _hold_back(sl)) for uid, sl in plan.items()}
        for slots in flash_entries(view, u.id, ap):
            out.append({**held, u.id: tuple(slots)})
    return out


class GreedyCrew:
    name = "greedy"

    def __init__(
        self,
        seed: int,
        cfg: Config,
        candidates: int = 10,
        worlds: int = 1,
        passes: int = 1,
        name: str = "greedy",
        weights: dict | None = None,
        trick: str | None = None,
        lookahead: int = 0,
    ):
        self.rng = random.Random(seed)
        self.cfg = cfg
        self.k = candidates
        self.worlds = worlds
        self.passes = passes
        self.name = name
        self.weights = weights
        self.trick = trick
        self.lookahead = lookahead
        self.sims = 0

    def plan(self, view: SideView) -> Plan:
        plan = advance_plan(view)
        if self.k <= 0:
            return plan
        ev = _Evaluator(view, self.rng, self.worlds, self.cfg, self.weights, self.trick, self.lookahead)
        best = ev(plan)
        for trial in flash_storm_plans(view, plan):
            if validate_plan(view.state, view.side, trial, self.cfg):
                continue
            v = ev(trial)
            if v > best:
                plan, best = trial, v
        units = sorted(u.id for u in view.state.units(view.side))
        for _ in range(self.passes):
            for uid in units:
                for cand in unit_candidates(view, uid, self.rng, self.k, plan, wants_side_jobs(self.weights)):
                    trial = {**plan, uid: cand}
                    if validate_plan(view.state, view.side, trial, self.cfg):
                        continue
                    v = ev(trial)
                    if v > best:
                        plan, best = trial, v
        self.sims += ev.calls
        return plan
