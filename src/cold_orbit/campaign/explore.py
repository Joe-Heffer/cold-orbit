"""Orbital survey, 6-hour watch clock, seed-fixed world sites and delves (rules S1 to S10).

Every function here is pure relative to the cloned `CampaignState` inside `Ctx`.
World sites are derived deterministically from `(state.seed, body_id)` and remain
fixed for the entire campaign.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import economy as eco
from .actions import ExploreSite, Orbit, SkimFuel, Survey
from .config import CampaignConfig, Outcome
from .context import Ctx, credits, mission_seed, over, rep
from .events import CK
from .orbits import body_velocity, dist, intercept_body, position, region_of, station_position
from .rng import pick
from .state import CampaignState, LocalOrbit, Mission, PendingEncounter, Transit

# Advances the campaign one watch; passed in by apply.py so this module need not import it.
TickFn = Callable[[Ctx, int | None], None]

SIGNATURES = ("thm", "em", "mas")


@dataclass(frozen=True, slots=True)
class SeededSite:
    slot: int
    body: str
    sector: int
    archetype: str
    name: str
    title: str
    signatures: tuple[str, ...]
    mode: str  # delve | tactical
    delve: str | None
    map: str | None
    guards: str
    frames: bool
    reward: Outcome | None


def heliocentric_au(cc: CampaignConfig, body_id: str) -> float:
    """Semi-major axis of the body's root planet/body around the Sun (AU)."""
    b = cc.bodies[body_id]
    while b.parent is not None:
        b = cc.bodies[b.parent]
    return b.orbit


def ship_position(s: CampaignState, cc: CampaignConfig) -> tuple[float, float]:
    """Current heliocentric (x, y) position of the ship in AU."""
    if s.station is not None:
        return station_position(cc, s.station, s.day)
    if s.orbit is not None:
        return position(cc, s.orbit.body, s.day + s.orbit.watch / cc.rules.watches_per_day)
    if s.free_flight is not None:
        return s.free_flight.pos
    return s.transit_now.position()


def world_sites(seed: int, body_id: str, cc: CampaignConfig) -> tuple[SeededSite, ...]:
    """S2: deterministically generate the fixed, persistent sites for `body_id`."""
    b = cc.bodies[body_id]
    if not b.surveyable or b.site_slots <= 0 or not cc.archetypes:
        return ()
    au = heliocentric_au(cc, body_id)
    eligible = [
        (aid, arch)
        for aid, arch in sorted(cc.archetypes.items())
        if b.world_class in arch.world_classes and arch.min_au <= au <= arch.max_au
    ]
    if not eligible:
        return ()
    sectors_pool = list(range(cc.rules.sectors))
    names_pool = list(cc.site_names.get(b.world_class, ("Uncharted Site",)))
    used_names: set[str] = set()
    out: list[SeededSite] = []
    for slot in range(min(b.site_slots, len(sectors_pool))):
        sec = pick(seed, sectors_pool, None, "world_sector", body_id, slot)
        sectors_pool.remove(sec)
        aids = [aid for aid, _ in eligible]
        weights = [arch.weight for _, arch in eligible]
        aid = pick(seed, aids, weights, "world_arch", body_id, slot)
        arch = cc.archetypes[aid]
        avail_names = [n for n in names_pool if n not in used_names] or names_pool
        base_name = pick(seed, avail_names, None, "world_name", body_id, slot)
        used_names.add(base_name)
        name = f"{b.name} {base_name}"
        frames = arch.frames or (arch.mode == "tactical" and au >= cc.rules.outer_frame_au)
        out.append(
            SeededSite(
                slot=slot,
                body=body_id,
                sector=sec,
                archetype=aid,
                name=name,
                title=arch.title,
                signatures=arch.signatures,
                mode=arch.mode,
                delve=arch.delve,
                map=arch.map,
                guards=arch.guards,
                frames=frames,
                reward=arch.reward,
            )
        )
    return tuple(out)


def hazard_sectors(cc: CampaignConfig, body_id: str, total_watches: int) -> frozenset[int]:
    """S3: sectors currently swept by the body's rotating orbital hazard."""
    b = cc.bodies[body_id]
    if b.orbit_hazard == "none" or b.hazard_arc <= 0:
        return frozenset()
    n = cc.rules.sectors
    start = total_watches % n
    return frozenset((start + i) % n for i in range(min(b.hazard_arc, n)))


