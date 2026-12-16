"""Campaign flight, daily ticking, manual orbital flight and in-flight encounters (rules T2 to T10, E1 to E7)."""

from __future__ import annotations

import math
from typing import Any

from . import economy as eco
from .actions import Choose, Dock, FlyStep, Travel
from .battle import start_battle
from .chrome import collect_loans, take_over_debt
from .config import CampaignConfig, Choice, Outcome
from .context import Ctx, credits, mission_seed, over, rep, wound
from .contracts import refresh_offers
from .events import CK
from .explore import discover_lead, enter_orbit, grant_bionic, ship_position
from .orbits import (
    body_velocity,
    dist,
    intercept,
    nearest_faction,
    position,
    region_of,
    station_position,
    station_velocity,
    step_orbit_checked,
    strains_at,
)
from .rng import pick, roll
from .state import CampaignState, FreeFlight, Mission, PendingEncounter, Transit


def plot(s: CampaignState, dest: str, throttle: str, cc: CampaignConfig) -> dict[str, Any]:
    """T2 to T4, E2: the course to a station: days, fuel, AU and the regions crossed,
    with the expected number of encounters from the public danger numbers."""
    start = ship_position(s, cc)
    if s.orbit is not None and cc.stations[dest].body == s.orbit.body:
        return {
            "dest": dest,
            "throttle": throttle,
            "days": 0,
            "arrive": s.day,
            "au": 0.0,
            "fuel": 0,
            "from": list(start),
            "to": list(start),
            "segments": [],
            "expected_encounters": 0.0,
            **eco.NO_STRAIN,
        }
    days, target, au = intercept(cc, start, dest, s.day, eco.speed(s, cc, throttle))
    seg = cc.rules.segment_days
    fuel = eco.leg_fuel(cc, throttle, au)
    sp = eco.strain_preview(s, cc, start, target, days, fuel)
    segments: list[dict[str, Any]] = []
    for k in range(seg, days, seg):
        p = (start[0] + (target[0] - start[0]) * k / days, start[1] + (target[1] - start[1]) * k / days)
        region, fac = region_of(cc, p, s.day + k)
        segments.append({"day": s.day + k, "region": region, "faction": fac, "danger": cc.rules.danger[region]})
    return {
        "dest": dest,
        "throttle": throttle,
        "days": days,
        "arrive": s.day + days,
        "au": round(au, 3),
        "fuel": fuel,
        "from": list(start),
        "to": list(target),
        "segments": segments,
        "expected_encounters": round(sum(x["danger"] for x in segments), 2),
        **sp,
    }


def encounter_text(text: str, faction: str | None, cc: CampaignConfig) -> str:
    name = cc.factions[faction].name if faction else "local"
    return text.replace("{faction}", name)


def choice_blocked(s: CampaignState, c: Choice, cc: CampaignConfig) -> str | None:
    """E3: why a choice cannot be taken, or None."""
    if c.needs_credits and s.credits < c.needs_credits:
        return f"needs {c.needs_credits} credits"
    if c.needs_cargo and s.cargo_used() < c.needs_cargo:
        return f"needs {c.needs_cargo} cargo"
    if c.needs_role and not s.has_fit(c.needs_role):
        return f"needs a fit {c.needs_role}"
    if c.success.board and not s.living():
        return "no crew to fight"
    return None


def choice_chance(s: CampaignState, c: Choice, cc: CampaignConfig) -> float | None:
    """E4, C9: chance a checked choice succeeds."""
    if c.check is None:
        return None
    k = c.check
    r = cc.rules
    p = k.chance
    if k.role and s.has_fit(k.role):
        p += k.role_bonus
        if s.has_fit_veteran(k.role, r.veteran_missions):
            p += r.veteran_check_bonus
    if k.evade:
        p += eco.evade(s, cc)
    return float(min(1.0, max(0.0, p)))


