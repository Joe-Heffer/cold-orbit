"""World traffic (rules W1 to W6, docs/campaign-rules.md). Presentation only.

Other craft fly between stations and circle their bodies, crews pass through colony bases
and the news reports arrivals and price moves. All of it is a pure function of the hidden
campaign seed and the day: nothing here is stored in `CampaignState`, nothing changes a
rule, and encounters are still rolled by E1 to E3. The page and the views get the craft,
never the seed.
"""

from __future__ import annotations

import math
from typing import Any

from .config import CampaignConfig, Traffic, TrafficClass
from .economy import drift_in
from .orbits import dist, intercept, lerp, station_position
from .rng import pick, roll
from .state import CampaignState

# Epoch schedules are cached per config and seed: the page asks for the same epochs again
# and again as the clock runs. Each entry keeps its config alive, so `id(cc)` stays unique.
_CACHE: dict[tuple, tuple[CampaignConfig, Any]] = {}
_CACHE_MAX = 4096


def _cached(cc: CampaignConfig, key: tuple, make):
    k = (id(cc), *key)
    hit = _CACHE.get(k)
    if hit is not None and hit[0] is cc:
        return hit[1]
    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.clear()
    val = make()
    _CACHE[k] = (cc, val)
    return val


def _root_orbit(cc: CampaignConfig, body: str) -> float:
    """The semi-major axis of the body's top-level ancestor (its own for a planet)."""
    b = cc.bodies[body]
    while b.parent is not None and cc.bodies[b.parent].orbit > 0:
        b = cc.bodies[b.parent]
    return b.orbit


def _reach(cc: CampaignConfig, body: str) -> float:
    """The farthest the body gets from the Sun, in AU."""
    out = 0.0
    b = cc.bodies[body]
    while True:
        out += b.orbit * (1.0 + b.eccentricity)
        if b.parent is None:
            return out
        b = cc.bodies[b.parent]


def _faction_name(cc: CampaignConfig, t: Traffic, faction: str | None) -> str:
    return cc.factions[faction].short if faction else t.independent


def _ports(cc: CampaignConfig) -> list[str]:
    """W1: stations craft fly between: those that sell fuel."""
    return [k for k, s in cc.stations.items() if "fuel" in s.services]


def lanes(cc: CampaignConfig, cls: str) -> tuple[list[tuple[str, str]], list[float]]:
    """W1: every ordered pair of ports this class flies between, with its weight."""

    def make():
        t = cc.traffic
        c = t.classes[cls]
        ports = [p for p in _ports(cc) if not c.needs or set(c.needs) & set(cc.stations[p].services)]
        out, weights = [], []
        for a in ports:
            for b in ports:
                if a == b:
                    continue
                sa, sb = cc.stations[a], cc.stations[b]
                same = sa.faction is not None and sa.faction == sb.faction
                if c.same_faction_only and not same:
                    continue
                gap = abs(_root_orbit(cc, sa.body) - _root_orbit(cc, sb.body))
                w = sa.traffic * sb.traffic * (c.same_faction if same else 1.0)
                w /= (gap + t.distance_scale) ** t.distance_power
                if w > 0:
                    out.append((a, b))
                    weights.append(w)
        return out, weights

    return _cached(cc, ("lanes", cls), make)


def _max_leg(cc: CampaignConfig, c: TrafficClass) -> int:
    """W2: an upper bound on any leg's days for this class, so a query knows how far back to look."""
    reach = max((_reach(cc, cc.stations[p].body) for p in _ports(cc)), default=0.0)
    slowest = c.speed * (1.0 - cc.traffic.speed_spread / 2)
    return math.ceil(2.0 * reach / slowest) + cc.rules.min_leg_days + 1


