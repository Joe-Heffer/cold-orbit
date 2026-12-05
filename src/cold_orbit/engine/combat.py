"""Shots, blasts, ignition and harm (rules S1 to S8, G1 to G4, H1 to H4, C1, C2, K1 to K4, B5, B7)."""

from __future__ import annotations

from collections import deque

from .actions import Bank, Overwatch, Shoot
from .context import Ctx
from .cover import covered
from .events import EK
from .grid import DIRS4, DIRS8, Pos, add, cheb, line
from .stance import screen_square
from .state import CANISTER, GRENADE, PRONE, UNIT, Entity


# ----- harm ------------------------------------------------------------
def apply_hits(ctx: Ctx) -> None:
    """H1, H2: apply the hits dealt during this phase, in order. K4: then the pins;
    a covered hit never wounds and does not count towards H2."""
    s = ctx.s
    for target, causes, _pos in ctx.hits:
        e = s.entities[target]
        if not e.alive:
            continue
        if e.status == "ok":
            e.status = "wounded"
            ctx.emit(EK.WOUNDED, target=target, pos=e.pos, caused_by=causes)
        else:
            e.status = "dead"
            e.vel = (0, 0)
            ctx.emit(EK.KILLED, target=target, pos=e.pos, caused_by=causes)
    ctx.hits.clear()
    pinned: set[str] = set()
    for target, causes, cover in ctx.pins:
        e = s.entities[target]
        if not e.alive or target in pinned:
            continue
        pinned.add(target)
        e.pinned = True
        ctx.emit(EK.PINNED, target=target, pos=e.pos, caused_by=causes, cover=cover)
    ctx.pins.clear()


def shot_source(segments: list[tuple[Pos, Pos]], n: int) -> Pos:
    """K3: the start of the segment holding the `n`-th square of a traced shot
    (1-based). A banked shot that hits after its bounce comes from the bounce."""
    for a, b in segments:
        k = len(line(a, b)) - 1
        if n <= k:
            return a
        n -= k
    return segments[-1][0]


def cover_for(s, rules, segments: list[tuple[Pos, Pos]], squares: list[Pos]) -> Pos | None:
    """K1 to K3: the cover square protecting the unit a traced shot stops on, if any."""
    if not rules.cover or not squares:
        return None
    return covered(s, shot_source(segments, len(squares)), squares[-1])


def kill_ejected(ctx: Ctx, e: Entity, cause: int) -> None:
    was_alive = e.alive
    e.status = "gone"
    e.vel = (0, 0)
    if e.kind == UNIT and was_alive:
        ctx.emit(EK.KILLED, target=e.id, pos=e.pos, caused_by=(cause,))


# ----- environment damage -------------------------------------------------
def break_window(ctx: Ctx, wid: str, cause: int | None) -> None:
    s = ctx.s
    if s.windows[wid] != "intact":
        return
    s.windows[wid] = "broken"
    pos = s.map.windows[wid]
    ev = ctx.emit(EK.WINDOW_BROKEN, target=wid, pos=pos, caused_by=(cause,))
    s.causes[f"window:{wid}"] = ev
    ctx.noise(pos, "window", None, ev)


def _spread(s, origin: Pos, radius: int, ok) -> list[Pos]:
    """Squares within `radius` steps of origin through squares where ok(p)."""
    out = []
    seen = {origin}
    q = deque([(origin, 0)])
    while q:
        c, d = q.popleft()
        if ok(c):
            out.append(c)
        if d >= radius:
            continue
        for dd in DIRS4:
            n = add(c, dd)
            if n not in seen and ok(n):
                seen.add(n)
                q.append((n, d + 1))
    return out


def break_pipe(ctx: Ctx, pid: str, cause: int | None) -> None:
    s, r = ctx.s, ctx.r
    if s.pipes[pid]:
        return
    s.pipes[pid] = True
    pos = s.map.pipes[pid]
    ev = ctx.emit(EK.PIPE_BROKEN, target=pid, pos=pos, caused_by=(cause,))
    s.causes[f"pipe:{pid}"] = ev
    ctx.noise(pos, "window", None, ev)
    starts = [add(pos, d) for d in DIRS4 if s.air_tile(add(pos, d))]
    for st in starts:
        for p in _spread(s, st, max(0, r.fog_radius - 1), s.air_tile):
            s.fog[p] = max(s.fog.get(p, 0), r.fog_beats)
            s.causes[f"fog:{p[0]},{p[1]}"] = ev
        for p in _spread(s, st, max(0, r.ice_radius - 1), lambda q: s.map.char(q) == "."):
            s.ice.add(p)
            s.causes[f"ice:{p[0]},{p[1]}"] = ev