def arc_sectors(centre: int, width: int, n: int) -> frozenset[int]:
    """`width` sectors centred around `centre` on a ring of `n` sectors."""
    half = width // 2
    return frozenset((centre - half + i) % n for i in range(min(width, n)))


def site_state(s: CampaignState, body_id: str, slot: int) -> str:
    return s.sites_state.get(body_id, {}).get(str(slot), "hidden")


def set_site_state(s: CampaignState, body_id: str, slot: int, state: str) -> None:
    s.sites_state.setdefault(body_id, {})[str(slot)] = state


def _maybe_record_chart(ctx: Ctx, body_id: str, cause: int) -> None:
    s, cc = ctx.s, ctx.cc
    if body_id in s.charts or body_id in s.charts_sold:
        return
    sites = world_sites(s.seed, body_id, cc)
    if not sites:
        return
    if all(site_state(s, body_id, st.slot) in ("pinpointed", "cleared") for st in sites):
        s.charts.append(body_id)
        ctx.stat("bodies_charted")
        ctx.emit(CK.SITE_FOUND, f"Full orbital chart compiled for {cc.bodies[body_id].name}.", caused_by=cause, body=body_id, chart=True)


def plot_body(s: CampaignState, body_id: str, throttle: str, cc: CampaignConfig) -> dict[str, Any]:
    """S1: plot an intercept course to enter local orbit around `body_id`."""
    start = ship_position(s, cc)
    same_body = (s.station is not None and cc.stations[s.station].body == body_id) or (s.orbit is not None and s.orbit.body == body_id)
    if same_body:
        return {
            "dest_body": body_id,
            "throttle": throttle,
            "days": 0,
            "arrive": s.day,
            "au": 0.0,
            "fuel": 0,
            "from": list(start),
            "to": list(start),
            "segments": [],
            "expected_encounters": 0.0,
            **eco.NO_STRAIN,
        }
    days, target, au = intercept_body(cc, start, body_id, s.day, eco.speed(s, cc, throttle))
    fuel = eco.leg_fuel(cc, throttle, au)
    seg = cc.rules.segment_days
    segments: list[dict[str, Any]] = []
    for k in range(seg, days, seg):
        p = (start[0] + (target[0] - start[0]) * k / days, start[1] + (target[1] - start[1]) * k / days)
        region, fac = region_of(cc, p, s.day + k)
        segments.append({"day": s.day + k, "region": region, "faction": fac, "danger": cc.rules.danger[region]})
    return {
        "dest_body": body_id,
        "throttle": throttle,
        "days": days,
        "arrive": s.day + days,
        "au": round(au, 3),
        "fuel": fuel,
        "from": list(start),
        "to": list(target),
        "segments": segments,
        "expected_encounters": round(sum(x["danger"] for x in segments), 2),
        **eco.strain_preview(s, cc, start, target, days, fuel),
    }


def body_approach(s: CampaignState, cc: CampaignConfig, body_id: str) -> dict[str, Any]:
    """S1/T9: manual-flight capture range and relative speed for entering local orbit."""
    ff = s.flight
    t = s.day + ff.day_frac
    bp = position(cc, body_id, t)
    bv = body_velocity(cc, body_id, t)
    d = dist(ff.pos, bp)
    rel_speed = math.hypot(ff.vel[0] - bv[0], ff.vel[1] - bv[1])
    b = cc.bodies[body_id]
    in_range = d <= cc.rules.dock_range
    too_fast = rel_speed > cc.rules.dock_max_speed
    return {
        "id": body_id,
        "name": b.name,
        "dist": round(d, 4),
        "rel_speed": round(rel_speed, 5),
        "in_range": in_range,
        "too_fast": too_fast,
        "can_orbit": b.surveyable and in_range and not too_fast,
    }


def orbitable_bodies(s: CampaignState, cc: CampaignConfig) -> list[dict[str, Any]]:
    """Surveyable bodies within capture range in manual flight, closest first."""
    if s.free_flight is None:
        return []
    near = [body_approach(s, cc, bid) for bid, b in cc.bodies.items() if b.surveyable]
    return sorted([x for x in near if x["in_range"]], key=lambda x: x["dist"])


