"""Campaign flight, daily ticking and in-flight encounters (rules T2 to T5, E1 to E7)."""

from __future__ import annotations

import math
from typing import Any

from . import economy as eco
from .actions import Choose, Travel
from .chrome import collect_loans
from .config import CampaignConfig, Outcome
from .context import Ctx, credits, mission_seed, over, rep, wound
from .contracts import refresh_offers
from .events import CK
from .orbits import intercept, nearest_faction, region_of, station_position
from .rng import pick, roll
from .state import CampaignState, Mission, PendingEncounter, Transit


def plot(s: CampaignState, dest: str, throttle: str, cc: CampaignConfig) -> dict[str, Any]:
    """T2 to T4, E2: the course to a station: days, fuel, AU and the regions crossed,
    with the expected number of encounters from the public danger numbers."""
    start = station_position(cc, s.station, s.day) if s.station else s.transit.position()
    days, target, au = intercept(cc, start, dest, s.day, eco.speed(s, cc, throttle))
    seg = cc.rules.segment_days
    segments = []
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
        "fuel": eco.leg_fuel(cc, throttle, au),
        "from": list(start),
        "to": list(target),
        "segments": segments,
        "expected_encounters": round(sum(x["danger"] for x in segments), 2),
    }


def encounter_text(text: str, faction: str | None, cc: CampaignConfig) -> str:
    name = cc.factions[faction].name if faction else "local"
    return text.replace("{faction}", name)


def choice_blocked(s: CampaignState, c, cc: CampaignConfig) -> str | None:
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


def choice_chance(s: CampaignState, c, cc: CampaignConfig) -> float | None:
    """E4: chance a checked choice succeeds."""
    if c.check is None:
        return None
    k = c.check
    p = k.chance + (k.role_bonus if k.role and s.has_fit(k.role) else 0.0) + (eco.evade(s, cc) if k.evade else 0.0)
    return min(1.0, max(0.0, p))


def check_choose(s: CampaignState, a: Choose, cc: CampaignConfig) -> list[str]:
    if s.encounter is None:
        return ["no encounter"]
    card = cc.encounters[s.encounter.card]
    if not 0 <= a.choice < len(card.choices):
        return ["no such choice"]
    why = choice_blocked(s, card.choices[a.choice], cc)
    return [why] if why else []


def depart(ctx: Ctx, a: Travel) -> None:
    s, cc = ctx.s, ctx.cc
    p = plot(s, a.dest, a.throttle, cc)
    s.ship.fuel -= p["fuel"]
    s.legs += 1
    origin = s.station
    s.transit = Transit(a.dest, a.throttle, tuple(p["from"]), tuple(p["to"]), s.day, p["days"], s.legs, 0, origin)
    s.station = None
    ctx.stat("legs")
    ctx.stat("fuel_burned", p["fuel"])
    ctx.emit(
        CK.DEPARTED,
        f"Left {cc.stations[origin].name} for {cc.stations[a.dest].name}: {p['days']} days, {p['fuel']} fuel.",
        origin=origin,
        dest=a.dest,
        throttle=a.throttle,
        days=p["days"],
        fuel=p["fuel"],
    )
    fly(ctx)


def fly(ctx: Ctx) -> None:
    """T5, E1: fly day by day until arrival, an encounter or a mission."""
    s, cc = ctx.s, ctx.cc
    while s.transit is not None and s.encounter is None and s.mission is None and not s.outcome:
        t = s.transit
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
    dest = s.transit.dest
    s.transit = None
    s.station = dest
    ev = ctx.emit(CK.ARRIVED, f"Docked at {cc.stations[dest].name}.", station=dest)
    if eco.docking_refused(s, cc, dest):
        ctx.emit(CK.DOCK_REFUSED, f"{cc.stations[dest].name} will not trade with you.", caused_by=ev, station=dest)
    refresh_offers(ctx, dest)


def tick(ctx: Ctx, cause: int | None = None) -> None:
    """One day passes: T5 (the day), C5 (healing), M7 and M8 (wages and debt),
    U7 to U9 (loan instalments), J6 (expiry) and Q4 (the time limit)."""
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
            over(ctx, "campaign_loss", "bankrupt: the creditors took the ship", ev)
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


def roll_encounter(ctx: Ctx, segment: int) -> None:
    """E1 to E3: one roll per segment against the danger of the region."""
    s, cc = ctx.s, ctx.cc
    t = s.transit
    p = t.position()
    region, fac = region_of(cc, p, s.day)
    if roll(s.seed, "encounter", t.leg, segment) >= cc.rules.danger[region]:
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
    cid = pick(s.seed, cards, weights, "card", t.leg, segment)
    s.encounter = PendingEncounter(cid, region, fac, t.leg, segment)
    card = cc.encounters[cid]
    ctx.stat("encounters")
    ctx.stat(f"encounter:{cid}")
    ctx.emit(CK.ENCOUNTER, encounter_text(card.text, fac, cc), card=cid, title=card.title, region=region, faction=fac)


def choose(ctx: Ctx, a: Choose) -> None:
    """E4 to E7: the choice's check, then its outcome."""
    s, cc = ctx.s, ctx.cc
    enc = s.encounter
    card = cc.encounters[enc.card]
    c = card.choices[a.choice]
    cause = ctx.emit(CK.CHOICE, c.label, card=enc.card, choice=a.choice)
    outcome = c.success
    chance = choice_chance(s, c, cc)
    if chance is not None:
        ok = roll(s.seed, "check", enc.leg, enc.segment, a.choice) < chance
        cause = ctx.emit(CK.CHECK, "Success." if ok else "Failure.", caused_by=cause, chance=round(chance, 3), success=ok)
        if not ok and c.failure is not None:
            outcome = c.failure
        ctx.stat("checks")
        ctx.stat("checks_passed", int(ok))
    s.encounter = None
    fac = enc.faction
    if fac is None and s.transit is not None:
        fac = nearest_faction(cc, s.transit.position(), s.day)
    apply_outcome(ctx, outcome, fac, cause, source=enc.card)
    if not s.outcome and s.mission is None:
        fly(ctx)


def apply_outcome(ctx: Ctx, o: Outcome, fac: str | None, cause: int, source: str = "") -> None:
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
    if o.board:
        s.mission = Mission(
            o.board,
            o.board_guards,
            mission_seed(s, "board", s.legs, s.next_event_id),
            None,
            None,
            o.reward.model_dump() if o.reward else None,
            cc.encounters[source].title if source in cc.encounters else "Boarding",
            [m.start() for m in s.crew if m.status != "dead"],
        )
        ctx.stat("boardings")
        ctx.emit(CK.LAUNCHED, "Boarding action.", caused_by=cause, map=o.board, guards=o.board_guards)
