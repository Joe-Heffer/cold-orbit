"""Ship engagements (rules B1 to B12 in docs/campaign-rules.md).

An encounter outcome with `battle` starts one. Each round both ships pick a manoeuvre
and an order in secret; manoeuvres resolve first (range), then orders (heat, shots).
The only chance is one seeded roll per shot. The enemy plans with a seeded policy that
reads only what the player's ship shows: range, its own state and the player's last
orders.
"""

from __future__ import annotations

import math
from typing import Any

from . import economy as eco
from .config import Battle, CampaignConfig, ShipProfile
from .context import Ctx, over
from .events import CK
from .rng import roll
from .state import BattleState, CampaignState, PendingEncounter

MANOEUVRES = ("close", "hold", "break")
ORDERS = ("fire", "lock", "jam", "brace", "vent")
TARGETS = ("hull", "drives", "weapons", "radiators")
DISRUPT_STATION = {"drives": "helm", "weapons": "guns"}
SHIFT = {"close": -1, "hold": 0, "break": 1}
ENDINGS = ("win", "escape", "board", "standoff", "surrender")
VERB = {
    "close": "close",
    "hold": "hold",
    "break": "break away",
    "fire": "fire",
    "lock": "lock on",
    "jam": "jam",
    "brace": "brace",
    "vent": "vent",
}


def rules(cc: CampaignConfig) -> Battle:
    if cc.rules.battle is None:
        raise ValueError("no battle rules")
    return cc.rules.battle


def player_ratings(s: CampaignState, cc: CampaignConfig) -> dict[str, int]:
    """B5, C9: each station's rating from crew, veteran standing, augments and ship upgrades."""
    b, r = rules(cc), cc.rules
    out: dict[str, int] = {}
    for st, role in b.stations.items():
        m = next((m for m in s.crew if m.role == role and m.status != "dead"), None)
        if m is None:
            crew_part = 0
        else:
            vet = r.veteran_station_bonus if m.fit and m.missions >= r.veteran_missions else 0
            crew_part = (b.rating_fit if m.fit else b.rating_wounded) + vet + sum(1 for a in m.augments if b.augments.get(a) == st)
        out[st] = crew_part + eco.station_bonus(s, cc, st)
    return out


def enemy_ratings(sp: ShipProfile) -> dict[str, int]:
    return {"helm": sp.helm, "guns": sp.guns, "engines": sp.engines, "sensors": sp.sensors}


def effective_ratings(base: dict[str, int], disrupt: dict[str, int], penalty: int) -> dict[str, int]:
    """B6: base station ratings minus active subsystem disruptions (clamped at zero)."""
    out = dict(base)
    for sys, st in DISRUPT_STATION.items():
        if disrupt.get(sys, 0) > 0:
            out[st] = max(0, out.get(st, 0) - penalty)
    return out


def new_range(r: int, mine: str, theirs: str, helm: int, their_helm: int) -> int:
    """B4: range after both manoeuvres. Close against Break is a helm contest."""
    if {mine, theirs} == {"close", "break"}:
        if helm > their_helm:
            delta = SHIFT[mine]
        elif their_helm > helm:
            delta = SHIFT[theirs]
        else:
            delta = 0
    else:
        delta = SHIFT[mine] + SHIFT[theirs]
    return max(0, r + delta)


def hit_chance(
    b: Battle,
    band: int,
    guns: int,
    jammed: bool,
    sensors: int,
    evade: float,
    vented: bool,
    locked: bool = False,
    target: str = "hull",
) -> float:
    """B6: chance one shot hits at `band`. Nobody shoots at Grapple or beyond Long."""
    if band <= 0 or band >= len(b.bands):
        return 0.0
    p = b.hit[band] + guns * b.guns_per - evade
    if locked:
        p += b.lock_hit
    if target != "hull":
        p -= b.subsystem_hit_penalty
    if jammed:
        p -= b.jam + sensors * b.sensors_per
    if vented:
        p += b.vent_exposure
    return min(1.0, max(0.0, p))