def _cargo(cc: CampaignConfig, c: TrafficClass, origin: str, dest: str) -> str:
    """W2: the class's fixed cargo, or the good with the best price margin from origin to dest."""
    if c.cargo or not c.goods:
        return c.cargo or "general freight"
    so, sd = cc.stations[origin], cc.stations[dest]
    best = max(c.goods, key=lambda g: (sd.goods.get(g, 1.0) / so.goods.get(g, 1.0), g))
    return cc.goods[best].name.lower()


def _hull_name(t: Traffic, c: TrafficClass, seed: int, *keys: object) -> str:
    first = pick(seed, list(t.hull_first), None, "traffic-name", *keys, 0)
    second = pick(seed, list(t.hull_second), None, "traffic-name", *keys, 1)
    return f"{c.prefix} {first} {second}".strip()


def _epoch(cc: CampaignConfig, seed: int, cls: str, epoch: int) -> list[dict[str, Any]]:
    """W2: the flights a class launches in one epoch."""

    def make():
        t = cc.traffic
        c = t.classes[cls]
        ls, ws = lanes(cc, cls)
        if not ls:
            return []
        out = []
        for i in range(c.per_epoch):
            origin, dest = pick(seed, ls, ws, "traffic", cls, epoch, i, "lane")
            depart = epoch * t.epoch_days + int(roll(seed, "traffic", cls, epoch, i, "day") * t.epoch_days)
            speed = c.speed * (1.0 + (roll(seed, "traffic", cls, epoch, i, "speed") - 0.5) * t.speed_spread)
            start = station_position(cc, origin, depart)
            days, target, _ = intercept(cc, start, dest, depart, speed)
            faction = cc.stations[origin].faction
            out.append(
                {
                    "id": f"{cls}-{epoch}-{i}",
                    "name": _hull_name(t, c, seed, cls, epoch, i),
                    "cls": cls,
                    "faction": faction,
                    "origin": origin,
                    "dest": dest,
                    "depart": depart,
                    "arrive": depart + days,
                    "from": [start[0], start[1]],
                    "to": [target[0], target[1]],
                    "cargo": _cargo(cc, c, origin, dest),
                }
            )
        return out

    return _cached(cc, ("epoch", seed, cls, epoch), make)


def flights_between(cc: CampaignConfig, seed: int, d0: float, d1: float) -> list[dict[str, Any]]:
    """W2: every flight in the air at some time in [d0, d1], oldest departure first."""
    t = cc.traffic
    if t is None:
        return []
    out = []
    for cls, c in t.classes.items():
        if c.kind != "lane" or c.per_epoch == 0:
            continue
        first = math.floor((d0 - _cached(cc, ("maxleg", cls), lambda c=c: _max_leg(cc, c))) / t.epoch_days)
        last = math.floor(d1 / t.epoch_days)
        for e in range(first, last + 1):
            for f in _epoch(cc, seed, cls, e):
                if f["depart"] <= d1 and f["arrive"] >= d0:
                    out.append(f)
    out.sort(key=lambda f: (f["depart"], f["id"]))
    return out


def flight_position(f: dict[str, Any], day: float) -> tuple[float, float]:
    """W2: where a flight is on a day, along its straight course."""
    k = min(1.0, max(0.0, (day - f["depart"]) / max(1, f["arrive"] - f["depart"])))
    return lerp(tuple(f["from"]), tuple(f["to"]), k)


def locals_for(cc: CampaignConfig, seed: int) -> list[dict[str, Any]]:
    """W3: craft that circle each port's body: tugs, shuttles. The page animates them."""
    t = cc.traffic
    if t is None:
        return []

    def make():
        out = []
        for sid in _ports(cc):
            st = cc.stations[sid]
            for cls, c in t.classes.items():
                if c.kind != "local":
                    continue
                for i in range(c.per_station):
                    lo, hi = c.period_s
                    out.append(
                        {
                            "id": f"{cls}-{sid}-{i}",
                            "name": _hull_name(t, c, seed, cls, sid, i),
                            "cls": cls,
                            "faction": st.faction,
                            "station": sid,
                            "body": st.body,
                            "period_s": round(lo + (hi - lo) * roll(seed, "traffic", cls, sid, i, "period"), 2),
                            "phase": round(roll(seed, "traffic", cls, sid, i, "phase") * math.tau, 4),
                            "ring": round(roll(seed, "traffic", cls, sid, i, "ring"), 4),
                            "dir": 1 if roll(seed, "traffic", cls, sid, i, "dir") < 0.5 else -1,
                        }
                    )
        return out

    return _cached(cc, ("locals", seed), make)


