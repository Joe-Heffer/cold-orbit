"""What one side may know. Policies and the UI only ever receive a SideView."""

from __future__ import annotations

from dataclasses import dataclass

from ..config import Config
from .state import CANISTER, CRATE, UNIT, GameState, Knowledge, other
from .vision import visible_tiles


@dataclass
class SideView:
    side: str
    turn: int
    state: GameState  # redacted copy: hidden enemies and their kit removed
    visible: frozenset
    enemy_roster: tuple[str, ...]  # enemies not known to be dead
    cfg: Config

    @property
    def knowledge(self) -> Knowledge:
        return self.state.knowledge[self.side]


def make_view(state: GameState, side: str, cfg: Config) -> SideView:
    s = state.clone()
    k = s.knowledge[side]
    tiles = visible_tiles(state, side, cfg.rules)
    enemy = other(side)
    roster = tuple(
        sorted(e.id for e in state.units(enemy, alive=False) if e.id not in k.known_dead)
    )
    for eid in list(s.entities):
        e = s.entities[eid]
        if e.kind == UNIT:
            if e.side == side:
                continue
            if eid in k.visible:
                continue
            if eid in k.tags and e.alive:
                continue  # tagged: exact position known
            if not e.alive and eid in k.known_dead and e.pos in tiles:
                continue
            del s.entities[eid]
        elif e.kind in (CRATE, CANISTER):
            continue  # part of the map briefing
        else:
            owner = state.entities.get(e.owner or "")
            if owner is not None and owner.side == side:
                continue
            if e.pos not in tiles:
                del s.entities[eid]
    s.knowledge = {side: k, enemy: Knowledge()}
    s.seed = 0  # A8: no side can foresee a roll
    return SideView(side, state.turn, s, tiles, roster, cfg)
