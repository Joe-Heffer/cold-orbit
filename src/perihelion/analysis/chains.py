"""Causal combination chains.

Every event lists the events that caused it. For each outcome (a wound, kill,
ejection or the objective) we walk its causes back within the same turn and
collect the environment changes and abilities on the way. Two or more distinct
kinds make a combination chain. Its signature is those kinds in the order they
first happened.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ..engine.events import COMBO_KINDS, EK, OUTCOME_KINDS, Event


@dataclass(frozen=True)
class Chain:
    turn: int
    outcome_id: int
    outcome: str
    target: str | None
    signature: tuple[str, ...]
    favours: str  # crew | guard

    @property
    def text(self) -> str:
        return " > ".join(self.signature)


def ancestors(ev: Event, by_id: dict[int, Event], same_turn: bool = True) -> list[Event]:
    seen: set[int] = set()
    out = []
    stack = list(ev.caused_by)
    while stack:
        i = stack.pop()
        if i in seen:
            continue
        seen.add(i)
        e = by_id.get(i)
        if e is None:
            continue
        if same_turn and e.turn != ev.turn:
            continue
        out.append(e)
        stack.extend(e.caused_by)
    out.sort(key=lambda e: e.id)
    return out


def favours(ev: Event, crew_ids: set[str]) -> str:
    if ev.kind == EK.OBJECTIVE:
        return "crew"
    return "guard" if ev.target in crew_ids else "crew"


def find_chains(events: list[Event], crew_ids: set[str]) -> list[Chain]:
    by_id = {e.id: e for e in events}
    out = []
    for ev in events:
        if ev.kind not in OUTCOME_KINDS:
            continue
        anc = ancestors(ev, by_id)
        kinds: list[str] = []
        for a in anc + ([ev] if ev.kind in COMBO_KINDS else []):
            if a.kind in COMBO_KINDS and a.kind.value not in kinds:
                kinds.append(a.kind.value)
        if len(kinds) >= 2:
            out.append(Chain(ev.turn, ev.id, ev.kind.value, ev.target, tuple(kinds), favours(ev, crew_ids)))
    return out


def contributions(events: list[Event], crew_ids: set[str]) -> dict[int, set[str]]:
    """Map each event id to the sides whose good outcomes it helped cause."""
    by_id = {e.id: e for e in events}
    out: dict[int, set[str]] = {}
    for ev in events:
        if ev.kind not in OUTCOME_KINDS:
            continue
        side = favours(ev, crew_ids)
        for a in ancestors(ev, by_id) + [ev]:
            out.setdefault(a.id, set()).add(side)
    return out


def is_designed(signature: tuple[str, ...], designed: Iterable[Iterable[str]]) -> bool:
    sig = set(signature)
    return any(sig <= set(d) for d in designed)
