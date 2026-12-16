"""What the player sees of the campaign: everything except the seed and future rolls.

Bots and the browser page get only this. It is JSON-safe.
"""

from __future__ import annotations

import copy
from typing import Any

from ..config import ITEMS
from . import economy as eco
from .apply import choice_blocked, choice_chance, encounter_text, plot
from .battle import battle_view, player_ratings
from .chrome import augment_price, finance_amount, finance_blocked, skip_blocked
from .config import CampaignConfig, Choice, member_weapon
from .explore import chart_pay, orbit_view, orbitable_bodies, plot_body, ship_position
from .gates import dock_gates, gate_info, is_open
from .names import KITS
from .orbits import orbital_elements, position, strains_at
from .state import CampaignState, Contract
from .station import has_way_out
from .traffic import class_info
from .travel import dockable_stations, nearest_station_info


def _contract(c: Contract, cc: CampaignConfig) -> dict[str, Any]:
    return {
        "id": c.id,
        "title": c.title,
        "offer": c.offer,
        "site": c.site,
        "site_name": cc.stations[c.site].name,
        "map": c.map,
        "guards": c.guards,
        "alert": c.guards != "ai",
        "pay": c.pay,
        "deadline": c.deadline,
        "client": c.client,
        "target": c.target,
        "brief": c.brief,
        "arc": c.arc_stage is not None,
    }


def bodies_at(cc: CampaignConfig, day: float) -> list[dict[str, Any]]:
    out = []
    for bid, b in cc.bodies.items():
        out.append(
            {
                "id": bid,
                "name": b.name,
                "pos": list(position(cc, bid, day)),
                "parent": b.parent,
                "orbit": b.orbit,
                "eccentricity": b.eccentricity,
                "periapsis": b.periapsis,
                "period": b.period,
                "phase": b.phase,
                "retrograde": b.retrograde,
                "mass_solar": b.mass_solar,
                "kind": b.kind,
                "surveyable": b.surveyable,
                "world_class": b.world_class,
                "orbit_hazard": b.orbit_hazard,
                "skim_fuel": b.skim_fuel,
                "site_slots": b.site_slots,
                "size": b.size,
                "colour": b.colour,
                "rings": b.rings,
                "note": b.note,
            }
        )
    return out


def static_info(cc: CampaignConfig) -> dict[str, Any]:
    """Facts that never change: factions, goods, stations, bodies, rules the page shows."""
    r = cc.rules
    return {
        "title": cc.arc_title,
        "factions": {k: f.model_dump() for k, f in cc.factions.items()},
        "goods": {k: g.model_dump() for k, g in cc.goods.items()},
        "stations": {
            k: {
                "name": s.name,
                "body": s.body,
                "faction": s.faction,
                "text": s.text,
                "services": list(s.services),
                "maps": list(s.maps),
                "goods": dict(s.goods),  # M2: the published price guide
                "upgrades": list(s.upgrades),
                "augments": list(s.augments),
                "base": s.base,
            }
            for k, s in cc.stations.items()
        },
        "bodies": bodies_at(cc, 0),
        "upgrades": {k: u.model_dump() for k, u in r.upgrades.items()},
        "strains": {k: x.model_dump() for k, x in r.strains.items()},  # R1, R5
        "gates": gate_info(cc),  # G4
        "traffic": class_info(cc),  # W1: how the page draws other craft
        "augments": {k: a.model_dump() for k, a in r.augments.items()},
        "augment_slots": r.augment_slots,
        "loan": {
            "fee": r.loan_fee,
            "rep": r.loan_rep,
            "cap": r.loan_cap,
            "days": r.loan_days,
            "instalment": r.loan_instalment,
            "missed_fee": r.loan_missed_fee,
            "missed_rep": r.loan_missed_rep,
            "repossess": r.loan_repossess,
            "missed_cap": r.loan_missed_cap,
            "creditor": r.debt_creditor,
            "debt_limit": r.debt_limit,
            "skip_faction": r.skip_faction,
            "skip_rep": r.skip_rep,
        },
        "kits": {k: k_.model_dump() for k, k_ in r.kits.items()},
        "roles": {k: list(v) for k, v in cc.roles.items()},
        "kit_capacity": cc.kit_capacity,
        "kit_size": dict(cc.kit_size),
        "role_kit": {c.role: {k: getattr(c, k) for k in KITS} for c in cc.start_crew},
        "weapons": dict(cc.weapons),  # E3
        "role_weapon": dict(cc.role_weapon),
        "items": list(ITEMS),
        "throttles": {k: t.model_dump() for k, t in r.throttles.items()},
        "danger": dict(r.danger),
        "belt": [r.belt_inner, r.belt_outer],
        "kuiper": [r.kuiper_inner, r.kuiper_outer],
        "faction_space": r.faction_space,
        "segment_days": r.segment_days,
        "max_days": r.max_days,
        "start_day": r.start_day,
        "orbital": {
            "solar_mu": r.solar_mu,
            "gravity_softening": r.gravity_softening,
            "manual_thrust": r.manual_thrust,
            "manual_burn_mult": r.manual_burn_mult,
            "manual_fuel_per_dv": r.manual_fuel_per_dv,
            "dock_range": r.dock_range,
            "dock_max_speed": r.dock_max_speed,
            "dock_rep": r.dock_rep,
            "sun_danger_au": r.sun_danger_au,
            "sun_crash_au": r.sun_crash_au,
            "fly_step_max_days": r.fly_step_max_days,
            "fly_substeps": r.fly_substeps,
        },
        "ship_name": r.ship_name,
        "crew_names": {k: list(v) for k, v in r.crew_names.items()},
        "start_crew": [m.role for m in cc.start_crew],
        "veteran": {
            "missions": r.veteran_missions,
            "check_bonus": r.veteran_check_bonus,
            "station_bonus": r.veteran_station_bonus,
        },
        "battle_bands": list(r.battle.bands) if r.battle else [],
        "arc": [{"title": a.title, "offer": a.offer, "site": a.site} for a in cc.arc],
    }


