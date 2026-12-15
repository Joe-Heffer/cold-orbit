"""Docked station services, mission debriefing and stranding checks (rules C4 to C8, M1 to M8)."""

from __future__ import annotations

from . import economy as eco
from .actions import (
    Action,
    Augment,
    Buy,
    BuyLead,
    BuyProbe,
    Debrief,
    Heal,
    Hire,
    Launch,
    Outfit,
    Refuel,
    Repair,
    Repay,
    Sell,
    SellCharts,
    Skip,
    Take,
    Upgrade,
)
from .chrome import apply_augment, apply_repay, apply_skip, forget_wearer
from .config import CampaignConfig, Outcome
from .context import Ctx, credits, mission_seed, over, rep
from .contracts import advance_arc, refresh_offers
from .events import CK
from .explore import _maybe_record_chart, discover_lead, sell_charts, set_site_state
from .gates import far_end, is_open, toll
from .loadout import take_outfit
from .names import KITS
from .rng import roll
from .state import CampaignState, Mission
from .travel import apply_outcome, fly, plot


def refuel_amount(s: CampaignState, a: Refuel, cc: CampaignConfig) -> int:
    room = eco.fuel_max(s, cc) - s.ship.fuel
    if a.amount is not None:
        return min(a.amount, room)
    price = eco.fuel_price(s, cc, s.here)
    n = room if price <= 0 else min(room, int(max(0, s.credits) / price))
    while n > 0 and eco.fuel_cost(s, cc, s.here, n) > s.credits:
        n -= 1
    return n


def repair_amount(s: CampaignState, a: Repair, cc: CampaignConfig) -> int:
    room = eco.hull_max(s, cc) - s.ship.hull
    if a.amount is not None:
        return min(a.amount, room)
    n = room
    while n > 0 and eco.repair_cost(s, cc, s.here, n) > s.credits:
        n -= 1
    return n


def outfit_price(s: CampaignState, a: Outfit, cc: CampaignConfig) -> int:
    if a.kit.startswith("item:"):
        return eco.scaled(s, cc, s.here, cc.rules.item_price * max(0, a.qty))
    if a.kit.startswith("weapon:") and a.kit[7:] in cc.rules.weapon_prices:
        return eco.scaled(s, cc, s.here, cc.rules.weapon_prices[a.kit[7:]] * max(0, a.qty))
    if a.kit in KITS:
        return eco.scaled(s, cc, s.here, cc.rules.kits[a.kit].price * max(0, a.qty))
    return 0


