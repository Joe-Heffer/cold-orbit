"""The campaign rules (docs/campaign-rules.md) as one pure function.

`apply(state, action, cc)` validates the action, clones the state, applies it and
returns the new state and the events it caused. The input is never modified. Travel
runs day by day until the ship arrives, an encounter needs a choice, or a boarding
mission needs playing.
"""

from __future__ import annotations

import math
from typing import Any

from ..config import ITEMS
from ..engine.state import CrewStart
from . import economy as eco
from .actions import (
    Action,
    Augment,
    BattleOrder,
    Buy,
    BuyLead,
    BuyProbe,
    Choose,
    Debrief,
    Dock,
    ExploreSite,
    FlyStep,
    Heal,
    Hire,
    Launch,
    Orbit,
    Outfit,
    Refuel,
    Repaint,
    Repair,
    Repay,
    Sell,
    SellCharts,
    SkimFuel,
    Survey,
    Take,
    Travel,
    Undock,
    Upgrade,
    Wait,
    Yield,
)
from .battle import check_order, end, resolve_round
from .chrome import check_augment, check_repay
from .config import KITS, THROTTLES, CampaignConfig
from .context import CampaignError, Ctx, member
from .contracts import refresh_offers
from .events import CK, CampaignEvent
from .explore import (
    body_approach,
    depart_orbit,
    explore_site,
    plot_body,
    site_state,
    skim_fuel,
    survey,
    world_sites,
)
from .state import CampaignState, CrewMember, Ship
from .station import (
    apply_debrief,
    apply_docked,
    check_stranded,
    outfit_price,
    refuel_amount,
    repair_amount,
)
from .travel import (
    check_choose,
    choice_blocked,
    choice_chance,
    choose,
    depart,
    dock,
    encounter_text,
    fly_step,
    plot,
    station_approach,
    tick,
    undock,
)
from .travel import (
    fly as _fly,
)

