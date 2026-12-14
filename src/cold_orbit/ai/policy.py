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
    """Build a policy from a name. Crew names take an optional style after a colon,
    for example `greedy:cautious` or `lookahead:saboteur`; `hunter:<event kind>`
    is greedy with a bonus for using one trick as often as it can."""
    from .crew_beam import BeamCrew
    from .crew_greedy import GreedyCrew
    from .crew_random import RandomCrew
    from .evaluate import PROFILES, W
    from .guards import GuardAI, RandomGuard

    base, _, arg = name.partition(":")
    if side == "guard":
        if base == "ai" and arg in ("", "alert"):
            return GuardAI(seed, cfg, alert=arg == "alert")
        if base == "random" and not arg:
            return RandomGuard(seed, cfg)
        raise ValueError(f"unknown guard policy {name!r}; choose from {GUARD_POLICIES}")
    if base == "hunter":
        if not arg:
            raise ValueError("hunter needs an event kind, for example hunter:window_broken")
        return GreedyCrew(seed, cfg, name=name, weights={**W, "trick": 6.0}, trick=arg)
    if arg and arg not in PROFILES:
        raise ValueError(f"unknown style {arg!r}; choose from {sorted(PROFILES)}")
    weights = PROFILES[arg] if arg else None
    if base == "random" and not arg:
        return RandomCrew(seed, cfg)
    if base == "advance" and not arg:
        return GreedyCrew(seed, cfg, candidates=0, name="advance")
    if base == "novice":
        return GreedyCrew(seed, cfg, candidates=3, name=name, weights=weights)
    if base == "greedy":
        return GreedyCrew(seed, cfg, name=name, weights=weights)
    if base == "lookahead":
        return GreedyCrew(seed, cfg, candidates=6, name=name, weights=weights, lookahead=1)
    if base == "planner":
        # Issue #151: two follow-up turns, errands (walk to a console or wall over
        # several turns) and distance scored at the end of the rollout, so gravity,
        # power and charges can pay off in the search.
        return GreedyCrew(seed, cfg, name=name, weights=weights, lookahead=2, errands=3, final_progress=True)
    if base == "beam":
        return BeamCrew(seed, cfg, name=name, weights=weights)
    raise ValueError(f"unknown crew policy {name!r}; choose from {CREW_POLICIES} (optionally with :style)")


CREW_POLICIES = ("random", "advance", "novice", "greedy", "lookahead", "planner", "beam", "hunter")
GUARD_POLICIES = ("ai", "ai:alert", "random")
