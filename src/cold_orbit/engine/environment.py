"""Phase 1 (interact and kit) and phase 7 (environment update)."""

from __future__ import annotations

from collections import defaultdict

from .abilities import BOND_ABILITIES, has_ability
from .actions import (
    Command,
    Interact,
    Listen,
    PlantCharge,
    PlantDecoy,
    SyncOrder,
    Tag,
    Throw,
    UseItem,
    charge_requirement,
    interact_requirement,
)
from .combat import _spread, apply_hits
from .context import Ctx
from .events import EK
from .grid import Pos, cheb
from .physics import aimed_throw
from .state import AIR_TANK, CHARGE, DECOY, GRENADE, Entity


def phase_interact(ctx: Ctx) -> None:
    s, r, cfg = ctx.s, ctx.r, ctx.cfg
    settings: dict[str, list[tuple[str, str]]] = defaultdict(list)
    throws: list[tuple[str, Throw, tuple]] = []
    for uid, act in ctx.acting(Interact, Listen, Tag, PlantDecoy, PlantCharge, Throw, UseItem, Command, SyncOrder):
        e = s.entities[uid]
        causes = ctx.act_causes(uid)
        match act:
            case Interact(feature=f, value=v):
                err = interact_requirement(s, e, f, v, e.pos, cfg)
                if err:
                    ctx.emit(EK.INTERACT_FAILED, actor=uid, target=f, pos=e.pos, caused_by=causes, reason=err)
                else:
                    settings[f].append((v, uid))
            case Listen():
                if has_ability(e, "listen", cfg):
                    ctx.listening.add(uid)
                    ctx.emit(EK.LISTENED, actor=uid, pos=e.pos, caused_by=causes)
            case Tag(target=t):
                if e.side is None:
                    continue
                k = s.knowledge[e.side]
                if has_ability(e, "tag", cfg) and t in k.visible:
                    k.tags[t] = ctx.turn + r.tag_turns
                    ctx.emit(EK.TAGGED, actor=uid, target=t, pos=s.entities[t].pos, caused_by=causes)
            case PlantDecoy(aim=aim):
                if has_ability(e, "decoy", cfg) and e.decoys > 0 and cheb(e.pos, aim) <= r.decoy_range:
                    path, _lean, blocked = aimed_throw(s, e.pos, aim, r.lean)
                    if blocked:  # G1: it would only land at the scout's feet
                        ctx.emit(EK.BLOCKED, actor=uid, pos=e.pos, caused_by=causes, reason="no throw line")
                        continue
                    e.decoys -= 1
                    land = path[-1]
                    did = f"decoy.{uid}.{e.decoys}"
                    ev = ctx.emit(EK.DECOY_PLACED, actor=uid, pos=land, caused_by=causes)
                    s.entities[did] = Entity(did, DECOY, land, owner=uid, side=None, emit=r.decoy_beats, motion_cause=ev)
                    s.causes[f"decoy:{did}"] = ev
            case Throw():
                throws.append((uid, act, causes))  # after this phase's doors and switches (G1)
            case PlantCharge(wall=w):
                _plant_charge(ctx, e, w, causes)
            case UseItem(aim=aim):
                _use_item(ctx, e, aim, causes)
            case Command():
                _set_command(ctx, e, act, causes)
            case SyncOrder():
                _set_sync_order(ctx, e, act, causes)
    for feature in sorted(settings):
        lst = settings[feature]
        values = {v for v, _ in lst}
        actor = min(u for _, u in lst)
        if len(values) > 1:
            ctx.emit(EK.CONTESTED, actor=actor, target=feature, values=sorted(values))
            continue
        _apply_setting(ctx, feature, values.pop(), actor)
    for uid, act, causes in throws:
        _throw(ctx, uid, act, causes)


