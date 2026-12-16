"""Shoves, drift, venting pull, collisions and ejection (rules P1 to P8, V2)."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable
from typing import Any

from .actions import Shove
from .combat import kill_ejected
from .context import Ctx
from .events import EK
from .grid import DIR_NAMES, DIRS4, DIRS8, Pos, add, cheb, clamp_dir, extend_line, line, sub
from .movement import resolve_steps
from .state import CHARGE, MAG_BOOTS, UNIT, Entity, GameState


def _movable(e: Entity) -> bool:
    return bool(e.present and e.status != "dead" and e.tether <= 0 and e.kind != CHARGE)  # X2


def _drifts(e: Entity) -> bool:
    """P3, U1: can gain a drift velocity in zero-G. Mag boots hold a unit to the deck."""
    return _movable(e) and MAG_BOOTS not in e.augments


def phase_shove(ctx: Ctx) -> None:
    s = ctx.s
    push: dict[str, list] = defaultdict(lambda: [0, 0, []])
    for uid, act in ctx.acting(Shove):
        e = s.entities[uid]
        tp = add(e.pos, act.dir)
        cands = [x for x in s.entities_at(tp) if x.id != uid and x.kind != CHARGE]
        cands.sort(key=lambda x: (not x.solid, x.id))
        name = DIR_NAMES.get(act.dir, str(act.dir))
        if not cands:
            ctx.emit(EK.SHOVED, actor=uid, pos=tp, caused_by=ctx.act_causes(uid), dir=name, missed=True)
            continue
        t = cands[0]
        ev = ctx.emit(EK.SHOVED, actor=uid, target=t.id, pos=tp, caused_by=ctx.act_causes(uid), dir=name)
        p = push[t.id]
        p[0] += act.dir[0]
        p[1] += act.dir[1]
        p[2].append(ev)
    intents: dict[str, Pos] = {}
    causes: dict[str, list[int]] = {}
    for tid in sorted(push):
        vx, vy, evs = push[tid]
        t = s.entities[tid]
        d = clamp_dir((vx, vy))
        if d == (0, 0) or not _movable(t):
            continue
        causes[tid] = evs
        if s.gravity or not _drifts(t):  # U1: a mag-booted unit is shoved one square
            intents[tid] = add(t.pos, d)
        else:
            t.vel = d
            t.motion_cause = evs[0]
    if intents:
        moved, _ = resolve_steps(s, intents, breach_ok=set(intents))
        for tid in sorted(moved):
            t = s.entities[tid]
            t.pos = intents[tid]
            t.motion_cause = causes[tid][0]
        _eject(ctx, sorted(moved), {t: (causes[t][0],) for t in moved})


def _eject(ctx: Ctx, ids: Iterable[str], cause_of: dict[str, tuple]) -> None:
    s = ctx.s
    for eid in ids:
        e = s.entities[eid]
        if e.present and s.is_breach(e.pos):
            key = s.breach_cause_key(s.breach_id(e.pos))
            ev = ctx.emit(
                EK.EJECTED,
                target=eid,
                pos=e.pos,
                caused_by=(*cause_of.get(eid, ()), ctx.env_cause(key)),
            )
            kill_ejected(ctx, e, ev)


def throw_path(s: GameState, origin: Pos, aim: Pos, max_len: int = 40) -> list[Pos]:
    """Squares a thrown object passes, ending where it lands (G1)."""
    if origin == aim:
        return [origin]
    pts = list(line(origin, aim)[1:])
    if not s.gravity:
        pts = list(extend_line(origin, aim, max_len))
    out = [origin]
    for p in pts:
        prev = out[-1]
        if not s.can_step(prev, p):
            break
        solid = s.solid_at(p)
        if solid is not None:
            if s.gravity and p == aim and solid.kind == UNIT:
                out.append(p)  # G1: lobbed at the feet of the unit it was aimed at
            break
        out.append(p)
    return out


def throw_origin(s: GameState, pos: Pos, aim: Pos, lean: bool = True) -> Pos:
    """Y5: the square a grenade leaves from. A unit beside a wall (a door frame, a
    corner) leans out when its direct throw stops short of the aim: the first lean
    square (x, y order) whose throw lands nearer the aim is used, else the unit's own."""
    if not lean or pos == aim:
        return pos
    land = throw_path(s, pos, aim)[-1]
    if land == aim:
        return pos
    best, best_d = pos, cheb(land, aim)
    for p in s.lean_squares(pos):
        d = cheb(throw_path(s, p, aim)[-1], aim)
        if d < best_d:
            best, best_d = p, d
            if d == 0:
                break
    return best


