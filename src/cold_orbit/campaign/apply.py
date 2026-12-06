"""The campaign rules (docs/campaign-rules.md) as one pure function.

`apply(state, action, cc)` validates the action, clones the state, applies it and
returns the new state and the events it caused. The input is never modified. Travel
runs day by day until the ship arrives, an encounter needs a choice, or a boarding
mission needs playing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from ..config import ITEMS
from ..engine.state import CrewStart
from . import economy as eco
from .actions import (
    Action,
    Buy,
    Choose,
    Debrief,
    Heal,
    Hire,
    Launch,
    Outfit,
    Refuel,
    Repair,
    Sell,
    Take,
    Travel,
    Upgrade,
    Wait,
)
from .config import KITS, THROTTLES, CampaignConfig, Outcome
from .events import CK, CampaignEvent
from .orbits import dist, intercept, nearest_faction, position, region_of, station_position
from .rng import pick, roll
from .state import CampaignState, Contract, CrewMember, Mission, PendingEncounter, Ship, Transit

MAX_WAIT = 60


class CampaignError(ValueError):
    """An action the rules do not allow in this state."""


@dataclass
class Ctx:
    s: CampaignState
    cc: CampaignConfig
    events: list[CampaignEvent] = field(default_factory=list)

    def emit(self, kind: CK, text: str = "", caused_by: tuple[int, ...] | int | None = None, **data: Any) -> int:
        s = self.s
        cb = () if caused_by is None else (caused_by,) if isinstance(caused_by, int) else tuple(caused_by)
        ev = CampaignEvent(s.next_event_id, s.day, kind, text, data, cb)
        s.next_event_id += 1
        self.events.append(ev)
        return ev.id

    def stat(self, key: str, n: int = 1) -> None:
        self.s.stats[key] = self.s.stats.get(key, 0) + n


# ----- starting a campaign ----------------------------------------------------------
NAME_MAX = 24  # characters in a crew or ship name the player chooses


def _clean_name(text: Any, default: str) -> str:
    """A chosen name with spaces tidied and trimmed, or the default when blank."""
    name = " ".join(str(text or "").split())[:NAME_MAX].strip()
    return name or default


def _clean_look(look: Any) -> dict[str, int]:
    if not isinstance(look, dict):
        return {}
    return {str(k)[:16]: int(v) for k, v in list(look.items())[:16] if isinstance(v, int) and not isinstance(v, bool)}


def new_campaign(
    cc: CampaignConfig, seed: int = 0, identity: dict[str, Any] | None = None
) -> tuple[CampaignState, list[CampaignEvent]]:
    """C1, M1: the founding crew with their role kit, at the start station.

    `identity` is what the player chose on the crew manifest: `{"ship": name, "crew":
    {role: {"name", "look", "bio"}}}`. It is presentation only and changes no rule;
    anything missing or blank keeps the default."""
    r = cc.rules
    identity = identity or {}
    chosen = identity.get("crew") or {}
    crew, used = [], []
    for m in cc.start_crew:
        pick = chosen.get(m.role) or {}
        name = _clean_name(pick.get("name"), r.crew_names[m.role][0])
        if name in used:
            name = r.crew_names[m.role][0] if r.crew_names[m.role][0] not in used else f"{name} {len(used) + 1}"
        used.append(name)
        crew.append(
            CrewMember(
                m.id, m.role, name, "ok", None, m.item, m.grenades, m.slow_grenades, m.decoys, m.charges,
                look=_clean_look(pick.get("look")),
                bio=" ".join(str(pick.get("bio") or "").split())[:120],
            )
        )
    s = CampaignState(
        seed=seed,
        day=r.start_day,
        station=r.start_station,
        ship=Ship(_clean_name(identity.get("ship"), r.ship_name), r.hull_max, min(r.start_fuel, r.fuel_max)),
        crew=crew,
        credits=r.start_credits,
        rep={f: fc.start_rep for f, fc in cc.factions.items()},
        cargo={},
        next_wage_day=r.start_day + r.wage_days,
        names_used=used,
    )
    ctx = Ctx(s, cc)
    ctx.emit(CK.STARTED, cc.arc_intro.replace("{ship}", s.ship.name), station=s.station)
    _refresh_offers(ctx, s.station)
    return s, ctx.events


# ----- validation ---------------------------------------------------------------------
def validate(s: CampaignState, a: Action, cc: CampaignConfig) -> list[str]:
    """Why the action is not allowed, or [] if it is."""
    if s.outcome:
        return ["the campaign is over"]
    if s.mission is not None and not isinstance(a, Debrief):
        return ["a mission is waiting: play it, then debrief"]
    if s.encounter is not None and not isinstance(a, Choose):
        return ["an encounter needs a choice"]
    if isinstance(a, Choose):
        return _check_choose(s, a, cc)
    if isinstance(a, Debrief):
        return [] if s.mission is not None else ["no mission to debrief"]
    if s.station is None:
        return ["the ship is in flight"]
    st = cc.stations[s.station]
    refused = eco.docking_refused(s, cc, s.station)

    def need(service: str) -> list[str]:
        if service not in st.services:
            return [f"{st.name} has no {service}"]
        if refused:
            return [f"{st.name} refuses to deal with you"]
        return []

    if isinstance(a, Travel):
        if a.dest not in cc.stations:
            return [f"unknown destination {a.dest!r}"]
        if a.dest == s.station:
            return ["already docked there"]
        if a.throttle not in THROTTLES:
            return [f"unknown throttle {a.throttle!r}"]
        if eco.docking_refused(s, cc, a.dest):
            return [f"{cc.stations[a.dest].name} would refuse to let you dock"]
        p = plot(s, a.dest, a.throttle, cc)
        if p["fuel"] > s.ship.fuel:
            return [f"needs {p['fuel']} fuel, the tanks hold {s.ship.fuel}"]
        return []
    if isinstance(a, Buy):
        errs = need("market")
        if errs:
            return errs
        if a.good not in st.goods:
            return [f"{st.name} does not trade {a.good}"]
        if a.qty <= 0:
            return ["buy at least one"]
        if s.cargo_used() + a.qty > eco.cargo_max(s, cc):
            return ["not enough cargo space"]
        if eco.buy_price(s, cc, s.station, a.good) * a.qty > s.credits:
            return ["not enough credits"]
        return []
    if isinstance(a, Sell):
        errs = need("market")
        if errs:
            return errs
        if a.good not in st.goods:
            return [f"{st.name} does not trade {a.good}"]
        if a.qty <= 0 or s.cargo.get(a.good, 0) < a.qty:
            return ["not that much in the hold"]
        return []
    if isinstance(a, Refuel):
        errs = need("fuel")
        if errs:
            return errs
        n = _refuel_amount(s, a, cc)
        if n <= 0:
            return ["the tanks are full" if s.ship.fuel >= eco.fuel_max(s, cc) else "not enough credits"]
        if eco.fuel_cost(s, cc, s.station, n) > s.credits:
            return ["not enough credits"]
        return []
    if isinstance(a, Repair):
        errs = need("repair")
        if errs:
            return errs
        n = _repair_amount(s, a, cc)
        if n <= 0:
            return ["the hull is whole" if s.ship.hull >= eco.hull_max(s, cc) else "not enough credits"]
        if eco.repair_cost(s, cc, s.station, n) > s.credits:
            return ["not enough credits"]
        return []
    if isinstance(a, Heal):
        errs = need("medbay")
        if errs:
            return errs
        m = _member(s, a.crew)
        if m is None or m.status != "wounded":
            return ["no wounded crew member by that id"]
        if eco.scaled(s, cc, s.station, cc.rules.medbay_price) > s.credits:
            return ["not enough credits"]
        return []
    if isinstance(a, Hire):
        errs = need("hire")
        if errs:
            return errs
        m = _member(s, a.crew)
        if m is None or m.status != "dead":
            return ["that post is not empty"]
        if eco.scaled(s, cc, s.station, cc.rules.hire_price) > s.credits:
            return ["not enough credits"]
        return []
    if isinstance(a, Outfit):
        errs = need("outfitter")
        if errs:
            return errs
        m = _member(s, a.crew)
        if m is None or m.status == "dead":
            return ["no such crew member"]
        price = _outfit_price(s, a, cc)
        if a.kit.startswith("item:"):
            if a.kit[5:] not in ITEMS:
                return [f"unknown escape item {a.kit[5:]!r}"]
            if m.item is not None:
                return [f"{m.name} already carries an escape item"]
        elif a.kit in KITS:
            kit = cc.rules.kits[a.kit]
            if kit.ability not in cc.roles.get(m.role, ()):
                return [f"a {m.role} cannot use {a.kit.replace('_', ' ')}"]
            if a.qty <= 0 or getattr(m, a.kit) + a.qty > kit.max:
                return [f"carries at most {kit.max}"]
        else:
            return [f"unknown kit {a.kit!r}"]
        if price > s.credits:
            return ["not enough credits"]
        return []
    if isinstance(a, Upgrade):
        errs = need("shipyard")
        if errs:
            return errs
        if a.upgrade not in st.upgrades:
            return [f"{st.name} does not fit that"]
        if a.upgrade in s.ship.upgrades:
            return ["already fitted"]
        if cc.rules.upgrades[a.upgrade].cost > s.credits:
            return ["not enough credits"]
        return []
    if isinstance(a, Take):
        if refused:
            return [f"{st.name} refuses to deal with you"]
        if not any(c.id == a.contract for c in s.offers.get(s.station, [])):
            return ["no such offer here"]
        if len(s.jobs) >= cc.rules.max_jobs:
            return [f"you already hold {cc.rules.max_jobs} contracts"]
        return []
    if isinstance(a, Launch):
        job = next((c for c in s.jobs if c.id == a.contract), None)
        if job is None:
            return ["no such contract"]
        if job.site != s.station:
            return [f"the job is at {cc.stations[job.site].name}"]
        if a.crew is not None:
            if not a.crew:
                return ["send at least one crew member"]
            for cid in a.crew:
                m = _member(s, cid)
                if m is None or m.status == "dead":
                    return [f"no living crew member {cid!r}"]
            if len(set(a.crew)) != len(a.crew):
                return ["a crew member is listed twice"]
        if not s.living():
            return ["no crew left"]
        return []
    if isinstance(a, Wait):
        if not 1 <= a.days <= MAX_WAIT:
            return [f"wait 1 to {MAX_WAIT} days"]
        return []
    return [f"unknown action {a!r}"]


def _check_choose(s: CampaignState, a: Choose, cc: CampaignConfig) -> list[str]:
    if s.encounter is None:
        return ["no encounter"]
    card = cc.encounters[s.encounter.card]
    if not 0 <= a.choice < len(card.choices):
        return ["no such choice"]
    why = choice_blocked(s, card.choices[a.choice], cc)
    return [why] if why else []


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


# ----- the one entry point ------------------------------------------------------------
def apply(state: CampaignState, a: Action, cc: CampaignConfig) -> tuple[CampaignState, list[CampaignEvent]]:
    errs = validate(state, a, cc)
    if errs:
        raise CampaignError("; ".join(errs))
    ctx = Ctx(state.clone(), cc)
    s = ctx.s
    if isinstance(a, Travel):
        _depart(ctx, a)
    elif isinstance(a, Choose):
        _choose(ctx, a)
    elif isinstance(a, Debrief):
        _debrief(ctx, a)
    elif isinstance(a, Wait):
        cause = ctx.emit(CK.WAITED, f"Waited {a.days} days at {cc.stations[s.station].name}.", days=a.days)
        for _ in range(a.days):
            _tick(ctx, cause)
            if s.outcome:
                break
        if not s.outcome and s.station:
            _refresh_offers(ctx, s.station)
    else:
        _docked(ctx, a)
    if not s.outcome and s.station is not None and s.mission is None:
        _check_stranded(ctx)
    return s, ctx.events


# ----- travel -------------------------------------------------------------------------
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


def _depart(ctx: Ctx, a: Travel) -> None:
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
    _fly(ctx)


def _fly(ctx: Ctx) -> None:
    """T5, E1: fly day by day until arrival, an encounter or a mission."""
    s, cc = ctx.s, ctx.cc
    while s.transit is not None and s.encounter is None and s.mission is None and not s.outcome:
        t = s.transit
        t.progress += 1
        _tick(ctx)
        if s.outcome:
            return
        if t.progress >= t.days:
            _arrive(ctx)
            return
        if t.progress % cc.rules.segment_days == 0:
            _roll_encounter(ctx, t.progress // cc.rules.segment_days)


def _arrive(ctx: Ctx) -> None:
    s, cc = ctx.s, ctx.cc
    dest = s.transit.dest
    s.transit = None
    s.station = dest
    ev = ctx.emit(CK.ARRIVED, f"Docked at {cc.stations[dest].name}.", station=dest)
    if eco.docking_refused(s, cc, dest):
        ctx.emit(CK.DOCK_REFUSED, f"{cc.stations[dest].name} will not trade with you.", caused_by=ev, station=dest)
    _refresh_offers(ctx, dest)


def _tick(ctx: Ctx, cause: int | None = None) -> None:
    """One day passes: T5 (the day), C5 (healing), M7 and M8 (wages and debt),
    J6 (expiry) and Q4 (the time limit)."""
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
            _over(ctx, "campaign_loss", "bankrupt: the creditors took the ship", ev)
            return
    for job in list(s.jobs):
        if job.arc_stage is None and s.day > job.deadline:
            s.jobs.remove(job)
            ev = ctx.emit(CK.EXPIRED, f"Contract expired: {job.title}.", caused_by=cause, contract=job.id)
            _rep(ctx, job.client, -r.contract_fail_rep, ev)
    if s.day >= r.start_day + r.max_days:
        _over(ctx, "campaign_loss", "out of time", cause)


def _roll_encounter(ctx: Ctx, segment: int) -> None:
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
            rep = s.rep.get(fac, 0)
            if card.rep_min is not None and rep < card.rep_min:
                continue
            if card.rep_max is not None and rep >= card.rep_max:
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


def encounter_text(text: str, faction: str | None, cc: CampaignConfig) -> str:
    name = cc.factions[faction].name if faction else "local"
    return text.replace("{faction}", name)


def _choose(ctx: Ctx, a: Choose) -> None:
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
    _outcome(ctx, outcome, fac, cause, source=enc.card)
    if not s.outcome and s.mission is None:
        _fly(ctx)


def _outcome(ctx: Ctx, o: Outcome, fac: str | None, cause: int, source: str = "") -> None:
    """E6: an outcome's effects, each its own event."""
    s, cc = ctx.s, ctx.cc
    cause = ctx.emit(CK.CHOICE, o.text, caused_by=cause, outcome=True) if o.text else cause
    if o.credits:
        _credits(ctx, o.credits, cause, source)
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
        _rep(ctx, fac if f == "@faction" else f, n, cause)
    for i in range(o.wound):
        _wound(ctx, cause, i)
        if s.outcome:
            return
    if o.hull:
        before = s.ship.hull
        s.ship.hull = min(eco.hull_max(s, cc), s.ship.hull + o.hull)
        ev = ctx.emit(CK.HULL, f"Hull {s.ship.hull - before:+d}.", caused_by=cause, delta=s.ship.hull - before)
        if s.ship.hull <= 0:
            s.ship.hull = 0
            _over(ctx, "campaign_loss", "the ship broke apart", ev)
            return
    if o.days:
        ev = ctx.emit(CK.DELAYED, f"{o.days} days lost.", caused_by=cause, days=o.days)
        for _ in range(o.days):
            _tick(ctx, ev)
            if s.outcome:
                return
    if o.board:
        s.mission = Mission(
            o.board,
            o.board_guards,
            _mission_seed(s, "board", s.legs, s.next_event_id),
            None,
            None,
            o.reward.model_dump() if o.reward else None,
            cc.encounters[source].title if source in cc.encounters else "Boarding",
            [m.start() for m in s.crew if m.status != "dead"],
        )
        ctx.stat("boardings")
        ctx.emit(CK.LAUNCHED, "Boarding action.", caused_by=cause, map=o.board, guards=o.board_guards)


