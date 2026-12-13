"""Contract board generation and story-arc progression (rules J1, Q1, Q2)."""

from __future__ import annotations

import math

from .config import CampaignConfig
from .context import Ctx, over
from .events import CK
from .orbits import dist, position
from .rng import pick, roll
from .state import CampaignState, Contract

MAP_JOBS = {
    "repossession": "Seize the drill",
    "cold-storage": "Empty the cold store",
    "relay": "Cut the relay",
    "derelict": "Clear the hulk",
}


def advance_arc(ctx: Ctx, cause: int) -> None:
    s, cc = ctx.s, ctx.cc
    stage = cc.arc[s.arc_stage]
    s.arc_stage += 1
    ev = ctx.emit(CK.ARC, stage.done, caused_by=cause, stage=s.arc_stage)
    for gid, g in cc.gates.items():  # G1: gates this stage opens
        if g.opens_after == s.arc_stage and s.arc_stage < len(cc.arc):
            a, b = (cc.stations[x].name for x in g.ends)
            ctx.emit(CK.GATE_OPENED, g.opened or f"{g.name} is open between {a} and {b}.", caused_by=ev, gate=gid)
    if s.arc_stage >= len(cc.arc):
        over(ctx, "campaign_win", (cc.arc_win or "the arc is complete").replace("{ship}", s.ship.name), ev)


def refresh_offers(ctx: Ctx, station: str, force_arc: bool = False) -> None:
    """J1: a station's offers change every contract_period days; Q1: the current arc
    stage is offered at its station until taken."""
    s, cc, r = ctx.s, ctx.cc, ctx.cc.rules
    st = cc.stations[station]
    period = s.day // r.contract_period
    fresh = s.offers_period.get(station) != period
    if fresh:
        s.offers_period[station] = period
        taken = {c.id for c in s.jobs}
        made = []
        if "contracts" in st.services:
            sites = [sid for sid, x in cc.stations.items() if x.maps and sid != station and x.faction != st.faction]
            for i in range(r.contracts_per_station):
                if not sites:
                    break
                cid = f"{station}-{period}-{i}"
                if cid in taken:
                    continue
                c = make_contract(s, cc, station, sites, cid, (station, period, i))
                made.append(c)
                if len(sites) > 1:
                    sites.remove(c.site)  # J1: one offer per site
        s.offers[station] = made
    offers = s.offers.setdefault(station, [])
    offers[:] = [c for c in offers if c.arc_stage is None]
    if s.arc_stage < len(cc.arc):
        a = cc.arc[s.arc_stage]
        held = any(c.arc_stage == s.arc_stage for c in s.jobs)
        if a.offer == station and not held:
            offers.insert(
                0,
                Contract(
                    f"arc-{s.arc_stage}",
                    a.title,
                    station,
                    a.site,
                    a.map,
                    a.guards,
                    a.pay,
                    r.start_day + r.max_days,
                    a.client,
                    a.target,
                    a.brief,
                    s.arc_stage,
                ),
            )
    if (fresh or force_arc) and offers:
        ctx.emit(
            CK.OFFERS,
            f"{len(offers)} contract{'s' if len(offers) != 1 else ''} on offer at {st.name}.",
            station=station,
            ids=[c.id for c in offers],
        )


def make_contract(
    s: CampaignState, cc: CampaignConfig, station: str, sites: list[str], cid: str, key: tuple
) -> Contract:
    r = cc.rules
    st = cc.stations[station]
    site = pick(s.seed, sites, None, "site", *key)
    sx = cc.stations[site]
    mp = pick(s.seed, list(sx.maps), None, "map", *key)
    alert = roll(s.seed, "alert", *key) < r.alert_share
    au = dist(position(cc, st.body, s.day), position(cc, sx.body, s.day))
    pay = (r.contract_pay + au * r.contract_pay_per_au) * (r.alert_pay if alert else 1.0)
    pay = int(round(pay / 10.0)) * 10
    days = math.ceil(au / r.throttles["cruise"].speed)
    client = st.faction
    target = sx.faction
    who = cc.factions[client].short if client else "A client"
    against = f" held by the {cc.factions[target].short}" if target else ""
    guard = " Expect alert, well-drilled guards." if alert else ""
    return Contract(
        cid,
        f"{MAP_JOBS.get(mp, 'Job')} at {sx.name}",
        station,
        site,
        mp,
        "ai:alert" if alert else "ai",
        pay,
        s.day + days + r.contract_days,
        client,
        target,
        f"{who} pays {pay} cr for a job at {sx.name}{against}.{guard}",
        None,
    )