def aimed_throw(s: GameState, origin: Pos, aim: Pos, lean: bool = True) -> tuple[list[Pos], Pos | None, bool]:
    """Y5, G1: how a unit at `origin` throws at `aim`. Returns the flight path (starting
    on the square the throw leaves from, `throw_origin`), the lean square if the thrower
    leans out, and whether the throw is blocked: a throw that cannot leave the thrower's
    own square would only land at the thrower's feet."""
    start = throw_origin(s, origin, aim, lean)
    path = throw_path(s, start, aim)
    blocked = start == origin and origin != aim and len(path) == 1
    return path, (start if start != origin else None), blocked


def phase_physics(ctx: Ctx) -> None:
    s, r = ctx.s, ctx.r
    # Thrown objects land.
    for e in sorted(s.entities.values(), key=lambda x: x.id):
        if e.flight is None or not e.present:
            continue
        path = throw_path(s, e.pos, e.flight)
        e.pos = path[-1]
        e.flight = None
        cause = (e.motion_cause,) + ((ctx.env_cause("gravity"),) if not s.gravity else ())
        ev = ctx.emit(EK.LANDED, actor=e.id, pos=e.pos, caused_by=cause)
        if not s.gravity:
            e.motion_cause = ev

    # Venting (vacuum exterior only; dense atmospheres flood inward instead of pulling out).
    vent_field: dict[str, dict[Pos, int]] = {}
    vent_cause: dict[str, int | None] = {}
    if s.exterior == "vacuum" and s.has_breaches():
        for zone, breaches in s.air_zones():
            if not breaches:
                continue
            if not any(s.pressure.get(p, 0) > 0 for p in zone):
                continue
            targets = [s.breach_pos(w) for w in breaches]
            dist = _distance_field(s, zone, targets)
            wcause = max((ctx.env_cause(s.breach_cause_key(w)) or 0) for w in breaches) or None
            for e in s.entities.values():
                if e.pos in zone and _movable(e) and r.vent_pull > 0 and dist.get(e.pos, 999) <= r.vent_reach:
                    vent_field[e.id] = dist
                    vent_cause[e.id] = wcause
    drift: set[str] = set()
    if not s.gravity:
        for e in s.entities.values():
            if e.vel != (0, 0) and _drifts(e) and e.id not in vent_field:
                drift.add(e.id)
    if not vent_field and not drift:
        return
    steps_left = dict.fromkeys(vent_field, r.vent_pull)
    steps_left.update(dict.fromkeys(drift, r.drift_speed))
    origin = {eid: s.entities[eid].pos for eid in steps_left}
    last_dir: dict[str, Pos] = {}
    collided: set[str] = set()
    for _ in range(max(steps_left.values(), default=0)):
        intents: dict[str, Pos] = {}
        for eid in sorted(steps_left):
            if steps_left[eid] <= 0:
                continue
            e = s.entities[eid]
            if not e.present:
                continue
            if eid in vent_field:
                nxt = _downhill(s, e.pos, vent_field[eid])
                if nxt is None:
                    steps_left[eid] = 0
                    continue
                intents[eid] = nxt
            else:
                intents[eid] = add(e.pos, e.vel)
        if not intents:
            break
        moved, blocked = resolve_steps(s, intents, breach_ok=set(intents))
        for eid in sorted(moved):
            e = s.entities[eid]
            last_dir[eid] = sub(intents[eid], e.pos)
            e.pos = intents[eid]
            steps_left[eid] -= 1
        for eid, (_reason, who) in sorted(blocked.items()):
            steps_left[eid] = 0
            if eid in drift:
                _collide(ctx, eid, who, intents[eid])
                collided.add(eid)
        # Ejection happens the moment something reaches a breach.
        for eid in sorted(moved):
            e = s.entities[eid]
            if s.is_breach(e.pos):
                steps_left[eid] = 0
                ev = _motion_event(ctx, eid, origin[eid], vent_field, vent_cause, drift)
                origin.pop(eid, None)
                key = s.breach_cause_key(s.breach_id(e.pos))
                eev = ctx.emit(EK.EJECTED, target=eid, pos=e.pos, caused_by=(ev, ctx.env_cause(key)))
                kill_ejected(ctx, e, eev)
    for eid in sorted(origin):
        e = s.entities[eid]
        if not e.present:
            continue
        if e.pos != origin[eid]:
            ev = _motion_event(ctx, eid, origin[eid], vent_field, vent_cause, drift)
            e.motion_cause = ev
            if eid in vent_field and not s.gravity and eid in last_dir and _drifts(e):
                e.vel = last_dir[eid]
    if s.gravity:
        for eid in vent_field:
            s.entities[eid].vel = (0, 0)