def _credits(ctx: Ctx, n: int, cause: int | None, source: str = "") -> None:
    ctx.s.credits += n
    if n > 0 and source:
        ctx.stat(f"income:{source}", n)
    ctx.emit(CK.CREDITS, f"{n:+d} cr.", caused_by=cause, delta=n)


def _rep(ctx: Ctx, faction: str | None, n: int, cause: int | None) -> None:
    s, r = ctx.s, ctx.cc.rules
    if faction is None or n == 0:
        return
    before = s.rep.get(faction, 0)
    s.rep[faction] = max(r.rep_min, min(r.rep_max, before + n))
    d = s.rep[faction] - before
    if d:
        ctx.emit(CK.REP, f"{ctx.cc.factions[faction].short} {d:+d}.", caused_by=cause, faction=faction, delta=d)


def _wound(ctx: Ctx, cause: int, i: int) -> None:
    """E6, C2: a fit crew member is wounded; with none fit, a wounded one dies."""
    s, r = ctx.s, ctx.cc.rules
    fit = [m for m in s.crew if m.status == "ok"]
    pool = fit or [m for m in s.crew if m.status == "wounded"]
    if not pool:
        return
    m = pick(s.seed, pool, None, "wound", s.legs, s.next_event_id, i)
    if m.status == "ok":
        m.status, m.heal_day = "wounded", s.day + r.heal_days
        ctx.stat("wounds")
        ctx.emit(CK.WOUNDED, f"{m.name} is wounded.", caused_by=cause, crew=m.id)
    else:
        m.status, m.heal_day = "dead", None
        ctx.stat("deaths")
        ev = ctx.emit(CK.KILLED, f"{m.name} is dead.", caused_by=cause, crew=m.id)
        if not s.living():
            _over(ctx, "campaign_loss", "the whole crew is dead", ev)