def _fmt(cc: CampaignConfig, template: str, f: dict[str, Any], here: str | None = None) -> str:
    t = cc.traffic
    return template.format(
        ship=f["name"],
        origin=cc.stations[f["origin"]].name,
        dest=cc.stations[f["dest"]].name,
        cargo=f["cargo"].capitalize() if template.startswith("{cargo}") else f["cargo"],
        faction=_faction_name(cc, t, f["faction"]),
        station=cc.stations[here].name if here else "",
    )


def station_board(cc: CampaignConfig, seed: int, station: str, day: int) -> dict[str, list[dict[str, Any]]]:
    """W5: arrivals and departures at a station within `board_days` of the day."""
    t = cc.traffic
    if t is None:
        return {"arrivals": [], "departures": []}
    lo, hi = max(day - t.board_days, cc.rules.start_day), day + t.board_days
    arrivals, departures = [], []
    for f in flights_between(cc, seed, lo, hi):
        c = t.classes[f["cls"]]
        row = {"id": f["id"], "name": f["name"], "cls": f["cls"], "class_name": c.name, "faction": f["faction"], "cargo": f["cargo"]}
        if f["dest"] == station and lo <= f["arrive"] <= hi:
            status = "Arrived" if f["arrive"] < day else "Docking" if f["arrive"] == day else "Due"
            arrivals.append({**row, "day": f["arrive"], "other": f["origin"], "other_name": cc.stations[f["origin"]].name, "status": status})
        if f["origin"] == station and lo <= f["depart"] <= hi:
            status = "Departed" if f["depart"] < day else "Boarding" if f["depart"] == day else "Scheduled"
            departures.append({**row, "day": f["depart"], "other": f["dest"], "other_name": cc.stations[f["dest"]].name, "status": status})
    arrivals.sort(key=lambda r: (r["day"], r["id"]))
    departures.sort(key=lambda r: (r["day"], r["id"]))
    return {"arrivals": arrivals, "departures": departures}


def docked_crew(cc: CampaignConfig, seed: int, station: str, day: int) -> list[dict[str, Any]]:
    """W4: crew of craft in port on the day (arrived within `layover_days`, or leaving within it)."""
    t = cc.traffic
    if t is None or t.crowd_max == 0:
        return []
    lay = t.layover_days
    seen, out = set(), []
    for f in flights_between(cc, seed, day - lay, day + lay):
        c = t.classes[f["cls"]]
        if not c.visits or f["id"] in seen:
            continue
        if f["dest"] == station and day - lay <= f["arrive"] <= day:
            lines, leaves = t.arriving_lines, f["arrive"] + lay
        elif f["origin"] == station and day <= f["depart"] <= day + lay:
            lines, leaves = t.leaving_lines, f["depart"]
        else:
            continue
        seen.add(f["id"])
        k = ("traffic-crew", f["id"])
        first = pick(seed, list(t.crew_first), None, *k, "first")
        last = pick(seed, list(t.crew_last), None, *k, "last")
        role = pick(seed, list(t.crew_roles), None, *k, "role")
        i = int(roll(seed, *k, "line") * len(lines))
        said = [lines[(i + j) % len(lines)] for j in range(min(2, len(lines)))]
        out.append(
            {
                "id": f["id"],
                "name": f"{first} {last}",
                "role": role,
                "ship": f["name"],
                "faction": f["faction"],
                "leaves": leaves,
                "lines": [_fmt(cc, line, f, station) for line in said],
            }
        )
    out.sort(key=lambda p: roll(seed, "traffic-crowd", station, day, p["id"]))
    return out[: t.crowd_max]


