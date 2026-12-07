"""Prices and ship numbers (rules M2 to M9, F4). Pure functions of state and config."""

from __future__ import annotations

import math

from .config import CampaignConfig
from .rng import roll
from .state import CampaignState


def rep_factor(s: CampaignState, cc: CampaignConfig, faction: str | None) -> float:
    """F4: good reputation makes a faction's prices lower, bad makes them higher."""
    r = s.rep.get(faction, 0) if faction else 0
    return 1.0 - cc.rules.rep_price * r / 100.0


def drift(s: CampaignState, cc: CampaignConfig, station: str, key: str) -> float:
    """M3: a price moves within ±price_drift, changing every price_period days."""
    period = s.day // cc.rules.price_period
    return 1.0 + (2.0 * roll(s.seed, "price", station, key, period) - 1.0) * cc.rules.price_drift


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


def _upgrades(s: CampaignState, cc: CampaignConfig):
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


def helm(s: CampaignState, cc: CampaignConfig) -> int:
    """B5: helm rating the ship's upgrades add in an engagement."""
    return sum(u.helm for u in _upgrades(s, cc))


def has_scoop(s: CampaignState, cc: CampaignConfig) -> bool:
    return any(u.skim_mult > 0.0 for u in _upgrades(s, cc))


def sensor_arc(s: CampaignState, cc: CampaignConfig) -> int:
    return 3 + sum(u.sensor_arc for u in _upgrades(s, cc))


def hazard_mult(s: CampaignState, cc: CampaignConfig) -> float:
    m = 1.0
    for u in _upgrades(s, cc):
        m *= u.hazard_mult
    return m


def leg_fuel(cc: CampaignConfig, throttle: str, au: float) -> int:
    """T4: fuel for a leg, paid on departure."""
    return math.ceil(au * cc.rules.throttles[throttle].fuel_per_au - 1e-9)


def docking_refused(s: CampaignState, cc: CampaignConfig, station: str) -> bool:
    """F2: a faction refuses docking below dock_rep."""
    f = cc.stations[station].faction
    return f is not None and s.rep.get(f, 0) < cc.rules.dock_rep