def _mission_seed(s: CampaignState, *keys: object) -> int:
    return int(roll(s.seed, "mission", *keys) * 2**31)


def _over(ctx: Ctx, outcome: str, reason: str, cause: int | None) -> None:
    s = ctx.s
    s.outcome, s.outcome_reason = outcome, reason
    s.encounter = None
    ctx.emit(CK.OVER, reason, caused_by=cause, outcome=outcome)


# ----- docked -------------------------------------------------------------------------
def _refuel_amount(s: CampaignState, a: Refuel, cc: CampaignConfig) -> int:
    room = eco.fuel_max(s, cc) - s.ship.fuel
    if a.amount is not None:
        return min(a.amount, room)
    price = eco.fuel_price(s, cc, s.station)
    n = room if price <= 0 else min(room, int(max(0, s.credits) / price))
    while n > 0 and eco.fuel_cost(s, cc, s.station, n) > s.credits:
        n -= 1
    return n


def _repair_amount(s: CampaignState, a: Repair, cc: CampaignConfig) -> int:
    room = eco.hull_max(s, cc) - s.ship.hull
    if a.amount is not None:
        return min(a.amount, room)
    n = room
    while n > 0 and eco.repair_cost(s, cc, s.station, n) > s.credits:
        n -= 1
    return n