def check_choose(s: CampaignState, a: Choose, cc: CampaignConfig) -> list[str]:
    if s.encounter is None:
        return ["no encounter"]
    card = cc.delves[s.encounter.card] if s.encounter.delve else cc.encounters[s.encounter.card]
    if not 0 <= a.choice < len(card.choices):
        return ["no such choice"]
    why = choice_blocked(s, card.choices[a.choice], cc)
    return [why] if why else []


def depart(ctx: Ctx, a: Travel) -> None:
    s, cc = ctx.s, ctx.cc
    p = plot(s, a.dest, a.throttle, cc)
    if p["days"] == 0 and s.orbit is not None:
        s.orbit = None
        s.station = a.dest
        ev = ctx.emit(CK.ARRIVED, f"Docked at {cc.stations[a.dest].name}.", station=a.dest)
        if eco.docking_refused(s, cc, a.dest):
            ctx.emit(CK.DOCK_REFUSED, f"{cc.stations[a.dest].name} will not trade with you.", caused_by=ev, station=a.dest)
        refresh_offers(ctx, a.dest)
        return
    s.ship.fuel -= p["fuel"]
    s.legs += 1
    origin = s.station
    s.transit = Transit(a.dest, a.throttle, tuple(p["from"]), tuple(p["to"]), s.day, p["days"], s.legs, 0, origin)
    s.station = None
    s.orbit = None
    s.free_flight = None
    ctx.stat("legs")
    ctx.stat("fuel_burned", p["fuel"])
    if origin is not None:
        msg = f"Left {cc.stations[origin].name} for {cc.stations[a.dest].name}: {p['days']} days, {p['fuel']} fuel."
    else:
        msg = f"Engaged autopilot for {cc.stations[a.dest].name}: {p['days']} days, {p['fuel']} fuel."
    ctx.emit(
        CK.DEPARTED,
        msg,
        origin=origin,
        dest=a.dest,
        throttle=a.throttle,
        days=p["days"],
        fuel=p["fuel"],
    )
    fly(ctx)


def undock(ctx: Ctx) -> None:
    """T6: leave the current station or local orbit into manual orbital flight."""
    s, cc = ctx.s, ctx.cc
    if s.orbit is not None:
        bid = s.orbit.body
        day_frac = s.orbit.watch / cc.rules.watches_per_day
        t = s.day + day_frac
        pos = position(cc, bid, t)
        vel = body_velocity(cc, bid, t)
        heading = math.atan2(vel[1], vel[0]) if math.hypot(*vel) > 1e-9 else 0.0
        s.legs += 1
        s.orbit = None
        s.free_flight = FreeFlight(pos=pos, vel=vel, heading=heading, day_frac=day_frac, fuel_frac=0.0, days_flown=0, leg=s.legs)
        ctx.stat("undocks")
        ctx.emit(CK.UNDOCKED, f"Broke orbit from {cc.bodies[bid].name} on manual helm.", body=bid)
        return
    origin = s.here
    pos = station_position(cc, origin, s.day)
    vel = station_velocity(cc, origin, s.day)
    heading = math.atan2(vel[1], vel[0]) if math.hypot(*vel) > 1e-9 else 0.0
    s.legs += 1
    s.station = None
    s.free_flight = FreeFlight(pos=pos, vel=vel, heading=heading, day_frac=0.0, fuel_frac=0.0, days_flown=0, leg=s.legs)
    ctx.stat("undocks")
    ctx.emit(CK.UNDOCKED, f"Undocked from {cc.stations[origin].name} on manual helm.", station=origin)


def station_approach(s: CampaignState, cc: CampaignConfig, station_id: str) -> dict[str, Any]:
    """T9: distance, relative speed and docking status for `station_id` from manual flight."""
    ff = s.flight
    t = s.day + ff.day_frac
    sp = station_position(cc, station_id, t)
    sv = station_velocity(cc, station_id, t)
    d = dist(ff.pos, sp)
    rel_speed = math.hypot(ff.vel[0] - sv[0], ff.vel[1] - sv[1])
    refused = eco.docking_refused(s, cc, station_id)
    in_range = d <= cc.rules.dock_range
    too_fast = rel_speed > cc.rules.dock_max_speed
    return {
        "id": station_id,
        "name": cc.stations[station_id].name,
        "dist": round(d, 4),
        "rel_speed": round(rel_speed, 5),
        "in_range": in_range,
        "too_fast": too_fast,
        "refused": refused,
        "can_dock": in_range and not too_fast and not refused,
    }


