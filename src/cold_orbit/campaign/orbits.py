"""Where bodies are on a given day (rule T1), courses (T2, T3) and orbital mechanics (T6 to T10)."""

from __future__ import annotations

import math
from typing import Any

from .config import Body, CampaignConfig

Vec = tuple[float, float]


class _OrbitalIndex:
    __slots__ = ("bodies", "faction_stations", "massive_bodies", "strain_items", "pos_cache")

    def __init__(self, cc: CampaignConfig) -> None:
        bodies: dict[str, tuple[str | None, float, float, float, float, float, float, float, float, bool]] = {}
        for bid, b in cc.bodies.items():
            direction = -1.0 if b.retrograde else 1.0
            e = b.eccentricity
            semi_minor = b.orbit * math.sqrt(1.0 - e * e)
            has_peri = bool(b.periapsis)
            w = math.radians(b.periapsis) if has_peri else 0.0
            cw = math.cos(w) if has_peri else 1.0
            sw = math.sin(w) if has_peri else 0.0
            bodies[bid] = (
                b.parent,
                b.orbit,
                b.phase,
                direction * 360.0,
                b.period,
                e,
                semi_minor,
                cw,
                sw,
                has_peri,
            )
        self.bodies = bodies
        self.faction_stations: tuple[tuple[str, str], ...] = tuple(
            (s.body, s.faction) for s in cc.stations.values() if s.faction is not None
        )
        mu_sun = cc.rules.solar_mu
        self.massive_bodies: tuple[tuple[str, bool, float], ...] = tuple(
            (bid, b.orbit == 0 and b.parent is None, mu_sun * b.mass_solar)
            for bid, b in cc.bodies.items()
            if b.mass_solar > 0.0
        )
        self.strain_items: tuple[tuple[str, float | None, float | None, str | None, float], ...] = tuple(
            (sid, st.inside_au, st.outside_au, st.near_body, st.radius_au * st.radius_au)
            for sid, st in cc.rules.strains.items()
        )
        self.pos_cache: dict[tuple[str, float], Vec] = {}


_CC_CACHE: dict[int, tuple[CampaignConfig, _OrbitalIndex]] = {}
_CC_CACHE_MAX = 32
_POS_CACHE_MAX = 8192


def _index(cc: CampaignConfig) -> _OrbitalIndex:
    hit = _CC_CACHE.get(id(cc))
    if hit is not None and hit[0] is cc:
        return hit[1]
    if len(_CC_CACHE) >= _CC_CACHE_MAX:
        _CC_CACHE.clear()
    idx = _OrbitalIndex(cc)
    _CC_CACHE[id(cc)] = (cc, idx)
    return idx


def solve_kepler(mean_anomaly: float, eccentricity: float) -> float:
    """Solve Kepler's equation E - e*sin(E) = M for eccentric anomaly E."""
    m = math.remainder(mean_anomaly, math.tau)
    if eccentricity == 0.0:
        return m
    e = eccentricity
    # Danby's initial estimate converges reliably even for high-eccentricity comets.
    ecc = m + 0.85 * e * (1.0 if math.sin(m) >= 0.0 else -1.0)
    for _ in range(12):
        s = math.sin(ecc)
        c = math.cos(ecc)
        f = ecc - e * s - m
        fp = 1.0 - e * c
        fpp = e * s
        step = -f / (fp - 0.5 * f * fpp / fp)
        ecc += step
        if abs(step) < 1e-12:
            break
    return ecc


def position(cc: CampaignConfig, body_id: str, day: float) -> Vec:
    """T1: Keplerian elliptical orbits around the parent (the Sun if none)."""
    idx = _index(cc)
    cache = idx.pos_cache
    key = (body_id, day)
    hit = cache.get(key)
    if hit is not None:
        return hit
    parent, orbit, phase, dir360, period, e, semi_minor, cw, sw, has_peri = idx.bodies[body_id]
    px, py = (0.0, 0.0) if parent is None else position(cc, parent, day)
    if orbit == 0:
        pos = (px, py)
    else:
        m = math.radians(phase + dir360 * day / period)
        ecc = solve_kepler(m, e)
        x_orb = orbit * (math.cos(ecc) - e)
        y_orb = semi_minor * math.sin(ecc)
        if has_peri:
            pos = (px + x_orb * cw - y_orb * sw, py + x_orb * sw + y_orb * cw)
        else:
            pos = (px + x_orb, py + y_orb)
    if len(cache) >= _POS_CACHE_MAX:
        cache.clear()
    cache[key] = pos
    return pos


def station_position(cc: CampaignConfig, station_id: str, day: float) -> Vec:
    return position(cc, cc.stations[station_id].body, day)


