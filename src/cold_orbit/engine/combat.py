"""Shots, blasts, ignition and harm (rules S1 to S8, A1 to A8, G1 to G4, H1 to H4, C1, C2, K1 to K4, B5, B7)."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable

from ..config import Config, Rules
from .actions import Aim, Bank, Overwatch, Shoot, costs_ap
from .context import Ctx
from .cover import covered
from .dice import roll
from .events import EK
from .grid import DIRS4, DIRS8, Pos, add, cheb, line
from .state import CANISTER, CHARGE, CRATE, GRENADE, PRONE, UNIT, Entity, GameState
from .vision import screen_square
from .weapons import Gun, gun_of, shot_range


# ----- harm ------------------------------------------------------------
def apply_hits(ctx: Ctx) -> None:
    """H1, H2: apply the hits dealt during this phase, in order. Each hit removes 1 HP;
    at 1 HP the unit is wounded (-1 AP next turn), and at 0 HP it is killed. K4: then
    the pins; a covered hit on a unit not yet pinned down does not wound and does not
    count towards H2."""
    s = ctx.s
    for target, causes, _pos in ctx.hits:
        e = s.entities[target]
        if not e.alive:
            continue
        if e.status == "wounded" and e.hp > 1:
            e.hp = 1
        e.hp = max(0, e.hp - 1)
        if e.hp <= 0:
            e.status = "dead"
            e.vel = (0, 0)
            ctx.emit(EK.KILLED, target=target, pos=e.pos, caused_by=causes)
        else:
            if e.hp == 1:
                e.status = "wounded"
            ctx.emit(EK.WOUNDED, target=target, pos=e.pos, caused_by=causes, hp=e.hp, max_hp=e.max_hp)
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


def pinned_down(e: Entity) -> bool:
    """K4: pinned earlier this turn, or last turn. A covered hit on such a unit wounds."""
    return e.pinned or e.exposed


def shot_source(segments: list[tuple[Pos, Pos]], n: int) -> Pos:
    """K3: the start of the segment holding the `n`-th square of a traced shot
    (1-based). A banked shot that hits after its bounce comes from the bounce."""
    for a, b in segments:
        k = len(line(a, b)) - 1
        if n <= k:
            return a
        n -= k
    return segments[-1][0]


def cover_for(s: GameState, rules: Rules, segments: list[tuple[Pos, Pos]], squares: list[Pos]) -> Pos | None:
    """K1 to K3: the cover square protecting the unit a traced shot stops on, if any.
    F6: a stunned unit has no cover."""
    if not rules.cover or not squares:
        return None
    if any(e.kind == UNIT and e.stunned for e in s.entities_at(squares[-1])):
        return None
    return covered(s, shot_source(segments, len(squares)), squares[-1])


def heavy_cover(s: GameState, rules: Rules, cov: Pos | None) -> bool:
    """Y4: the cover square found by `cover_for` is a door frame."""
    return cov is not None and rules.doorway_cover and s.door_frame(cov)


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


def _spread(s: GameState, origin: Pos, radius: int, ok: Callable[[Pos], bool]) -> list[Pos]:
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
        for p in _spread(s, st, max(0, r.ice_radius - 1), lambda q: s.char(q) == "."):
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
    s: GameState,
    shooter: str | None,
    segments: list[tuple[Pos, Pos]],
    shot_range: int,
    screens: bool = False,
    skip: frozenset[str] = frozenset(),
) -> tuple[list[Pos], tuple | None]:
    """S1: walk a shot along `segments` and return the squares it passes through
    (ending on the square where it stops) and what stops it, if anything:
    ("window", id), ("pipe", id), ("wall", pos), ("unit", id), ("canister", id),
    or, with `screens` (B5), ("screen", unit id, low wall pos) when a low wall
    takes a shot meant for a crouched or prone unit. A shooter keeping low shoots over its wall.
    Units in `skip` were missed (A3) and the shot passes through them.
    Dust sparks are not reported here; see `_trace`. Pure: reads `s` only."""
    solids: dict[Pos, Entity] = {}
    for e in s.entities.values():
        if e.solid and e.id != shooter and e.id not in skip and e.kind != CRATE:
            prev = solids.get(e.pos)
            if prev is None or e.id < prev.id:
                solids[e.pos] = e
    m = s.map
    window_at = m.window_at
    pipe_at = m.pipe_at
    blocks_effect = s.blocks_effect
    fire_line = s.fire_line
    squares: list[Pos] = []
    for a, b in segments:
        for p in fire_line(a, b)[1:]:
            if len(squares) >= shot_range:
                return squares, None
            squares.append(p)
            if blocks_effect(p):
                if p in window_at:
                    return squares, ("window", window_at[p])
                if p in pipe_at:
                    return squares, ("pipe", pipe_at[p])
                return squares, ("wall", p)
            hit = solids.get(p)
            if hit is None:
                continue
            if hit.kind == UNIT:
                wall = screen_square(s, hit, a) if screens else None
                if wall is not None:
                    if wall in squares:
                        squares = squares[: squares.index(wall) + 1]
                    else:
                        squares[-1] = wall
                    return squares, ("screen", hit.id, wall)
                return squares, ("unit", hit.id)
            if hit.kind == CANISTER:
                return squares, ("canister", hit.id)
            return squares, ("object", hit.id)
    return squares, None


def hit_chance(
    rules: Rules,
    travelled: int,
    aimed: bool = False,
    reaction: bool = False,
    *,
    covered: bool = False,
    heavy: bool = False,
    flanked: bool = False,
    role_offset: float = 0.0,
    bond_bonus: float = 0.0,
    gun: Gun | None = None,
) -> float:
    """A2, A5, L6: the chance that a shot hits a unit it reaches after `travelled` squares.
    E3: `gun` (a `weapons.Gun`) replaces the `[rules]` accuracy curve."""
    g = gun or rules
    c = g.aim_base - g.aim_falloff * max(0, travelled - g.aim_short_range) + role_offset + bond_bonus
    if aimed:
        c += rules.aim_bonus
    if reaction:
        c -= rules.overwatch_penalty
    if covered:
        c -= rules.cover_penalty
        if heavy:
            c -= rules.heavy_cover_penalty
    if flanked:
        c += rules.flank_bonus
    return float(min(rules.aim_max, max(rules.aim_min, c)))


def role_aim_offset(cfg: Config, unit: Entity | None) -> float:
    if unit is None or not unit.role:
        return 0.0
    role = cfg.roles.get(unit.role)
    return role.aim_offset if role is not None else 0.0


def _bond_applies(s: GameState, shooter_id: str, target_id: str, bond: dict | None) -> bool:
    if bond is None:
        return False
    if not bond.get("tagged_only"):
        return True
    shooter = s.entities.get(shooter_id)
    if shooter is None:
        return False
    k = s.knowledge.get(shooter.side or "")
    return k is not None and target_id in k.tags


def _trace(
    ctx: Ctx,
    shooter: str,
    origin: Pos,
    segments: list[tuple[Pos, Pos]],
    cause: int,
    effects: list,
    aimed: bool = False,
    reaction: bool = False,
) -> tuple[Pos, dict, set[str], int | None]:
    """Queue the effects of one shot. Returns the square where it stopped, the event
    data for the first unit it reached (empty if it reached none: its hit `chance`, its
    id as `first`, and `heavy` / `doorway` flags for Y4 analysis), the units it hit and
    any BOND_SYNC event emitted.
    A1 to A5: each unit the line reaches rolls; a miss passes through and carries on."""
    s, r = ctx.s, ctx.r
    skip: set[str] = set()
    first: dict = {}
    hit: set[str] = set()
    bond = ctx.bond_buffs.get(shooter)
    bond_ev: int | None = None
    offset = role_aim_offset(ctx.cfg, s.entities.get(shooter))
    g = gun_of(s.entities[shooter], ctx.cfg)  # E3
    while True:
        squares, stop = trace_line(s, shooter, segments, g.shot_range, screens=r.stance, skip=frozenset(skip))
        if stop is None or stop[0] != "unit":
            break
        tid = stop[1]
        synced = _bond_applies(s, shooter, tid, bond)
        if synced and bond_ev is None and bond is not None:
            bond_ev = ctx.emit(
                EK.BOND_SYNC,
                actor=shooter,
                target=bond["partner"],
                pos=s.entities[shooter].pos,
                caused_by=bond["causes"],
                bond=bond["bond"],
                label=bond["label"],
            )
        if not r.accuracy:
            break
        pierce = synced and r.bond_pierce_cover
        cov = None if pierce else cover_for(s, r, segments, squares)
        heavy = heavy_cover(s, r, cov)
        chance = hit_chance(
            r,
            len(squares),
            aimed,
            reaction,
            covered=cov is not None,
            heavy=heavy,
            flanked=r.cover and cov is None,
            role_offset=offset,
            bond_bonus=r.bond_aim_bonus if synced else 0.0,
            gun=g,
        )
        if not first:
            first = {"chance": round(chance, 4), "first": tid}
            if heavy:
                first["heavy"] = True
            if s.in_doorway(s.entities[tid].pos):
                first["at_doorway"] = True
        x = roll(s.seed, ctx.turn, ctx.beat, ctx.phase, origin, squares[-1])
        if x < chance:
            break
        ctx.emit(
            EK.SHOT_MISSED,
            actor=shooter,
            target=tid,
            pos=squares[-1],
            caused_by=(cause,),
            chance=round(chance, 4),
            roll=round(x, 4),
        )
        skip.add(tid)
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
            hit.add(ref)
            synced = _bond_applies(s, shooter, ref, bond)
            cover = None if (synced and r.bond_pierce_cover) else cover_for(s, r, segments, squares)
            if cover is not None:
                effects.append(("pin", ref, cause, end, cover))
            else:
                effects.append(("hit", ref, cause, end))
    return (squares[-1] if squares else origin), first, hit, bond_ev


# ----- aiming (A4) --------------------------------------------------------
def aim_step(ctx: Ctx) -> None:
    """Phase 1: units that aim this beat steady their next shot. Any other AP action
    except a shot drops the aim; so does being moved (checked in `take_aim`)."""
    if not ctx.r.accuracy:
        return
    for uid in sorted(ctx.slots):
        e = ctx.s.entities.get(uid)
        if e is None or not e.alive:
            ctx.aimed.pop(uid, None)
            continue
        act = ctx.action_of(uid)
        if isinstance(act, Aim):
            ev = ctx.emit(EK.AIMED, actor=uid, pos=e.pos, caused_by=ctx.act_causes(uid))
            ctx.aimed[uid] = (e.pos, ev)
        elif costs_ap(act) and not isinstance(act, (Shoot, Bank, Overwatch)):
            ctx.aimed.pop(uid, None)


def take_aim(ctx: Ctx, uid: str) -> int | None:
    """A4: spend the unit's aim on this shot. Returns the AIMED event if it still holds."""
    held = ctx.aimed.pop(uid, None)
    if held is None or held[0] != ctx.s.entities[uid].pos:
        return None
    return held[1]


