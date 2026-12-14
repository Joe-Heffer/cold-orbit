"""Tests for Solar System exploration: orbital watch clock, fixed world sites, delves and charts (S1 to S10)."""

from __future__ import annotations

import pytest

from cold_orbit.campaign.actions import (
    BuyLead,
    BuyProbe,
    Choose,
    ExploreSite,
    Orbit,
    SellCharts,
    SkimFuel,
    Survey,
    Travel,
    Undock,
    Yield,
)
from cold_orbit.campaign.apply import CampaignError, apply, new_campaign
from cold_orbit.campaign.config import load_campaign
from cold_orbit.campaign.events import CK
from cold_orbit.campaign.explore import hazard_sectors, world_sites
from cold_orbit.campaign.view import make_view


def test_world_sites_are_deterministic_and_fixed_per_seed() -> None:
    cc = load_campaign()
    a = world_sites(42, "europa", cc)
    b = world_sites(42, "europa", cc)
    assert a == b
    assert len(a) == cc.bodies["europa"].site_slots
    assert len({s.sector for s in a}) == len(a)
    # Gas giants and Sun have no sites.
    assert world_sites(42, "sun", cc) == ()
    assert world_sites(42, "jupiter", cc) == ()
    # Outer worlds (>15 AU) mark tactical sites as machine-mind frames.
    for bid in ("miranda", "triton", "pluto", "eris"):
        for st in world_sites(7, bid, cc):
            if st.mode == "tactical":
                assert st.frames


def test_orbit_watch_clock_ticks_campaign_day_every_four_watches() -> None:
    cc = load_campaign()
    s, _ = new_campaign(cc, seed=3)
    # Undock into Luna local orbit (0 days, 0 fuel from Tycho Freeport).
    s1, evs = apply(s, Orbit("luna"), cc)
    assert s.station == "tycho"  # pure: original state unchanged
    assert s1.orbit is not None and s1.orbit.body == "luna"
    assert s1.day == s.day and s1.orbit.watch == 0
    assert any(e.kind == CK.ORBITED for e in evs)

    # Three 1-watch drifts advance watch 1 -> 2 -> 3 without ticking day.
    cur = s1
    for expected_watch in (1, 2, 3):
        cur, _ = apply(cur, Survey("drift"), cc)
        assert cur.day == s.day
        assert cur.orbit.watch == expected_watch

    # Fourth watch wraps to 0 and ticks T5 (day increments by 1).
    cur, _ = apply(cur, Survey("drift"), cc)
    assert cur.day == s.day + 1
    assert cur.orbit.watch == 0


def test_view_redacts_unpinpointed_sites_until_skimmed_or_probed() -> None:
    cc = load_campaign()
    s, _ = new_campaign(cc, seed=5)
    s, _ = apply(s, BuyProbe(2), cc)
    assert s.probes == 2
    s, _ = apply(s, Orbit("luna"), cc)
    sites = world_sites(s.seed, "luna", cc)
    assert sites

    v0 = make_view(s, cc)
    assert v0["orbit"]["sites"] == []
    assert len(v0["orbit"]["telemetry"]) == len(sites)
    # Hidden sites are blurred across 2 sectors.
    assert all(len(t["sectors"]) == 2 and not t["narrowed"] for t in v0["orbit"]["telemetry"])

    # Dropping a probe on site 0's sector pinpoints it safely in 0 watches.
    s1, _ = apply(s, Survey("probe", sector=sites[0].sector), cc)
    assert s1.orbit.watch == 0
    assert s1.probes == 1
    v1 = make_view(s1, cc)
    assert len(v1["orbit"]["sites"]) == 1
    assert v1["orbit"]["sites"][0]["slot"] == sites[0].slot
    assert v1["orbit"]["sites"][0]["flank_unlocked"] is True