def apply_docked(ctx: Ctx, a: Action) -> None:
    s, cc = ctx.s, ctx.cc
    here = s.here
    match a:
        case Buy() | Sell():
            unit = eco.buy_price(s, cc, here, a.good) if isinstance(a, Buy) else eco.sell_price(s, cc, here, a.good)
            sign = 1 if isinstance(a, Buy) else -1
            s.cargo[a.good] = s.cargo.get(a.good, 0) + sign * a.qty
            s.cargo = {g: n for g, n in s.cargo.items() if n}
            s.credits -= sign * unit * a.qty
            ctx.stat("income:trade" if sign < 0 else "spent:trade", unit * a.qty)
            verb = "Bought" if sign > 0 else "Sold"
            ctx.emit(
                CK.TRADED,
                f"{verb} {a.qty} {cc.goods[a.good].name.lower()} at {unit} cr.",
                good=a.good,
                qty=sign * a.qty,
                price=unit,
            )
        case Refuel():
            n = refuel_amount(s, a, cc)
            cost = eco.fuel_cost(s, cc, here, n)
            s.ship.fuel += n
            s.credits -= cost
            ctx.stat("spent:fuel", cost)
            ctx.emit(CK.REFUELLED, f"Took on {n} fuel for {cost} cr.", amount=n, cost=cost)
        case Repair():
            n = repair_amount(s, a, cc)
            cost = eco.repair_cost(s, cc, here, n)
            s.ship.hull += n
            s.credits -= cost
            ctx.stat("spent:repair", cost)
            ctx.emit(CK.REPAIRED, f"Repaired {n} hull for {cost} cr.", amount=n, cost=cost)
        case Heal():
            m = s.member(a.crew)
            cost = eco.scaled(s, cc, here, cc.rules.medbay_price)
            m.status, m.heal_day = "ok", None
            s.credits -= cost
            ctx.stat("spent:medbay", cost)
            ctx.emit(CK.HEALED, f"{m.name} treated in the medbay for {cost} cr.", crew=m.id, cost=cost)
        case Hire():
            m = s.member(a.crew)
            cost = eco.scaled(s, cc, here, cc.rules.hire_price)
            names = [n for n in cc.rules.crew_names[m.role] if n not in s.names_used]
            name = names[0] if names else f"{m.role.title()} {len(s.names_used) + 1}"
            s.names_used.append(name)
            old = m.name
            m.name, m.status, m.heal_day, m.item, m.missions = name, "ok", None, None, 0
            m.sealed = False
            m.weapon = cc.rules.hire_weapon or cc.role_weapon.get(m.role)  # C6
            m.look, m.bio, m.augments = {}, "", []
            forget_wearer(s, m.id)
            m.grenades = m.slow_grenades = m.decoys = m.charges = m.flashbangs = 0
            s.credits -= cost
            ctx.stat("spent:hire", cost)
            ctx.emit(
                CK.HIRED,
                f"{name} signs on as {m.role}, in {old}'s place, for {cost} cr.",
                crew=m.id,
                name=name,
                cost=cost,
            )
        case Outfit():
            cost = outfit_price(s, a, cc)
            what = take_outfit(s, a, cc)
            s.credits -= cost
            ctx.stat("spent:kit", cost)
            if a.crew:
                m = s.member(a.crew)
                ctx.emit(CK.OUTFITTED, f"{m.name} takes {what} for {cost} cr.", crew=m.id, kit=a.kit, qty=a.qty, cost=cost)
            else:
                ctx.emit(CK.OUTFITTED, f"Stowed {what} in the locker for {cost} cr.", crew=None, kit=a.kit, qty=a.qty, cost=cost)
        case Upgrade():
            u = cc.rules.upgrades[a.upgrade]
            s.ship.upgrades.append(a.upgrade)
            s.ship.hull += u.hull_max
            s.credits -= u.cost
            ctx.stat("spent:upgrade", u.cost)
            ctx.emit(CK.UPGRADED, f"Fitted {u.name} for {u.cost} cr.", upgrade=a.upgrade, cost=u.cost)
        case Augment():
            apply_augment(ctx, a)
        case Repay():
            apply_repay(ctx, a)
        case Skip():
            apply_skip(ctx, a)
        case Take():
            offers = s.offers[here]
            c = next(c for c in offers if c.id == a.contract)
            offers.remove(c)
            s.jobs.append(c)
            ctx.emit(CK.TAKEN, f"Took the contract: {c.title}.", contract=c.id)
        case BuyProbe():
            cost = eco.scaled(s, cc, here, cc.rules.probe_price * a.qty)
            s.probes += a.qty
            s.credits -= cost
            ctx.stat("spent:kit", cost)
            ctx.emit(CK.OUTFITTED, f"Bought {a.qty} survey probe(s) for {cost} cr.", kit="probe", qty=a.qty, cost=cost)
        case SellCharts():
            sell_charts(ctx)
        case BuyLead():
            cost = eco.scaled(s, cc, here, cc.rules.rumour_price)
            s.credits -= cost
            ev = ctx.emit(CK.CREDITS, f"Paid {cost} cr for orbital rumours.", delta=-cost)
            discover_lead(ctx, ev)
        case Launch():
            job = next(c for c in s.jobs if c.id == a.contract)
            s.mission = Mission(
                job.map,
                job.guards,
                mission_seed(s, "job", job.id),
                here,
                job.id,
                None,
                job.title,
                [m.start() for m in s.crew if m.status != "dead" and (a.crew is None or m.id in a.crew)],
            )
            ctx.emit(CK.LAUNCHED, f"Mission: {job.title}.", contract=job.id, map=job.map, guards=job.guards)


def _sync_kit(m, c: dict) -> None:
    m.item = c.get("item")
    for k in KITS:
        if c.get(k) is not None:
            setattr(m, k, max(0, min(getattr(m, k), int(c[k]))))


def _pay_side_jobs(ctx: Ctx, res: dict, sent: set[str], cause: int | None) -> None:
    """J7 (tactical O5): side jobs pay whether or not the mission is won, if the crew member
    responsible came back alive by themselves (a crew member carried out under C7 does not count)."""
    r = ctx.cc.rules
    back = {c["id"] for c in res.get("crew", []) if c.get("id") in sent and c.get("status") in ("ok", "wounded")}
    caches = sum(1 for who in (res.get("loot") or {}).values() if who in back)
    if caches and r.cache_pay:
        n = caches * r.cache_pay
        credits(ctx, n, cause, "side")
        ctx.emit(CK.SIDE_PAID, f"Sold the salvage for {n} cr.", caused_by=cause, job="salvage", caches=caches)
        ctx.stat("caches", caches)
    if res.get("transmitter") in back and r.transmitter_pay:
        credits(ctx, r.transmitter_pay, cause, "side")
        name = ctx.s.member(res["transmitter"]).name
        ctx.emit(
            CK.SIDE_PAID, f"{name}'s transmitter job paid {r.transmitter_pay} cr.", caused_by=cause, job="transmitter"
        )
        ctx.stat("transmitters")