def _outfit_price(s: CampaignState, a: Outfit, cc: CampaignConfig) -> int:
    if a.kit.startswith("item:"):
        return eco.scaled(s, cc, s.station, cc.rules.item_price)
    if a.kit in KITS:
        return eco.scaled(s, cc, s.station, cc.rules.kits[a.kit].price * max(0, a.qty))
    return 0


def _member(s: CampaignState, cid: str) -> CrewMember | None:
    return next((m for m in s.crew if m.id == cid), None)


def _docked(ctx: Ctx, a: Action) -> None:
    s, cc = ctx.s, ctx.cc
    here = s.station
    if isinstance(a, Buy | Sell):
        unit = eco.buy_price(s, cc, here, a.good) if isinstance(a, Buy) else eco.sell_price(s, cc, here, a.good)
        sign = 1 if isinstance(a, Buy) else -1
        s.cargo[a.good] = s.cargo.get(a.good, 0) + sign * a.qty
        s.cargo = {g: n for g, n in s.cargo.items() if n}
        s.credits -= sign * unit * a.qty
        if sign < 0:
            ctx.stat("income:trade", unit * a.qty)
        else:
            ctx.stat("spent:trade", unit * a.qty)
        verb = "Bought" if sign > 0 else "Sold"
        ctx.emit(CK.TRADED, f"{verb} {a.qty} {cc.goods[a.good].name.lower()} at {unit} cr.", good=a.good, qty=sign * a.qty, price=unit)
    elif isinstance(a, Refuel):
        n = _refuel_amount(s, a, cc)
        cost = eco.fuel_cost(s, cc, here, n)
        s.ship.fuel += n
        s.credits -= cost
        ctx.stat("spent:fuel", cost)
        ctx.emit(CK.REFUELLED, f"Took on {n} fuel for {cost} cr.", amount=n, cost=cost)
    elif isinstance(a, Repair):
        n = _repair_amount(s, a, cc)
        cost = eco.repair_cost(s, cc, here, n)
        s.ship.hull += n
        s.credits -= cost
        ctx.stat("spent:repair", cost)
        ctx.emit(CK.REPAIRED, f"Repaired {n} hull for {cost} cr.", amount=n, cost=cost)
    elif isinstance(a, Heal):
        m = s.member(a.crew)
        cost = eco.scaled(s, cc, here, cc.rules.medbay_price)
        m.status, m.heal_day = "ok", None
        s.credits -= cost
        ctx.stat("spent:medbay", cost)
        ctx.emit(CK.HEALED, f"{m.name} treated in the medbay for {cost} cr.", crew=m.id, cost=cost)
    elif isinstance(a, Hire):
        m = s.member(a.crew)
        cost = eco.scaled(s, cc, here, cc.rules.hire_price)
        names = [n for n in cc.rules.crew_names[m.role] if n not in s.names_used]
        name = names[0] if names else f"{m.role.title()} {len(s.names_used) + 1}"
        s.names_used.append(name)
        old = m.name
        m.name, m.status, m.heal_day, m.item, m.missions = name, "ok", None, None, 0
        m.look, m.bio = {}, ""
        m.grenades = m.slow_grenades = m.decoys = m.charges = 0
        s.credits -= cost
        ctx.stat("spent:hire", cost)
        ctx.emit(CK.HIRED, f"{name} signs on as {m.role}, in {old}'s place, for {cost} cr.", crew=m.id, name=name, cost=cost)
    elif isinstance(a, Outfit):
        m = s.member(a.crew)
        cost = _outfit_price(s, a, cc)
        if a.kit.startswith("item:"):
            m.item = a.kit[5:]
            what = a.kit[5:].replace("_", " ")
        else:
            setattr(m, a.kit, getattr(m, a.kit) + a.qty)
            what = f"{a.qty} {a.kit.replace('_', ' ')}"
        s.credits -= cost
        ctx.stat("spent:kit", cost)
        ctx.emit(CK.OUTFITTED, f"{m.name} takes {what} for {cost} cr.", crew=m.id, kit=a.kit, qty=a.qty, cost=cost)
    elif isinstance(a, Upgrade):
        u = cc.rules.upgrades[a.upgrade]
        s.ship.upgrades.append(a.upgrade)
        s.ship.hull += u.hull_max
        s.credits -= u.cost
        ctx.stat("spent:upgrade", u.cost)
        ctx.emit(CK.UPGRADED, f"Fitted {u.name} for {u.cost} cr.", upgrade=a.upgrade, cost=u.cost)
    elif isinstance(a, Take):
        offers = s.offers[here]
        c = next(c for c in offers if c.id == a.contract)
        offers.remove(c)
        s.jobs.append(c)
        ctx.emit(CK.TAKEN, f"Took the contract: {c.title}.", contract=c.id)
    elif isinstance(a, Launch):
        job = next(c for c in s.jobs if c.id == a.contract)
        s.mission = Mission(
            job.map,
            job.guards,
            _mission_seed(s, "job", job.id),
            here,
            job.id,
            None,
            job.title,
            [m.start() for m in s.crew if m.status != "dead" and (a.crew is None or m.id in a.crew)],
        )
        ctx.emit(CK.LAUNCHED, f"Mission: {job.title}.", contract=job.id, map=job.map, guards=job.guards)


