"""World traffic (rules W1 to W6, docs/campaign-rules.md). Presentation only.

Other craft fly between stations and circle their bodies, crews pass through colony bases
and the news reports arrivals and price moves. All of it is a pure function of the hidden
campaign seed and the day: nothing here is stored in `CampaignState`, nothing changes a
rule, and encounters are still rolled by E1 to E3. The page and the views get the craft,
never the seed.
"""

from __future__ import annotations

import bisect
import math
import re
from collections.abc import Callable
from typing import Any, TypeVar

from .config import CampaignConfig, Traffic, TrafficClass
from .economy import drift_in
from .explore import ship_position
from .orbits import dist, intercept, lerp, station_position
from .rng import pick, roll
from .state import CampaignState

# Lanes, names and each craft's voyages are cached per config and seed: the page asks for the
# same days again and again as the clock runs, and a craft's voyages are only ever extended.
# Each entry keeps its config alive, so `id(cc)` stays unique.
T = TypeVar("T")
_CACHE: dict[tuple, tuple[CampaignConfig, Any]] = {}
_CACHE_MAX = 4096


def _need_traffic(cc: CampaignConfig) -> Traffic:
    """The traffic table; callers only run when the campaign defines one."""
    assert cc.traffic is not None, "this campaign has no traffic"
    return cc.traffic


def _cached(cc: CampaignConfig, key: tuple, make: Callable[[], T]) -> T:
    k = (id(cc), *key)
    hit = _CACHE.get(k)
    if hit is not None and hit[0] is cc:
        return hit[1]  # type: ignore[no-any-return]  # stored by the same key with the same type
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


def _faction_name(cc: CampaignConfig, t: Traffic, faction: str | None) -> str:
    return cc.factions[faction].short if faction else t.independent


def _ports(cc: CampaignConfig) -> list[str]:
    """W1: stations craft fly between: those that sell fuel."""
    return [k for k, s in cc.stations.items() if "fuel" in s.services]


def lanes(cc: CampaignConfig, cls: str) -> tuple[list[tuple[str, str]], list[float]]:
    """W1: every ordered pair of ports this class flies between, with its weight."""

    def make() -> tuple[list[tuple[str, str]], list[float]]:
        t = _need_traffic(cc)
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


def _cargo(cc: CampaignConfig, c: TrafficClass, origin: str, dest: str) -> str:
    """W2: the class's fixed cargo, or the good with the best price margin from origin to dest."""
    if c.cargo or not c.goods:
        return c.cargo or "general freight"
    so, sd = cc.stations[origin], cc.stations[dest]
    best = max(c.goods, key=lambda g: (sd.goods.get(g, 1.0) / so.goods.get(g, 1.0), g))
    return cc.goods[best].name.lower()


def _hulls(cc: CampaignConfig) -> list[tuple[str, str]]:
    """W2, W3: every named craft as (class, hull id): lane fleets first, then local craft."""
    t = _need_traffic(cc)
    out = [(cls, f"{cls}-{h}") for cls, c in t.classes.items() if c.kind == "lane" for h in range(c.fleet)]
    out += [
        (cls, f"{cls}-{sid}-{i}") for sid in _ports(cc) for cls, c in t.classes.items() if c.kind == "local" for i in range(c.per_station)
    ]
    return out


def _names(cc: CampaignConfig, seed: int) -> dict[str, str]:
    """W2: a different name for every craft, while the word lists last."""

    def make() -> dict[str, str]:
        t = _need_traffic(cc)
        words = sorted(((a, b) for a in t.hull_first for b in t.hull_second), key=lambda w: roll(seed, "traffic-name", *w))
        return {
            hid: f"{t.classes[cls].prefix} {words[i % len(words)][0]} {words[i % len(words)][1]}".strip()
            for i, (cls, hid) in enumerate(_hulls(cc))
        }

    return _cached(cc, ("names", seed), make)


def _routes(cc: CampaignConfig, cls: str) -> dict[str, tuple[list[str], list[float]]]:
    """W1: the lanes out of each port for a class."""

    def make() -> dict[str, tuple[list[str], list[float]]]:
        out: dict[str, tuple[list[str], list[float]]] = {}
        for (a, b), w in zip(*lanes(cc, cls), strict=True):
            dests, ws = out.setdefault(a, ([], []))
            dests.append(b)
            ws.append(w)
        return out

    return _cached(cc, ("routes", cls), make)


