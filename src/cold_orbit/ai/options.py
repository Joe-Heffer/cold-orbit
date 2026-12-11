"""Candidate actions for one unit, from that side's view. Used by the bots and
for the branching-factor metric."""

from __future__ import annotations

import random
from math import comb

from ..engine.abilities import has_ability
from ..engine.actions import (
    Bank,
    Interact,
    Listen,
    Move,
    Overwatch,
    PlantCharge,
    PlantDecoy,
    Shoot,
    Shove,
    Stance,
    Tag,
    Throw,
    UseItem,
    charge_requirement,
    interact_requirement,
    unit_ap,
)
from ..engine.combat import bank_segments, blast_squares
from ..engine.cover import covered
from ..engine.grid import DIRS4, DIRS8, Pos, add, cheb
from ..engine.physics import aimed_throw
from ..engine.stance import screen_square
from ..engine.state import CANISTER, UNIT, other
from ..engine.view import SideView
from .paths import bfs, distance_field, goal_squares, path_to, side_squares


def enemy_targets(view: SideView) -> list[Pos]:
    """Squares where enemies are, or recently were."""
    s = view.state
    k = view.knowledge
    pts = [e.pos for e in s.units(other(view.side))]
    for eid, (pos, turn, _b) in sorted(k.last_known.items()):
        if eid not in k.visible and view.turn - turn <= 1:
            pts.append(pos)
    return list(dict.fromkeys(pts))