def make_view(s: CampaignState, cc: CampaignConfig) -> dict[str, Any]:
    r = cc.rules
    v: dict[str, Any] = {
        "day": s.day,
        "credits": s.credits,
        "locker": dict(sorted(s.locker.items())),  # C10
        "ship": {
            "name": s.ship.name,
            "hull": s.ship.hull,
            "hull_max": eco.hull_max(s, cc),
            "fuel": s.ship.fuel,
            "fuel_max": eco.fuel_max(s, cc),
            "cargo": dict(s.cargo),
            "cargo_used": s.cargo_used(),
            "cargo_max": eco.cargo_max(s, cc),
            "upgrades": list(s.ship.upgrades),
            "evade": eco.evade(s, cc),
            "probes": s.probes,
            "probe_max": r.probe_max,
            "has_scoop": eco.has_scoop(s, cc),
            "speed": {t: eco.speed(s, cc, t) for t in r.throttles},
            "strain_cover": eco.covered(s, cc),  # R5: 1 bare, 0 cancelled
            "strains_here": [] if s.station is not None else strains_at(cc, ship_position(s, cc), s.day),
            "ratings": player_ratings(s, cc) if r.battle else None,
        },
        "crew": [
            {
                "id": m.id,
                "role": m.role,
                "name": m.name,
                "status": m.status,
                "heal_day": m.heal_day,
                "item": m.item,
                "weapon": member_weapon(cc, m),  # E3
                "kit": {k: getattr(m, k) for k in KITS},
                "missions": m.missions,
                "veteran": m.status != "dead" and m.missions >= r.veteran_missions,
                "sealed": m.sealed,
                "look": dict(m.look),
                "bio": m.bio,
                "augments": list(m.augments),
            }
            for m in s.crew
        ],
        "loans": {
            f: {
                "balance": ln.balance,
                "due_day": ln.due_day,
                "missed": ln.missed,
                "instalment": min(r.loan_instalment, ln.balance),
                "financed": [{"crew": x.crew, "augment": x.augment} for x in ln.financed],
            }
            for f, ln in sorted(s.loans.items())
        },
        "debt": s.debt(),
        "skipped": s.skipped,
        "rep": dict(s.rep),
        "station": s.station,
        "position": list(ship_position(s, cc)),
        "transit": None,
        "free_flight": None,
        "orbit": orbit_view(s, cc),
        "charts": list(s.charts),
        "charts_value": sum(chart_pay(cc, bid) for bid in s.charts),
        "leads": [dict(ld) for ld in s.leads],
        "jobs": [_contract(c, cc) for c in s.jobs],
        "encounter": None,
        "battle": battle_view(s, cc),
        "mission": None,
        "outcome": s.outcome,
        "outcome_reason": s.outcome_reason,
        "next_wage_day": s.next_wage_day,
        "wage_bill": r.wage * len(s.living()),
        "arc": None,
        "gates_open": [g for g in cc.gates if is_open(s, cc, g)],  # G1
        "bodies": [{"id": b["id"], "pos": b["pos"]} for b in bodies_at(cc, s.day)],
    }
    if s.arc_stage < len(cc.arc):
        a = cc.arc[s.arc_stage]
        v["arc"] = {
            "stage": s.arc_stage,
            "of": len(cc.arc),
            "title": a.title,
            "offer": a.offer,
            "offer_name": cc.stations[a.offer].name,
            "site": a.site,
            "brief": a.brief,
            "held": any(c.arc_stage == s.arc_stage for c in s.jobs),
        }
    if s.transit is not None:
        t = s.transit_now
        v["transit"] = {
            "dest": t.dest,
            "throttle": t.throttle,
            "from": list(t.origin),
            "to": list(t.target),
            "depart_day": t.depart_day,
            "days": t.days,
            "progress": t.progress,
            "origin": t.origin_station,
        }
    if s.free_flight is not None:
        ff = s.flight
        v["free_flight"] = {
            "pos": list(ff.pos),
            "vel": list(ff.vel),
            "heading": ff.heading,
            "day_frac": ff.day_frac,
            "fuel_frac": ff.fuel_frac,
            "days_flown": ff.days_flown,
            "elements": orbital_elements(ff.pos, ff.vel, r.solar_mu),
            "max_thrust": {
                "cruise": eco.manual_thrust(s, cc, False),
                "burn": eco.manual_thrust(s, cc, True),
            },
            "dockable": dockable_stations(s, cc),
            "orbitable": orbitable_bodies(s, cc),
            "nearest": nearest_station_info(s, cc),
        }
    if s.encounter is not None:
        e = s.encounter_now
        card = cc.delves[e.card] if e.delve else cc.encounters[e.card]
        v["encounter"] = {
            "id": e.card,
            "title": card.title,
            "text": card.text if e.delve else encounter_text(card.text, e.faction, cc),
            "region": e.region,
            "faction": e.faction,
            "delve": e.delve,
            "choices": [
                {
                    "label": c.label,
                    "blocked": choice_blocked(s, c, cc),
                    "chance": choice_chance(s, c, cc),
                    "boards": bool(c.success.board),
                    "engagement": _engagement(c, cc),
                }
                for c in card.choices
            ],
        }
    if s.mission is not None:
        m = s.mission_now
        v["mission"] = {
            "map": m.map,
            "guards": m.guards,
            "title": m.title,
            "contract": m.contract,
            "site": m.site,
            "boarding": m.contract is None,
            "defend": bool((m.env or {}).get("defend")),  # O8: the enemy boarded the player's ship
            "crew": [c.to_dict() for c in m.crew],
        }
    if s.station is not None:
        v["dock"] = dock_view(s, cc)
    return v