def _voyages(cc: CampaignConfig, seed: int, cls: str, h: int, until: float) -> dict[str, Any]:
    """W2: one craft's voyages in order, extended until one departs after `until`.

    A craft starts `warmup_days` before the campaign at a port picked by the weight of the
    lanes out of it. Each voyage picks a lane out of the port it is in, lays over between
    `layover_min` and `layover_max` days and flies a straight intercept course (as T2)."""
    t = _need_traffic(cc)
    c = t.classes[cls]
    hid = f"{cls}-{h}"
    routes = _routes(cc, cls)

    def make() -> dict[str, Any]:
        homes = sorted(routes)
        if not homes:
            return {"list": [], "arrives": [], "home": None, "port": None, "free": 0, "done": True}
        home = pick(seed, homes, [sum(routes[p][1]) for p in homes], "traffic-home", hid)
        return {
            "list": [],
            "arrives": [],
            "home": home,
            "port": home,
            "free": cc.rules.start_day - t.warmup_days,
            "done": False,
        }

    st = _cached(cc, ("voyages", seed, hid), make)
    vs = st["list"]
    arrives = st["arrives"]
    while not st["done"] and (not vs or vs[-1]["depart"] <= until):
        k = len(vs)
        port = st["port"]
        dests, ws = routes.get(port, ([], []))
        if not dests:
            st["done"] = True
            break
        dest = pick(seed, dests, ws, "traffic", hid, k, "lane")
        span = t.layover_max - t.layover_min + 1
        depart = st["free"] + t.layover_min + int(roll(seed, "traffic", hid, k, "layover") * span)
        speed = c.speed * (1.0 + (roll(seed, "traffic", hid, k, "speed") - 0.5) * t.speed_spread)
        start = station_position(cc, port, depart)
        days, target, _ = intercept(cc, start, dest, depart, speed)
        arrive = depart + days
        vs.append(
            {
                "id": f"{hid}-{k}",
                "hull": hid,
                "name": _names(cc, seed)[hid],
                "cls": cls,
                "faction": cc.stations[st["home"]].faction,
                "origin": port,
                "dest": dest,
                "depart": depart,
                "arrive": arrive,
                "from": [start[0], start[1]],
                "to": [target[0], target[1]],
                "cargo": _cargo(cc, c, port, dest),
            }
        )
        arrives.append(arrive)
        st["port"], st["free"] = dest, arrive
    return st


def _fleets(cc: CampaignConfig) -> list[tuple[str, int]]:
    return _cached(
        cc,
        ("fleets",),
        lambda: [(cls, h) for cls, c in _need_traffic(cc).classes.items() if c.kind == "lane" for h in range(c.fleet)],
    )


def flights_between(cc: CampaignConfig, seed: int, d0: float, d1: float) -> list[dict[str, Any]]:
    """W2: every voyage in the air at some time in [d0, d1], earliest departure first."""
    if cc.traffic is None:
        return []

    def make() -> list[dict[str, Any]]:
        out = []
        for cls, h in _fleets(cc):
            st = _voyages(cc, seed, cls, h, d1)
            vs = st["list"]
            arrives = st["arrives"]
            i = bisect.bisect_left(arrives, d0)
            n = len(vs)
            while i < n:
                f = vs[i]
                if f["depart"] > d1:
                    break
                out.append(f)
                i += 1
        out.sort(key=lambda f: (f["depart"], f["id"]))
        return out

    return list(_cached(cc, ("flights_between", seed, d0, d1), make))


def flight_position(f: dict[str, Any], day: float) -> tuple[float, float]:
    """W2: where a flight is on a day, along its straight course."""
    k = min(1.0, max(0.0, (day - f["depart"]) / max(1, f["arrive"] - f["depart"])))
    return lerp(tuple(f["from"]), tuple(f["to"]), k)


def locals_for(cc: CampaignConfig, seed: int) -> list[dict[str, Any]]:
    """W3: craft that circle each port's body: tugs, shuttles. The page animates them."""
    t = cc.traffic
    if t is None:
        return []

    def make() -> list[dict[str, Any]]:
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
                            "name": _names(cc, seed)[f"{cls}-{sid}-{i}"],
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


_SENTENCE = re.compile(r"(^|[.!?]\s+)([a-z])")


def _fmt(cc: CampaignConfig, template: str, f: dict[str, Any], here: str | None = None) -> str:
    """Fill a line of news or talk, starting each sentence with a capital."""
    t = _need_traffic(cc)
    text = template.format(
        ship=f["name"],
        origin=cc.stations[f["origin"]].name,
        dest=cc.stations[f["dest"]].name,
        cargo=f["cargo"],
        faction=_faction_name(cc, t, f["faction"]),
        station=cc.stations[here].name if here else "",
    )
    return _SENTENCE.sub(lambda m: m.group(1) + m.group(2).upper(), text)