# ----- overwatch (W1 to W5) ---------------------------------------------
def overwatch_set(ctx: Ctx) -> dict[str, tuple[Pos, int, bool]]:
    """Phase 1: register this beat's watchers. Returns uid -> (aim, OVERWATCH_SET event, aimed)."""
    out: dict[str, tuple[Pos, int, bool]] = {}
    if not ctx.r.overwatch:
        return out
    for uid, act in ctx.acting(Overwatch):
        e = ctx.s.entities[uid]
        aim_ev = take_aim(ctx, uid)
        ev = ctx.emit(EK.OVERWATCH_SET, actor=uid, pos=e.pos, caused_by=(*ctx.act_causes(uid), aim_ev), aim=act.aim)
        out[uid] = (act.aim, ev, aim_ev is not None)
    return out


def overwatch_check(ctx: Ctx, entered: set[str], fired: set[str], effects: list) -> set[str]:
    """W2 to W4: after a movement sub-step, every watcher that has not fired checks its
    line against the state now. If the first thing on the line is an enemy unit that
    entered a square this sub-step, the watcher fires at it. All watchers check the same
    state, so they fire simultaneously. A6: each shot rolls; a target it misses walks on.
    Returns the units hit (their paths end here)."""
    s = ctx.s
    stopped: set[str] = set()
    shots = []
    for uid, (aim, set_ev, _aimed) in sorted(ctx.watchers.items()):
        if uid in fired:
            continue
        w = s.entities[uid]
        if not w.alive:
            continue
        reach = shot_range(w, ctx.cfg)  # E3
        lean = lean_origin(s, w, aim, reach, ctx.r.stance) if ctx.r.lean else None
        origin = lean or w.pos
        _, stop = trace_line(s, uid, [(origin, aim)], reach, screens=ctx.r.stance)
        if stop is None or stop[0] != "unit" or stop[1] not in entered:
            continue
        target = s.entities[stop[1]]
        if target.side == w.side:
            continue
        shots.append((uid, w, target, set_ev, lean))
    for uid, w, target, set_ev, lean in shots:
        fired.add(uid)
        ev = ctx.reserve()
        aim, _, aimed = ctx.watchers[uid]
        origin = lean or w.pos
        end, extra, hit, bond_ev = _trace(ctx, uid, origin, [(origin, aim)], ev, effects, aimed=aimed, reaction=True)
        if s.in_doorway(w.pos):
            extra["from_doorway"] = True
        if lean is not None:
            extra["lean"] = lean
        ctx.emit(
            EK.OVERWATCH_FIRED,
            actor=uid,
            target=target.id,
            pos=end,
            caused_by=(set_ev, bond_ev),
            event_id=ev,
            aim=aim,
            **{"from": origin, "end": end},
            **extra,
        )
        ctx.noise(w.pos, "shot", w.side, ev, gun_of(w, ctx.cfg).noise)
        if target.id in hit:
            stopped.add(target.id)
    return stopped


