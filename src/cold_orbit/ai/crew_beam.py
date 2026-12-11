"""Beam search over the crew's joint plan: units are assigned in turn and the
best `width` partial plans are kept at each step. Stronger and slower than greedy."""

from __future__ import annotations

import random

from ..config import Config
from ..engine.actions import Plan, validate_plan
from ..engine.view import SideView
from .crew_greedy import _Evaluator, advance_plan, flash_storm_plans, unit_candidates
from .evaluate import wants_side_jobs


class BeamCrew:
    name = "beam"

    def __init__(
        self,
        seed: int,
        cfg: Config,
        width: int = 4,
        candidates: int = 14,
        worlds: int = 2,
        weights: dict | None = None,
        name: str = "beam",
    ):
        self.weights = weights
        self.name = name
        self.rng = random.Random(seed)
        self.cfg = cfg
        self.width = width
        self.k = candidates
        self.worlds = worlds
        self.sims = 0

    def plan(self, view: SideView) -> Plan:
        base = advance_plan(view)
        ev = _Evaluator(view, self.rng, self.worlds, self.cfg, self.weights)
        beam: list[tuple[float, Plan]] = [(ev(base), base)]
        for trial in flash_storm_plans(view, base):  # F1: flash a room, then go in
            if not validate_plan(view.state, view.side, trial, self.cfg):
                beam.append((ev(trial), trial))
        beam = sorted(beam, key=lambda t: -t[0])[: self.width]
        units = sorted(u.id for u in view.state.units(view.side))
        for uid in units:
            nxt: list[tuple[float, Plan]] = list(beam)
            seen = {repr(sorted(p.items())) for _, p in beam}
            for _v, plan in beam:
                for cand in unit_candidates(view, uid, self.rng, self.k, plan, wants_side_jobs(self.weights)):
                    trial = {**plan, uid: cand}
                    key = repr(sorted(trial.items()))
                    if key in seen or validate_plan(view.state, view.side, trial, self.cfg):
                        continue
                    seen.add(key)
                    nxt.append((ev(trial), trial))
            nxt.sort(key=lambda t: -t[0])
            beam = nxt[: self.width]
        self.sims += ev.calls
        return beam[0][1]