def dist(a: Vec, b: Vec) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def lerp(a: Vec, b: Vec, k: float) -> Vec:
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)


def intercept_body(cc: CampaignConfig, start: Vec, body_id: str, day: int, speed: float) -> tuple[int, Vec, float]:
    """T2, T3, S1: whole days to reach `body_id` where it will be on arrival,
    flying straight at `speed` AU a day. Returns (days, arrival point, AU flown)."""
    rules = cc.rules
    days = rules.min_leg_days
    for _ in range(rules.intercept_steps):
        target = position(cc, body_id, day + days)
        need = max(rules.min_leg_days, math.ceil(dist(start, target) / speed - 1e-9))
        if need == days:
            break
        days = need
    target = position(cc, body_id, day + days)
    return days, target, dist(start, target)


def intercept(cc: CampaignConfig, start: Vec, station_id: str, day: int, speed: float) -> tuple[int, Vec, float]:
    """T2, T3: whole days to reach the station's body where it will be on arrival,
    flying straight at `speed` AU a day. Returns (days, arrival point, AU flown)."""
    return intercept_body(cc, start, cc.stations[station_id].body, day, speed)


def region_of(cc: CampaignConfig, p: Vec, day: float) -> tuple[str, str | None]:
    """E2: the region a point is in: faction space (near a body with a faction's station),
    the belt, or open space. Faction space wins over the belt."""
    idx = _index(cc)
    px, py = p
    fs = cc.rules.faction_space
    best_d2 = fs * fs
    best_fac: str | None = None
    for body_id, fac in idx.faction_stations:
        bx, by = position(cc, body_id, day)
        dx = px - bx
        dy = py - by
        d2 = dx * dx + dy * dy
        if d2 <= best_d2 and (best_fac is None or d2 < best_d2):
            best_d2 = d2
            best_fac = fac
    if best_fac is not None:
        return "faction", best_fac
    r = math.hypot(px, py)
    if cc.rules.belt_inner <= r <= cc.rules.belt_outer:
        return "belt", None
    return "open", None


def strains_at(cc: CampaignConfig, p: Vec, day: float) -> list[str]:
    """R1: the strains whose region holds the point `p` on `day`, in config order."""
    idx = _index(cc)
    px, py = p
    r = math.hypot(px, py)
    out = []
    for sid, inside_au, outside_au, near_body, radius_sq in idx.strain_items:
        if inside_au is not None and r >= inside_au:
            continue
        if outside_au is not None and r < outside_au:
            continue
        if near_body is not None:
            bx, by = position(cc, near_body, day)
            dx = px - bx
            dy = py - by
            if dx * dx + dy * dy > radius_sq:
                continue
        out.append(sid)
    return out


def nearest_faction(cc: CampaignConfig, p: Vec, day: float) -> str | None:
    """The faction of the nearest station with one (for "@faction" outside faction space)."""
    idx = _index(cc)
    px, py = p
    best_d2 = math.inf
    best_fac: str | None = None
    for body_id, fac in idx.faction_stations:
        bx, by = position(cc, body_id, day)
        dx = px - bx
        dy = py - by
        d2 = dx * dx + dy * dy
        if d2 < best_d2:
            best_d2 = d2
            best_fac = fac
    return best_fac


def body_velocity(cc: CampaignConfig, body_id: str, day: float) -> Vec:
    """T6: heliocentric Keplerian orbital velocity in AU/day.

    For moons (whose orbits around their parent planet are stretched for legibility),
    returns the root planet's heliocentric orbital velocity so undocking places the ship
    in a stable solar orbit co-moving with that planetary system."""
    b: Body = cc.bodies[body_id]
    while b.parent is not None:
        b = cc.bodies[b.parent]
    if b.orbit == 0:
        return (0.0, 0.0)
    direction = -1.0 if b.retrograde else 1.0
    n = direction * math.tau / b.period  # mean motion (rad/day)
    m = math.radians(b.phase) + n * day
    e = b.eccentricity
    ecc = solve_kepler(m, e)
    s = math.sin(ecc)
    c = math.cos(ecc)
    edot = n / (1.0 - e * c)
    vx_orb = -b.orbit * s * edot
    vy_orb = b.orbit * math.sqrt(1.0 - e * e) * c * edot
    if b.periapsis:
        w = math.radians(b.periapsis)
        cw, sw = math.cos(w), math.sin(w)
        return (vx_orb * cw - vy_orb * sw, vx_orb * sw + vy_orb * cw)
    return (vx_orb, vy_orb)


def station_velocity(cc: CampaignConfig, station_id: str, day: float) -> Vec:
    return body_velocity(cc, cc.stations[station_id].body, day)