def finish_overwatch(ctx: Ctx, effects: list) -> None:
    """W4: harm from overwatch shots lands at the end of phase 2."""
    if effects:
        _apply_effects(ctx, effects)
    apply_hits(ctx)


def bank_segments(s: GameState, origin: Pos, bounce: Pos, aim: Pos) -> list[tuple[Pos, Pos]] | None:
    """S6: the shot travels to the square before the bounce wall, then on to the aim."""
    pts = s.fire_line(origin, bounce)
    prev = origin
    for p in pts[1:]:
        if p == bounce:
            return [(origin, prev), (prev, aim)]
        if s.blocks_effect(p):
            return None
        prev = p
    return None


def _walled_short(squares: list[Pos], stop: tuple | None, aim: Pos) -> bool:
    """Y1: a traced shot stopped by a wall, pipe or window short of its aim square."""
    return stop is not None and stop[0] in ("wall", "pipe", "window") and bool(squares) and squares[-1] != aim


def lean_origin(s: GameState, e: Entity, aim: Pos, shot_range: int, screens: bool) -> Pos | None:
    """Y1 to Y3: the square a unit leans out to when its direct shot at `aim` is stopped
    by a wall, pipe or window short of the aim, or None. The unit needs one of those
    orthogonally beside it (a door frame, a corner). The lean square is an open square
    orthogonally next to the unit; the first in (x, y) order whose line to `aim` is not
    stopped short wins. Aiming at a pipe or window square itself never leans, so it
    can still be broken on purpose (S7)."""
    squares, stop = trace_line(s, e.id, [(e.pos, aim)], shot_range, screens=screens)
    if not _walled_short(squares, stop, aim):
        return None
    for p in s.lean_squares(e.pos):
        squares, stop = trace_line(s, e.id, [(p, aim)], shot_range, screens=screens)
        if not _walled_short(squares, stop, aim):
            return p
    return None