def dockable_stations(s: CampaignState, cc: CampaignConfig) -> list[dict[str, Any]]:
    """T9: all stations within docking range of the ship in manual flight, closest first."""
    if s.free_flight is None:
        return []
    near = [station_approach(s, cc, sid) for sid in cc.stations]
    return sorted([x for x in near if x["in_range"]], key=lambda x: x["dist"])


def nearest_station_info(s: CampaignState, cc: CampaignConfig) -> dict[str, Any] | None:
    """Closest station to the ship in manual flight (for telemetry display)."""
    if s.free_flight is None:
        return None
    approaches = [station_approach(s, cc, sid) for sid in cc.stations]
    return min(approaches, key=lambda x: x["dist"]) if approaches else None


def dock(ctx: Ctx, a: Dock) -> None:
    """T9: dock at a nearby station from manual orbital flight."""
    s, cc = ctx.s, ctx.cc
    s.free_flight = None
    s.station = a.station
    ev = ctx.emit(CK.ARRIVED, f"Docked at {cc.stations[a.station].name}.", station=a.station, manual=True)
    if eco.docking_refused(s, cc, a.station):
        ctx.emit(CK.DOCK_REFUSED, f"{cc.stations[a.station].name} will not trade with you.", caused_by=ev, station=a.station)
    refresh_offers(ctx, a.station)


