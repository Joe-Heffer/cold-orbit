"""What one side may know. Policies and the UI only ever receive a SideView."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..config import Config
from .actions import Aim, Bank, Move, Overwatch, Plan, Shoot, Throw, costs_ap
from .combat import blast_squares
from .grid import Pos
from .physics import aimed_throw
from .state import CANISTER, CRATE, UNIT, GameState, Knowledge, other
from .vision import visible_tiles
from .weapons import shot_range


@dataclass(frozen=True, slots=True)
class Telegraph:
    """I8: a visible enemy's committed key action for the coming turn."""

    unit: str
    role: str | None
    kind: str  # "overwatch" | "aim" | "rush" | "throw" | "flash"
    beat: int  # 1-based beat when it fires / happens
    origin: Pos
    target: Pos
    beats: tuple[int, ...] = ()
    squares: tuple[Pos, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "unit": self.unit,
            "role": self.role,
            "kind": self.kind,
            "beat": self.beat,
            "origin": list(self.origin),
            "target": list(self.target),
            "beats": list(self.beats) if self.beats else [self.beat],
            "squares": [list(p) for p in self.squares],
        }


@dataclass
class SideView:
    side: str
    turn: int
    state: GameState  # redacted copy: hidden enemies and their kit removed
    visible: frozenset
    enemy_roster: tuple[str, ...]  # enemies not known to be dead
    cfg: Config
    telegraphs: tuple[Telegraph, ...] = ()

    @property
    def knowledge(self) -> Knowledge:
        return self.state.knowledge[self.side]


def _lane_squares(state: GameState, origin: Pos, aim: Pos, shot_range: int) -> tuple[Pos, ...]:
    """Squares along the shot line from `origin` towards `aim` before the first wall."""
    out: list[Pos] = []
    for p in state.fire_line(origin, aim)[1:]:
        if len(out) >= shot_range or not state.map.in_bounds(p) or state.blocks_effect(p):
            break
        out.append(p)
    return tuple(out)


def extract_telegraphs(state: GameState, enemy_plan: Plan | None, side: str, cfg: Config) -> tuple[Telegraph, ...]:
    """I8: key commitments of enemies currently visible to `side`.

    Hidden enemies (and tagged enemies out of sight) never telegraph. Quiet patrols,
    plain snap shots, stances and interactions are not telegraphed."""
    if not enemy_plan or not cfg.rules.telegraph:
        return ()
    k = state.knowledge[side]
    enemy = other(side)
    r = cfg.rules
    out: list[Telegraph] = []
    for uid in sorted(enemy_plan):
        e = state.entities.get(uid)
        if e is None or e.kind != UNIT or not e.alive or e.side != enemy or uid not in k.visible:
            continue
        slots = enemy_plan[uid]
        at = e.pos
        aimed_at: Pos | None = None
        rushed = False
        ow_groups: dict[tuple[Pos, Pos], tuple[list[int], tuple[Pos, ...]]] = {}
        for idx, act in enumerate(slots):
            beat = idx + 1
            if isinstance(act, Aim):
                aimed_at = at
            elif isinstance(act, Overwatch):
                sqs = _lane_squares(state, at, act.aim, shot_range(e, cfg))
                end = sqs[-1] if sqs else act.aim
                entry = ow_groups.get((at, end))
                if entry is None:
                    ow_groups[(at, end)] = ([beat], sqs)
                else:
                    entry[0].append(beat)
                aimed_at = None
            elif isinstance(act, (Shoot, Bank)):
                if aimed_at is not None and aimed_at == at:
                    sqs = _lane_squares(state, at, act.aim, shot_range(e, cfg))
                    out.append(Telegraph(uid, e.role, "aim", beat, at, act.aim, (beat,), sqs))
                aimed_at = None
            elif isinstance(act, Move):
                aimed_at = None
                if act.path:
                    is_rush = act.gait == "run" and (len(act.path) >= r.run_threshold or e.role == "breacher")
                    if is_rush and not rushed:
                        out.append(Telegraph(uid, e.role, "rush", beat, at, act.path[-1], (beat,), tuple(act.path)))
                        rushed = True
                    at = act.path[-1]
            elif isinstance(act, Throw):
                aimed_at = None
                path = aimed_throw(state, at, act.aim, r.lean)[0]
                land = path[-1] if path else act.aim
                radius = r.flash_radius if act.flash else r.blast_radius  # F7: a flashbang is telegraphed too
                blast = tuple(blast_squares(state, land, radius))
                out.append(Telegraph(uid, e.role, "flash" if act.flash else "throw", beat, at, land, (beat,), blast))
            elif act is not None and costs_ap(act):
                aimed_at = None
        for (origin, end), (beats, sqs) in sorted(ow_groups.items(), key=lambda kv: kv[1][0][0]):
            out.append(Telegraph(uid, e.role, "overwatch", beats[0], origin, end, tuple(beats), sqs))
    return tuple(out)


def make_view(
    state: GameState,
    side: str,
    cfg: Config,
    enemy_plan: Plan | None = None,
) -> SideView:
    s = state.clone()
    k = s.knowledge[side]
    tiles = visible_tiles(state, side, cfg.rules)
    enemy = other(side)
    roster = tuple(
        sorted(e.id for e in state.units(enemy, alive=False) if e.id not in k.known_dead)
    )
    telegraphs = extract_telegraphs(state, enemy_plan, side, cfg)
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
    return SideView(side, state.turn, s, tiles, roster, cfg, telegraphs)