def release_dust(ctx: Ctx, can: Entity, cause: int | None) -> None:
    s, r = ctx.s, ctx.r
    if not can.present:
        return
    can.status = "gone"
    ev = ctx.emit(EK.DUST_RELEASED, target=can.id, pos=can.pos, caused_by=(cause,))
    for p in _spread(s, can.pos, r.dust_radius, s.air_tile):
        s.dust[p] = max(s.dust.get(p, 0), r.dust_beats)
        s.causes[f"dust:{p[0]},{p[1]}"] = ev


# ----- shots -------------------------------------------------------------
def trace_line(
    s, shooter: str | None, segments: list[tuple[Pos, Pos]], shot_range: int, screens: bool = False
) -> tuple[list[Pos], tuple | None]:
    """S1: walk a shot along `segments` and return the squares it passes through
    (ending on the square where it stops) and what stops it, if anything:
    ("window", id), ("pipe", id), ("wall", pos), ("unit", id), ("canister", id),
    or, with `screens` (B5), ("screen", unit id, low wall pos) when a low wall
    takes a shot meant for a crouched or prone unit, or fired by one.
    Dust sparks are not reported here; see `_trace`. Pure: reads `s` only."""
    squares: list[Pos] = []
    me = s.entities.get(shooter) if shooter else None
    if screens and me is not None and segments:
        wall = screen_square(s, me, segments[0][1])
        if wall is not None:
            return [wall], ("screen", shooter, wall)
    for a, b in segments:
        for p in line(a, b)[1:]:
            if len(squares) >= shot_range:
                return squares, None
            squares.append(p)
            if s.blocks_effect(p):
                if p in s.map.window_at:
                    return squares, ("window", s.map.window_at[p])
                if p in s.map.pipe_at:
                    return squares, ("pipe", s.map.pipe_at[p])
                return squares, ("wall", p)
            for e in sorted(s.entities_at(p), key=lambda x: x.id):
                if e.id == shooter or not e.solid:
                    continue
                if e.kind == UNIT:
                    wall = screen_square(s, e, a) if screens else None
                    if wall is not None:
                        if wall in squares:
                            squares = squares[: squares.index(wall) + 1]
                        else:
                            squares[-1] = wall
                        return squares, ("screen", e.id, wall)
                    return squares, ("unit", e.id)
                if e.kind == CANISTER:
                    return squares, ("canister", e.id)
                return squares, ("object", e.id)
    return squares, None


def _trace(ctx: Ctx, shooter: str, origin: Pos, segments: list[tuple[Pos, Pos]], cause: int, effects: list) -> Pos | None:
    """Queue the effects of one shot; return the square where it stopped."""
    s, r = ctx.s, ctx.r
    squares, stop = trace_line(s, shooter, segments, r.shot_range, screens=r.stance)
    for p in squares:
        if p in s.dust and s.has_air(p) and not s.blocks_effect(p):
            effects.append(("spark", p, cause))
    if stop is not None:
        kind, ref = stop[0], stop[1]
        end = squares[-1]
        if kind in ("window", "pipe", "canister"):
            effects.append((kind, ref, cause))
        elif kind == "screen":
            effects.append(("screen", ref, cause, stop[2]))
        elif kind == "unit":
            cover = cover_for(s, r, segments, squares)
            if cover is not None:
                effects.append(("pin", ref, cause, end, cover))
            else:
                effects.append(("hit", ref, cause, end))
    return squares[-1] if squares else origin


