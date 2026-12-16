"""Where might hidden enemies be? A simple, deterministic belief model built only
from clues a side has: last known positions, noise markers, tags and the
squares it can see. Shared by the bots (determinisation) and the predictability
metric."""

from __future__ import annotations

import random
from collections import deque

from ..engine.grid import DIRS8, Pos, add
from ..engine.state import UNIT, Entity, GameState, Knowledge, other
from ..engine.view import SideView
from ..engine.vision import refresh_knowledge

W_PRIOR = 1.0
W_LKP = 60.0
W_MARKER = 25.0


def _spread(s: GameState, start: Pos, radius: int) -> set[Pos]:
    seen = {start}
    q = deque([(start, 0)])
    while q:
        c, d = q.popleft()
        if d >= radius:
            continue
        for dd in DIRS8:
            n = add(c, dd)
            if n not in seen and not s.blocks_move(n):
                seen.add(n)
                q.append((n, d + 1))
    return seen


def hidden_enemies(view: SideView) -> list[str]:
    present = {e.id for e in view.state.units(other(view.side))}
    return [eid for eid in view.enemy_roster if eid not in present]


def belief(view: SideView) -> dict[str, dict[Pos, float]]:
    """Probability over squares for each hidden enemy."""
    s = view.state
    k = view.knowledge
    r = view.cfg.rules
    unseen = [p for p in s.map.floor_positions() if p not in view.visible and s.solid_at(p) is None]
    if not unseen:
        return {}
    unseen_set = set(unseen)
    base = {p: W_PRIOR / len(unseen) for p in unseen}
    marker_w: dict[Pos, float] = {}
    for m in k.markers:
        tiles = [p for p in m.tiles() if p in unseen_set]
        for p in tiles:
            marker_w[p] = marker_w.get(p, 0.0) + W_MARKER / len(tiles) / max(1, len(k.markers))
    per_turn = r.ap * r.move_range
    out = {}
    for eid in hidden_enemies(view):
        w = dict(base)
        for p, x in marker_w.items():
            w[p] += x
        lk = k.last_known.get(eid)
        if lk is not None:
            pos, turn, _beat = lk
            age = max(1, view.turn - turn)
            area = [p for p in _spread(s, pos, min(per_turn * age, 30)) if p in unseen_set]
            for p in area:
                w[p] += W_LKP / len(area)
        total = sum(w.values())
        out[eid] = {p: x / total for p, x in w.items()}
    return out


def predictability(view: SideView, truth: GameState) -> list[tuple[str, float, float, bool]]:
    """For each hidden enemy: (id, probability on its true square, uniform baseline, in top 5)."""
    b = belief(view)
    out = []
    for eid, dist in sorted(b.items()):
        e = truth.entities.get(eid)
        if e is None or not e.alive:
            continue
        p = dist.get(e.pos, 0.0)
        top = sorted(dist.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        out.append((eid, p, 1.0 / max(1, len(dist)), any(t[0] == e.pos for t in top)))
    return out


def determinise(view: SideView, rng: random.Random) -> GameState:
    """A full state consistent with the view: hidden enemies placed by sampling the belief."""
    s = view.state.clone()
    cfg = view.cfg
    b = belief(view)
    taken = {e.pos for e in s.entities.values() if e.solid}
    enemy_side = other(view.side)
    spawn_roles = {g.id: g.role or cfg.guard_role for g in s.map.guard_spawns} if enemy_side == "guard" else {}
    default_role = cfg.guard_role if enemy_side == "guard" else (cfg.crew[0].role if cfg.crew else cfg.guard_role)
    for eid, dist in sorted(b.items()):
        items = [(p, w) for p, w in sorted(dist.items()) if p not in taken]
        if not items:
            continue
        pos = rng.choices([p for p, _ in items], weights=[w for _, w in items], k=1)[0]
        taken.add(pos)
        role = spawn_roles.get(eid, default_role)
        kit = cfg.roles.get(role, cfg.roles[default_role])
        s.entities[eid] = Entity(
            eid,
            UNIT,
            pos,
            side=enemy_side,
            role=role,
            grenades=kit.grenades,
            slow_grenades=kit.slow_grenades,
            flashbangs=kit.flashbangs,
        )
    k_enemy = Knowledge()
    k_enemy.visible = set()
    s.knowledge[enemy_side] = k_enemy

    refresh_knowledge(s, cfg.rules)
    s.seed = rng.randrange(1 << 30)  # A8: the real seed is hidden, so each sampled world rolls its own dice
    return s