MAX_WAIT = 60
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

    `identity` is what the player chose on the ship screen and crew manifest: `{"ship": name,
    "ship_look": {...}, "crew": {role: {"name", "look", "bio"}}}`. It is presentation only and changes no rule;
    anything missing or blank keeps the default."""
    r = cc.rules
    identity = identity or {}
    chosen = identity.get("crew") or {}
    crew, used = [], []
    for m in cc.start_crew:
        pick_info = chosen.get(m.role) or {}
        name = _clean_name(pick_info.get("name"), r.crew_names[m.role][0])
        if name in used:
            name = r.crew_names[m.role][0] if r.crew_names[m.role][0] not in used else f"{name} {len(used) + 1}"
        used.append(name)
        crew.append(
            CrewMember(
                m.id,
                m.role,
                name,
                "ok",
                None,
                m.item,
                m.grenades,
                m.slow_grenades,
                m.decoys,
                m.charges,
                flashbangs=m.flashbangs,
                look=_clean_look(pick_info.get("look")),
                bio=" ".join(str(pick_info.get("bio") or "").split())[:120],
            )
        )
    s = CampaignState(
        seed=seed,
        day=r.start_day,
        station=r.start_station,
        ship=Ship(
            _clean_name(identity.get("ship"), r.ship_name),
            r.hull_max,
            min(r.start_fuel, r.fuel_max),
            look=_clean_look(identity.get("ship_look")),
        ),
        crew=crew,
        credits=r.start_credits,
        rep={f: fc.start_rep for f, fc in cc.factions.items()},
        cargo={},
        next_wage_day=r.start_day + r.wage_days,
        names_used=used,
    )
    ctx = Ctx(s, cc)
    ctx.emit(CK.STARTED, cc.arc_intro.replace("{ship}", s.ship.name), station=s.station)
    refresh_offers(ctx, s.station)
    return s, ctx.events


def validate(s: CampaignState, a: Action, cc: CampaignConfig) -> list[str]:
    """Why the action is not allowed, or [] if it is."""
    if s.outcome:
        return ["the campaign is over"]
    if s.mission is not None and not isinstance(a, Debrief):
        return ["a mission is waiting: play it, then debrief"]
    if s.encounter is not None and not isinstance(a, Choose):
        return ["an encounter needs a choice"]
    if s.battle is not None and not isinstance(a, (BattleOrder, Yield)):
        return ["an engagement is on: give your orders or yield"]
    if isinstance(a, BattleOrder):
        return check_order(s, cc, a.manoeuvre, a.order)
    if isinstance(a, Yield):
        return [] if s.battle is not None else ["no engagement"]
    if isinstance(a, Choose):
        return check_choose(s, a, cc)
    if isinstance(a, Debrief):
        return [] if s.mission is not None else ["no mission to debrief"]
    if isinstance(a, FlyStep):
        if s.free_flight is None:
            return ["not in manual flight"]
        if not math.isfinite(a.dt) or a.dt <= 0 or a.dt > cc.rules.fly_step_max_days:
            return [f"dt must be between 0 and {cc.rules.fly_step_max_days} days"]
        if not (math.isfinite(a.thrust_x) and math.isfinite(a.thrust_y)):
            return ["invalid thrust vector"]
        return []
    if isinstance(a, Dock):
        if s.free_flight is None:
            return ["not in manual flight"]
        if a.station not in cc.stations:
            return [f"unknown station {a.station!r}"]
        ap = station_approach(s, cc, a.station)
        if ap["refused"]:
            return [f"{ap['name']} would refuse to let you dock"]
        if not ap["in_range"]:
            return [f"too far from {ap['name']} ({ap['dist']:.2f} AU; need within {cc.rules.dock_range:.2f} AU)"]
        if ap["too_fast"]:
            return [f"moving too fast relative to {ap['name']} to dock"]
        return []
    if isinstance(a, Orbit):
        if s.station is None and s.orbit is None and s.free_flight is None:
            return ["the ship is in transit"]
        if a.body not in cc.bodies:
            return [f"unknown body {a.body!r}"]
        if not cc.bodies[a.body].surveyable:
            return [f"{cc.bodies[a.body].name} cannot be orbited for survey"]
        if s.orbit is not None and s.orbit.body == a.body:
            return ["already in orbit there"]
        if a.throttle not in THROTTLES:
            return [f"unknown throttle {a.throttle!r}"]
        if s.free_flight is not None and body_approach(s, cc, a.body)["can_orbit"]:
            return []
        p = plot_body(s, a.body, a.throttle, cc)
        if p["fuel"] > s.ship.fuel:
            return [f"needs {p['fuel']} fuel, the tanks hold {s.ship.fuel}"]
        return []
    if isinstance(a, Survey):
        if s.orbit is None:
            return ["not in local orbit"]
        if a.mode not in ("drift", "skim", "probe"):
            return [f"unknown survey mode {a.mode!r}"]
        if a.sector is not None and not (0 <= a.sector < cc.rules.sectors):
            return [f"sector must be 0 to {cc.rules.sectors - 1}"]
        if a.mode == "skim" and s.ship.fuel < cc.rules.skim_scan_fuel:
            return [f"needs {cc.rules.skim_scan_fuel} fuel to skim"]
        if a.mode == "probe" and s.probes <= 0:
            return ["no survey probes aboard"]
        return []
    if isinstance(a, SkimFuel):
        if s.orbit is None:
            return ["not in local orbit"]
        b = cc.bodies[s.orbit.body]
        if b.skim_fuel <= 0:
            return [f"{b.name} has no harvestable volatiles"]
        if not eco.has_scoop(s, cc) and not s.has_fit("engineer"):
            return ["needs a volatile scoop or a fit engineer"]
        if a.sector is not None and not (0 <= a.sector < cc.rules.sectors):
            return [f"sector must be 0 to {cc.rules.sectors - 1}"]
        return []
    if isinstance(a, ExploreSite):
        if s.orbit is None:
            return ["not in local orbit"]
        if s.ship.fuel < cc.rules.excursion_fuel:
            return [f"needs {cc.rules.excursion_fuel} fuel to launch the skiff"]
        if not s.living():
            return ["no crew left"]
        sites = world_sites(s.seed, s.orbit.body, cc)
        st_site = next((x for x in sites if x.slot == a.slot), None)
        if st_site is None:
            return ["no such site"]
        if site_state(s, s.orbit.body, a.slot) != "pinpointed":
            return ["site must be pinpointed and uncleared"]
        if a.entry not in ("main", "flank"):
            return ["entry must be main or flank"]
        if a.entry == "flank" and not s.orbit.clean_skim.get(str(a.slot), False):
            return ["flank entry requires a clean skim or probe"]
        if a.crew is not None:
            if not a.crew:
                return ["send at least one crew member"]
            for cid in a.crew:
                m = member(s, cid)
                if m is None or m.status == "dead":
                    return [f"no living crew member {cid!r}"]
            if len(set(a.crew)) != len(a.crew):
                return ["a crew member is listed twice"]
        return []
    if isinstance(a, Repaint):
        return []
    if isinstance(a, Travel) and (s.free_flight is not None or s.orbit is not None):
        if a.dest not in cc.stations:
            return [f"unknown destination {a.dest!r}"]
        if a.throttle not in THROTTLES:
            return [f"unknown throttle {a.throttle!r}"]
        if eco.docking_refused(s, cc, a.dest):
            return [f"{cc.stations[a.dest].name} would refuse to let you dock"]
        p = plot(s, a.dest, a.throttle, cc)
        if p["fuel"] > s.ship.fuel:
            return [f"needs {p['fuel']} fuel, the tanks hold {s.ship.fuel}"]
        return []
    if isinstance(a, Undock) and s.orbit is not None:
        return []
    if s.station is None:
        return ["the ship is not docked at a station"]
    st = cc.stations[s.station]
    refused = eco.docking_refused(s, cc, s.station)

    def need(service: str) -> list[str]:
        if service not in st.services:
            return [f"{st.name} has no {service}"]
        if refused:
            return [f"{st.name} refuses to deal with you"]
        return []

    match a:
        case Travel():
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
        case Buy():
            if errs := need("market"):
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
        case Sell():
            if errs := need("market"):
                return errs
            if a.good not in st.goods:
                return [f"{st.name} does not trade {a.good}"]
            if a.qty <= 0 or s.cargo.get(a.good, 0) < a.qty:
                return ["not that much in the hold"]
            return []
        case Refuel():
            if errs := need("fuel"):
                return errs
            n = refuel_amount(s, a, cc)
            if n <= 0:
                return ["the tanks are full" if s.ship.fuel >= eco.fuel_max(s, cc) else "not enough credits"]
            if eco.fuel_cost(s, cc, s.station, n) > s.credits:
                return ["not enough credits"]
            return []
        case Repair():
            if errs := need("repair"):
                return errs
            n = repair_amount(s, a, cc)
            if n <= 0:
                return ["the hull is whole" if s.ship.hull >= eco.hull_max(s, cc) else "not enough credits"]
            if eco.repair_cost(s, cc, s.station, n) > s.credits:
                return ["not enough credits"]
            return []
        case Heal():
            if errs := need("medbay"):
                return errs
            m = member(s, a.crew)
            if m is None or m.status != "wounded":
                return ["no wounded crew member by that id"]
            if eco.scaled(s, cc, s.station, cc.rules.medbay_price) > s.credits:
                return ["not enough credits"]
            return []
        case Hire():
            if errs := need("hire"):
                return errs
            m = member(s, a.crew)
            if m is None or m.status != "dead":
                return ["that post is not empty"]
            if eco.scaled(s, cc, s.station, cc.rules.hire_price) > s.credits:
                return ["not enough credits"]
            return []
        case Outfit():
            if errs := need("outfitter"):
                return errs
            m = member(s, a.crew)
            if m is None or m.status == "dead":
                return ["no such crew member"]
            price = outfit_price(s, a, cc)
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
        case Upgrade():
            if errs := need("shipyard"):
                return errs
            if a.upgrade not in st.upgrades:
                return [f"{st.name} does not fit that"]
            if a.upgrade in s.ship.upgrades:
                return ["already fitted"]
            need_first = cc.rules.upgrades[a.upgrade].requires
            if need_first is not None and need_first not in s.ship.upgrades:
                return [f"needs {cc.rules.upgrades[need_first].name} fitted first"]
            if cc.rules.upgrades[a.upgrade].cost > s.credits:
                return ["not enough credits"]
            return []
        case Augment():
            if errs := need("clinic"):
                return errs
            return check_augment(s, a, cc)
        case Repay():
            if refused:
                return [f"{st.name} refuses to deal with you"]
            return check_repay(s, a, cc)
        case Take():
            if refused:
                return [f"{st.name} refuses to deal with you"]
            if not any(c.id == a.contract for c in s.offers.get(s.station, [])):
                return ["no such offer here"]
            if len(s.jobs) >= cc.rules.max_jobs:
                return [f"you already hold {cc.rules.max_jobs} contracts"]
            return []
        case Launch():
            job = next((c for c in s.jobs if c.id == a.contract), None)
            if job is None:
                return ["no such contract"]
            if job.site != s.station:
                return [f"the job is at {cc.stations[job.site].name}"]
            if a.crew is not None:
                if not a.crew:
                    return ["send at least one crew member"]
                for cid in a.crew:
                    m = member(s, cid)
                    if m is None or m.status == "dead":
                        return [f"no living crew member {cid!r}"]
                if len(set(a.crew)) != len(a.crew):
                    return ["a crew member is listed twice"]
            if not s.living():
                return ["no crew left"]
            return []
        case BuyProbe():
            if errs := need("outfitter"):
                return errs
            if a.qty <= 0 or s.probes + a.qty > cc.rules.probe_max:
                return [f"carries at most {cc.rules.probe_max} probes"]
            if eco.scaled(s, cc, s.station, cc.rules.probe_price * a.qty) > s.credits:
                return ["not enough credits"]
            return []
        case SellCharts():
            if refused:
                return [f"{st.name} refuses to deal with you"]
            if not s.charts:
                return ["no survey charts to sell"]
            return []
        case BuyLead():
            if refused:
                return [f"{st.name} refuses to deal with you"]
            if "contracts" not in st.services and "market" not in st.services:
                return [f"{st.name} has no brokers for leads"]
            if eco.scaled(s, cc, s.station, cc.rules.rumour_price) > s.credits:
                return ["not enough credits"]
            return []
        case Wait():
            if not 1 <= a.days <= MAX_WAIT:
                return [f"wait 1 to {MAX_WAIT} days"]
            return []
        case Undock():
            return []
        case _:
            return [f"unknown action {a!r}"]


def apply(state: CampaignState, a: Action, cc: CampaignConfig) -> tuple[CampaignState, list[CampaignEvent]]:
    errs = validate(state, a, cc)
    if errs:
        raise CampaignError("; ".join(errs))
    ctx = Ctx(state.clone(), cc)
    s = ctx.s
    match a:
        case Travel():
            depart(ctx, a)
        case Undock():
            undock(ctx)
        case FlyStep():
            fly_step(ctx, a)
        case Dock():
            dock(ctx, a)
        case Orbit():
            depart_orbit(ctx, a, fly_fn=lambda c: _fly(c))
        case Survey():
            survey(ctx, a, tick)
        case SkimFuel():
            skim_fuel(ctx, a, tick)
        case ExploreSite():
            explore_site(ctx, a, tick)
        case Choose():
            choose(ctx, a)
        case BattleOrder():
            resolve_round(ctx, a.manoeuvre, a.order)
        case Yield():
            end(ctx, "surrender", ctx.emit(CK.CHOICE, "Yield.", ship=s.battle.ship))
        case Debrief():
            apply_debrief(ctx, a)
        case Repaint():
            old = s.ship.name
            s.ship.name = _clean_name(a.name, old)
            s.ship.look = _clean_look(a.look)
            text = f"The {old} is renamed the {s.ship.name}." if s.ship.name != old else f"The {old} is repainted."
            ctx.emit(CK.REPAINTED, text, name=s.ship.name, was=old, look=dict(s.ship.look))
        case Wait():
            cause = ctx.emit(CK.WAITED, f"Waited {a.days} days at {cc.stations[s.station].name}.", days=a.days)
            for _ in range(a.days):
                tick(ctx, cause)
                if s.outcome:
                    break
            if not s.outcome and s.station:
                refresh_offers(ctx, s.station)
        case _:
            apply_docked(ctx, a)
    if not s.outcome and s.station is not None and s.mission is None:
        check_stranded(ctx)
    return s, ctx.events


__all__ = [
    "CampaignError",
    "CrewStart",
    "Travel",
    "apply",
    "choice_blocked",
    "choice_chance",
    "encounter_text",
    "new_campaign",
    "plot",
    "validate",
]