def apply_debrief(ctx: Ctx, a: Debrief) -> None:
    """C4, J5, J6, E7, Q2: a mission's result comes back to the roster and the books."""
    s, r = ctx.s, ctx.cc.rules
    mis = s.mission_now
    res = a.result
    win = res.get("outcome") == "crew_win"
    back = {c["id"]: c for c in res.get("crew", [])}
    cause = ctx.emit(
        CK.MISSION_ENDED,
        res.get("reason") or ("Mission complete." if win else "Mission failed."),
        win=win,
        map=mis.map,
    )
    sent = {c.id for c in mis.crew}
    survivors = not res.get("withdrawn") and any(
        c.get("status") in ("ok", "wounded") for c in back.values() if c.get("id") in sent
    )
    for m in s.crew:
        if m.id not in sent:
            continue
        c = back.get(m.id)
        if c is None:
            continue
        before_missions = m.missions
        m.missions += 1
        before = m.status
        status = c.get("status", "ok")
        if before == "dead" or status not in ("ok", "wounded", "dead"):
            status = "dead" if before == "dead" else before
        if (
            status == "dead"
            and before != "dead"
            and survivors
            and roll(s.seed, "recover", mis.seed, m.id) < r.recover_chance
        ):
            # C7: if anyone sent comes back, they carry their fallen out; some live.
            ctx.stat("recovered")
            ctx.emit(
                CK.WOUNDED, f"{m.name} was carried out alive, badly hurt.", caused_by=cause, crew=m.id, recovered=True
            )
            m.status, m.heal_day = "wounded", s.day + r.heal_days * 2
            _sync_kit(m, c)
            if before_missions < r.veteran_missions <= m.missions:
                ctx.stat("veterans")
                ctx.emit(
                    CK.VETERAN,
                    f"{m.name} has earned veteran standing.",
                    caused_by=cause,
                    crew=m.id,
                    role=m.role,
                    missions=m.missions,
                )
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
        _sync_kit(m, c)
        if m.status != "dead" and before_missions < r.veteran_missions <= m.missions:
            ctx.stat("veterans")
            ctx.emit(
                CK.VETERAN,
                f"{m.name} has earned veteran standing.",
                caused_by=cause,
                crew=m.id,
                role=m.role,
                missions=m.missions,
            )
    _pay_side_jobs(ctx, res, sent, cause)
    s.mission = None
    ctx.stat("missions")
    ctx.stat("missions_won", int(win))
    if not s.living():
        over(ctx, "campaign_loss", "the whole crew is dead", cause)
        return
    if mis.contract is not None:
        job = next((c for c in s.jobs if c.id == mis.contract), None)
        if job is not None:
            s.jobs.remove(job)
            if win:
                credits(ctx, job.pay, cause, "arc" if job.arc_stage is not None else "contract")
                ctx.emit(CK.PAID, f"Paid {job.pay} cr for {job.title}.", caused_by=cause, contract=job.id)
                rep(ctx, job.client, r.contract_rep_gain, cause)
                rep(ctx, job.target, -r.contract_rep_loss, cause)
                if job.arc_stage is not None and job.arc_stage == s.arc_stage:
                    advance_arc(ctx, cause)
            else:
                ev = ctx.emit(CK.FAILED, f"Contract failed: {job.title}.", caused_by=cause, contract=job.id)
                rep(ctx, job.client, -r.contract_fail_rep, ev)
                if job.arc_stage is not None:
                    refresh_offers(ctx, s.here, force_arc=True)
    elif win and mis.reward:
        if mis.explore_body is not None and mis.explore_slot is not None:
            set_site_state(s, mis.explore_body, mis.explore_slot, "cleared")
            s.leads = [
                ld for ld in s.leads if not (ld["body"] == mis.explore_body and ld["slot"] == mis.explore_slot)
            ]
            ctx.stat("explore_drops_won")
            _maybe_record_chart(ctx, mis.explore_body, cause)
        apply_outcome(ctx, Outcome.model_validate(mis.reward), None, cause, source="explore" if mis.explore_body else "boarding")
    if win and res.get("intel_gathered"):
        discover_lead(ctx, cause)
    if s.outcome:
        return
    if s.transit is not None:
        fly(ctx)
    elif s.station is not None:
        refresh_offers(ctx, s.station, force_arc=True)


def check_stranded(ctx: Ctx) -> None:
    """M8: docked, unable to buy enough fuel to reach any station, and no job here."""
    s, cc = ctx.s, ctx.cc
    here = s.here
    if any(c.site == here for c in s.jobs) or any(c.site == here for c in s.offers.get(here, [])):
        return
    if not has_way_out(s, cc, here):
        over(ctx, "campaign_loss", f"stranded at {cc.stations[here].name} with no fuel and no money", None)


def has_way_out(s: CampaignState, cc: CampaignConfig, here: str) -> bool:
    """M8 without the job exemption: docked at `here`, can the ship buy (or already
    hold) the fuel to cruise to another station that will take it, or pay for an open gate?
    Pure: the course preview asks it of a hypothetical arrival (view.routes)."""
    st = cc.stations[here]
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
            return True
    for gid, g in cc.gates.items():  # G2: an open gate is a way out too
        usable = here in g.ends and is_open(s, cc, gid) and g.fuel <= fuel and toll(s, cc, gid, here) <= budget
        if usable and not eco.docking_refused(s, cc, far_end(cc, gid, here)):
            return True
    return False
