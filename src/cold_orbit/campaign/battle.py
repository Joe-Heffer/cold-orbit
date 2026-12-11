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
ORDERS = ("fire", "jam", "brace", "vent")
SHIFT = {"close": -1, "hold": 0, "break": 1}
ENDINGS = ("win", "escape", "board", "standoff", "surrender")
VERB = {"close": "close", "hold": "hold", "break": "break away", "fire": "fire", "jam": "jam", "brace": "brace", "vent": "vent"}


def rules(cc: CampaignConfig) -> Battle:
    if cc.rules.battle is None:
        raise ValueError("no battle rules")
    return cc.rules.battle


def player_ratings(s: CampaignState, cc: CampaignConfig) -> dict[str, int]:
    """B5, C9: each station's rating from the crew member of its role, veteran standing, augments and upgrades."""
    b, r = rules(cc), cc.rules
    out: dict[str, int] = {}
    for st, role in b.stations.items():
        m = next((m for m in s.crew if m.role == role and m.status != "dead"), None)
        if m is None:
            out[st] = 0
            continue
        vet = r.veteran_station_bonus if m.fit and m.missions >= r.veteran_missions else 0
        out[st] = (b.rating_fit if m.fit else b.rating_wounded) + vet + sum(1 for a in m.augments if b.augments.get(a) == st)
    out["helm"] += eco.helm(s, cc)
    return out


def enemy_ratings(sp: ShipProfile) -> dict[str, int]:
    return {"helm": sp.helm, "guns": sp.guns, "engines": sp.engines, "sensors": sp.sensors}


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


def hit_chance(b: Battle, band: int, guns: int, jammed: bool, sensors: int, evade: float, vented: bool) -> float:
    """B6: chance one shot hits at `band`. Nobody shoots at Grapple or beyond Long."""
    if band <= 0 or band >= len(b.bands):
        return 0.0
    p = b.hit[band] + guns * b.guns_per - evade
    if jammed:
        p -= b.jam + sensors * b.sensors_per
    if vented:
        p += b.vent_exposure
    return min(1.0, max(0.0, p))


def damage(b: Battle, band: int, braced: bool) -> int:
    d = b.damage[band] if 0 <= band < len(b.damage) else 0
    return math.ceil(d * b.brace) if braced else d


def heat_after(b: Battle, heat: int, manoeuvre: str, order: str, engines: int) -> int:
    """B7: heat at the end of a round, before any scram."""
    h = heat + (b.burn_heat if manoeuvre != "hold" else 0)
    h += {"fire": b.fire_heat, "jam": b.jam_heat}.get(order, 0)
    if order == "vent":
        h -= b.vent + engines
    return max(0, h - b.passive_cool)


def heat_band(b: Battle, heat: int) -> str:
    """B9: what the enemy's heat looks like without a fit scout."""
    return "hot" if heat > b.heat_hot else "warm" if heat > b.heat_warm else "cool"


def enemy_plan(s: CampaignState, bs: BattleState, cc: CampaignConfig) -> tuple[str, str]:
    """B12: the enemy's manoeuvre and order for the coming round."""
    b, sp = rules(cc), cc.ships[bs.ship]
    if bs.enemy_scram:
        return "hold", "vent"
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
    burn = b.burn_heat if man != "hold" else 0
    if bs.enemy_heat >= sp.vent_at:
        order = "vent"
    elif bs.enemy_heat + burn + b.fire_heat - b.passive_cool <= b.heat_max and roll(*key, "fire") < sp.aggression:
        order = "fire"
    elif bs.last.get("order") == "fire" and roll(*key, "guard") < 0.5:
        order = "brace"
    else:
        order = "jam"
    return ("hold" if order == "vent" else man), order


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


def check_order(s: CampaignState, cc: CampaignConfig, manoeuvre: str, order: str) -> list[str]:
    if s.battle is None:
        return ["no engagement"]
    if manoeuvre not in MANOEUVRES:
        return [f"manoeuvre must be one of {MANOEUVRES}"]
    if order not in ORDERS:
        return [f"order must be one of {ORDERS}"]
    burns = manoeuvre != "hold" and order != "vent" and not s.battle.scram
    if burns and s.ship.fuel < rules(cc).burn_fuel:
        return ["no fuel to burn: hold"]
    return []


def _hull(ctx: Ctx, n: int, cause: int) -> int:
    s = ctx.s
    before = s.ship.hull
    s.ship.hull = max(0, s.ship.hull - n)
    return ctx.emit(CK.HULL, f"Hull {s.ship.hull - before:+d}.", caused_by=cause, delta=s.ship.hull - before)


def _wound_station(ctx: Ctx, d: int, cause: int) -> None:
    """B13: a heavy hit may wound the fit crew member at a station it strikes. Two seeded
    rolls: whether it wounds, and which station (the four share the hits equally)."""
    s, cc = ctx.s, ctx.cc
    b, bs = rules(cc), s.battle
    assert bs is not None
    if not b.wound_damage or d < b.wound_damage:
        return
    if roll(s.seed, "battle", bs.leg, bs.segment, bs.round, "wound") >= b.wound_chance:
        return
    stations = list(b.stations)
    st = stations[min(len(stations) - 1, int(roll(s.seed, "battle", bs.leg, bs.segment, bs.round, "station") * len(stations)))]
    m = next((m for m in s.crew if m.role == b.stations[st] and m.status == "ok"), None)
    if m is None:
        return
    m.status, m.heal_day = "wounded", s.day + cc.rules.heal_days
    ctx.stat("wounds")
    ctx.emit(CK.WOUNDED, f"{m.name} is wounded at the {st} station.", caused_by=cause, crew=m.id, station=st)