# ----- overwatch (W1 to W5) ---------------------------------------------
def overwatch_set(ctx: Ctx) -> dict[str, tuple[Pos, int]]:
    """Phase 1: register this beat's watchers. Returns uid -> (aim, OVERWATCH_SET event)."""
    out: dict[str, tuple[Pos, int]] = {}
    if not ctx.r.overwatch:
        return out
    for uid, act in ctx.acting(Overwatch):
        e = ctx.s.entities[uid]
        ev = ctx.emit(EK.OVERWATCH_SET, actor=uid, pos=e.pos, caused_by=ctx.act_causes(uid), aim=act.aim)
        out[uid] = (act.aim, ev)
    return out


def overwatch_check(ctx: Ctx, entered: set[str], fired: set[str], effects: list) -> set[str]:
    """W2 to W4: after a movement sub-step, every watcher that has not fired checks its
    line against the state now. If the first thing on the line is an enemy unit that
    entered a square this sub-step, the watcher fires at it. All watchers check the same
    state, so they fire simultaneously. Returns the units hit (their paths end here)."""
    s = ctx.s
    stopped: set[str] = set()
    shots = []
    for uid, (aim, set_ev) in sorted(ctx.watchers.items()):
        if uid in fired:
            continue
        w = s.entities[uid]
        if not w.alive:
            continue
        _, stop = trace_line(s, uid, [(w.pos, aim)], ctx.r.shot_range, screens=ctx.r.stance)
        if stop is None or stop[0] != "unit" or stop[1] not in entered:
            continue
        target = s.entities[stop[1]]
        if target.side == w.side:
            continue
        shots.append((uid, w, target, set_ev))
    for uid, w, target, set_ev in shots:
        fired.add(uid)
        ev = ctx.reserve()
        end = _trace(ctx, uid, w.pos, [(w.pos, ctx.watchers[uid][0])], ev, effects)
        ctx.emit(EK.OVERWATCH_FIRED, actor=uid, target=target.id, pos=end, caused_by=(set_ev,), event_id=ev,
                 aim=ctx.watchers[uid][0], **{"from": w.pos, "end": end})
        ctx.noise(w.pos, "shot", w.side, ev)
        stopped.add(target.id)
    return stopped


def finish_overwatch(ctx: Ctx, effects: list) -> None:
    """W4: harm from overwatch shots lands at the end of phase 2."""
    if effects:
        _apply_effects(ctx, effects)
    apply_hits(ctx)


def bank_segments(s, origin: Pos, bounce: Pos, aim: Pos) -> list[tuple[Pos, Pos]] | None:
    """S6: the shot travels to the square before the bounce wall, then on to the aim."""
    pts = line(origin, bounce)
    prev = origin
    for p in pts[1:]:
        if p == bounce:
            return [(origin, prev), (prev, aim)]
        if s.blocks_effect(p):
            return None
        prev = p
    return None


def phase_shoot(ctx: Ctx) -> None:
    s = ctx.s
    effects: list = []
    for uid, act in ctx.acting(Shoot, Bank):
        e = s.entities[uid]
        ev = ctx.reserve()
        if isinstance(act, Shoot):
            segs = [(e.pos, act.aim)]
            end = _trace(ctx, uid, e.pos, segs, ev, effects)
            ctx.emit(EK.SHOT, actor=uid, pos=e.pos, caused_by=ctx.act_causes(uid), event_id=ev, aim=act.aim, end=end)
        else:
            segs = bank_segments(s, e.pos, act.bounce, act.aim) or [(e.pos, act.bounce)]
            end = _trace(ctx, uid, e.pos, segs, ev, effects)
            ctx.emit(
                EK.BANK_SHOT, actor=uid, pos=e.pos, caused_by=ctx.act_causes(uid), event_id=ev,
                aim=act.aim, bounce=act.bounce, end=end,
            )
        ctx.noise(e.pos, "shot", e.side, ev)
    _apply_effects(ctx, effects)
    apply_hits(ctx)


def _apply_effects(ctx: Ctx, effects: list) -> None:
    s = ctx.s
    for eff in effects:
        kind = eff[0]
        if kind == "hit":
            _, tid, cause, p = eff
            ctx.hit(tid, (cause,), p)
        elif kind == "pin":
            _, tid, cause, p, cover = eff
            ctx.pin(tid, (cause,), p, cover)
        elif kind == "screen":
            _, tid, cause, wall = eff
            ctx.emit(EK.SCREENED, target=tid, pos=wall, caused_by=(cause,))
        elif kind == "window":
            break_window(ctx, eff[1], eff[2])
        elif kind == "pipe":
            break_pipe(ctx, eff[1], eff[2])
        elif kind == "canister":
            release_dust(ctx, s.entities[eff[1]], eff[2])
        elif kind == "spark":
            ctx.sparks.append((frozenset({eff[1]}), eff[2]))