def phase_shoot(ctx: Ctx) -> None:
    s = ctx.s
    effects: list = []
    for uid, act in ctx.acting(Shoot, Bank):
        e = s.entities[uid]
        ev = ctx.reserve()
        aim_ev = take_aim(ctx, uid)
        causes = (*ctx.act_causes(uid), aim_ev)
        lean = None
        if isinstance(act, Shoot):
            if ctx.r.lean:
                lean = lean_origin(s, e, act.aim, shot_range(e, ctx.cfg), ctx.r.stance)
            segs = [(lean or e.pos, act.aim)]
        else:
            segs = bank_segments(s, e.pos, act.bounce, act.aim) or [(e.pos, act.bounce)]
        end, extra, _hit, bond_ev = _trace(ctx, uid, segs[0][0], segs, ev, effects, aimed=aim_ev is not None)
        causes = (*causes, bond_ev)
        if s.in_doorway(e.pos):
            extra["from_doorway"] = True
        if lean is not None:
            extra["lean"] = lean
        g = gun_of(e, ctx.cfg)  # E3
        if isinstance(act, Shoot):
            ctx.emit(EK.SHOT, actor=uid, pos=e.pos, caused_by=causes, event_id=ev, aim=act.aim, end=end, weapon=g.id, **extra)
        else:
            ctx.emit(
                EK.BANK_SHOT,
                actor=uid,
                pos=e.pos,
                caused_by=causes,
                event_id=ev,
                aim=act.aim,
                bounce=act.bounce,
                end=end,
                weapon=g.id,
                **extra,
            )
        ctx.noise(e.pos, "shot", e.side, ev, g.noise)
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
            if cover is not None and pinned_down(s.entities[tid]):
                # K4: cover saves a unit once; one already pinned down is wounded through it.
                ctx.hit(tid, (cause,), p, cover=cover, pinned=True)
            else:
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
def blast_squares(s: GameState, centre: Pos, radius: int) -> list[Pos]:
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
            (e.id for e in s.entities.values() if e.kind in (GRENADE, CHARGE) and e.present and e.fuse == ctx.abs_beat),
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
        if g.kind == GRENADE and g.flash:
            _flash(ctx, g, sympathetic.get(gid))
            continue
        if g.kind == CHARGE:
            ev = _breach_wall(ctx, g, sympathetic.get(gid))
        else:
            thrown = ctx.env_cause(f"grenade:{gid}")
            ev = ctx.emit(
                EK.DETONATED,
                actor=gid,
                pos=g.pos,
                caused_by=(thrown, g.motion_cause, sympathetic.get(gid)),
            )
        ctx.noise(_heard_from(s, g.pos), "blast", None, ev)
        for p in blast_squares(s, g.pos, r.blast_radius):
            for c in s.entities_at(p):
                if c.kind == CHARGE and c.id not in sympathetic and c.id != gid:
                    sympathetic[c.id] = ev
                    queue.append(c.id)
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


