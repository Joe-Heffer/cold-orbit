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
    Jump,
    Launch,
    Orbit,
    Outfit,
    Refuel,
    Repair,
    Repay,
    Sell,
    SellCharts,
    SkimFuel,
    Skip,
    Survey,
    Take,
    Travel,
    Undock,
    Upgrade,
    Wait,
    Yield,
)
from .battle import check_order, end, resolve_round
from .chrome import check_augment, check_repay, check_skip
from .config import KITS, THROTTLES, CampaignConfig, kit_load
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
from .gates import jump, jump_blocked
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

    `identity` is what the player chose on the crew manifest: `{"ship": name, "crew":
    {role: {"name", "look", "bio"}}}`. It is presentation only and changes no rule;
    anything missing or blank keeps the default."""
    r = cc.rules
    identity = identity or {}
    chosen = identity.get("crew") or {}
    crew: list[Any] = []
    used: list[str] = []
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
    assert s.station is not None
    refresh_offers(ctx, s.station)
    return s, ctx.events


def _validate_crew_selection(s: CampaignState, crew: tuple[str, ...] | None) -> list[str]:
    if crew is None:
        return []
    if not crew:
        return ["send at least one crew member"]
    for cid in crew:
        m = member(s, cid)
        if m is None or m.status == "dead":
            return [f"no living crew member {cid!r}"]
    if len(set(crew)) != len(crew):
        return ["a crew member is listed twice"]
    return []


def _validate_travel(
    s: CampaignState, a: Travel, cc: CampaignConfig, *, docked_at: str | None = None
) -> list[str]:
    if a.dest not in cc.stations:
        return [f"unknown destination {a.dest!r}"]
    if docked_at is not None and a.dest == docked_at:
        return ["already docked there"]
    if a.throttle not in THROTTLES:
        return [f"unknown throttle {a.throttle!r}"]
    if eco.docking_refused(s, cc, a.dest):
        return [f"{cc.stations[a.dest].name} would refuse to let you dock"]
    p = plot(s, a.dest, a.throttle, cc)
    if p["fuel"] > s.ship.fuel:
        return [f"needs {p['fuel']} fuel, the tanks hold {s.ship.fuel}"]
    return []


def _validate_flight(s: CampaignState, a: FlyStep | Dock, cc: CampaignConfig) -> list[str]:
    if s.free_flight is None:
        return ["not in manual flight"]
    if isinstance(a, FlyStep):
        if not math.isfinite(a.dt) or a.dt <= 0 or a.dt > cc.rules.fly_step_max_days:
            return [f"dt must be between 0 and {cc.rules.fly_step_max_days} days"]
        if not (math.isfinite(a.thrust_x) and math.isfinite(a.thrust_y)):
            return ["invalid thrust vector"]
        return []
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


def _validate_orbit_entry(s: CampaignState, a: Orbit, cc: CampaignConfig) -> list[str]:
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


def _validate_survey_or_skim(s: CampaignState, a: Survey | SkimFuel, cc: CampaignConfig) -> list[str]:
    if s.orbit is None:
        return ["not in local orbit"]
    if isinstance(a, Survey):
        if a.mode not in ("drift", "skim", "probe"):
            return [f"unknown survey mode {a.mode!r}"]
        if a.sector is not None and not (0 <= a.sector < cc.rules.sectors):
            return [f"sector must be 0 to {cc.rules.sectors - 1}"]
        if a.mode == "skim" and s.ship.fuel < cc.rules.skim_scan_fuel:
            return [f"needs {cc.rules.skim_scan_fuel} fuel to skim"]
        if a.mode == "probe" and s.probes <= 0:
            return ["no survey probes aboard"]
        return []
    b = cc.bodies[s.orbit.body]
    if b.skim_fuel <= 0:
        return [f"{b.name} has no harvestable volatiles"]
    if not eco.has_scoop(s, cc) and not s.has_fit("engineer"):
        return ["needs a volatile scoop or a fit engineer"]
    if a.sector is not None and not (0 <= a.sector < cc.rules.sectors):
        return [f"sector must be 0 to {cc.rules.sectors - 1}"]
    return []


def _validate_explore_site(s: CampaignState, a: ExploreSite, cc: CampaignConfig) -> list[str]:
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
    return _validate_crew_selection(s, a.crew)


def _need_service(cc: CampaignConfig, station_id: str, refused: bool, service: str) -> list[str]:
    st = cc.stations[station_id]
    if service not in st.services:
        return [f"{st.name} has no {service}"]
    if refused:
        return [f"{st.name} refuses to deal with you"]
    return []


def _validate_market(
    s: CampaignState,
    a: Buy | Sell | SellCharts | BuyLead,
    cc: CampaignConfig,
    station_id: str,
    refused: bool,
) -> list[str]:
    st = cc.stations[station_id]
    match a:
        case Buy():
            if errs := _need_service(cc, station_id, refused, "market"):
                return errs
            if a.good not in st.goods:
                return [f"{st.name} does not trade {a.good}"]
            if a.qty <= 0:
                return ["buy at least one"]
            if s.cargo_used() + a.qty > eco.cargo_max(s, cc):
                return ["not enough cargo space"]
            if eco.buy_price(s, cc, station_id, a.good) * a.qty > s.credits:
                return ["not enough credits"]
            return []
        case Sell():
            if errs := _need_service(cc, station_id, refused, "market"):
                return errs
            if a.good not in st.goods:
                return [f"{st.name} does not trade {a.good}"]
            if a.qty <= 0 or s.cargo.get(a.good, 0) < a.qty:
                return ["not that much in the hold"]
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
            if eco.scaled(s, cc, station_id, cc.rules.rumour_price) > s.credits:
                return ["not enough credits"]
            return []


def _validate_ship_services(
    s: CampaignState,
    a: Refuel | Repair | Upgrade | BuyProbe,
    cc: CampaignConfig,
    station_id: str,
    refused: bool,
) -> list[str]:
    st = cc.stations[station_id]
    match a:
        case Refuel():
            if errs := _need_service(cc, station_id, refused, "fuel"):
                return errs
            n = refuel_amount(s, a, cc)
            if n <= 0:
                return ["the tanks are full" if s.ship.fuel >= eco.fuel_max(s, cc) else "not enough credits"]
            if eco.fuel_cost(s, cc, station_id, n) > s.credits:
                return ["not enough credits"]
            return []
        case Repair():
            if errs := _need_service(cc, station_id, refused, "repair"):
                return errs
            n = repair_amount(s, a, cc)
            if n <= 0:
                return ["the hull is whole" if s.ship.hull >= eco.hull_max(s, cc) else "not enough credits"]
            if eco.repair_cost(s, cc, station_id, n) > s.credits:
                return ["not enough credits"]
            return []
        case Upgrade():
            if errs := _need_service(cc, station_id, refused, "shipyard"):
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
        case BuyProbe():
            if errs := _need_service(cc, station_id, refused, "outfitter"):
                return errs
            if a.qty <= 0 or s.probes + a.qty > cc.rules.probe_max:
                return [f"carries at most {cc.rules.probe_max} probes"]
            if eco.scaled(s, cc, station_id, cc.rules.probe_price * a.qty) > s.credits:
                return ["not enough credits"]
            return []


def _validate_crew_services(
    s: CampaignState,
    a: Heal | Hire | Outfit | Augment,
    cc: CampaignConfig,
    station_id: str,
    refused: bool,
) -> list[str]:
    match a:
        case Heal():
            if errs := _need_service(cc, station_id, refused, "medbay"):
                return errs
            m = member(s, a.crew)
            if m is None or m.status != "wounded":
                return ["no wounded crew member by that id"]
            if eco.scaled(s, cc, station_id, cc.rules.medbay_price) > s.credits:
                return ["not enough credits"]
            return []
        case Hire():
            if errs := _need_service(cc, station_id, refused, "hire"):
                return errs
            m = member(s, a.crew)
            if m is None or m.status != "dead":
                return ["that post is not empty"]
            if eco.scaled(s, cc, station_id, cc.rules.hire_price) > s.credits:
                return ["not enough credits"]
            return []
        case Outfit():
            if errs := _need_service(cc, station_id, refused, "outfitter"):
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
                if a.qty <= 0 or getattr(m, a.kit) + a.qty > kit.max:
                    return [f"carries at most {kit.max}"]
                load = kit_load(cc, {k: getattr(m, k) + (a.qty if k == a.kit else 0) for k in KITS})
                if load > cc.kit_capacity:
                    return [f"{m.name} has no room: kit capacity is {cc.kit_capacity}"]
            else:
                return [f"unknown kit {a.kit!r}"]
            if price > s.credits:
                return ["not enough credits"]
            return []
        case Augment():
            if errs := _need_service(cc, station_id, refused, "clinic"):
                return errs
            return check_augment(s, a, cc)


def _validate_contracts_and_credit(
    s: CampaignState,
    a: Repay | Skip | Take | Launch | Wait | Undock,
    cc: CampaignConfig,
    station_id: str,
    refused: bool,
) -> list[str]:
    st = cc.stations[station_id]
    match a:
        case Repay():
            if refused:
                return [f"{st.name} refuses to deal with you"]
            return check_repay(s, a, cc)
        case Skip():
            if refused:
                return [f"{st.name} refuses to deal with you"]
            return check_skip(s, a, cc)
        case Take():
            if refused:
                return [f"{st.name} refuses to deal with you"]
            if not any(c.id == a.contract for c in s.offers.get(station_id, [])):
                return ["no such offer here"]
            if len(s.jobs) >= cc.rules.max_jobs:
                return [f"you already hold {cc.rules.max_jobs} contracts"]
            return []
        case Launch():
            job = next((c for c in s.jobs if c.id == a.contract), None)
            if job is None:
                return ["no such contract"]
            if job.site != station_id:
                return [f"the job is at {cc.stations[job.site].name}"]
            if errs := _validate_crew_selection(s, a.crew):
                return errs
            if not s.living():
                return ["no crew left"]
            return []
        case Wait():
            if not 1 <= a.days <= MAX_WAIT:
                return [f"wait 1 to {MAX_WAIT} days"]
            return []
        case Undock():
            return []


def _validate_docked(s: CampaignState, a: Action, cc: CampaignConfig, station_id: str) -> list[str]:
    match a:
        case Travel():
            return _validate_travel(s, a, cc, docked_at=station_id)
        case Jump():
            if a.gate not in cc.gates:
                return [f"unknown gate {a.gate!r}"]
            why = jump_blocked(s, cc, a.gate)
            return [why] if why else []
        case Buy() | Sell() | SellCharts() | BuyLead():
            return _validate_market(s, a, cc, station_id, eco.docking_refused(s, cc, station_id))
        case Refuel() | Repair() | Upgrade() | BuyProbe():
            return _validate_ship_services(s, a, cc, station_id, eco.docking_refused(s, cc, station_id))
        case Heal() | Hire() | Outfit() | Augment():
            return _validate_crew_services(s, a, cc, station_id, eco.docking_refused(s, cc, station_id))
        case Repay() | Skip() | Take() | Launch() | Wait() | Undock():
            return _validate_contracts_and_credit(s, a, cc, station_id, eco.docking_refused(s, cc, station_id))
        case _:
            return [f"unknown action {a!r}"]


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
    match a:
        case BattleOrder():
            return check_order(s, cc, a.manoeuvre, a.order)
        case Yield():
            return [] if s.battle is not None else ["no engagement"]
        case Choose():
            return check_choose(s, a, cc)
        case Debrief():
            return [] if s.mission is not None else ["no mission to debrief"]
        case FlyStep() | Dock():
            return _validate_flight(s, a, cc)
        case Orbit():
            return _validate_orbit_entry(s, a, cc)
        case Survey() | SkimFuel():
            return _validate_survey_or_skim(s, a, cc)
        case ExploreSite():
            return _validate_explore_site(s, a, cc)
        case Travel() if s.free_flight is not None or s.orbit is not None:
            return _validate_travel(s, a, cc)
        case Undock() if s.orbit is not None:
            return []
    if s.station is None:
        return ["the ship is not docked at a station"]
    return _validate_docked(s, a, cc, s.station)


def apply(state: CampaignState, a: Action, cc: CampaignConfig) -> tuple[CampaignState, list[CampaignEvent]]:
    errs = validate(state, a, cc)
    if errs:
        raise CampaignError("; ".join(errs))
    ctx = Ctx(state.clone(), cc)
    s = ctx.s
    match a:
        case Travel():
            depart(ctx, a)
        case Jump():
            jump(ctx, a.gate, tick)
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
            assert s.battle is not None
            end(ctx, "surrender", ctx.emit(CK.CHOICE, "Yield.", ship=s.battle.ship))
        case Debrief():
            apply_debrief(ctx, a)
        case Wait():
            assert s.station is not None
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