def enter_orbit(ctx: Ctx, body_id: str, watch: int = 0, manual: bool = False) -> None:
    """S1: place the ship into High Orbit around `body_id`."""
    s, cc = ctx.s, ctx.cc
    s.station = None
    s.transit = None
    s.free_flight = None
    s.orbit = LocalOrbit(body=body_id, watch=watch % cc.rules.watches_per_day, sector=0, total_watches=watch)
    ctx.stat("orbits_entered")
    b = cc.bodies[body_id]
    ev = ctx.emit(CK.ORBITED, f"Entered high orbit around {b.name}.", body=body_id, manual=manual)
    # Deep-space array narrows visible sectors immediately on arrival.
    if eco.sensor_arc(s, cc) > 3:
        vis = arc_sectors(s.orbit.sector, eco.sensor_arc(s, cc), cc.rules.sectors)
        for st in world_sites(s.seed, body_id, cc):
            if st.sector in vis and site_state(s, body_id, st.slot) == "hidden":
                set_site_state(s, body_id, st.slot, "narrowed")
                ctx.emit(
                    CK.SURVEYED, f"Deep-space array isolated a signal in sector {st.sector}.", caused_by=ev, body=body_id, sector=st.sector
                )


def depart_orbit(ctx: Ctx, a: Orbit, fly_fn: Callable[[Ctx], None]) -> None:
    """S1: burn on autopilot to `a.body` (or undock straight into orbit around the current body)."""
    s, cc = ctx.s, ctx.cc
    if s.free_flight is not None:
        ap = body_approach(s, cc, a.body)
        if ap["can_orbit"]:
            watch = round(s.free_flight.day_frac * cc.rules.watches_per_day) % cc.rules.watches_per_day
            enter_orbit(ctx, a.body, watch=watch, manual=True)
            return
    p = plot_body(s, a.body, a.throttle, cc)
    if p["days"] == 0:
        enter_orbit(ctx, a.body, watch=0)
        return
    s.ship.fuel -= p["fuel"]
    s.legs += 1
    origin = s.station
    s.transit = Transit(
        dest="",
        throttle=a.throttle,
        origin=tuple(p["from"]),
        target=tuple(p["to"]),
        depart_day=s.day,
        days=p["days"],
        leg=s.legs,
        progress=0,
        origin_station=origin,
        dest_body=a.body,
    )
    s.station = None
    s.orbit = None
    s.free_flight = None
    ctx.stat("legs")
    ctx.stat("fuel_burned", p["fuel"])
    ctx.emit(
        CK.DEPARTED,
        f"Plotted orbital intercept for {cc.bodies[a.body].name}: {p['days']} days, {p['fuel']} fuel.",
        origin=origin,
        dest_body=a.body,
        throttle=a.throttle,
        days=p["days"],
        fuel=p["fuel"],
    )
    fly_fn(ctx)


def advance_watches(ctx: Ctx, watches: int, cause: int | None, tick_fn: TickFn) -> None:
    """S3: advance the 6-hour orbital watch clock, rotating sectors and firing T5 every 4th watch."""
    s, r = ctx.s, ctx.cc.rules
    orb = s.orbit
    if orb is None:
        return
    for _ in range(watches):
        orb.watch += 1
        orb.total_watches += 1
        orb.sector = (orb.sector + 1) % r.sectors
        if orb.watch >= r.watches_per_day:
            orb.watch = 0
            tick_fn(ctx, cause)
            if s.outcome:
                return


def _apply_orbital_hazard(ctx: Ctx, body_id: str, sector: int, cause: int) -> bool:
    """Apply rotating hazard damage if `sector` is swept on this watch. Returns True if hit."""
    s, cc = ctx.s, ctx.cc
    b = cc.bodies[body_id]
    haz = hazard_sectors(cc, body_id, s.orbit_now.total_watches)
    if sector not in haz or b.hazard_hull <= 0:
        return False
    dmg = max(1, round(b.hazard_hull * eco.hazard_mult(s, cc)))
    before = s.ship.hull
    s.ship.hull = max(0, s.ship.hull - dmg)
    ev = ctx.emit(
        CK.HAZARD,
        f"{b.orbit_hazard.title()} hazard in sector {sector} struck the hull (-{before - s.ship.hull} hull).",
        caused_by=cause,
        body=body_id,
        sector=sector,
        hazard=b.orbit_hazard,
        hull=-(before - s.ship.hull),
    )
    if s.ship.hull <= 0:
        over(ctx, "campaign_loss", "the ship broke apart in low orbit", ev)
    return True