def fly_step(ctx: Ctx, a: FlyStep) -> None:
    """T6 to T10: advance manual orbital flight by `a.dt` days under gravity and thrust."""
    s, cc = ctx.s, ctx.cc
    r = cc.rules
    ff = s.flight
    if a.heading is not None and math.isfinite(a.heading):
        ff.heading = a.heading

    max_accel = eco.manual_thrust(s, cc, a.burn)
    tx, ty = a.thrust_x, a.thrust_y
    mag = math.hypot(tx, ty)
    if mag > max_accel and mag > 0.0:
        scale = max_accel / mag
        tx *= scale
        ty *= scale
        mag = max_accel

    remaining = a.dt
    while remaining > 1e-9 and s.encounter is None and s.battle is None and s.mission is None and not s.outcome:
        to_next_day = 1.0 - ff.day_frac
        step_dt = min(remaining, to_next_day)

        # Fuel check for this sub-chunk (T8).
        eff_tx, eff_ty = tx, ty
        if mag > 0.0 and r.manual_fuel_per_dv > 0.0:
            avail_fuel = max(0.0, float(s.ship.fuel) - ff.fuel_frac)
            need_fuel = mag * step_dt * r.manual_fuel_per_dv
            if avail_fuel <= 1e-12:
                eff_tx, eff_ty = 0.0, 0.0
                used_fuel = 0.0
            elif need_fuel > avail_fuel:
                k = avail_fuel / need_fuel
                eff_tx *= k
                eff_ty *= k
                used_fuel = avail_fuel
            else:
                used_fuel = need_fuel
            if used_fuel > 0.0:
                ff.fuel_frac += used_fuel
                whole = int(ff.fuel_frac)
                if whole > 0:
                    deduct = min(s.ship.fuel, whole)
                    s.ship.fuel -= deduct
                    ff.fuel_frac -= whole
                    ctx.stat("fuel_burned", deduct)
                if s.ship.fuel == 0:
                    ff.fuel_frac = 0.0

        ff.pos, ff.vel, min_r = step_orbit_checked(cc, ff.pos, ff.vel, s.day + ff.day_frac, step_dt, (eff_tx, eff_ty))
        if min_r <= r.sun_crash_au:
            before = s.ship.hull
            s.ship.hull = 0
            ev = ctx.emit(CK.HULL, "The ship fell into the Sun.", delta=-before)
            over(ctx, "campaign_loss", "lost to the Sun", ev)
            return

        ff.day_frac += step_dt
        remaining -= step_dt
        if ff.day_frac >= 1.0 - 1e-9:
            ff.day_frac = 0.0
            ff.days_flown += 1
            tick(ctx)
            if s.outcome:
                return
            if ff.days_flown % r.segment_days == 0:
                roll_encounter_at(ctx, ff.pos, ff.leg, ff.days_flown // r.segment_days)


def fly(ctx: Ctx) -> None:
    """T5, E1: fly day by day until arrival, an encounter or a mission."""
    s, cc = ctx.s, ctx.cc
    while s.transit is not None and s.encounter is None and s.battle is None and s.mission is None and not s.outcome:
        t = s.transit_now
        t.progress += 1
        tick(ctx)
        if s.outcome:
            return
        if t.progress >= t.days:
            arrive(ctx)
            return
        if t.progress % cc.rules.segment_days == 0:
            roll_encounter(ctx, t.progress // cc.rules.segment_days)


def arrive(ctx: Ctx) -> None:
    s, cc = ctx.s, ctx.cc
    if s.transit_now.dest_body:
        bid = s.transit_now.dest_body
        s.transit = None
        enter_orbit(ctx, bid, watch=0)
        return
    dest = s.transit_now.dest
    s.transit = None
    s.station = dest
    ev = ctx.emit(CK.ARRIVED, f"Docked at {cc.stations[dest].name}.", station=dest)
    if eco.docking_refused(s, cc, dest):
        ctx.emit(CK.DOCK_REFUSED, f"{cc.stations[dest].name} will not trade with you.", caused_by=ev, station=dest)
    refresh_offers(ctx, dest)


def tick(ctx: Ctx, cause: int | None = None) -> None:
    """One day passes: T5 (the day), C5 (healing), M7 and M8 (wages and debt),
    U7 to U10 (loan instalments, cash debt to the creditor), J6 (expiry) and Q4 (the time limit)."""
    s, r = ctx.s, ctx.cc.rules
    s.day += 1
    for m in s.crew:
        if m.status == "wounded" and m.heal_day is not None and s.day >= m.heal_day:
            m.status, m.heal_day = "ok", None
            ctx.emit(CK.HEALED, f"{m.name}'s wound has healed.", caused_by=cause, crew=m.id)
    if s.day >= s.next_wage_day:
        pay = r.wage * len(s.living())
        s.credits -= pay
        s.next_wage_day += r.wage_days
        ctx.stat("wages", pay)
        ev = ctx.emit(CK.WAGES, f"Paid {pay} cr in wages.", caused_by=cause, amount=pay)
        if s.credits < -r.debt_limit:
            if r.debt_creditor is None or s.skipped:
                why = "bankrupt: nobody covers a crew that skipped" if s.skipped else "bankrupt: the creditors took the ship"
                over(ctx, "campaign_loss", why, ev)
                return
            take_over_debt(ctx, ev)
    if s.station is None:
        far = round(math.hypot(*ship_position(s, ctx.cc)) * 10)
        s.stats["reach_au_x10"] = max(s.stats.get("reach_au_x10", 0), far)  # analysis only
        strain(ctx, cause)
        if s.outcome:
            return
    if s.loans:
        collect_loans(ctx, cause)
    for job in list(s.jobs):
        if job.arc_stage is None and s.day > job.deadline:
            s.jobs.remove(job)
            ev = ctx.emit(CK.EXPIRED, f"Contract expired: {job.title}.", caused_by=cause, contract=job.id)
            rep(ctx, job.client, -r.contract_fail_rep, ev)
    if s.day >= r.start_day + r.max_days:
        over(ctx, "campaign_loss", "out of time", cause)


def strain(ctx: Ctx, cause: int | None = None) -> None:
    """R2 to R4: a day outside a dock costs the hull and fuel of the strains where the ship is."""
    s, cc = ctx.s, ctx.cc
    if not cc.rules.strains:
        return
    ids = strains_at(cc, ship_position(s, cc), s.day)
    hull, fuel = eco.strain_day(s, cc, ids, s.day)
    fuel = min(fuel, s.ship.fuel)
    if not hull and not fuel:
        return
    names = ", ".join(cc.rules.strains[i].name.lower() for i in ids)
    parts = [f"{hull} hull"] if hull else []
    if fuel:
        parts.append(f"{fuel} fuel")
    s.ship.hull -= hull
    s.ship.fuel -= fuel
    ctx.stat("strain_hull", hull)
    ctx.stat("strain_fuel", fuel)
    ev = ctx.emit(CK.STRAIN, f"{names.capitalize()}: lost {' and '.join(parts)}.", caused_by=cause, strains=ids, hull=-hull, fuel=-fuel)
    if s.ship.hull <= 0:
        s.ship.hull = 0
        over(ctx, "campaign_loss", f"worn down by {names}", ev)


def roll_encounter(ctx: Ctx, segment: int) -> None:
    """E1 to E3: one roll per segment against the danger of the region."""
    t = ctx.s.transit_now
    roll_encounter_at(ctx, t.position(), t.leg, segment)


def roll_encounter_at(ctx: Ctx, pos: tuple[float, float], leg: int, segment: int) -> None:
    """E1 to E3: one roll per segment against the danger of the region at `pos`."""
    s, cc = ctx.s, ctx.cc
    region, fac = region_of(cc, pos, s.day)
    if roll(s.seed, "encounter", leg, segment) >= cc.rules.danger[region]:
        return
    cards, weights = [], []
    for cid, card in cc.encounters.items():
        if region not in card.regions:
            continue
        if card.rep_min is not None or card.rep_max is not None:
            if fac is None:
                continue
            r_val = s.rep.get(fac, 0)
            if card.rep_min is not None and r_val < card.rep_min:
                continue
            if card.rep_max is not None and r_val >= card.rep_max:
                continue
        cards.append(cid)
        weights.append(card.weight)
    if not cards:
        return
    cid = pick(s.seed, cards, weights, "card", leg, segment)
    s.encounter = PendingEncounter(cid, region, fac, leg, segment)
    card = cc.encounters[cid]
    ctx.stat("encounters")
    ctx.stat(f"encounter:{cid}")
    ctx.emit(CK.ENCOUNTER, encounter_text(card.text, fac, cc), card=cid, title=card.title, region=region, faction=fac)


def choose(ctx: Ctx, a: Choose) -> None:
    """E4 to E7, S7: the choice's check, then its outcome (for flight encounters and delves)."""
    s, cc = ctx.s, ctx.cc
    enc = s.encounter_now
    card = cc.delves[enc.card] if enc.delve else cc.encounters[enc.card]
    c = card.choices[a.choice]
    cause = ctx.emit(CK.CHOICE, c.label, card=enc.card, choice=a.choice, delve=enc.delve)
    outcome = c.success
    chance = choice_chance(s, c, cc)
    if chance is not None:
        ok = (
            roll(s.seed, "check", enc.leg, enc.segment, enc.stage, a.choice) < chance
            if enc.delve
            else (roll(s.seed, "check", enc.leg, enc.segment, a.choice) < chance)
        )
        cause = ctx.emit(CK.CHECK, "Success." if ok else "Failure.", caused_by=cause, chance=round(chance, 3), success=ok)
        if not ok and c.failure is not None:
            outcome = c.failure
        ctx.stat("checks")
        ctx.stat("checks_passed", int(ok))
    s.encounter = None
    fac = enc.faction
    if fac is None and not enc.delve:
        if s.transit is not None:
            fac = nearest_faction(cc, s.transit.position(), s.day)
        elif s.free_flight is not None:
            fac = nearest_faction(cc, s.free_flight.pos, s.day)
    apply_outcome(ctx, outcome, fac, cause, source=enc.card, enc=enc)
    if not s.outcome and s.mission is None and s.encounter is None and s.battle is None and s.transit is not None:
        fly(ctx)


def apply_outcome(ctx: Ctx, o: Outcome, fac: str | None, cause: int, source: str = "", enc: PendingEncounter | None = None) -> None:
    """E6: an outcome's effects, each its own event."""
    s, cc = ctx.s, ctx.cc
    cause = ctx.emit(CK.CHOICE, o.text, caused_by=cause, outcome=True) if o.text else cause
    if o.credits:
        credits(ctx, o.credits, cause, source)
    if o.fuel:
        before = s.ship.fuel
        s.ship.fuel = max(0, min(eco.fuel_max(s, cc), s.ship.fuel + o.fuel))
        ctx.emit(CK.FUEL, f"Fuel {s.ship.fuel - before:+d}.", caused_by=cause, delta=s.ship.fuel - before)
    for g, n in o.cargo.items():
        n = min(n, eco.cargo_max(s, cc) - s.cargo_used())
        if n > 0:
            s.cargo[g] = s.cargo.get(g, 0) + n
            ctx.emit(CK.CARGO, f"+{n} {cc.goods[g].name.lower()}.", caused_by=cause, good=g, delta=n)
    if o.lose_cargo:
        for g in sorted(s.cargo):
            n = math.ceil(s.cargo[g] * o.lose_cargo)
            if n:
                s.cargo[g] -= n
                ctx.emit(CK.CARGO, f"-{n} {cc.goods[g].name.lower()}.", caused_by=cause, good=g, delta=-n)
        s.cargo = {g: n for g, n in s.cargo.items() if n}
    for f, n in o.rep.items():
        rep(ctx, fac if f == "@faction" else f, n, cause)
    for i in range(o.wound):
        wound(ctx, cause, i)
        if s.outcome:
            return
    if o.hull:
        before = s.ship.hull
        s.ship.hull = min(eco.hull_max(s, cc), s.ship.hull + o.hull)
        ev = ctx.emit(CK.HULL, f"Hull {s.ship.hull - before:+d}.", caused_by=cause, delta=s.ship.hull - before)
        if s.ship.hull <= 0:
            s.ship.hull = 0
            over(ctx, "campaign_loss", "the ship broke apart", ev)
            return
    if o.days:
        ev = ctx.emit(CK.DELAYED, f"{o.days} days lost.", caused_by=cause, days=o.days)
        for _ in range(o.days):
            tick(ctx, ev)
            if s.outcome:
                return
    if o.lead:
        discover_lead(ctx, cause)
    if o.bionic:
        grant_bionic(ctx, o.bionic, cause)
    if o.board:
        env: dict[str, Any] = {}
        if o.board_frames:
            env["frames"] = True
        if o.board_defend:
            env["defend"] = True  # O8: the crew hold their own helm against the boarders
        if enc is not None and enc.body is not None and enc.body in cc.bodies:
            env = {**cc.bodies[enc.body].tactical_env, **env}
        s.mission = Mission(
            o.board,
            o.board_guards,
            mission_seed(s, "board", s.legs, s.next_event_id),
            None,
            None,
            o.reward.model_dump() if o.reward else None,
            cc.delves[source].title
            if source in cc.delves
            else cc.encounters[source].title
            if source in cc.encounters
            else cc.ships[source].name
            if source in cc.ships
            else "Boarding",
            [m.start() for m in s.crew if m.status != "dead"],
            env=env,
        )
        ctx.stat("boardings")
        ctx.emit(
            CK.LAUNCHED,
            "Repel boarders." if o.board_defend else "Boarding action.",
            caused_by=cause,
            map=o.board,
            guards=o.board_guards,
            defend=o.board_defend,
        )
    elif o.battle:
        start_battle(ctx, o.battle, fac, enc, cause)
    elif o.next_delve and o.next_delve in cc.delves:
        card = cc.delves[o.next_delve]
        s.encounter = PendingEncounter(
            card=o.next_delve,
            region="open",
            faction=None,
            leg=enc.leg if enc else s.legs,
            segment=enc.segment if enc else 0,
            delve=True,
            body=enc.body if enc else None,
            slot=enc.slot if enc else None,
            stage=(enc.stage + 1) if enc else 1,
        )
        ctx.emit(CK.ENCOUNTER, card.text, caused_by=cause, card=o.next_delve, title=card.title, delve=True)