def _throw(ctx: Ctx, uid: str, act: Throw, causes: tuple) -> None:
    """G1, F1, Y5: a grenade or flashbang leaves the thrower (or its lean square) with
    its fuse set. Judged after this phase's doors and switches, so a door opened on
    the same beat lets the throw through."""
    s, r, cfg = ctx.s, ctx.r, ctx.cfg
    e = s.entities[uid]
    aim, slow, flash = act.aim, act.slow, act.flash
    if flash:  # F1
        slow = False
        ok = r.flashbang and e.flashbangs > 0 and has_ability(e, "flashbang", cfg)
    elif slow:
        ok = e.slow_grenades > 0 and has_ability(e, "slow_grenade", cfg)
    else:
        ok = e.grenades > 0 and has_ability(e, "grenade", cfg)
    if not ok:
        what = "flashbang" if flash else "grenade"
        ctx.emit(EK.INTERACT_FAILED, actor=uid, target=what, pos=e.pos, reason="none left")
        return
    path, lean, blocked = aimed_throw(s, e.pos, aim, r.lean)
    if blocked:  # G1: kept, rather than dropped at the thrower's feet
        ctx.emit(EK.BLOCKED, actor=uid, pos=e.pos, caused_by=causes, reason="no throw line")
        return
    if flash:
        e.flashbangs -= 1
    elif slow:
        e.slow_grenades -= 1
    else:
        e.grenades -= 1
    gid = f"grenade.{uid}.t{ctx.turn}b{ctx.beat}"
    extra: dict = {"flash": True} if flash else {}
    if lean is not None:
        extra["lean"] = lean
    ev = ctx.emit(EK.THROWN, actor=uid, pos=e.pos, caused_by=causes, aim=aim, slow=slow, grenade=gid, **extra)
    fuse = ctx.abs_beat + (1 if slow else 0)
    s.entities[gid] = Entity(gid, GRENADE, path[0], owner=uid, fuse=fuse, flight=aim, motion_cause=ev, flash=flash)
    s.causes[f"grenade:{gid}"] = ev


def _apply_setting(ctx: Ctx, feature: str, value: str, actor: str) -> None:
    s = ctx.s
    e = s.entities[actor]
    causes = ctx.act_causes(actor)
    if feature in s.map.doors:
        want_open = value == "open"
        if s.doors[feature] == want_open:
            return
        pos = s.map.doors[feature]
        if not want_open:
            blockers = [x.id for x in s.entities_at(pos)]
            if blockers:
                ev = ctx.emit(EK.DOOR_JAMMED, actor=actor, target=feature, pos=pos, caused_by=causes, by=blockers[0])
                ctx.noise(pos, "jam", None, ev)
                return
        s.doors[feature] = want_open
        ev = ctx.emit(EK.DOOR_CHANGED, actor=actor, target=feature, pos=pos, caused_by=causes, state="open" if want_open else "closed")
        s.causes[f"door:{feature}"] = ev
        ctx.noise(pos, "door", e.side, ev)
    elif feature == "gravity":
        on = value == "on"
        if s.gravity == on:
            return
        s.gravity = on
        ev = ctx.emit(EK.GRAVITY_CHANGED, actor=actor, pos=s.map.consoles["gravity"].pos, caused_by=causes, on=on)
        s.causes["gravity"] = ev
        if on:
            for x in s.entities.values():
                x.vel = (0, 0)
    elif feature.startswith("power:"):
        circ = feature.split(":", 1)[1]
        on = value == "on"
        if s.power.get(circ, True) == on:
            return
        s.power[circ] = on
        ev = ctx.emit(EK.POWER_CHANGED, actor=actor, target=circ, pos=s.map.consoles[feature].pos, caused_by=causes, on=on)
        s.causes[feature] = ev
        if on:
            tiles = set()
            for room in s.map.circuits.get(circ, ()):
                tiles |= set(s.map.rooms[room]) & set(s.dust)
            if tiles:
                ctx.sparks.append((frozenset(tiles), ev))
    elif feature == "drill" and s.defend:
        # O8: a boarder at the helm wins the mission for the guards at the end of the turn.
        if s.helm_taken:
            return
        s.helm_taken = True
        pos = s.map.consoles["drill"].pos
        ev = ctx.emit(EK.HELM_TAKEN, actor=actor, pos=pos, caused_by=causes)
        ctx.noise(pos, "drill", e.side, ev)
    elif feature == "drill":
        if s.objective_done:
            return
        s.objective_done = True
        pos = s.map.consoles["drill"].pos
        ev = ctx.emit(EK.OBJECTIVE, actor=actor, pos=pos, caused_by=causes)
        ctx.noise(pos, "drill", e.side, ev)
    elif feature == "transmitter":
        if s.transmitter is not None:
            return
        s.transmitter = actor
        ctx.emit(EK.TRANSMITTER_PLANTED, actor=actor, pos=s.map.consoles["transmitter"].pos, caused_by=causes)
    elif feature in s.map.consoles and s.map.consoles[feature].kind == "cache":
        if feature in s.loot:
            return
        s.loot[feature] = actor
        pos = s.map.consoles[feature].pos
        ev = ctx.emit(EK.LOOT_TAKEN, actor=actor, target=feature, pos=pos, caused_by=causes)
        s.causes[f"cache:{feature}"] = ev  # I9: what a side that notices the empty cache links to
        ctx.noise(pos, "cache", e.side, ev)