def _engagement(c: Choice, cc: CampaignConfig) -> dict[str, Any] | None:
    """B12: the enemy profile a choice that starts an engagement shows (what a scanner would read)."""
    sp = cc.ships.get(c.success.battle) if c.success.battle else None
    if sp is None:
        return None
    return {
        "ship": c.success.battle,
        "name": sp.name,
        "hull": sp.hull,
        "helm": sp.helm,
        "guns": sp.guns,
        "engines": sp.engines,
        "sensors": sp.sensors,
        "start_range": sp.start_range,
        "preferred": list(sp.preferred),
        "silhouette": sp.silhouette,
        "accent": sp.accent or "#ff7a5c",
        "weapon_style": sp.weapon_style,
    }


def dock_view(s: CampaignState, cc: CampaignConfig) -> dict[str, Any]:
    """M2 to M9, J1: what the station sells and offers today."""
    here = s.here
    st = cc.stations[here]
    r = cc.rules
    refused = eco.docking_refused(s, cc, here)
    d: dict[str, Any] = {
        "id": here,
        "name": st.name,
        "faction": st.faction,
        "text": st.text,
        "services": [] if refused else list(st.services),
        "refused": refused,
        "offers": [_contract(c, cc) for c in s.offers.get(here, [])],
        "launchable": [c.id for c in s.jobs if c.site == here],
        "gates": dock_gates(s, cc),  # G2, G4
    }
    if refused:
        return d
    if "market" in st.services:
        d["market"] = {
            g: {"buy": eco.buy_price(s, cc, here, g), "sell": eco.sell_price(s, cc, here, g), "name": cc.goods[g].name} for g in st.goods
        }
    if "fuel" in st.services:
        d["fuel_price"] = round(eco.fuel_price(s, cc, here), 2)
        room = eco.fuel_max(s, cc) - s.ship.fuel
        d["fill_cost"] = eco.fuel_cost(s, cc, here, room)
    if "repair" in st.services:
        d["repair_price"] = eco.repair_cost(s, cc, here, 1)
        d["repair_all"] = eco.repair_cost(s, cc, here, eco.hull_max(s, cc) - s.ship.hull)
    if "medbay" in st.services:
        d["medbay_price"] = eco.scaled(s, cc, here, r.medbay_price)
    if "hire" in st.services:
        d["hire_price"] = eco.scaled(s, cc, here, r.hire_price)
    if "outfitter" in st.services:
        d["kit_prices"] = {k: eco.scaled(s, cc, here, kit.price) for k, kit in r.kits.items()}
        d["item_price"] = eco.scaled(s, cc, here, r.item_price)
        d["weapon_prices"] = {w: eco.scaled(s, cc, here, p) for w, p in r.weapon_prices.items()}
        d["probe_price"] = eco.scaled(s, cc, here, r.probe_price)
    if "contracts" in st.services or "market" in st.services:
        d["rumour_price"] = eco.scaled(s, cc, here, r.rumour_price)
    if s.charts:
        d["charts_value"] = sum(chart_pay(cc, bid) for bid in s.charts)
        d["charts_rep"] = r.chart_rep * len(s.charts)
    if r.skip_faction is not None and st.faction == r.skip_faction and r.debt_creditor in s.loans:
        d["skip"] = {"owed": s.loans[r.debt_creditor].balance, "cash": max(0, -s.credits), "blocked": skip_blocked(s, cc)}
    if "clinic" in st.services:
        d["clinic"] = [
            {
                "id": u,
                "name": r.augments[u].name,
                "text": r.augments[u].text,
                "price": augment_price(s, cc, here, u),
                "finance": finance_amount(s, cc, here, u),
                "finance_blocked": finance_blocked(s, cc, here, u),
            }
            for u in st.augments
        ]
    if "shipyard" in st.services:
        d["upgrades"] = [
            {
                "id": u,
                **r.upgrades[u].model_dump(),
                "owned": u in s.ship.upgrades,
                "locked": r.upgrades[u].requires is not None and r.upgrades[u].requires not in s.ship.upgrades,
            }
            for u in st.upgrades
        ]
    return d