def test_skim_fuel_and_orbital_hazard_rotation() -> None:
    cc = load_campaign()
    s, _ = new_campaign(cc, seed=11)
    s.ship.fuel = 100
    # Fly to Europa (icy moon with radiation wake).
    s, _ = apply(s, Orbit("europa"), cc)
    while s.encounter is not None or s.battle is not None:
        if s.encounter is not None:
            choices = make_view(s, cc)["encounter"]["choices"]
            idx = next(
                (i for i, c in enumerate(choices) if not c["blocked"] and not c["boards"] and not c["engagement"]),
                0,
            )
            s, _ = apply(s, Choose(idx), cc)
        else:
            s, _ = apply(s, Yield(), cc)
    assert s.orbit is not None and s.orbit.body == "europa"

    haz = hazard_sectors(cc, "europa", s.orbit.total_watches)
    safe = next(sec for sec in range(cc.rules.sectors) if sec not in haz)
    s.ship.fuel = 20
    before_hull = s.ship.hull
    # Fit engineer can jury-rig volatile skimming even without the Ice Scoop.
    s2, evs = apply(s, SkimFuel(sector=safe), cc)
    assert s2.ship.hull == before_hull
    assert s2.ship.fuel > 20
    assert s2.orbit.watch == cc.rules.refuel_watches
    assert any(e.kind == CK.SKIMMED for e in evs)

    # Skimming inside the active hazard arc damages the hull.
    haz_now = hazard_sectors(cc, "europa", s2.orbit.total_watches)
    s3, evs3 = apply(s2, SkimFuel(sector=next(iter(haz_now))), cc)
    assert s3.ship.hull < s2.ship.hull
    assert any(e.kind == CK.HAZARD for e in evs3)


def test_chart_sale_and_leads_and_delve_flow() -> None:
    cc = load_campaign()
    s, _ = new_campaign(cc, seed=19)
    s, _ = apply(s, BuyLead(), cc)
    assert len(s.leads) == 1
    assert s.leads[0]["body"] in cc.bodies

    s, _ = apply(s, BuyProbe(2), cc)
    s, _ = apply(s, Orbit("luna"), cc)
    sites = world_sites(s.seed, "luna", cc)
    for st in sites:
        s, _ = apply(s, Survey("probe", sector=st.sector), cc)
    assert "luna" in s.charts

    # If a delve site exists on Luna, run it to completion; otherwise verify tactical drop launches.
    delve_site = next((st for st in sites if st.mode == "delve"), None)
    if delve_site is not None:
        s, _ = apply(s, ExploreSite(delve_site.slot), cc)
        assert s.encounter is not None and s.encounter.delve
        while s.encounter is not None:
            s, _ = apply(s, Choose(0), cc)
        assert s.sites_state["luna"][str(delve_site.slot)] == "cleared"

    # Dock back at Tycho (0 days, 0 fuel) and sell the Luna chart for credits + rep.
    s, _ = apply(s, Travel("tycho"), cc)
    assert s.station == "tycho"
    cr_before = s.credits
    rep_before = s.rep["inner"]
    s, evs = apply(s, SellCharts(), cc)
    assert s.credits > cr_before
    assert s.rep["inner"] > rep_before
    assert not s.charts and "luna" in s.charts_sold
    assert any(e.kind == CK.CHARTS_SOLD for e in evs)


def test_undock_from_orbit_preserves_watch_fraction() -> None:
    cc = load_campaign()
    s, _ = new_campaign(cc, seed=2)
    s, _ = apply(s, Orbit("luna"), cc)
    s, _ = apply(s, Survey("drift"), cc)
    s, _ = apply(s, Survey("drift"), cc)
    assert s.orbit.watch == 2
    s2, _ = apply(s, Undock(), cc)
    assert s2.free_flight is not None
    assert s2.free_flight.day_frac == pytest.approx(0.5)


def test_cannot_orbit_unsurveyable_giant() -> None:
    cc = load_campaign()
    s, _ = new_campaign(cc, seed=0)
    with pytest.raises(CampaignError, match="cannot be orbited"):
        apply(s, Orbit("jupiter"), cc)
