"""Prices and ship numbers (rules M2 to M9, F4). Pure functions of state and config."""

from __future__ import annotations

import math

from .config import CampaignConfig, Upgrade
from .orbits import Vec, strains_at
from .rng import roll
from .state import CampaignState


def rep_factor(s: CampaignState, cc: CampaignConfig, faction: str | None) -> float:
    """F4: good reputation makes a faction's prices lower, bad makes them higher."""
    r = s.rep.get(faction, 0) if faction else 0
    return 1.0 - cc.rules.rep_price * r / 100.0


def drift(s: CampaignState, cc: CampaignConfig, station: str, key: str) -> float:
    """M3: a price moves within ±price_drift, changing every price_period days."""
    return drift_in(s.seed, cc, station, key, s.day // cc.rules.price_period)


def drift_in(seed: int, cc: CampaignConfig, station: str, key: str, period: int) -> float:
    """M3: the drift of one price in one price period."""
    return 1.0 + (2.0 * roll(seed, "price", station, key, period) - 1.0) * cc.rules.price_drift


def buy_price(s: CampaignState, cc: CampaignConfig, station: str, good: str) -> int:
    """M2: what the station charges for one unit."""
    st = cc.stations[station]
    base = cc.goods[good].price * st.goods.get(good, 1.0)
    return max(1, round(base * drift(s, cc, station, good) * rep_factor(s, cc, st.faction)))


def sell_price(s: CampaignState, cc: CampaignConfig, station: str, good: str) -> int:
    """M3: what the station pays for one unit."""
    return max(1, math.floor(buy_price(s, cc, station, good) * (1.0 - cc.rules.sell_spread)))


def fuel_price(s: CampaignState, cc: CampaignConfig, station: str) -> float:
    st = cc.stations[station]
    return st.fuel_price * drift(s, cc, station, "fuel") * rep_factor(s, cc, st.faction)


def fuel_cost(s: CampaignState, cc: CampaignConfig, station: str, units: int) -> int:
    return math.ceil(units * fuel_price(s, cc, station) - 1e-9)


def repair_cost(s: CampaignState, cc: CampaignConfig, station: str, points: int) -> int:
    st = cc.stations[station]
    return math.ceil(points * cc.rules.repair_price * rep_factor(s, cc, st.faction) - 1e-9)


def scaled(s: CampaignState, cc: CampaignConfig, station: str, price: int) -> int:
    """M6, C5, C6: outfitter, medbay and hiring prices move with reputation only."""
    return math.ceil(price * rep_factor(s, cc, cc.stations[station].faction) - 1e-9)


def _upgrades(s: CampaignState, cc: CampaignConfig) -> list[Upgrade]:
    return [cc.rules.upgrades[u] for u in s.ship.upgrades]


def fuel_max(s: CampaignState, cc: CampaignConfig) -> int:
    return cc.rules.fuel_max + sum(u.fuel_max for u in _upgrades(s, cc))


def hull_max(s: CampaignState, cc: CampaignConfig) -> int:
    return cc.rules.hull_max + sum(u.hull_max for u in _upgrades(s, cc))


def cargo_max(s: CampaignState, cc: CampaignConfig) -> int:
    return cc.rules.cargo_max + sum(u.cargo_max for u in _upgrades(s, cc))


def speed(s: CampaignState, cc: CampaignConfig, throttle: str) -> float:
    m = 1.0
    for u in _upgrades(s, cc):
        m *= u.speed_mult
    return cc.rules.throttles[throttle].speed * m


def manual_thrust(s: CampaignState, cc: CampaignConfig, burn: bool = False) -> float:
    """T8: maximum manual thrust acceleration (AU/day^2), boosted by drive upgrades and hard burn."""
    m = 1.0
    for u in _upgrades(s, cc):
        m *= u.speed_mult
    base = cc.rules.manual_thrust * m
    return base * cc.rules.manual_burn_mult if burn else base


def evade(s: CampaignState, cc: CampaignConfig) -> float:
    return sum(u.evade for u in _upgrades(s, cc))


def station_bonus(s: CampaignState, cc: CampaignConfig, station: str) -> int:
    """B5: upgrade bonus for a battle station (helm, guns, engines, sensors)."""
    if station not in ("helm", "guns", "engines", "sensors"):
        return 0
    return sum(int(getattr(u, station, 0)) for u in _upgrades(s, cc))


def helm(s: CampaignState, cc: CampaignConfig) -> int:
    """B5: helm rating the ship's upgrades add in an engagement."""
    return station_bonus(s, cc, "helm")


def battle_heat_max(s: CampaignState, cc: CampaignConfig) -> int:
    """B8: maximum battle heat before scram, including radiator upgrades."""
    base = cc.rules.battle.heat_max if cc.rules.battle else 0
    return base + sum(u.heat_max for u in _upgrades(s, cc))


def has_scoop(s: CampaignState, cc: CampaignConfig) -> bool:
    return any(u.skim_mult > 0.0 for u in _upgrades(s, cc))


def sensor_arc(s: CampaignState, cc: CampaignConfig) -> int:
    return 3 + sum(u.sensor_arc for u in _upgrades(s, cc))


def hazard_mult(s: CampaignState, cc: CampaignConfig) -> float:
    m = 1.0
    for u in _upgrades(s, cc):
        m *= u.hazard_mult
    return m


def strain_mult(s: CampaignState, cc: CampaignConfig, strain: str) -> float:
    """R3: the product of the fitted upgrades' multipliers for the strain's trait."""
    trait = cc.rules.strains[strain].trait
    m = 1.0
    for u in _upgrades(s, cc):
        m *= u.traits.get(trait, 1.0)
    return m


def strain_day(s: CampaignState, cc: CampaignConfig, strains: list[str], day: int) -> tuple[int, int]:
    """R2, R3: whole hull and fuel lost on `day` to these strains. Fractional rates are
    spread over days without chance: day d costs floor(rate * (d + 1)) - floor(rate * d)."""
    hull = fuel = 0
    for sid in strains:
        st = cc.rules.strains[sid]
        m = strain_mult(s, cc, sid)
        for rate, acc in ((st.hull_per_day * m, "h"), (st.fuel_per_day * m, "f")):
            if rate <= 0:
                continue
            n = math.floor(rate * (day + 1) + 1e-9) - math.floor(rate * day + 1e-9)
            if acc == "h":
                hull += n
            else:
                fuel += n
    return hull, fuel


def covered(s: CampaignState, cc: CampaignConfig) -> dict[str, float]:
    """R5: each strain's multiplier for this ship (1 bare, 0 cancelled)."""
    return {sid: strain_mult(s, cc, sid) for sid in cc.rules.strains}


NO_STRAIN = {"strain_hull": 0, "strain_fuel": 0, "strains": [], "strain_fatal": False, "strain_dry": False}


def strain_preview(s: CampaignState, cc: CampaignConfig, start: Vec, target: Vec, days: int, fuel: int) -> dict:
    """R5: hull and fuel a straight leg of `days` days (costing `fuel` to start) would lose
    to strains, sampled day by day as the leg flies; flags a leg that would break the hull
    or end with an empty tank."""
    strains = cc.rules.strains
    if not strains or days <= 0:
        return dict(NO_STRAIN)
    rates = {sid: (st.hull_per_day * m, st.fuel_per_day * m) for sid, st in strains.items() for m in (strain_mult(s, cc, sid),)}
    hull = drain = 0
    seen: list[str] = []
    seen_set: set[str] = set()
    sx, sy = start
    dx_t = target[0] - sx
    dy_t = target[1] - sy
    base_day = s.day
    for k in range(1, days + 1):
        p = (sx + dx_t * k / days, sy + dy_t * k / days)
        day = base_day + k
        ids = strains_at(cc, p, day)
        if not ids:
            continue
        for sid in ids:
            hr, fr = rates[sid]
            if hr > 0:
                hull += math.floor(hr * (day + 1) + 1e-9) - math.floor(hr * day + 1e-9)
            if fr > 0:
                drain += math.floor(fr * (day + 1) + 1e-9) - math.floor(fr * day + 1e-9)
            if sid not in seen_set:
                seen_set.add(sid)
                seen.append(sid)
    return {
        "strain_hull": hull,
        "strain_fuel": drain,
        "strains": seen,
        "strain_fatal": hull >= s.ship.hull,
        "strain_dry": drain > 0 and fuel + drain >= s.ship.fuel,
    }


def leg_fuel(cc: CampaignConfig, throttle: str, au: float) -> int:
    """T4: fuel for a leg, paid on departure."""
    return math.ceil(au * cc.rules.throttles[throttle].fuel_per_au - 1e-9)


def docking_refused(s: CampaignState, cc: CampaignConfig, station: str) -> bool:
    """F2: a faction refuses docking below dock_rep."""
    f = cc.stations[station].faction
    return f is not None and s.rep.get(f, 0) < cc.rules.dock_rep
