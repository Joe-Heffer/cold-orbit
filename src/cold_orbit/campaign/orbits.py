"""Where bodies are on a given day (rule T1) and courses between them (T2, T3)."""

from __future__ import annotations

import math

from .config import Body, CampaignConfig

Vec = tuple[float, float]


def position(cc: CampaignConfig, body_id: str, day: float) -> Vec:
    """T1: circular orbits around the parent (the Sun if none)."""
    b: Body = cc.bodies[body_id]
    px, py = (0.0, 0.0) if b.parent is None else position(cc, b.parent, day)
    if b.orbit == 0:
        return (px, py)
    a = math.radians(b.phase + 360.0 * day / b.period)
    return (px + b.orbit * math.cos(a), py + b.orbit * math.sin(a))


def station_position(cc: CampaignConfig, station_id: str, day: float) -> Vec:
    return position(cc, cc.stations[station_id].body, day)


def dist(a: Vec, b: Vec) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def lerp(a: Vec, b: Vec, k: float) -> Vec:
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)


def intercept(cc: CampaignConfig, start: Vec, station_id: str, day: int, speed: float) -> tuple[int, Vec, float]:
    """T2, T3: whole days to reach the station's body where it will be on arrival,
    flying straight at `speed` AU a day. Returns (days, arrival point, AU flown)."""
    rules = cc.rules
    days = rules.min_leg_days
    for _ in range(rules.intercept_steps):
        target = station_position(cc, station_id, day + days)
        need = max(rules.min_leg_days, math.ceil(dist(start, target) / speed - 1e-9))
        if need == days:
            break
        days = need
    target = station_position(cc, station_id, day + days)
    return days, target, dist(start, target)


def region_of(cc: CampaignConfig, p: Vec, day: float) -> tuple[str, str | None]:
    """E2: the region a point is in: faction space (near a body with a faction's station),
    the belt, or open space. Faction space wins over the belt."""
    best: tuple[float, str] | None = None
    for s in cc.stations.values():
        if s.faction is None:
            continue
        d = dist(p, position(cc, s.body, day))
        if d <= cc.rules.faction_space and (best is None or d < best[0]):
            best = (d, s.faction)
    if best is not None:
        return "faction", best[1]
    r = math.hypot(*p)
    if cc.rules.belt_inner <= r <= cc.rules.belt_outer:
        return "belt", None
    return "open", None


def nearest_faction(cc: CampaignConfig, p: Vec, day: float) -> str | None:
    """The faction of the nearest station with one (for "@faction" outside faction space)."""
    best: tuple[float, str] | None = None
    for s in cc.stations.values():
        if s.faction is None:
            continue
        d = dist(p, position(cc, s.body, day))
        if best is None or d < best[0]:
            best = (d, s.faction)
    return best[1] if best else None