def news(s: CampaignState, cc: CampaignConfig) -> list[dict[str, Any]]:
    """W6: recent arrivals and departures of note, big price moves and nearby chatter, newest first."""
    from .explore import ship_position

    t = cc.traffic
    if t is None:
        return []
    day, seed = s.day, s.seed
    d0 = max(day - t.news_days, cc.rules.start_day)  # nothing from before the campaign began
    items: list[tuple[int, int, dict[str, Any]]] = []
    for f in flights_between(cc, seed, d0, day):
        c = t.classes[f["cls"]]
        if c.news_arrive and d0 <= f["arrive"] <= day:
            items.append((f["arrive"], 1, {"day": f["arrive"], "kind": "arrival", "faction": f["faction"], "text": _fmt(cc, c.news_arrive, f)}))
        if c.news_depart and d0 <= f["depart"] <= day:
            items.append((f["depart"], 0, {"day": f["depart"], "kind": "departure", "faction": f["faction"], "text": _fmt(cc, c.news_depart, f)}))
    # W6: the biggest price move at each market when prices change (M3)
    period = cc.rules.price_period
    if t.market_up and t.market_down:
        for p in range(max(1, math.ceil(max(d0, 1) / period)), day // period + 1):
            for sid, st in cc.stations.items():
                if "market" not in st.services or not st.goods:
                    continue
                moves = [(drift_in(seed, cc, sid, g, p) / drift_in(seed, cc, sid, g, p - 1) - 1.0, g) for g in st.goods]
                move, g = max(moves, key=lambda m: (abs(m[0]), m[1]))
                if abs(move) >= t.market_news_min:
                    text = (t.market_up if move > 0 else t.market_down).format(
                        good=cc.goods[g].name, pct=round(abs(move) * 100), station=st.name
                    )
                    items.append((p * period, 2, {"day": p * period, "kind": "market", "faction": st.faction, "text": text}))
    # W6: chatter from craft passing the ship in flight
    if s.station is None and t.chatter:
        here = ship_position(s, cc)
        for f in flights_between(cc, seed, day, day):
            if dist(flight_position(f, day), here) <= t.chatter_au:
                line = t.chatter[int(roll(seed, "traffic-chatter", f["id"], day) * len(t.chatter))]
                items.append((day, 3, {"day": day, "kind": "chatter", "faction": f["faction"], "text": _fmt(cc, line, f)}))
    items.sort(key=lambda x: (-x[0], -x[1], x[2]["text"]))
    return [x[2] for x in items[: t.news_max]]


def world_view(s: CampaignState, cc: CampaignConfig) -> dict[str, Any]:
    """W5, W6: the traffic the page draws, the board where the ship is docked, and the news."""
    t = cc.traffic
    if t is None:
        return {"flights": [], "locals": [], "board": None, "news": []}
    return {
        "flights": flights_between(cc, s.seed, s.day - 1, s.day + t.lookahead_days),
        "locals": locals_for(cc, s.seed),
        "board": station_board(cc, s.seed, s.station, s.day) if s.station is not None else None,
        "news": news(s, cc),
    }


def class_info(cc: CampaignConfig) -> dict[str, Any]:
    """W1: what the page needs to draw each class of craft."""
    t = cc.traffic
    if t is None:
        return {"classes": {}, "independent": "Independent", "independent_colour": "#9aa3b2"}
    return {
        "classes": {k: {"name": c.name, "kind": c.kind, "glyph": c.glyph, "size": c.size, "colour": c.colour} for k, c in t.classes.items()},
        "independent": t.independent,
        "independent_colour": t.independent_colour,
    }