def survey(ctx: Ctx, a: Survey, tick_fn: TickFn) -> None:
    """S4, S5: Drift & Integrate, Low-Orbit Skim, or Survey Probe."""
    s, cc, r = ctx.s, ctx.cc, ctx.cc.rules
    orb = s.orbit_now
    bid = orb.body
    sites = world_sites(s.seed, bid, cc)
    if a.mode == "drift":
        ev = ctx.emit(CK.SURVEYED, f"Drifted in high orbit around {cc.bodies[bid].name}.", body=bid, mode="drift")
        advance_watches(ctx, r.drift_watches, ev, tick_fn)
        if s.outcome:
            return
        vis = arc_sectors(orb.sector, eco.sensor_arc(s, cc), r.sectors)
        found = 0
        for st in sites:
            if st.sector not in vis:
                continue
            cur = site_state(s, bid, st.slot)
            if cur == "hidden":
                set_site_state(s, bid, st.slot, "narrowed")
                found += 1
                ctx.emit(CK.SURVEYED, f"Isolated telemetry signature in sector {st.sector}.", caused_by=ev, body=bid, sector=st.sector)
            elif cur == "narrowed" and s.has_fit("scout"):
                # A fit Scout can confirm whether the signature is natural or artificial.
                ctx.emit(
                    CK.SURVEYED,
                    f"Scout confirmed {st.title.lower()} signature in sector {st.sector}.",
                    caused_by=ev,
                    body=bid,
                    sector=st.sector,
                )
        if not found:
            ctx.emit(CK.SURVEYED, "Passive sweep complete; hazard arc rotated.", caused_by=ev, body=bid, sector=orb.sector)
    elif a.mode == "skim":
        sec = orb.sector if a.sector is None else a.sector
        s.ship.fuel -= r.skim_scan_fuel
        ctx.stat("fuel_burned", r.skim_scan_fuel)
        ev = ctx.emit(
            CK.SURVEYED,
            f"Skimmed low orbit over {cc.bodies[bid].name} sector {sec}.",
            body=bid,
            mode="skim",
            sector=sec,
            fuel=-r.skim_scan_fuel,
        )
        hit = _apply_orbital_hazard(ctx, bid, sec, ev)
        if s.outcome:
            return
        advance_watches(ctx, r.skim_scan_watches, ev, tick_fn)
        if s.outcome:
            return
        hits = [st for st in sites if st.sector == sec]
        for st in hits:
            if site_state(s, bid, st.slot) != "cleared":
                set_site_state(s, bid, st.slot, "pinpointed")
                orb.clean_skim[str(st.slot)] = not hit
                ctx.emit(
                    CK.SITE_FOUND,
                    f"Pinpointed {st.name} ({st.title}) in sector {sec}.",
                    caused_by=ev,
                    body=bid,
                    slot=st.slot,
                    sector=sec,
                    clean=not hit,
                )
        _maybe_record_chart(ctx, bid, ev)
    elif a.mode == "probe":
        sec = orb.sector if a.sector is None else a.sector
        s.probes -= 1
        ev = ctx.emit(CK.SURVEYED, f"Dropped survey probe into {cc.bodies[bid].name} sector {sec}.", body=bid, mode="probe", sector=sec)
        for st in sites:
            if st.sector == sec and site_state(s, bid, st.slot) != "cleared":
                set_site_state(s, bid, st.slot, "pinpointed")
                orb.clean_skim[str(st.slot)] = True
                ctx.emit(
                    CK.SITE_FOUND,
                    f"Probe pinpointed {st.name} ({st.title}) in sector {sec}.",
                    caused_by=ev,
                    body=bid,
                    slot=st.slot,
                    sector=sec,
                    clean=True,
                )
        _maybe_record_chart(ctx, bid, ev)


def skim_fuel(ctx: Ctx, a: SkimFuel, tick_fn: TickFn) -> None:
    """S6: harvest reaction mass from volatile-rich moons, rings or comets."""
    s, cc, r = ctx.s, ctx.cc, ctx.cc.rules
    orb = s.orbit_now
    bid = orb.body
    b = cc.bodies[bid]
    sec = orb.sector if a.sector is None else a.sector
    ev = ctx.emit(CK.SKIMMED, f"Skimmed volatiles from {b.name} sector {sec}.", body=bid, sector=sec)
    _apply_orbital_hazard(ctx, bid, sec, ev)
    if s.outcome:
        return
    advance_watches(ctx, r.refuel_watches, ev, tick_fn)
    if s.outcome:
        return
    raw = b.skim_fuel if eco.has_scoop(s, cc) else max(1, int(b.skim_fuel * r.engineer_skim_ratio))
    before = s.ship.fuel
    s.ship.fuel = min(eco.fuel_max(s, cc), s.ship.fuel + raw)
    gained = s.ship.fuel - before
    ctx.stat("fuel_skimmed", gained)
    ctx.emit(CK.FUEL, f"Harvested +{gained} fuel from {b.name}.", caused_by=ev, delta=gained)