def resolve_round(ctx: Ctx, manoeuvre: str, order: str) -> None:
    """B3 to B10: one round. Both plans are fixed before anything resolves."""
    s, cc = ctx.s, ctx.cc
    b, bs = rules(cc), s.battle
    assert bs is not None
    sp = cc.ships[bs.ship]
    em, eo = enemy_plan(s, bs, cc)
    pm, po = ("hold", "vent") if bs.scram else ("hold" if order == "vent" else manoeuvre, order)
    bs.round += 1
    me, them = player_ratings(s, cc), enemy_ratings(sp)
    bs.range = new_range(bs.range, pm, em, me["helm"], them["helm"])
    band = b.bands[bs.range] if bs.range < len(b.bands) else "out of range"
    text = f"Round {bs.round}: you {VERB[pm]} and {VERB[po]}; they {VERB[em]} and {VERB[eo]}. Range: {band}."
    cause = ctx.emit(
        CK.ROUND, text, ship=bs.ship, round=bs.round, mine=[pm, po], theirs=[em, eo], range=bs.range, forced=bs.scram
    )
    bs.log.append(text)
    ctx.stat("battle_rounds")
    # B7: heat moves with the orders, and burns cost fuel.
    if pm != "hold" and b.burn_fuel:
        s.ship.fuel = max(0, s.ship.fuel - b.burn_fuel)
        ctx.emit(CK.FUEL, f"Fuel {-b.burn_fuel:+d}.", caused_by=cause, delta=-b.burn_fuel)
    bs.heat = heat_after(b, bs.heat, pm, po, me["engines"])
    bs.enemy_heat = heat_after(b, bs.enemy_heat, em, eo, them["engines"])
    # B6: both ships fire at the new range, at the same moment.
    if po == "fire":
        p = hit_chance(b, bs.range, me["guns"], eo == "jam", them["sensors"], 0.0, eo == "vent")
        ok = roll(s.seed, "battle", bs.leg, bs.segment, bs.round, "player") < p
        d = damage(b, bs.range, eo == "brace") if ok else 0
        ctx.emit(CK.SHOT, "You hit them." if ok else "You miss.", caused_by=cause, side="player", chance=round(p, 3), hit=ok, damage=d)
        if d:
            bs.enemy_hull = max(0, bs.enemy_hull - d)
            bs.log.append(f"You hit them for {d}.")
    if eo == "fire":
        p = hit_chance(b, bs.range, them["guns"], po == "jam", me["sensors"], eco.evade(s, cc), po == "vent")
        ok = roll(s.seed, "battle", bs.leg, bs.segment, bs.round, "enemy") < p
        d = damage(b, bs.range, po == "brace") if ok else 0
        ev = ctx.emit(CK.SHOT, "They hit you." if ok else "They miss.", caused_by=cause, side="enemy", chance=round(p, 3), hit=ok, damage=d)
        if d:
            _hull(ctx, d, ev)
            bs.hull_lost += d
            ctx.stat("battle_hull_lost", d)
            bs.log.append(f"They hit you for {d}.")
            _wound_station(ctx, d, ev)
    # B8: scram above heat_max.
    bs.scram = bs.heat > b.heat_max
    if bs.scram:
        ev = ctx.emit(CK.SCRAM, "Your reactor scrams. Next round you can only hold and vent.", caused_by=cause, side="player")
        _hull(ctx, b.scram_hull, ev)
        bs.hull_lost += b.scram_hull
        ctx.stat("battle_hull_lost", b.scram_hull)
        bs.log.append("Your reactor scrams.")
    bs.enemy_scram = bs.enemy_heat > b.heat_max
    if bs.enemy_scram:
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
    me, them = player_ratings(s, cc), enemy_ratings(sp)
    sensed = s.has_fit(b.stations["sensors"])
    evade = eco.evade(s, cc)
    bands = range(len(b.bands))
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
        "heat": bs.heat,
        "heat_max": b.heat_max,
        "scram": bs.scram,
        "vented": bs.vented,
        "stations": {
            st: {
                "role": b.stations[st],
                "rating": me[st],
                "veteran": s.has_fit_veteran(b.stations[st], cc.rules.veteran_missions),
            }
            for st in b.stations
        },
        "enemy": {
            "hull": bs.enemy_hull,
            "hull_max": sp.hull,
            "heat": bs.enemy_heat if sensed else None,
            "heat_band": heat_band(b, bs.enemy_heat),
            "scram": bs.enemy_scram,
            "last_order": bs.last.get("enemy_order") if sensed else None,
            "last_manoeuvre": bs.last.get("enemy_manoeuvre"),
            "stations": them,
            "preferred": list(sp.preferred),
        },
        "sensed": sensed,
        "last": dict(bs.last),
        "log": list(bs.log),
        # B6: chances per band before Jam or Vent; the page adjusts for the order picked.
        "your_hit": [round(hit_chance(b, i, me["guns"], False, 0, 0.0, False), 3) for i in bands],
        "their_hit": [round(hit_chance(b, i, them["guns"], False, 0, evade, False), 3) for i in bands],
        "your_jam": round(b.jam + me["sensors"] * b.sensors_per, 3),
        "their_jam": round(b.jam + them["sensors"] * b.sensors_per, 3),
        "damage": list(b.damage),
        "brace": b.brace,
        "vent_exposure": b.vent_exposure,
        "heat_costs": {
            "fire": b.fire_heat,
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