def gravity_accel(cc: CampaignConfig, pos: Vec, day: float) -> Vec:
    """T7: Newtonian gravitational acceleration (AU/day^2) from the Sun and massive bodies."""
    idx = _index(cc)
    eps2 = cc.rules.gravity_softening ** 2
    ax, ay = 0.0, 0.0
    px, py = pos
    for bid, is_origin, mu in idx.massive_bodies:
        if is_origin:
            dx, dy = -px, -py
            r2 = dx * dx + dy * dy
            if r2 < 1e-12:
                continue
            inv_r3 = 1.0 / (r2 * math.sqrt(r2))
        else:
            bx, by = position(cc, bid, day)
            dx, dy = bx - px, by - py
            r2 = dx * dx + dy * dy + eps2
            inv_r3 = 1.0 / (r2 * math.sqrt(r2))
        ax += mu * dx * inv_r3
        ay += mu * dy * inv_r3
    return (ax, ay)


def step_orbit_checked(
    cc: CampaignConfig,
    pos: Vec,
    vel: Vec,
    day: float,
    dt: float,
    thrust_accel: Vec = (0.0, 0.0),
) -> tuple[Vec, Vec, float]:
    """T7: advance (pos, vel) by `dt` days using Velocity Verlet, also returning the closest
    heliocentric distance `min_r` reached across all substeps."""
    if dt == 0.0:
        return pos, vel, math.hypot(*pos)
    n_steps = max(1, math.ceil(abs(dt) * cc.rules.fly_substeps))
    h = dt / n_steps
    tx, ty = thrust_accel
    x, y = pos
    vx, vy = vel
    t = day
    min_r = math.hypot(x, y)
    gax, gay = gravity_accel(cc, (x, y), t)
    ax, ay = gax + tx, gay + ty
    for _ in range(n_steps):
        x += vx * h + 0.5 * ax * h * h
        y += vy * h + 0.5 * ay * h * h
        t += h
        r = math.hypot(x, y)
        if r < min_r:
            min_r = r
        gax2, gay2 = gravity_accel(cc, (x, y), t)
        ax2, ay2 = gax2 + tx, gay2 + ty
        vx += 0.5 * (ax + ax2) * h
        vy += 0.5 * (ay + ay2) * h
        ax, ay = ax2, ay2
    return (x, y), (vx, vy), min_r


def step_orbit(
    cc: CampaignConfig,
    pos: Vec,
    vel: Vec,
    day: float,
    dt: float,
    thrust_accel: Vec = (0.0, 0.0),
) -> tuple[Vec, Vec]:
    """T7: advance (pos, vel) by `dt` days under solar/planetary gravity and constant thrust
    using symplectic Velocity Verlet integration."""
    npos, nvel, _ = step_orbit_checked(cc, pos, vel, day, dt, thrust_accel)
    return npos, nvel


def orbital_elements(pos: Vec, vel: Vec, mu: float) -> dict[str, Any]:
    """Osculating heliocentric Keplerian elements from position (AU) and velocity (AU/day)."""
    x, y = pos
    vx, vy = vel
    r = math.hypot(x, y)
    speed = math.hypot(vx, vy)
    if r < 1e-9 or mu <= 0.0:
        return {
            "r": r,
            "speed": speed,
            "energy": 0.0,
            "h": 0.0,
            "e": 0.0,
            "a": None,
            "periapsis_arg": 0.0,
            "perihelion": r,
            "aphelion": None,
            "period": None,
            "escaped": False,
        }
    h = x * vy - y * vx  # specific angular momentum (z-component)
    energy = 0.5 * speed * speed - mu / r
    # Eccentricity vector: e_vec = (v x h_vec) / mu - r_vec / r
    # With h_vec = (0, 0, h), v x h_vec = (vy * h, -vx * h)
    ex = (vy * h) / mu - x / r
    ey = (-vx * h) / mu - y / r
    e = math.hypot(ex, ey)
    periapsis_arg = math.atan2(ey, ex) if e > 1e-9 else 0.0
    escaped = energy >= 0.0 or e >= 1.0
    if abs(energy) < 1e-12:
        a = None
        perihelion = 0.5 * h * h / mu
        aphelion = None
        period = None
    else:
        a = -mu / (2.0 * energy)
        perihelion = a * (1.0 - e) if not escaped else abs(a) * (e - 1.0)
        aphelion = a * (1.0 + e) if not escaped else None
        period = math.tau * math.sqrt((a ** 3) / mu) if not escaped and a > 0.0 else None
    return {
        "r": r,
        "speed": speed,
        "energy": energy,
        "h": h,
        "e": e,
        "a": a,
        "periapsis_arg": periapsis_arg,
        "perihelion": max(0.0, perihelion),
        "aphelion": aphelion,
        "period": period,
        "escaped": escaped,
    }