# ----- grenades and ignition --------------------------------------------
def blast_squares(s, centre: Pos, radius: int) -> list[Pos]:
    out = []
    cx, cy = centre
    for y in range(cy - radius, cy + radius + 1):
        for x in range(cx - radius, cx + radius + 1):
            p = (x, y)
            if not s.map.in_bounds(p):
                continue
            pts = line(centre, p)
            if all(not s.blocks_effect(q) for q in pts[1:-1]):
                out.append(p)
    return out


def phase_detonate(ctx: Ctx) -> None:
    s, r = ctx.s, ctx.r
    queue = deque(
        sorted(
            (e.id for e in s.entities.values() if e.kind == GRENADE and e.present and e.fuse == ctx.abs_beat),
        )
    )
    effects: list = []
    sympathetic: dict[str, int] = {}
    while queue:
        gid = queue.popleft()
        g = s.entities[gid]
        if not g.present:
            continue
        g.status = "gone"
        thrown = ctx.env_cause(f"grenade:{gid}")
        ev = ctx.emit(
            EK.DETONATED,
            actor=gid,
            pos=g.pos,
            caused_by=(thrown, g.motion_cause, sympathetic.get(gid)),
        )
        ctx.noise(g.pos, "blast", None, ev)
        for p in blast_squares(s, g.pos, r.blast_radius):
            if s.blocks_effect(p):
                if p in s.map.window_at:
                    effects.append(("window", s.map.window_at[p], ev))
                elif p in s.map.pipe_at:
                    effects.append(("pipe", s.map.pipe_at[p], ev))
                continue
            if p in s.dust:
                effects.append(("spark", p, ev))
            for e in sorted(s.entities_at(p), key=lambda x: x.id):
                if e.kind == UNIT and e.alive:
                    if r.stance and e.stance == PRONE and p != g.pos:
                        effects.append(("pin", e.id, ev, p, None))  # B7
                    else:
                        effects.append(("hit", e.id, ev, p))
                elif e.kind == CANISTER:
                    effects.append(("canister", e.id, ev))
                elif e.kind == GRENADE and e.present and e.id not in sympathetic:
                    sympathetic[e.id] = ev
                    queue.append(e.id)
    _apply_effects(ctx, effects)
    _ignite(ctx)
    apply_hits(ctx)


def _ignite(ctx: Ctx) -> None:
    """C2: a spark in a dust cloud that has air ignites the whole cloud."""
    s = ctx.s
    if not ctx.sparks or not s.dust:
        ctx.sparks.clear()
        return
    done: set[Pos] = set()
    for tiles, cause in ctx.sparks:
        for t in sorted(tiles):
            if t not in s.dust or t in done:
                continue
            cloud = []
            seen = {t}
            q = deque([t])
            while q:
                c = q.popleft()
                cloud.append(c)
                for d in DIRS8:
                    n = add(c, d)
                    if n in s.dust and n not in seen:
                        seen.add(n)
                        q.append(n)
            done |= seen
            if not any(s.has_air(c) for c in cloud):
                continue
            dust_cause = ctx.env_cause(f"dust:{t[0]},{t[1]}")
            ev = ctx.emit(EK.IGNITED, pos=t, caused_by=(cause, dust_cause), squares=len(cloud))
            ctx.noise(t, "ignition", None, ev)
            cs = set(cloud)
            for e in sorted(s.entities.values(), key=lambda x: x.id):
                if e.alive and e.pos in cs:
                    if ctx.r.stance and e.stance == PRONE:
                        ctx.pin(e.id, (ev,), e.pos, None)  # B7
                    else:
                        ctx.hit(e.id, (ev,), e.pos)
            for c in cloud:
                s.dust.pop(c, None)
    ctx.sparks.clear()


def within(a: Pos, b: Pos, r: int) -> bool:
    return cheb(a, b) <= r
