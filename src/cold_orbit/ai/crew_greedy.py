"""Greedy crew: start from a sensible advance plan, then improve one unit at a
time, scoring each candidate by simulating the turn against guards placed by
sampling the crew's belief (determinisation)."""

from __future__ import annotations

import random

from ..config import Config
from ..engine.abilities import has_ability
from ..engine.actions import (
    Aim,
    Command,
    Interact,
    Move,
    Plan,
    Shoot,
    costs_ap,
    interact_requirement,
    unit_ap,
    validate_plan,
)
from ..engine.grid import cheb
from ..engine.resolve import resolve_turn
from ..engine.state import GameState
from ..engine.view import SideView, make_view
from ..engine.weapons import gun_of, shot_range
from .belief import determinise
from .errands import Errand, apply_errands, errand_done, errand_slots, unit_errands
from .evaluate import W, progress, score, wants_side_jobs
from .guards import GuardAI
from .options import enemy_targets, flash_options, reachable, unit_options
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
    land a turn later (gravity, power, slow grenades) become visible. Units given an
    errand (`ai/errands.py`) keep walking to it in those turns instead of advancing.

    With `final_progress`, distance to the goal is scored once, on the last state of
    the rollout, instead of after every turn: a detour that ends nearer the goal two
    turns later (walking to a wall to blow a shortcut) is then not charged for the
    squares it gives up on the way."""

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
        final_progress: bool = False,
    ) -> None:
        self.cfg = cfg
        self.final = final_progress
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

    def __call__(self, plan: Plan, errands: dict[str, Errand] | None = None) -> float:
        total = 0.0
        for w, gp, gseed in self.worlds:
            after, events = resolve_turn(w, {"crew": plan, "guard": gp}, self.cfg)
            v = score(w, after, self.cfg.rules, self.w, events, self.trick, not self.final)
            self.calls += 1
            state = after
            factor = 1.0
            for _ in range(self.lookahead):
                if state.outcome:
                    break
                factor *= self.discount
                cview = make_view(state, "crew", self.cfg)
                cp = advance_plan(cview)
                if errands:
                    todo = {uid: er for uid, er in errands.items() if not errand_done(state, er)}
                    trial = apply_errands(cview, cp, todo)
                    if not validate_plan(state, "crew", trial, self.cfg):
                        cp = trial
                gp2 = GuardAI(gseed + state.turn, self.cfg).plan(make_view(state, "guard", self.cfg))
                nxt, ev2 = resolve_turn(state, {"crew": cp, "guard": gp2}, self.cfg)
                v += factor * score(state, nxt, self.cfg.rules, self.w, ev2, self.trick, not self.final)
                self.calls += 1
                state = nxt
            if self.final:
                v += progress(state, self.w)
            total += v
        return total / max(1, len(self.worlds))


def storm_candidates(view: SideView, uid: str, current: tuple | None = None) -> list[list]:
    """F1 to F4: plans that flash a room on beat 1 and use the stun. For each flashbang
    worth throwing (`flash_options`): flash, move as close to the target as the unit can
    and shoot it; flash and move in; and flash, then the unit's current plan one beat
    later. Each is cut to the unit's AP."""
    s = view.state
    cfg = view.cfg
    r = cfg.rules
    beats = r.beats
    u = s.entities[uid]
    ap = min(unit_ap(u, cfg), beats)
    if ap <= 0 or beats < 2:
        return []
    flashes = flash_options(view, uid, u.pos)
    if not flashes:
        return []
    parent = reachable(view, u.pos)
    dests = [p for p in parent if p != u.pos]
    goal = distance_field(s, goal_squares(s))
    later = [a for a in (current or ()) if a is not None]
    out: list[list] = []

    def fit(actions: list) -> list:
        slots: list = [None] * beats
        spent = 0
        for b, a in enumerate(actions[:beats]):
            if a is None:
                continue
            if costs_ap(a):
                if spent >= ap:
                    break
                spent += 1
            slots[b] = a
        return slots

    for flash in flashes:
        t = min(enemy_targets(view), key=lambda p: (cheb(p, flash.aim), p))
        if dests:
            d = min(dests, key=lambda p: (cheb(p, t), goal.get(p, 999), p))
            move = Move(tuple(path_to(parent, d)))
            shot = Shoot(t) if cheb(d, t) <= shot_range(u, cfg) else None
            out.append(fit([flash, move, shot]))
            out.append(fit([flash, move]))
        if later:
            out.append(fit([flash, *later]))
    return out


def unit_candidates(view: SideView, uid: str, rng: random.Random, k: int, plan: Plan, side_jobs: bool = False) -> list[tuple]:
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

    def add(slots: list) -> None:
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
        g = gun_of(u, cfg)  # E3
        far = [t for t in enemy_targets(view) if g.aim_short_range < cheb(u.pos, t) <= g.shot_range]
        for t in sorted(far, key=lambda p: (cheb(u.pos, p), p))[:2]:
            slots = [None] * beats
            slots[0], slots[1] = Aim(), Shoot(t)
            add(slots)
    # F1 to F4: flash the room on beat 1, then storm it while the guards are stunned.
    for slots in storm_candidates(view, uid, plan.get(uid)):
        add(slots)
    # leader commands built from the current plan
    if any(isinstance(o, Command) for o in opts) or has_ability(u, "command", cfg):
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
        errands: int = 0,
        final_progress: bool = False,
    ) -> None:
        self.rng = random.Random(seed)
        self.cfg = cfg
        self.k = candidates
        self.worlds = worlds
        self.passes = passes
        self.name = name
        self.weights = weights
        self.trick = trick
        self.lookahead = lookahead
        self.errands = errands
        self.final_progress = final_progress
        self.sims = 0
        # The errand each unit chose last turn: offered again first, so a walk to a
        # console is not dropped for want of a candidate.
        self.memory: dict[str, Errand] = {}

    def _errand_candidates(self, view: SideView, uid: str) -> list[tuple[tuple, Errand]]:
        if self.errands <= 0:
            return []
        ers = unit_errands(view, uid, self.errands)
        if uid in self.memory and self.memory[uid] not in ers and not errand_done(view.state, self.memory[uid]):
            ers.insert(0, self.memory[uid])
        out = []
        for er in ers:
            slots = errand_slots(view, uid, er)
            if slots is not None:
                out.append((slots, er))
        return out

    def plan(self, view: SideView) -> Plan:
        plan = advance_plan(view)
        if self.k <= 0:
            return plan
        ev = _Evaluator(
            view,
            self.rng,
            self.worlds,
            self.cfg,
            self.weights,
            self.trick,
            self.lookahead,
            final_progress=self.final_progress,
        )
        assigned: dict[str, Errand] = {}
        best = ev(plan)
        units = sorted(u.id for u in view.state.units(view.side))
        for _ in range(self.passes):
            for uid in units:
                cands: list[tuple[tuple, Errand | None]] = [
                    (c, None) for c in unit_candidates(view, uid, self.rng, self.k, plan, wants_side_jobs(self.weights))
                ]
                cands += self._errand_candidates(view, uid)
                for cand, er in cands:
                    trial = {**plan, uid: cand}
                    if validate_plan(view.state, view.side, trial, self.cfg):
                        continue
                    errs = {k: v for k, v in assigned.items() if k != uid}
                    if er is not None:
                        errs[uid] = er
                    v = ev(trial, errs)
                    if v > best:
                        plan, best, assigned = trial, v, errs
        self.memory = assigned
        self.sims += ev.calls
        return plan