def believed_enemies(view: SideView, memory: int = 2) -> list[Pos]:
    """Squares where enemies are, were seen within `memory` turns, or were heard (I3):
    the guards a crew member storming a room should expect to meet."""
    k = view.knowledge
    pts = [e.pos for e in view.state.units(other(view.side))]
    for eid, (pos, turn, _b) in sorted(k.last_known.items()):
        if eid not in k.visible and view.turn - turn <= memory:
            pts.append(pos)
    for m in k.markers:
        x0, y0, x1, y1 = m.area
        pts.append(((x0 + x1) // 2, (y0 + y1) // 2))
    return list(dict.fromkeys(pts))


def can_flash(view: SideView, e) -> bool:
    """F1: the unit has a flashbang to throw and the rules allow it."""
    cfg = view.cfg
    return cfg.rules.flashbang and e.flashbangs > 0 and has_ability(e, "flashbang", cfg)


def flash_aims(view: SideView, uid: str, at: Pos, s=None, limit: int = 2) -> list[tuple[Pos, Pos, Pos]]:
    """F1, F2, Y5: flashbang aims into another room (through a door or a breach) that
    stun at least one known or believed enemy and none of the thrower's own side. Throws
    lean from beside a door frame as the engine does (`aimed_throw`). `s` lets a caller
    judge the throw in a state with a door already opened. Returns (aim, landing, enemy)
    triples, best first: most enemies stunned, then the nearest landing to the aim."""
    s = view.state if s is None else s
    r = view.cfg.rules
    room_of = s.map.room_of
    here = room_of.get(at)
    threats = [t for t in believed_enemies(view) if cheb(at, t) <= r.throw_range + 1]
    if not threats:
        return []
    own = {u.pos for u in s.units(view.side)} | {at}
    scored: dict[Pos, tuple[int, int, Pos, Pos]] = {}
    for t in threats:
        for aim in [t, *(add(t, d) for d in DIRS8)]:
            if aim in scored or not s.map.in_bounds(aim) or cheb(at, aim) > r.throw_range or s.blocks_effect(aim):
                continue
            path, _lean, blocked = aimed_throw(s, at, aim, r.lean)
            land = path[-1]
            if blocked or room_of.get(land) in (None, here):
                continue
            reach = {p for p in blast_squares(s, land, r.flash_radius) if not s.blocks_effect(p)}
            if reach & own:
                continue  # F2: the flash would stun the thrower or an ally
            hit = [x for x in threats if x in reach]
            if hit:
                scored[aim] = (len(hit), cheb(land, aim), land, hit[0])
    best = sorted(scored.items(), key=lambda kv: (-kv[1][0], kv[1][1], kv[0]))
    return [(aim, v[2], v[3]) for aim, v in best[:limit]]


def reachable(view: SideView, at: Pos) -> dict[Pos, Pos | None]:
    s = view.state
    blockers = {e.pos for e in s.entities.values() if e.solid and e.pos != at}
    return bfs(s, at, frozenset(blockers), limit=view.cfg.rules.move_range)


def unit_options(
    view: SideView, uid: str, at: Pos, rng: random.Random, max_moves: int = 6, side_jobs: bool = False
) -> list:
    """Candidate actions for one unit. Side jobs (O3, O4) are offered only with `side_jobs`:
    a bot that does not value them plays better without the extra candidates."""
    s = view.state
    cfg = view.cfg
    r = cfg.rules
    e = s.entities[uid]
    opts: list = []

    # Moves: goal-ward, towards and away from enemies, a sidestep, and a few random ones.
    parent = reachable(view, at)
    dests = [p for p in parent if p != at]
    if dests:
        chosen: list[Pos] = []
        goal = distance_field(s, goal_squares(s))
        dests_sorted = sorted(dests, key=lambda p: (goal.get(p, 999), p))
        chosen.append(dests_sorted[0])
        targets = enemy_targets(view)
        if targets:
            t = min(targets, key=lambda p: cheb(p, at))
            chosen.append(min(dests, key=lambda p: (cheb(p, t), p)))
            chosen.append(max(dests, key=lambda p: (cheb(p, t), p)))
            if r.cover:
                # K2: the nearest square with cover facing the closest enemy, and the
                # goal-ward square with cover facing it.
                safe = [p for p in dests if covered(s, t, p) is not None]
                if safe:
                    chosen.append(min(safe, key=lambda p: (cheb(p, t), p)))
                    chosen.append(min(safe, key=lambda p: (goal.get(p, 999), p)))
        near = [p for p in dests if cheb(p, at) == 1]
        if near:
            chosen.append(rng.choice(sorted(near)))
        rest = sorted(dests)
        rng.shuffle(rest)
        chosen.extend(rest[: max(0, max_moves - len(chosen))])
        side = side_squares(s, uid) if side_jobs else ()
        if side:  # O3, O4: one more move, towards the nearest open side job
            sf = distance_field(s, side)
            chosen.append(min(dests, key=lambda p: (sf.get(p, 999), p)))
        for d in dict.fromkeys(chosen):
            opts.append(Move(tuple(path_to(parent, d))))
        if r.stance:
            opts.extend(_sneak_options(view, e, parent, dests, goal, targets))

    # Shots at enemies and at environment features in range.
    targets = enemy_targets(view)
    for t in targets:
        if cheb(at, t) <= r.shot_range:
            opts.append(Shoot(t))  # B5: a unit keeping low shoots over its low wall
    for p in list(s.map.windows.values()) + list(s.map.pipes.values()):
        if cheb(at, p) <= r.shot_range and _line_clear(s, at, p):
            if (p in s.map.window_at and s.window_state_at(p) == "intact") or (
                p in s.map.pipe_at and not s.pipes[s.map.pipe_at[p]]
            ):
                opts.append(Shoot(p))
    for c in s.entities.values():
        if c.kind == CANISTER and c.present and cheb(at, c.pos) <= r.shot_range and _line_clear(s, at, c.pos):
            opts.append(Shoot(c.pos))

    # Overwatch only when no enemy in sight can be shot directly. The evaluator's sampled
    # guards have no memory, so they patrol into covered lanes far more often than real
    # guards that have spotted the crew (round 01: 8 to 12% of planned overwatch fired).
    in_sight = [e.pos for e in s.units(other(view.side)) if cheb(at, e.pos) <= r.shot_range and _line_clear(s, at, e.pos)]
    if r.overwatch and not in_sight:
        opts.extend(_overwatch_options(view, at, targets))

    if has_ability(e, "bank_shot", cfg):
        opts.extend(_bank_options(view, at, targets[:2]))
    if e.grenades and has_ability(e, "grenade", cfg):
        opts.extend(Throw(t) for t in targets if cheb(at, t) <= r.throw_range)
    if e.slow_grenades and has_ability(e, "slow_grenade", cfg):
        opts.extend(Throw(t, slow=True) for t in targets if cheb(at, t) <= r.throw_range)

    # Interactions.
    for did in s.map.doors:
        want = "closed" if s.doors[did] else "open"
        if interact_requirement(s, e, did, want, at, cfg) is None:
            opts.append(Interact(did, want))
    if interact_requirement(s, e, "gravity", "on", at, cfg) is None:
        opts.append(Interact("gravity", "on" if not s.gravity else "off"))
    for cid in s.map.consoles:
        if cid.startswith("power:"):
            circ = cid.split(":", 1)[1]
            want = "off" if s.power.get(circ, True) else "on"
            if interact_requirement(s, e, cid, want, at, cfg) is None:
                opts.append(Interact(cid, want))
    if not s.objective_done and interact_requirement(s, e, "drill", "start", at, cfg) is None:
        opts.append(Interact("drill", "start"))
    for cid, c in s.map.consoles.items() if side_jobs else ():  # O3, O4: side jobs
        if c.kind == "cache" and interact_requirement(s, e, cid, "take", at, cfg) is None:
            opts.append(Interact(cid, "take"))
        elif c.kind == "transmitter" and interact_requirement(s, e, cid, "plant", at, cfg) is None:
            opts.append(Interact(cid, "plant"))

    for d in DIRS8:
        n = add(at, d)
        o = s.solid_at(n)
        if o is not None and o.id != uid and (o.kind != UNIT or o.side != e.side):
            opts.append(Shove(d))

    if r.stance:
        opts.extend(_stance_options(view, e, at, targets))

    if has_ability(e, "listen", cfg):
        opts.append(Listen())
    if has_ability(e, "tag", cfg):
        opts.extend(Tag(t) for t in sorted(view.knowledge.visible))
    if e.decoys and has_ability(e, "decoy", cfg):
        floor = [p for p in s.map.floor_positions() if 2 <= cheb(at, p) <= r.decoy_range]
        if floor:
            opts.append(PlantDecoy(rng.choice(floor)))

    if e.charges and has_ability(e, "breach_charge", cfg):
        opts.extend(_charge_options(view, at))

    if e.item == "medical_foam" and e.status == "wounded":
        opts.append(UseItem(None))
    elif e.item == "tether" and (not s.gravity or any(st == "broken" for st in s.windows.values())):
        opts.append(UseItem(None))
    elif e.item == "smoke" and targets:
        opts.append(UseItem(at))
    elif e.item == "breach_seal":
        for wp in s.map.windows.values():
            if cheb(at, wp) <= 1 and s.window_state_at(wp) == "broken":
                opts.append(UseItem(wp))
    return opts


def _charge_options(view: SideView, at: Pos) -> list:
    """X1: blow an interior wall when the far side is a shortcut towards the goal.
    Bots never blow the hull: they would vent the room they stand in."""
    s = view.state
    goal = distance_field(s, goal_squares(s))
    here = goal.get(at, 999)
    out = []
    for d in DIRS4:
        w = add(at, d)
        if s.map.is_hull(w) or charge_requirement(s, w, at) is not None:
            continue
        beyond = add(w, d)
        if s.air_tile(beyond) and goal.get(beyond, 999) + 4 < here:
            out.append(PlantCharge(w))
    return out


def _screened_at(s, e, p: Pos, threat: Pos) -> bool:
    """B5: would `e`, crouched at `p`, be screened from `threat`?"""
    probe = type(e)(e.id, e.kind, p, stance="crouch")
    return screen_square(s, probe, threat) is not None


def _sneak_options(view: SideView, e, parent: dict, dests: list[Pos], goal: dict, targets: list[Pos]) -> list:
    """B2, B4: a silent goal-ward sneak, and a sneak to a square screened from the
    nearest enemy by a low wall."""
    s = view.state
    reach = view.cfg.rules.sneak_range
    near = [p for p in dests if len(path_to(parent, p)) <= reach]
    if not near:
        return []
    out = [min(near, key=lambda p: (goal.get(p, 999), p))]
    if targets:
        t = min(targets, key=lambda p: cheb(p, e.pos))
        hide = [p for p in near if _screened_at(s, e, p, t)]
        if hide:
            out.append(min(hide, key=lambda p: (goal.get(p, 999), p)))
    return [Move(tuple(path_to(parent, p)), "sneak") for p in dict.fromkeys(out)]


def _stance_options(view: SideView, e, at: Pos, targets: list[Pos]) -> list:
    """B3: stand up to shoot, crouch behind a low wall facing an enemy, or go prone
    when the nearest enemy is beyond `prone_sight_range` (B6)."""
    s = view.state
    r = view.cfg.rules
    out: list = []
    if e.stance != "stand":
        out.append(Stance("stand"))
    if not targets:
        return out
    t = min(targets, key=lambda p: cheb(p, at))
    if e.stance != "crouch" and _screened_at(s, e, at, t):
        out.append(Stance("crouch"))
    if e.stance != "prone" and cheb(at, t) > r.prone_sight_range:
        out.append(Stance("prone"))
    return out


def _overwatch_options(view: SideView, at: Pos, targets: list[Pos], limit: int = 4) -> list:
    """Lines worth covering: through squares next to a known enemy (where it may walk)
    and across nearby doorways, extended to full range so the lane is as long as it can be."""
    s = view.state
    r = view.cfg.rules
    lanes: list[Pos] = []
    for t in targets[:2]:
        for d in DIRS8:
            p = add(t, d)
            if s.map.in_bounds(p) and not s.blocks_effect(p) and 0 < cheb(at, p) <= r.shot_range:
                lanes.append(p)
    for dp in s.map.doors.values():
        if 0 < cheb(at, dp) <= r.shot_range and s.doors.get(s.map.door_at[dp], True):
            lanes.append(dp)
    out: list = []
    seen: set[Pos] = set()
    for p in sorted(lanes, key=lambda q: (cheb(at, q), q)):
        if not _line_clear(s, at, p):
            continue
        aim = _extend(s, at, p, r.shot_range)
        if aim in seen:
            continue
        seen.add(aim)
        out.append(Overwatch(aim))
        if len(out) >= limit:
            break
    return out


def _extend(s, a: Pos, b: Pos, rng: int) -> Pos:
    """The furthest in-range square on the ray from `a` through `b`."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = max(abs(dx), abs(dy))
    best = b
    for k in range(n, rng + 1):
        q = (a[0] + round(dx * k / n), a[1] + round(dy * k / n))
        if not s.map.in_bounds(q) or cheb(a, q) > rng:
            break
        best = q
    return best


def _line_clear(s, a: Pos, b: Pos) -> bool:
    return all(not s.blocks_effect(p) for p in s.fire_line(a, b)[1:-1])


def _bank_options(view: SideView, at: Pos, targets: list[Pos]) -> list:
    s = view.state
    r = view.cfg.rules
    out = []
    for t in targets:
        if _line_clear(s, at, t):
            continue  # a direct shot will do
        best = None
        for y in range(at[1] - 6, at[1] + 7):
            for x in range(at[0] - 6, at[0] + 7):
                w = (x, y)
                if not s.map.in_bounds(w) or not s.blocks_effect(w):
                    continue
                if cheb(at, w) + cheb(w, t) > r.shot_range:
                    continue
                segs = bank_segments(s, at, w, t)
                if segs and _line_clear(s, segs[1][0], t) and segs[1][0] != at:
                    score = cheb(at, w) + cheb(w, t)
                    if best is None or score < best[0]:
                        best = (score, w)
        if best:
            out.append(Bank(best[1], t))
    return out


def count_unit_plans(view: SideView, uid: str) -> int:
    """Rough count of distinct legal plans for one unit this turn (branching factor).
    Moves count once per destination; shots once per visible square in range."""
    s = view.state
    cfg = view.cfg
    r = cfg.rules
    e = s.entities[uid]
    at = e.pos
    n = len([p for p in reachable(view, at) if p != at])
    n += sum(1 for p in view.visible if cheb(at, p) <= r.shot_range and p != at)
    n += 8  # shoves
    opts = unit_options(view, uid, at, random.Random(0), max_moves=0, side_jobs=True)
    n += len(opts) - sum(1 for o in opts if isinstance(o, (Shoot, Overwatch, Shove)))
    ap = unit_ap(e, cfg)
    beats = r.beats
    return sum(comb(beats, k) * n**k for k in range(0, min(ap, beats) + 1))