def _motion_event(
    ctx: Ctx, eid: str, start: Pos, vent_field: dict[str, dict[Pos, int]], vent_cause: dict[str, int | None], drift: set[str]
) -> int:
    e = ctx.s.entities[eid]
    came_from: dict[str, Any] = {"from": start}  # `from` is a keyword, so it goes in as a dict
    if eid in vent_field:
        return ctx.emit(
            EK.VENT_PULLED,
            actor=eid,
            pos=e.pos,
            caused_by=(vent_cause.get(eid), e.motion_cause),
            **came_from,
        )
    return ctx.emit(
        EK.DRIFTED,
        actor=eid,
        pos=e.pos,
        caused_by=(e.motion_cause, ctx.env_cause("gravity")),
        **came_from,
    )


def _collide(ctx: Ctx, eid: str, who: str | None, into: Pos) -> None:
    s, r = ctx.s, ctx.r
    e = s.entities[eid]
    vel = e.vel
    e.vel = (0, 0)
    extra: dict[str, Any] = {"with": "wall"} if who is None else {}
    ev = ctx.emit(
        EK.COLLIDED,
        actor=eid,
        target=who,
        pos=e.pos,
        caused_by=(e.motion_cause, ctx.env_cause("gravity")),
        **extra,
    )
    e.motion_cause = ev
    if who is not None:
        o = s.entities[who]
        if not s.gravity and _drifts(o):
            o.vel = vel  # P4: Newton's cradle
            o.motion_cause = ev
    if r.drift_speed >= r.impact_threshold:
        if e.kind == "unit" and e.alive:
            ctx.hit(eid, (ev,), e.pos)
        if who is not None and s.entities[who].alive:
            ctx.hit(who, (ev,), s.entities[who].pos)


def _distance_field(s: GameState, zone: frozenset[Pos], targets: list[Pos]) -> dict[Pos, int]:
    dist = dict.fromkeys(targets, 0)
    q = deque(targets)
    while q:
        c = q.popleft()
        for d in DIRS4:
            n = add(c, d)
            if n in dist or n not in zone:
                continue
            dist[n] = dist[c] + 1
            q.append(n)
    return dist


def _downhill(s: GameState, p: Pos, dist: dict[Pos, int]) -> Pos | None:
    here = dist.get(p)
    if here is None or here == 0:
        return None
    best = None
    for d in DIRS8:
        n = add(p, d)
        dn = dist.get(n)
        if dn is None or dn >= here:
            continue
        if not s.can_step(p, n, allow_breach=True):
            continue
        if best is None or dn < best[0]:
            best = (dn, n)
    return best[1] if best else None