def damage(b: Battle, band: int, braced: bool, locked: bool = False, target: str = "hull") -> int:
    if band <= 0 or band >= len(b.damage):
        return 0
    d = b.damage[band]
    if locked:
        d += b.lock_damage
    if target != "hull":
        d = math.ceil(d * b.subsystem_damage_mult)
    return math.ceil(d * b.brace) if braced else d


def heat_after(b: Battle, heat: int, manoeuvre: str, order: str, engines: int) -> int:
    """B7: heat at the end of a round, before any scram."""
    h = heat + (b.burn_heat if manoeuvre != "hold" else 0)
    h += {"fire": b.fire_heat, "lock": b.lock_heat, "jam": b.jam_heat}.get(order, 0)
    if order == "vent":
        h -= b.vent + engines
    return max(0, h - b.passive_cool)


def heat_band(b: Battle, heat: int) -> str:
    """B9: what the enemy's heat looks like without a fit scout."""
    return "hot" if heat > b.heat_hot else "warm" if heat > b.heat_warm else "cool"


def enemy_plan(s: CampaignState, bs: BattleState, cc: CampaignConfig) -> tuple[str, str, str]:
    """B12: the enemy's manoeuvre, order and target for the coming round."""
    b, sp = rules(cc), cc.ships[bs.ship]
    if bs.enemy_scram:
        return "hold", "vent", "hull"
    lo, hi = sp.preferred
    key = (s.seed, "battle", bs.leg, bs.segment, bs.round + 1, "plan")
    if bs.enemy_hull < sp.hull * sp.flee_below:
        man = "break"
    elif bs.range > hi or (bs.range == hi and bs.last.get("manoeuvre") == "break"):
        # It closes to its range, and chases a ship that is breaking away from it.
        man = "close"
    elif bs.range < lo:
        man = "break"
    else:
        man = "hold"
    if roll(*key, "wander") < sp.wander:
        others = [m for m in MANOEUVRES if m != man]
        man = others[int(roll(*key, "which") * len(others))]
    est_r = max(0, bs.range + SHIFT[man])
    burn = b.burn_heat if man != "hold" else 0
    in_fire_band = 0 < est_r < len(b.bands)
    can_fire = bs.enemy_heat + burn + b.fire_heat - b.passive_cool <= b.heat_max and in_fire_band
    can_lock = bs.enemy_heat + burn + b.lock_heat - b.passive_cool <= b.heat_max and in_fire_band
    can_jam = bs.enemy_heat + burn + b.jam_heat - b.passive_cool <= b.heat_max

    if bs.enemy_heat >= sp.vent_at:
        order = "vent"
    elif bs.locked and not bs.enemy_locked and can_jam and roll(*key, "break_lock") < 0.55:
        order = "jam"
    elif can_fire and (bs.enemy_locked or bs.vented):
        order = "fire"
    elif not bs.enemy_locked and can_lock and (est_r >= 3 or bs.last.get("order") == "jam") and roll(*key, "lock") < sp.lock_bias:
        order = "lock"
    elif can_fire and roll(*key, "fire") < sp.aggression:
        order = "fire"
    elif bs.last.get("order") == "fire" and roll(*key, "guard") < 0.45:
        order = "brace"
    elif can_jam:
        order = "jam"
    else:
        order = "brace"

    final_man = "hold" if order == "vent" else man
    target = "hull"
    if order == "fire" and sp.preferred_target in TARGETS and sp.preferred_target != "hull":
        shot_r = max(0, bs.range + SHIFT[final_man])
        if shot_r <= 2 and not bs.vented and roll(*key, "target") < 0.55:
            target = sp.preferred_target
    return final_man, order, target


def start_battle(ctx: Ctx, ship: str, fac: str | None, enc: PendingEncounter | None, cause: int) -> None:
    """B1, B2: the engagement starts at the profile's range, both ships cold."""
    s, cc = ctx.s, ctx.cc
    sp = cc.ships[ship]
    s.battle = BattleState(
        ship=ship,
        faction=fac,
        leg=enc.leg if enc else s.legs,
        segment=enc.segment if enc else s.next_event_id,
        range=sp.start_range,
        enemy_hull=sp.hull,
    )
    ctx.stat("battles")
    ctx.stat(f"battle:{ship}")
    band = rules(cc).bands[sp.start_range]
    ctx.emit(CK.BATTLE, f"{sp.name}: {sp.text} Range: {band}.", caused_by=cause, ship=ship, range=sp.start_range)