def station_board(cc: CampaignConfig, seed: int, station: str, day: int) -> dict[str, list[dict[str, Any]]]:
    """W5: arrivals and departures at a station within `board_days` of the day."""
    t = cc.traffic
    if t is None:
        return {"arrivals": [], "departures": []}

    def make() -> dict[str, list[dict[str, Any]]]:
        lo, hi = max(day - t.board_days, cc.rules.start_day), day + t.board_days
        arrivals, departures = [], []
        for f in flights_between(cc, seed, lo, hi):
            c = t.classes[f["cls"]]
            row = {"id": f["id"], "name": f["name"], "cls": f["cls"], "class_name": c.name, "faction": f["faction"], "cargo": f["cargo"]}
            if f["dest"] == station and lo <= f["arrive"] <= hi:
                status = "Arrived" if f["arrive"] < day else "Docking" if f["arrive"] == day else "Due"
                arrivals.append(
                    {**row, "day": f["arrive"], "other": f["origin"], "other_name": cc.stations[f["origin"]].name, "status": status}
                )
            if f["origin"] == station and lo <= f["depart"] <= hi:
                status = "Departed" if f["depart"] < day else "Boarding" if f["depart"] == day else "Scheduled"
                departures.append(
                    {**row, "day": f["depart"], "other": f["dest"], "other_name": cc.stations[f["dest"]].name, "status": status}
                )
        arrivals.sort(key=lambda r: (r["day"], r["id"]))
        departures.sort(key=lambda r: (r["day"], r["id"]))
        return {"arrivals": arrivals, "departures": departures}

    res = _cached(cc, ("board", seed, station, day), make)
    return {"arrivals": list(res["arrivals"]), "departures": list(res["departures"])}


def docked_crew(cc: CampaignConfig, seed: int, station: str, day: int) -> list[dict[str, Any]]:
    """W4: crews of craft in port at the station on the day, between one voyage and the next.
    A craft keeps its crew member from voyage to voyage."""
    t = cc.traffic
    if t is None or t.crowd_max == 0:
        return []
    out = []
    for cls, h in _fleets(cc):
        if not t.classes[cls].visits:
            continue
        st = _voyages(cc, seed, cls, h, day)
        vs = st["list"]
        # the voyage after the stay holding `day`: the first that departs after it
        k = next((i for i, f in enumerate(vs) if f["depart"] > day), None)
        if k is None:
            continue
        nxt = vs[k]
        prev = vs[k - 1] if k > 0 else None
        if nxt["origin"] != station or (prev is not None and prev["arrive"] > day):
            continue
        arrived = prev["arrive"] if prev else cc.rules.start_day - t.warmup_days
        leaving = (nxt["depart"] - day) <= (day - arrived)
        f, lines = (nxt, t.leaving_lines) if leaving or prev is None else (prev, t.arriving_lines)
        key = ("traffic-crew", st["home"], f["hull"])
        first = pick(seed, list(t.crew_first), None, *key, "first")
        last = pick(seed, list(t.crew_last), None, *key, "last")
        role = pick(seed, list(t.crew_roles), None, *key, "role")
        i = int(roll(seed, "traffic-line", f["id"]) * len(lines))
        said = [lines[(i + j) % len(lines)] for j in range(min(2, len(lines)))]
        out.append(
            {
                "id": f["hull"],
                "name": f"{first} {last}",
                "role": role,
                "ship": f["name"],
                "faction": f["faction"],
                "arrived": max(arrived, cc.rules.start_day),
                "leaves": nxt["depart"],
                "lines": [_fmt(cc, line, f, station) for line in said],
            }
        )
    out.sort(key=lambda p: roll(seed, "traffic-crowd", station, day, p["id"]))
    return out[: t.crowd_max]


def news(s: CampaignState, cc: CampaignConfig) -> list[dict[str, Any]]:
    """W6: recent arrivals and departures of note, big price moves and nearby chatter, newest first."""
    t = cc.traffic
    if t is None:
        return []
    day, seed = s.day, s.seed
    d0 = max(day - t.news_days, cc.rules.start_day)  # nothing from before the campaign began
    items: list[tuple[int, int, dict[str, Any]]] = []
    for f in flights_between(cc, seed, d0, day):
        c = t.classes[f["cls"]]
        if c.news_arrive and d0 <= f["arrive"] <= day:
            items.append(
                (f["arrive"], 1, {"day": f["arrive"], "kind": "arrival", "faction": f["faction"], "text": _fmt(cc, c.news_arrive, f)})
            )
        if c.news_depart and d0 <= f["depart"] <= day:
            items.append(
                (f["depart"], 0, {"day": f["depart"], "kind": "departure", "faction": f["faction"], "text": _fmt(cc, c.news_depart, f)})
            )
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
        "classes": {
            k: {"name": c.name, "kind": c.kind, "glyph": c.glyph, "size": c.size, "colour": c.colour} for k, c in t.classes.items()
        },
        "independent": t.independent,
        "independent_colour": t.independent_colour,
    }