def routes(s: CampaignState, cc: CampaignConfig) -> list[dict[str, Any]]:
    """Every station's course from here at cruise and burn (for bots and the page)."""
    if s.station is None and s.free_flight is None and s.orbit is None:
        return []
    out = []
    for dest in cc.stations:
        if dest == s.station:
            continue
        for t in cc.rules.throttles:
            p = plot(s, dest, t, cc)
            p["refused"] = eco.docking_refused(s, cc, dest)
            p["affordable"] = p["fuel"] <= s.ship.fuel
            p.update(way_out_preview(s, cc, dest, p))
            out.append(p)
    return out


def way_out_preview(s: CampaignState, cc: CampaignConfig, dest: str, p: dict[str, Any]) -> dict[str, Any]:
    """M8 preview: would the ship, docked at `dest` after this course, still have a way out?
    Counts the wages due on the way and the pay of jobs held at `dest` (assumed won), but
    not strain fuel, encounters or the stranding check's job exemption."""
    r = cc.rules
    arrive = p["arrive"]
    paydays = 0 if arrive < s.next_wage_day else 1 + (arrive - s.next_wage_day) // r.wage_days
    fuel = max(0, s.ship.fuel - p["fuel"] - p.get("strain_fuel", 0))
    credits = s.credits - paydays * r.wage * len(s.living()) + sum(c.pay for c in s.jobs if c.site == dest)
    h = copy.copy(s)
    h.ship = copy.copy(s.ship)
    h.ship.fuel = fuel
    h.station, h.transit, h.free_flight, h.orbit = dest, None, None, None
    h.day, h.credits = arrive, credits
    return {"way_out": has_way_out(h, cc, dest), "arrive_fuel": fuel, "arrive_credits": credits}


def body_routes(s: CampaignState, cc: CampaignConfig) -> list[dict[str, Any]]:
    """Cruise courses to every surveyable body (for bots and the page)."""
    if s.station is None and s.free_flight is None and s.orbit is None:
        return []
    out = []
    for bid, b in cc.bodies.items():
        if not b.surveyable or (s.orbit is not None and s.orbit.body == bid):
            continue
        p = plot_body(s, bid, "cruise", cc)
        p["affordable"] = p["fuel"] <= s.ship.fuel
        out.append(p)
    return out
