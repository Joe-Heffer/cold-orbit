"""Random legal plans: a baseline that shows what luck alone achieves."""

from __future__ import annotations

import random

from ..config import Config
from ..engine.actions import Plan, unit_ap, validate_plan
from ..engine.view import SideView
from .options import unit_options


def random_plan(view: SideView, rng: random.Random) -> Plan:
    s = view.state
    beats = view.cfg.rules.beats
    out: Plan = {}
    for u in sorted(s.units(view.side), key=lambda e: e.id):
        ap = min(unit_ap(u, view.cfg), beats)
        chosen_beats = sorted(rng.sample(range(beats), k=rng.randint(0, ap)))
        slots: list = [None] * beats
        at = u.pos
        for b in chosen_beats:
            opts = [o for o in unit_options(view, u.id, at, rng, max_moves=4, side_jobs=True) if type(o).__name__ != "Command"]
            if not opts:
                continue
            a = rng.choice(opts)
            slots[b] = a
            if type(a).__name__ == "Move" and s.gravity:
                at = a.path[-1]
        cand = {u.id: tuple(slots)}
        if validate_plan(s, view.side, cand, view.cfg):
            cand = {u.id: (None,) * beats}
        out.update(cand)
    return out


class RandomCrew:
    name = "random"

    def __init__(self, seed: int, cfg: Config) -> None:
        self.rng = random.Random(seed)
        self.cfg = cfg

    def plan(self, view: SideView) -> Plan:
        return random_plan(view, self.rng)