def _debrief(ctx: Ctx, a: Debrief) -> None:
    """C4, J5, J6, E7, Q2: a mission's result comes back to the roster and the books."""
    s, r = ctx.s, ctx.cc.rules
    mis = s.mission
    res = a.result
    win = res.get("outcome") == "crew_win"
    back = {c["id"]: c for c in res.get("crew", [])}
    cause = ctx.emit(CK.MISSION_ENDED, res.get("reason") or ("Mission complete." if win else "Mission failed."), win=win, map=mis.map)
    sent = {c.id for c in mis.crew}
    survivors = not res.get("withdrawn") and any(c.get("status") in ("ok", "wounded") for c in back.values() if c.get("id") in sent)
    for m in s.crew:
        if m.id not in sent:
            continue
        c = back.get(m.id)
        if c is None:
            continue
        m.missions += 1
        before = m.status
        status = c.get("status", "ok")
        if before == "dead" or status not in ("ok", "wounded", "dead"):
            status = "dead" if before == "dead" else before
        if status == "dead" and before != "dead" and survivors and roll(s.seed, "recover", mis.seed, m.id) < r.recover_chance:
            # C7: if anyone sent comes back, they carry their fallen out; some live.
            status = "wounded"
            ctx.stat("recovered")
            ctx.emit(CK.WOUNDED, f"{m.name} was carried out alive, badly hurt.", caused_by=cause, crew=m.id, recovered=True)
            m.status, m.heal_day = "wounded", s.day + r.heal_days * 2
            m.item = c.get("item")
            for k in KITS:
                if c.get(k) is not None:
                    setattr(m, k, max(0, min(getattr(m, k), int(c[k]))))
            continue
        if status == "dead" and before != "dead":
            m.status, m.heal_day = "dead", None
            ctx.stat("deaths")
            ctx.emit(CK.KILLED, f"{m.name} did not come back.", caused_by=cause, crew=m.id)
        elif status == "wounded" and before != "wounded":
            m.status, m.heal_day = "wounded", s.day + r.heal_days
            ctx.stat("wounds")
            ctx.emit(CK.WOUNDED, f"{m.name} came back wounded.", caused_by=cause, crew=m.id)
        elif status == "wounded" and m.heal_day is None:
            m.heal_day = s.day + r.heal_days
        elif status == "ok" and before == "wounded":
            m.status, m.heal_day = "ok", None  # medical foam in the field
        m.item = c.get("item")
        for k in KITS:
            if c.get(k) is not None:
                setattr(m, k, max(0, min(getattr(m, k), int(c[k]))))
    s.mission = None
    ctx.stat("missions")
    ctx.stat("missions_won", int(win))
    if not s.living():
        _over(ctx, "campaign_loss", "the whole crew is dead", cause)
        return
    if mis.contract is not None:
        job = next((c for c in s.jobs if c.id == mis.contract), None)
        if job is not None:
            s.jobs.remove(job)
            if win:
                _credits(ctx, job.pay, cause, "arc" if job.arc_stage is not None else "contract")
                ctx.emit(CK.PAID, f"Paid {job.pay} cr for {job.title}.", caused_by=cause, contract=job.id)
                _rep(ctx, job.client, r.contract_rep_gain, cause)
                _rep(ctx, job.target, -r.contract_rep_loss, cause)
                if job.arc_stage is not None and job.arc_stage == s.arc_stage:
                    _advance_arc(ctx, cause)
            else:
                ev = ctx.emit(CK.FAILED, f"Contract failed: {job.title}.", caused_by=cause, contract=job.id)
                _rep(ctx, job.client, -r.contract_fail_rep, ev)
                if job.arc_stage is not None:
                    _refresh_offers(ctx, s.station, force_arc=True)
    elif win and mis.reward:
        _outcome(ctx, Outcome.model_validate(mis.reward), None, cause, source="boarding")
    if s.outcome:
        return
    if s.transit is not None:
        _fly(ctx)
    elif s.station is not None:
        _refresh_offers(ctx, s.station, force_arc=True)