def _plant_charge(ctx: Ctx, e: Entity, wall: Pos, causes: tuple[int | None, ...]) -> None:
    """X1, X2: stick a fused charge on the wall; it blows in phase 6 (X3)."""
    s = ctx.s
    err = None if has_ability(e, "breach_charge", ctx.cfg) and e.charges > 0 else "no breach charges left"
    err = err or charge_requirement(s, wall, e.pos)
    if err:
        ctx.emit(EK.INTERACT_FAILED, actor=e.id, target="breach charge", pos=e.pos, caused_by=causes, reason=err)
        return
    e.charges -= 1
    cid = f"charge.{e.id}.t{ctx.turn}b{ctx.beat}"
    fuse = ctx.abs_beat + ctx.r.charge_fuse
    ev = ctx.emit(EK.CHARGE_PLANTED, actor=e.id, pos=wall, caused_by=causes, charge=cid, fuse=fuse)
    s.entities[cid] = Entity(cid, CHARGE, wall, owner=e.id, fuse=fuse, motion_cause=ev)
    s.causes[f"charge:{cid}"] = ev


def _use_item(ctx: Ctx, e: Entity, aim: Pos | None, causes: tuple[int | None, ...]) -> None:
    s, r = ctx.s, ctx.r
    item = e.item
    if item is None:
        return
    if item == "breach_seal":
        wid = s.map.window_at.get(aim) if aim else None
        if wid is None or aim is None or cheb(e.pos, aim) > 1 or s.windows[wid] != "broken":
            ctx.emit(EK.INTERACT_FAILED, actor=e.id, target=wid or "window", pos=e.pos, reason="no broken window to seal")
            return  # V5: nothing happens; the seal is kept
        s.windows[wid] = "sealed"
        ev = ctx.emit(EK.WINDOW_SEALED, actor=e.id, target=wid, pos=aim, caused_by=causes)
        s.causes[f"window:{wid}"] = ev
    elif item == "tether":
        e.tether = r.tether_beats
        e.vel = (0, 0)
        ctx.emit(EK.TETHERED, actor=e.id, pos=e.pos, caused_by=causes)
    elif item == "smoke":
        if aim is None:
            return
        land = aimed_throw(s, e.pos, aim, r.lean)[0][-1]
        ev = ctx.emit(EK.SMOKE, actor=e.id, pos=land, caused_by=causes)
        for p in _spread(s, land, r.smoke_radius, s.air_tile):
            s.fog[p] = max(s.fog.get(p, 0), r.smoke_beats)
            s.causes[f"fog:{p[0]},{p[1]}"] = ev
    elif item == "medical_foam":
        target = e
        if aim is not None and aim != e.pos:
            cands = [u for u in s.units(e.side) if u.pos == aim]
            if not cands or cheb(e.pos, aim) > 1:
                ctx.emit(EK.INTERACT_FAILED, actor=e.id, target="medical_foam", pos=e.pos, reason="no ally there")
                return
            target = cands[0]
        if target.status != "wounded" and target.hp >= target.max_hp:
            ctx.emit(EK.INTERACT_FAILED, actor=e.id, target="medical_foam", pos=e.pos, reason="not wounded")
            return
        target.status = "ok"
        target.hp = target.max_hp
        ctx.emit(EK.TREATED, actor=e.id, target=target.id, pos=target.pos, caused_by=causes)
    e.item = None


def _set_command(ctx: Ctx, e: Entity, act: Command, causes: tuple[int | None, ...]) -> None:
    if not has_ability(e, "command", ctx.cfg):
        return
    ev = ctx.emit(
        EK.COMMAND_SET,
        actor=e.id,
        target=act.ally,
        pos=e.pos,
        caused_by=causes,
        condition=act.condition,
        area=act.area,
        from_beat=act.from_beat,
        to_beat=act.to_beat,
    )
    ctx.triggers.append(
        {
            "leader": e.id,
            "side": e.side,
            "ally": act.ally,
            "from": act.from_beat,
            "to": act.to_beat,
            "condition": act.condition,
            "area": act.area,
            "set_beat": ctx.beat,
            "event": ev,
        }
    )