def check_order(s: CampaignState, cc: CampaignConfig, manoeuvre: str, order: str, target: str = "hull") -> list[str]:
    if s.battle is None:
        return ["no engagement"]
    if manoeuvre not in MANOEUVRES:
        return [f"manoeuvre must be one of {MANOEUVRES}"]
    if order not in ORDERS:
        return [f"order must be one of {ORDERS}"]
    if target not in TARGETS:
        return [f"target must be one of {TARGETS}"]
    burns = manoeuvre != "hold" and order != "vent" and not s.battle.scram
    if burns and s.ship.fuel < rules(cc).burn_fuel:
        return ["no fuel to burn: hold"]
    return []


def _hull(ctx: Ctx, n: int, cause: int) -> int:
    s = ctx.s
    before = s.ship.hull
    s.ship.hull = max(0, s.ship.hull - n)
    return ctx.emit(CK.HULL, f"Hull {s.ship.hull - before:+d}.", caused_by=cause, delta=s.ship.hull - before)


def _tick_disrupt(d: dict[str, int]) -> dict[str, int]:
    return {k: v - 1 for k, v in d.items() if v > 1}


def resolve_round(ctx: Ctx, manoeuvre: str, order: str, target: str = "hull") -> None:
    """B3 to B14: one round. Both orders are fixed before anything resolves."""
    s, cc = ctx.s, ctx.cc
    b, bs = rules(cc), s.battle
    assert bs is not None
    sp = cc.ships[bs.ship]
    em, eo, et = enemy_plan(s, bs, cc)
    pm, po, pt = (
        ("hold", "vent", "hull") if bs.scram else ("hold" if order == "vent" else manoeuvre, order, target if order == "fire" else "hull")
    )
    bs.round += 1
    me_base, them_base = player_ratings(s, cc), enemy_ratings(sp)
    me = effective_ratings(me_base, bs.disrupt, b.disrupt_penalty)
    them = effective_ratings(them_base, bs.enemy_disrupt, b.disrupt_penalty)
    bs.disrupt = _tick_disrupt(bs.disrupt)
    bs.enemy_disrupt = _tick_disrupt(bs.enemy_disrupt)

    range_before = bs.range
    contest: str | None = None
    if {pm, em} == {"close", "break"}:
        contest = "won" if me["helm"] > them["helm"] else "lost" if them["helm"] > me["helm"] else "tie"
    bs.range = new_range(range_before, pm, em, me["helm"], them["helm"])
    band = b.bands[bs.range] if bs.range < len(b.bands) else "out of range"
    text = f"Round {bs.round}: you {VERB[pm]} and {VERB[po]}; they {VERB[em]} and {VERB[eo]}. Range: {band}."
    cause = ctx.emit(
        CK.ROUND,
        text,
        ship=bs.ship,
        round=bs.round,
        mine=[pm, po, pt],
        theirs=[em, eo, et],
        range_before=range_before,
        range=bs.range,
        contest=contest,
        forced=bs.scram,
    )
    bs.log.append(text)
    ctx.stat("battle_rounds")
    # B7: heat moves with the orders, and burns cost fuel.
    if pm != "hold" and b.burn_fuel:
        s.ship.fuel = max(0, s.ship.fuel - b.burn_fuel)
        ctx.emit(CK.FUEL, f"Fuel {-b.burn_fuel:+d}.", caused_by=cause, delta=-b.burn_fuel)
    bs.heat = heat_after(b, bs.heat, pm, po, me["engines"])
    bs.enemy_heat = heat_after(b, bs.enemy_heat, em, eo, them["engines"])
    # B6: EW jamming breaks any existing lock before simultaneous shots resolve.
    if eo == "jam" and bs.locked:
        bs.locked = False
        ctx.emit(
            CK.LOCK, "Their jamming breaks your target lock.", caused_by=cause, side="player", active=False, broken=True, spoofed=False
        )
        bs.log.append("Their jamming breaks your lock.")
    if po == "jam" and bs.enemy_locked:
        bs.enemy_locked = False
        ctx.emit(CK.LOCK, "Your jamming breaks their target lock.", caused_by=cause, side="enemy", active=False, broken=True, spoofed=False)
        bs.log.append("Your jamming breaks their lock.")
    # B6: both ships fire at the new range, at the same moment (never at Grapple or Clear).
    in_range = 0 < bs.range < len(b.bands)
    if po == "fire" and in_range:
        p_locked = bs.locked
        bs.locked = False
        p = hit_chance(b, bs.range, me["guns"], eo == "jam", them["sensors"], 0.0, eo == "vent", locked=p_locked, target=pt)
        ok = roll(s.seed, "battle", bs.leg, bs.segment, bs.round, "player") < p
        d = damage(b, bs.range, eo == "brace", locked=p_locked, target=pt) if ok else 0
        sev = ctx.emit(
            CK.SHOT,
            "You hit them." if ok else "You miss.",
            caused_by=cause,
            side="player",
            chance=round(p, 3),
            hit=ok,
            damage=d,
            target=pt,
            locked=p_locked,
        )
        if d:
            bs.enemy_hull = max(0, bs.enemy_hull - d)
            bs.log.append(f"You hit them ({pt}) for {d}." if pt != "hull" else f"You hit them for {d}.")
        if ok and pt != "hull":
            if eo == "brace":
                ctx.emit(
                    CK.SYSTEM_HIT,
                    f"Their brace shields {pt}.",
                    caused_by=sev,
                    side="enemy",
                    system=pt,
                    blocked=True,
                    heat_delta=0,
                    rounds=0,
                )
            elif pt == "radiators":
                bs.enemy_heat += b.radiator_heat
                ctx.emit(
                    CK.SYSTEM_HIT,
                    f"Hit enemy radiators (+{b.radiator_heat} heat).",
                    caused_by=sev,
                    side="enemy",
                    system="radiators",
                    blocked=False,
                    heat_delta=b.radiator_heat,
                    rounds=0,
                )
                bs.log.append(f"Hit enemy radiators (+{b.radiator_heat} heat).")
            else:
                bs.enemy_disrupt[pt] = max(bs.enemy_disrupt.get(pt, 0), b.disrupt_rounds)
                ctx.emit(
                    CK.SYSTEM_HIT,
                    f"Enemy {pt} disrupted (−{b.disrupt_penalty} for {b.disrupt_rounds} rounds).",
                    caused_by=sev,
                    side="enemy",
                    system=pt,
                    blocked=False,
                    heat_delta=0,
                    rounds=b.disrupt_rounds,
                )
                bs.log.append(f"Enemy {pt} disrupted.")
    if eo == "fire" and in_range:
        e_locked = bs.enemy_locked
        bs.enemy_locked = False
        p = hit_chance(b, bs.range, them["guns"], po == "jam", me["sensors"], eco.evade(s, cc), po == "vent", locked=e_locked, target=et)
        ok = roll(s.seed, "battle", bs.leg, bs.segment, bs.round, "enemy") < p
        d = damage(b, bs.range, po == "brace", locked=e_locked, target=et) if ok else 0
        ev = ctx.emit(
            CK.SHOT,
            "They hit you." if ok else "They miss.",
            caused_by=cause,
            side="enemy",
            chance=round(p, 3),
            hit=ok,
            damage=d,
            target=et,
            locked=e_locked,
        )
        if d:
            _hull(ctx, d, ev)
            bs.hull_lost += d
            ctx.stat("battle_hull_lost", d)
            bs.log.append(f"They hit you ({et}) for {d}." if et != "hull" else f"They hit you for {d}.")
        if ok and et != "hull":
            if po == "brace":
                ctx.emit(
                    CK.SYSTEM_HIT,
                    f"Your brace shields {et}.",
                    caused_by=ev,
                    side="player",
                    system=et,
                    blocked=True,
                    heat_delta=0,
                    rounds=0,
                )
            elif et == "radiators":
                bs.heat += b.radiator_heat
                ctx.emit(
                    CK.SYSTEM_HIT,
                    f"They hit your radiators (+{b.radiator_heat} heat).",
                    caused_by=ev,
                    side="player",
                    system="radiators",
                    blocked=False,
                    heat_delta=b.radiator_heat,
                    rounds=0,
                )
                bs.log.append(f"Radiators hit (+{b.radiator_heat} heat).")
            else:
                bs.disrupt[et] = max(bs.disrupt.get(et, 0), b.disrupt_rounds)
                ctx.emit(
                    CK.SYSTEM_HIT,
                    f"Your {et} disrupted (−{b.disrupt_penalty} for {b.disrupt_rounds} rounds).",
                    caused_by=ev,
                    side="player",
                    system=et,
                    blocked=False,
                    heat_delta=0,
                    rounds=b.disrupt_rounds,
                )
                bs.log.append(f"Your {et} disrupted.")
    # B6: acquire new target locks (spoofed if the target is jamming this round).
    if po == "lock":
        if eo == "jam":
            bs.locked = False
            ctx.emit(
                CK.LOCK, "Their jamming spoofs your target lock.", caused_by=cause, side="player", active=False, broken=False, spoofed=True
            )
            bs.log.append("Their jamming spoofs your lock.")
        else:
            bs.locked = True
            ctx.emit(CK.LOCK, "You lock onto the enemy.", caused_by=cause, side="player", active=True, broken=False, spoofed=False)
            bs.log.append("You lock onto them.")
    if eo == "lock":
        if po == "jam":
            bs.enemy_locked = False
            ctx.emit(
                CK.LOCK, "Your jamming spoofs their target lock.", caused_by=cause, side="enemy", active=False, broken=False, spoofed=True
            )
            bs.log.append("Your jamming spoofs their lock.")
        else:
            bs.enemy_locked = True
            ctx.emit(CK.LOCK, "Enemy acquires a target lock.", caused_by=cause, side="enemy", active=True, broken=False, spoofed=False)
            bs.log.append("They lock onto you.")
    # B8: scram above heat_max (player radiators can raise the ceiling; scram drops lock).
    bs.scram = bs.heat > eco.battle_heat_max(s, cc)
    if bs.scram:
        bs.locked = False
        ev = ctx.emit(CK.SCRAM, "Your reactor scrams. Next round you can only hold and vent.", caused_by=cause, side="player")
        _hull(ctx, b.scram_hull, ev)
        bs.hull_lost += b.scram_hull
        ctx.stat("battle_hull_lost", b.scram_hull)
        bs.log.append("Your reactor scrams.")
    bs.enemy_scram = bs.enemy_heat > b.heat_max
    if bs.enemy_scram:
        bs.enemy_locked = False
        ctx.emit(CK.SCRAM, "Their reactor scrams.", caused_by=cause, side="enemy")
        bs.enemy_hull = max(0, bs.enemy_hull - b.scram_hull)
        bs.log.append("Their reactor scrams.")
    bs.vented = po == "vent"
    bs.last = {"manoeuvre": pm, "order": po, "enemy_manoeuvre": em, "enemy_order": eo}
    # B10: the engagement may end.
    if s.ship.hull <= 0:
        s.battle = None
        ctx.stat("battle:lost")
        over(ctx, "campaign_loss", "the ship broke apart", cause)
        return
    if bs.enemy_hull <= 0:
        end(ctx, "win", cause)
    elif bs.range >= len(b.bands):
        end(ctx, "escape", cause)
    elif bs.range == 0:
        end(ctx, "board", cause)
    elif bs.round >= b.max_rounds:
        end(ctx, "standoff", cause)