def _advance_arc(ctx: Ctx, cause: int) -> None:
    s, cc = ctx.s, ctx.cc
    stage = cc.arc[s.arc_stage]
    s.arc_stage += 1
    ev = ctx.emit(CK.ARC, stage.done, caused_by=cause, stage=s.arc_stage)
    if s.arc_stage >= len(cc.arc):
        _over(ctx, "campaign_win", (cc.arc_win or "the arc is complete").replace("{ship}", s.ship.name), ev)


# ----- contracts ----------------------------------------------------------------------
def _refresh_offers(ctx: Ctx, station: str, force_arc: bool = False) -> None:
    """J1: a station's offers change every contract_period days; Q1: the current arc
    stage is offered at its station until taken."""
    s, cc, r = ctx.s, ctx.cc, ctx.cc.rules
    st = cc.stations[station]
    period = s.day // r.contract_period
    fresh = s.offers_period.get(station) != period
    if fresh:
        s.offers_period[station] = period
        taken = {c.id for c in s.jobs}
        made = []
        if "contracts" in st.services:
            sites = [sid for sid, x in cc.stations.items() if x.maps and sid != station and x.faction != st.faction]
            for i in range(r.contracts_per_station):
                if not sites:
                    break
                cid = f"{station}-{period}-{i}"
                if cid in taken:
                    continue
                c = _make_contract(s, cc, station, sites, cid, (station, period, i))
                made.append(c)
                if len(sites) > 1:
                    sites.remove(c.site)  # J1: one offer per site
        s.offers[station] = made
    offers = s.offers.setdefault(station, [])
    offers[:] = [c for c in offers if c.arc_stage is None]
    if s.arc_stage < len(cc.arc):
        a = cc.arc[s.arc_stage]
        held = any(c.arc_stage == s.arc_stage for c in s.jobs)
        if a.offer == station and not held:
            offers.insert(
                0,
                Contract(
                    f"arc-{s.arc_stage}",
                    a.title,
                    station,
                    a.site,
                    a.map,
                    a.guards,
                    a.pay,
                    r.start_day + r.max_days,
                    a.client,
                    a.target,
                    a.brief,
                    s.arc_stage,
                ),
            )
    if (fresh or force_arc) and offers:
        ctx.emit(CK.OFFERS, f"{len(offers)} contract{'s' if len(offers) != 1 else ''} on offer at {st.name}.", station=station, ids=[c.id for c in offers])