def explore_site(ctx: Ctx, a: ExploreSite, tick_fn: TickFn) -> None:
    """S7: drop the skiff onto a pinpointed site (Delve chain or Tactical Drop)."""
    s, cc, r = ctx.s, ctx.cc, ctx.cc.rules
    orb = s.orbit_now
    bid = orb.body
    sites = world_sites(s.seed, bid, cc)
    st = next(x for x in sites if x.slot == a.slot)
    s.ship.fuel -= r.excursion_fuel
    ctx.stat("fuel_burned", r.excursion_fuel)
    ev = ctx.emit(CK.LAUNCHED, f"Dropped skiff onto {st.name} ({st.title}).", body=bid, slot=st.slot, entry=a.entry)
    advance_watches(ctx, r.excursion_watches, ev, tick_fn)
    if s.outcome:
        return
    if st.mode == "delve" and st.delve:
        set_site_state(s, bid, st.slot, "cleared")
        s.leads = [ld for ld in s.leads if not (ld["body"] == bid and ld["slot"] == st.slot)]
        ctx.stat("delves_started")
        _maybe_record_chart(ctx, bid, ev)
        s.encounter = PendingEncounter(
            card=st.delve,
            region="open",
            faction=None,
            leg=s.legs,
            segment=orb.total_watches,
            delve=True,
            body=bid,
            slot=st.slot,
            stage=0,
        )
        card = cc.delves[st.delve]
        ctx.emit(CK.ENCOUNTER, card.text, caused_by=ev, card=st.delve, title=card.title, delve=True, body=bid, slot=st.slot)
        return
    # Tactical drop: build MissionEnv from body physics + orbital recon.
    b = cc.bodies[bid]
    env = dict(b.tactical_env)
    env["entry"] = a.entry
    env["pre_noise"] = s.has_fit("scout")
    if st.frames:
        env["frames"] = True
    clean = orb.clean_skim.get(str(st.slot), True)
    guards = st.guards if clean else "ai:alert"
    crew = [m.start() for m in s.crew if m.status != "dead" and (a.crew is None or m.id in a.crew)]
    s.mission = Mission(
        map=st.map or "derelict",
        guards=guards,
        seed=mission_seed(s, "explore", bid, st.slot),
        site=None,
        contract=None,
        reward=st.reward.model_dump() if st.reward else None,
        title=st.name,
        crew=crew,
        env=env,
        explore_body=bid,
        explore_slot=st.slot,
    )
    ctx.stat("explore_drops")


def discover_lead(ctx: Ctx, cause: int) -> dict[str, Any] | None:
    """S8: reveal coordinates to a real, undiscovered seeded site in the Solar System."""
    s, cc = ctx.s, ctx.cc
    existing = {(ld["body"], ld["slot"]) for ld in s.leads}
    candidates: list[SeededSite] = []
    for bid in sorted(cc.bodies):
        for st in world_sites(s.seed, bid, cc):
            if (bid, st.slot) in existing:
                continue
            if site_state(s, bid, st.slot) in ("pinpointed", "cleared"):
                continue
            candidates.append(st)
    if not candidates:
        return None
    # Prefer tactical vaults and outer worlds when available.
    weights = [2.5 if st.mode == "tactical" else 1.0 for st in candidates]
    chosen = pick(s.seed, candidates, weights, "lead", len(s.leads), s.next_event_id)
    set_site_state(s, chosen.body, chosen.slot, "narrowed")
    lead = {
        "body": chosen.body,
        "body_name": cc.bodies[chosen.body].name,
        "slot": chosen.slot,
        "sector": chosen.sector,
        "title": chosen.title,
    }
    s.leads.append(lead)
    ctx.stat("leads_found")
    ctx.emit(
        CK.LEAD_FOUND,
        f"New lead: {chosen.title} detected in {cc.bodies[chosen.body].name} sector {chosen.sector}.",
        caused_by=cause,
        **lead,
    )
    return lead