def end(ctx: Ctx, how: str, cause: int) -> None:
    """B10, B11: apply the profile's outcome and carry on flying."""
    from .travel import apply_outcome, fly

    s, cc = ctx.s, ctx.cc
    bs = s.battle
    assert bs is not None
    s.battle = None
    ctx.stat(f"battle:{how}")
    ev = ctx.emit(CK.BATTLE_END, how, caused_by=cause, ship=bs.ship, how=how, rounds=bs.round, hull_lost=bs.hull_lost)
    apply_outcome(ctx, getattr(cc.ships[bs.ship], how), bs.faction, ev, source=bs.ship)
    if not s.outcome and s.mission is None and s.encounter is None and s.battle is None and s.transit is not None:
        fly(ctx)


def battle_view(s: CampaignState, cc: CampaignConfig) -> dict[str, Any] | None:
    """B9: what the player sees. Never the seed, never the enemy's coming plan."""
    bs = s.battle
    if bs is None:
        return None
    b, sp = rules(cc), cc.ships[bs.ship]
    me_base, them_base = player_ratings(s, cc), enemy_ratings(sp)
    me = effective_ratings(me_base, bs.disrupt, b.disrupt_penalty)
    them = effective_ratings(them_base, bs.enemy_disrupt, b.disrupt_penalty)
    sensed = s.has_fit(b.stations["sensors"])
    evade = eco.evade(s, cc)
    bands = range(len(b.bands))
    station_sys = {v: k for k, v in DISRUPT_STATION.items()}
    crew_by_role = {m.role: m for m in s.crew if m.status != "dead"}
    return {
        "ship": bs.ship,
        "name": sp.name,
        "text": sp.text,
        "round": bs.round,
        "max_rounds": b.max_rounds,
        "range": bs.range,
        "bands": list(b.bands),
        "hull": s.ship.hull,
        "hull_max": eco.hull_max(s, cc),
        "fuel": s.ship.fuel,
        "heat": bs.heat,
        "heat_max": eco.battle_heat_max(s, cc),
        "scram": bs.scram,
        "vented": bs.vented,
        "locked": bs.locked,
        "disrupt": dict(bs.disrupt),
        "upgrades": list(s.ship.upgrades),
        "stations": {
            st: {
                "role": b.stations[st],
                "name": crew_by_role[b.stations[st]].name if b.stations[st] in crew_by_role else None,
                "rating": me[st],
                "base_rating": me_base[st],
                "disrupted": bs.disrupt.get(station_sys[st], 0) if st in station_sys else 0,
                "veteran": s.has_fit_veteran(b.stations[st], cc.rules.veteran_missions),
            }
            for st in b.stations
        },
        "enemy": {
            "hull": bs.enemy_hull,
            "hull_max": sp.hull,
            "heat": bs.enemy_heat if sensed else None,
            "heat_band": heat_band(b, bs.enemy_heat),
            "heat_max": b.heat_max,
            "scram": bs.enemy_scram,
            "locked": bs.enemy_locked,
            "disrupt": dict(bs.enemy_disrupt),
            "last_order": bs.last.get("enemy_order") if sensed else None,
            "last_manoeuvre": bs.last.get("enemy_manoeuvre"),
            "stations": them,
            "base_stations": them_base,
            "preferred": list(sp.preferred),
            "silhouette": sp.silhouette,
            "accent": sp.accent or "#ff7a5c",
            "weapon_style": sp.weapon_style,
        },
        "sensed": sensed,
        "last": dict(bs.last),
        "log": list(bs.log),
        # B6: chances per band before Lock, subsystem penalty, Jam or Vent; the page adjusts for the order picked.
        "your_hit": [round(hit_chance(b, i, me["guns"], False, 0, 0.0, False), 3) for i in bands],
        "their_hit": [round(hit_chance(b, i, them["guns"], False, 0, evade, False), 3) for i in bands],
        "your_jam": round(b.jam + me["sensors"] * b.sensors_per, 3),
        "their_jam": round(b.jam + them["sensors"] * b.sensors_per, 3),
        "damage": list(b.damage),
        "brace": b.brace,
        "vent_exposure": b.vent_exposure,
        "lock_hit": b.lock_hit,
        "lock_damage": b.lock_damage,
        "subsystem_hit_penalty": b.subsystem_hit_penalty,
        "subsystem_damage_mult": b.subsystem_damage_mult,
        "disrupt_penalty": b.disrupt_penalty,
        "disrupt_rounds": b.disrupt_rounds,
        "radiator_heat": b.radiator_heat,
        "scram_hull": b.scram_hull,
        "heat_costs": {
            "fire": b.fire_heat,
            "lock": b.lock_heat,
            "jam": b.jam_heat,
            "burn": b.burn_heat,
            "burn_fuel": b.burn_fuel,
            "vent": b.vent + me["engines"],
            "passive": b.passive_cool,
        },
        "helm": me["helm"],
        "their_helm": them["helm"],
        "outcomes": {k: getattr(sp, k).text for k in ENDINGS},
    }