MAP_JOBS = {
    "repossession": "Seize the drill",
    "cold-storage": "Empty the cold store",
    "relay": "Cut the relay",
    "derelict": "Clear the hulk",
}


def _make_contract(s: CampaignState, cc: CampaignConfig, station: str, sites: list[str], cid: str, key: tuple) -> Contract:
    r = cc.rules
    st = cc.stations[station]
    site = pick(s.seed, sites, None, "site", *key)
    sx = cc.stations[site]
    mp = pick(s.seed, list(sx.maps), None, "map", *key)
    alert = roll(s.seed, "alert", *key) < r.alert_share
    au = dist(position(cc, st.body, s.day), position(cc, sx.body, s.day))
    pay = (r.contract_pay + au * r.contract_pay_per_au) * (r.alert_pay if alert else 1.0)
    pay = int(round(pay / 10.0)) * 10
    days = math.ceil(au / r.throttles["cruise"].speed)
    client = st.faction
    target = sx.faction
    who = cc.factions[client].short if client else "A client"
    against = f" held by the {cc.factions[target].short}" if target else ""
    guard = " Expect alert, well-drilled guards." if alert else ""
    return Contract(
        cid,
        f"{MAP_JOBS.get(mp, 'Job')} at {sx.name}",
        station,
        site,
        mp,
        "ai:alert" if alert else "ai",
        pay,
        s.day + days + r.contract_days,
        client,
        target,
        f"{who} pays {pay} cr for a job at {sx.name}{against}.{guard}",
        None,
    )


# ----- stranding ----------------------------------------------------------------------
def _check_stranded(ctx: Ctx) -> None:
    """M8: docked, unable to buy enough fuel to reach any station, and no job here."""
    s, cc = ctx.s, ctx.cc
    here = s.station
    st = cc.stations[here]
    if any(c.site == here for c in s.jobs) or any(c.site == here for c in s.offers.get(here, [])):
        return
    budget = s.credits
    if "market" in st.services and not eco.docking_refused(s, cc, here):
        budget += sum(eco.sell_price(s, cc, here, g) * n for g, n in s.cargo.items() if g in st.goods)
    fuel = s.ship.fuel
    if "fuel" in st.services and not eco.docking_refused(s, cc, here):
        price = eco.fuel_price(s, cc, here)
        fuel += int(max(0, budget) / price) if price > 0 else 10**9
    for dest in cc.stations:
        if dest == here or eco.docking_refused(s, cc, dest):
            continue
        if plot(s, dest, "cruise", cc)["fuel"] <= fuel:
            return
    _over(ctx, "campaign_loss", f"stranded at {st.name} with no fuel and no money", None)


__all__ = ["CampaignError", "CrewStart", "apply", "new_campaign", "plot", "validate"]
