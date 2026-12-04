"""The policy protocol and registry. A policy sees only a SideView."""

from __future__ import annotations

from typing import Protocol

from ..config import Config
from ..engine.actions import Plan
from ..engine.view import SideView


class Policy(Protocol):
    name: str

    def plan(self, view: SideView) -> Plan: ...


def make_policy(name: str, side: str, seed: int, cfg: Config) -> Policy:
    from .crew_beam import BeamCrew
    from .crew_greedy import GreedyCrew
    from .crew_random import RandomCrew
    from .guards import GuardAI, RandomGuard

    if side == "guard":
        table = {"ai": GuardAI, "random": RandomGuard}
    else:
        table = {"random": RandomCrew, "greedy": GreedyCrew, "beam": BeamCrew, "advance": None}
        if name == "advance":
            return GreedyCrew(seed, cfg, candidates=0, name="advance")
    if name not in table or table[name] is None:
        raise ValueError(f"unknown {side} policy {name!r}; choose from {sorted(table)}")
    return table[name](seed, cfg)


CREW_POLICIES = ("random", "advance", "greedy", "beam")
GUARD_POLICIES = ("ai", "random")