def grant_bionic(ctx: Ctx, bionic: str, cause: int) -> None:
    """S10: install a salvaged pre-Singularity bionic on a living crew member."""
    s = ctx.s
    if bionic != "sealed":
        return
    target = next((m for m in s.crew if m.status != "dead" and not m.sealed), None)
    if target is None:
        credits(ctx, 400, cause, "bionic_salvage")
        ctx.emit(CK.BIONIC, "All crew already carry sealed chassis; sold the spare module for 400 cr.", caused_by=cause, bionic=bionic)
        return
    target.sealed = True
    ctx.stat("bionics_found")
    ctx.emit(
        CK.BIONIC, f"{target.name} fitted with a pre-Singularity Sealed Vacuum Chassis.", caused_by=cause, crew=target.id, bionic=bionic
    )


def chart_pay(cc: CampaignConfig, body_id: str) -> int:
    r = cc.rules
    return int(round((r.chart_base_pay + heliocentric_au(cc, body_id) * r.chart_au_pay) / 10.0) * 10)


def sell_charts(ctx: Ctx) -> None:
    """S9: sell all compiled orbital charts to the current station's faction."""
    s, cc = ctx.s, ctx.cc
    st = cc.stations[s.here]
    total_cr = sum(chart_pay(cc, bid) for bid in s.charts)
    total_rep = cc.rules.chart_rep * len(s.charts)
    sold = list(s.charts)
    s.charts_sold.extend(sold)
    s.charts.clear()
    ev = ctx.emit(
        CK.CHARTS_SOLD, f"Sold {len(sold)} orbital survey chart(s) for {total_cr} cr.", bodies=sold, credits=total_cr, rep=total_rep
    )
    credits(ctx, total_cr, ev, "charts")
    rep(ctx, st.faction, total_rep, ev)


def orbit_view(s: CampaignState, cc: CampaignConfig) -> dict[str, Any] | None:
    """JSON-safe, redacted player view of Local Orbit (hides unrevealed site identities)."""
    orb = s.orbit
    if orb is None:
        return None
    r = cc.rules
    bid = orb.body
    b = cc.bodies[bid]
    sites = world_sites(s.seed, bid, cc)
    haz = sorted(hazard_sectors(cc, bid, orb.total_watches))
    next_haz = sorted(hazard_sectors(cc, bid, orb.total_watches + 1))
    vis = sorted(arc_sectors(orb.sector, eco.sensor_arc(s, cc), r.sectors))

    # Telemetry signatures visible from high orbit (hidden sites blur across 2 sectors!).
    telemetry: list[dict[str, Any]] = []
    revealed_sites: list[dict[str, Any]] = []
    for st in sites:
        state = site_state(s, bid, st.slot)
        if state == "hidden":
            blur = sorted({st.sector, (st.sector + 1) % r.sectors})
            telemetry.append({"sectors": blur, "signatures": list(st.signatures), "narrowed": False})
        elif state == "narrowed":
            telemetry.append({"sectors": [st.sector], "signatures": list(st.signatures), "narrowed": True})
        else:
            revealed_sites.append(
                {
                    "slot": st.slot,
                    "sector": st.sector,
                    "name": st.name,
                    "title": st.title,
                    "mode": st.mode,
                    "state": state,
                    "frames": st.frames,
                    "flank_unlocked": bool(orb.clean_skim.get(str(st.slot), False)),
                    "signatures": list(st.signatures),
                }
            )
    can_skim_fuel = b.skim_fuel > 0 and (eco.has_scoop(s, cc) or s.has_fit("engineer"))
    skim_yield = (b.skim_fuel if eco.has_scoop(s, cc) else max(1, int(b.skim_fuel * r.engineer_skim_ratio))) if can_skim_fuel else 0
    return {
        "body": bid,
        "name": b.name,
        "world_class": b.world_class,
        "au": round(heliocentric_au(cc, bid), 3),
        "watch": orb.watch,
        "watches_per_day": r.watches_per_day,
        "sector": orb.sector,
        "sectors": r.sectors,
        "visible_sectors": vis,
        "hazard": b.orbit_hazard,
        "hazard_hull": round(b.hazard_hull * eco.hazard_mult(s, cc)) if b.hazard_hull else 0,
        "hazard_sectors": haz,
        "next_hazard_sectors": next_haz,
        "telemetry": telemetry,
        "sites": revealed_sites,
        "can_skim_fuel": can_skim_fuel,
        "skim_yield": skim_yield,
        "tactical_env": dict(b.tactical_env),
        "charted": bid in s.charts or bid in s.charts_sold,
        "stations_here": [sid for sid, st_cfg in cc.stations.items() if st_cfg.body == bid],
    }