def _flash(ctx: Ctx, g: Entity, set_off: int | None) -> None:
    """F2 to F4: a flashbang stuns every living unit within `flash_radius` with line of
    effect, either side. It harms nothing, breaks nothing and sets nothing off."""
    s, r = ctx.s, ctx.r
    thrown = ctx.env_cause(f"grenade:{g.id}")
    ev = ctx.emit(EK.FLASHED, actor=g.id, pos=g.pos, caused_by=(thrown, g.motion_cause, set_off))
    ctx.noise(_heard_from(s, g.pos), "flash", None, ev)
    for p in blast_squares(s, g.pos, r.flash_radius):
        if s.blocks_effect(p):
            continue
        for e in sorted(s.entities_at(p), key=lambda x: x.id):
            if e.kind != UNIT or not e.alive:
                continue
            # The rest of this beat counts as one; a second flash extends, never stacks.
            e.stunned = max(e.stunned, r.flash_beats + 1)
            ctx.aimed.pop(e.id, None)  # F4: a stunned unit loses its aim
            ctx.emit(EK.STUNNED, target=e.id, pos=p, caused_by=(ev,), beats=r.flash_beats)


def _heard_from(s: GameState, p: Pos) -> Pos:
    """A blast on a hull wall is heard from the air square beside it."""
    if s.has_air(p):
        return p
    return next((n for n in (add(p, d) for d in DIRS4) if s.has_air(n)), p)


def _breach_wall(ctx: Ctx, g: Entity, set_off: int | None) -> int:
    """X4 to X6: the charge's wall square becomes a hole before the blast."""
    s = ctx.s
    p = g.pos
    hull = s.map.is_hull(p)
    s.holes.add(p)
    if not hull:
        near = [s.pressure.get(n, 0.0) for n in (add(p, d) for d in DIRS4) if s.air_tile(n) and n in s.pressure]
        s.pressure[p] = max(near, default=0.0)
    ev = ctx.emit(
        EK.WALL_BREACHED,
        actor=g.owner,
        pos=p,
        caused_by=(ctx.env_cause(f"charge:{g.id}"), g.motion_cause, set_off),
        charge=g.id,
        hull=hull,
    )
    s.causes[f"hole:{p[0]},{p[1]}"] = ev
    return ev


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