def _set_sync_order(ctx: Ctx, e: Entity, act: SyncOrder, causes: tuple[int | None, ...]) -> None:
    if not ctx.r.bond_sync or not has_ability(e, "command", ctx.cfg):
        return
    bond = BOND_ABILITIES.get(act.cue)
    if bond is None:
        return
    ev = ctx.emit(
        EK.SYNC_ORDERED,
        actor=e.id,
        pos=e.pos,
        caused_by=causes,
        cue=act.cue,
        label=bond.label or act.cue,
        roles=list(bond.roles),
    )
    ctx.sync_orders.append(
        {
            "leader": e.id,
            "side": e.side,
            "cue": act.cue,
            "set_beat": ctx.beat,
            "event": ev,
        }
    )


def phase_environment(ctx: Ctx) -> None:
    s, r = ctx.s, ctx.r
    # V1 to V3 (vacuum exterior) or inward dense atmosphere flooding (dust / fog).
    pressure = s.pressure
    vacuum_cause: dict = {}
    if s.exterior == "vacuum":
        for zone, breaches in s.air_zones():
            if zone:
                try:
                    total = sum(map(pressure.__getitem__, zone))
                except KeyError:
                    total = sum(pressure.get(p, 0.0) for p in zone)
                mean = total / len(zone)
            else:
                mean = 0.0
            if breaches:
                mean = max(0.0, mean - r.vent_rate * len(breaches) / len(zone))
            mean = round(mean, 6)
            pressure.update(dict.fromkeys(zone, mean))
            if mean <= 0:
                c = [ctx.env_cause(s.breach_cause_key(w)) for w in breaches] or [None]
                vacuum_cause.update(dict.fromkeys(zone, c))
    elif s.has_breaches():
        # Dense cryogenic (dust) or corrosive cloud (fog) worlds flood inward through breaches.
        for _zone, breaches in s.air_zones():
            for w in breaches:
                bp = s.breach_pos(w)
                ev = ctx.env_cause(s.breach_cause_key(w))
                if s.exterior == "dust":
                    for p in _spread(s, bp, r.dust_radius, s.air_tile):
                        s.dust[p] = max(s.dust.get(p, 0), r.dust_beats)
                        if ev is not None:
                            s.causes[f"dust:{p[0]},{p[1]}"] = ev
                elif s.exterior == "fog":
                    for p in _spread(s, bp, r.fog_radius, s.air_tile):
                        s.fog[p] = max(s.fog.get(p, 0), r.fog_beats)
                        if ev is not None:
                            s.causes[f"fog:{p[0]},{p[1]}"] = ev
    for u in sorted(s.units(), key=lambda x: x.id):
        if pressure.get(u.pos, 1.0) > 0:
            u.vacuum_beats = 0
        elif r.vacuum_harm and not (u.sealed or has_ability(u, "sealed", ctx.cfg)):
            c = vacuum_cause.get(u.pos, [None])
            air = r.suit_air + (r.air_tank_beats if AIR_TANK in u.augments else 0)  # U2
            if u.vacuum_beats < air:
                u.vacuum_beats += 1
                ctx.emit(
                    EK.SUIT_AIR,
                    target=u.id,
                    pos=u.pos,
                    caused_by=tuple(c),
                    remaining=air - u.vacuum_beats,
                )
            else:
                ev = ctx.emit(EK.VACUUM, target=u.id, pos=u.pos, caused_by=tuple(c))
                ctx.hit(u.id, (ev,), u.pos)
    for d in (s.fog, s.dust):
        if not d:
            continue
        for p in list(d):
            rem = d[p] - 1
            if rem <= 0:
                del d[p]
            else:
                d[p] = rem
    decoys = []
    for e in s.entities.values():
        if e.tether > 0:
            e.tether -= 1
        if e.kind == DECOY and e.present:
            decoys.append(e)
    if decoys:
        for e in sorted(decoys, key=lambda x: x.id):
            if e.emit > 0:
                owner = s.entities.get(e.owner or "")
                side = owner.side if owner else None
                ctx.noise(e.pos, "decoy", side, ctx.env_cause(f"decoy:{e.id}"))
                e.emit -= 1
            if e.emit <= 0:
                e.status = "gone"
    apply_hits(ctx)
