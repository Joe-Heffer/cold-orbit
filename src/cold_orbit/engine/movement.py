"""Simultaneous stepping (rules M1 to M8), gaits (B2, B4) and the movement phase."""

from __future__ import annotations

from collections import defaultdict, deque

from .actions import Move, move_reach
from .combat import finish_overwatch, overwatch_check
from .context import Ctx
from .events import EK
from .grid import DIR_NAMES, Pos, add, sub, unit_dir
from .stance import set_stance
from .state import GAIT_STANCE, MAG_BOOTS, GameState


def resolve_steps(
    s: GameState, intents: dict[str, Pos], breach_ok: frozenset[str] | set[str] = frozenset()
) -> tuple[set[str], dict[str, tuple[str, str | None]]]:
    """Resolve one simultaneous sub-step.

    `intents` maps entity id to the square it tries to enter. Returns the ids
    that moved and, for the rest, (reason, blocking entity id or None).
    Non-solid entities (grenades, decoys) only collide with the map.
    """
    ents = s.entities
    blocked: dict[str, tuple[str, str | None]] = {}
    for u in sorted(intents):
        if not s.can_step(ents[u].pos, intents[u], allow_breach=u in breach_ok):
            blocked[u] = ("wall", None)
    solid = sorted(u for u in intents if ents[u].solid)

    # M2: several solids entering the same square are all blocked.
    targets: dict[Pos, list[str]] = defaultdict(list)
    for u in solid:
        if u not in blocked:
            targets[intents[u]].append(u)
    for us in targets.values():
        if len(us) > 1:
            for u in us:
                others = [o for o in us if o != u]
                blocked[u] = ("contest", others[0])

    # M3: swaps are blocked.
    at = {ents[u].pos: u for u in solid}
    for u in solid:
        if u in blocked:
            continue
        v = at.get(intents[u])
        if v is not None and v != u and intents.get(v) == ents[u].pos and v not in blocked:
            blocked[u] = ("swap", v)
            blocked[v] = ("swap", u)

    # M4 to M6: entering an occupied square works only if the occupant leaves.
    occ = s.occupancy()
    changed = True
    while changed:
        changed = False
        for u in solid:
            if u in blocked:
                continue
            o = occ.get(intents[u])
            if o is None or o == u:
                continue
            if o in intents and o not in blocked:
                continue
            blocked[u] = ("occupied", o)
            changed = True
    moved = {u for u in intents if u not in blocked}
    return moved, blocked


def phase_move(ctx: Ctx) -> None:
    s, r = ctx.s, ctx.r
    walkers: dict[str, deque[Pos]] = {}
    trail: dict[str, list[Pos]] = {}  # squares entered, for the event (UI playback)
    start: dict[str, Pos] = {}
    acts: dict[str, int] = {}
    running: set[str] = set()  # B4: only run moves make running noise
    for uid, act in ctx.acting(Move):
        e = s.entities[uid]
        if not act.path:
            continue
        if r.stance:
            # B2: the gait sets the stance before the first sub-step.
            set_stance(ctx, e, GAIT_STANCE.get(act.gait, "stand"), ctx.act_causes(uid))
        if act.gait == "run" or not r.stance:
            running.add(uid)
        if not e.walks(s.gravity):
            # P5, U1: push-off and drift.
            if s.support_adjacent(e.pos, ignore=uid):
                d = unit_dir(e.pos, act.path[0])
                ev = ctx.emit(
                    EK.PUSH_OFF,
                    actor=uid,
                    pos=e.pos,
                    caused_by=(ctx.env_cause("gravity"),) + ctx.act_causes(uid),
                    dir=DIR_NAMES.get(d, str(d)),
                )
                e.vel = d
                e.motion_cause = ev
            else:
                ctx.emit(EK.BLOCKED, actor=uid, pos=e.pos, reason="nothing to push off")
            continue
        walkers[uid] = deque(act.path[: move_reach(e, act.gait, ctx.beat, ctx.cfg)])
        start[uid] = e.pos
        acts[uid] = 0
        trail[uid] = []
    if not walkers:
        return
    fired: set[str] = set()
    ow_effects: list = []
    slid: dict[str, Pos] = {}
    slide_from: dict[str, Pos] = {}
    bumped: dict[str, tuple[str, str | None, Pos]] = {}
    for _ in range(r.move_range + r.reflex_squares + 2):
        intents = {u: q[0] for u, q in walkers.items() if q}
        if not intents:
            break
        moved, blocked = resolve_steps(s, intents, breach_ok=set(slide_from) & set(intents))
        for u in sorted(moved):
            e = s.entities[u]
            old = e.pos
            e.pos = intents[u]
            trail[u].append(e.pos)
            walkers[u].popleft()
            acts[u] += 1
            if u in slide_from and u not in slid:
                slid[u] = e.pos
            elif e.pos in s.ice and u in running and u not in slide_from and MAG_BOOTS not in e.augments:
                # M8: a runner loses the rest of its path and slides one more square
                # (sneaking and crawling pick their way across; U1: not in mag boots).
                walkers[u].clear()
                walkers[u].append(add(e.pos, sub(e.pos, old)))
                slide_from[u] = e.pos
        for u, (reason, who) in sorted(blocked.items()):
            walkers[u].clear()
            bumped[u] = (reason, who, s.entities[u].pos)
        if ctx.watchers and moved:
            for u in overwatch_check(ctx, set(moved), fired, ow_effects):
                walkers[u].clear()  # W2: shot where it stands, the rest of the path is lost
    for u in sorted(start):
        e = s.entities[u]
        side = e.side
        if e.pos != start[u]:
            mev = ctx.emit(
                EK.MOVED, actor=u, pos=e.pos, caused_by=ctx.act_causes(u), **{"from": start[u], "steps": acts[u], "path": tuple(trail[u])},
            )
            e.motion_cause = e.motion_cause if e.motion_cause and e.vel != (0, 0) else None
            if u in slid:
                cause = ctx.env_cause(f"ice:{slide_from[u][0]},{slide_from[u][1]}")
                sev = ctx.emit(EK.ICE_SLID, actor=u, pos=e.pos, caused_by=(cause, mev))
                e.motion_cause = sev
            if u in running and acts[u] >= r.run_threshold and e.pos not in s.dust:
                ctx.noise(e.pos, "run", side, mev)
        if u in bumped:
            reason, who, at = bumped[u]
            if reason in ("wall",) and u not in slide_from:
                ctx.emit(EK.BLOCKED, actor=u, pos=at, reason=reason)
                continue
            bev = ctx.emit(EK.BLOCKED, actor=u, target=who, pos=at, reason=reason)
            if at not in s.dust:
                ctx.noise(at, "bump", side, bev)
    if fired:
        finish_overwatch(ctx, ow_effects)
