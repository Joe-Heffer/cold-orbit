"""Coverage for campaign bots, headless campaign simulations and action validation."""

from __future__ import annotations

import csv
import json
import math

import pytest

from cold_orbit.campaign.actions import (
    Augment,
    BattleOrder,
    Buy,
    BuyLead,
    BuyProbe,
    Choose,
    Debrief,
    Dock,
    ExploreSite,
    FlyStep,
    Heal,
    Hire,
    Launch,
    Orbit,
    Outfit,
    Refuel,
    Repair,
    Repay,
    Sell,
    SellCharts,
    SkimFuel,
    Skip,
    Survey,
    Take,
    Travel,
    Undock,
    Upgrade,
    Wait,
    Yield,
)
from cold_orbit.campaign.apply import new_campaign, validate
from cold_orbit.campaign.bots import STYLES, CampaignBot
from cold_orbit.campaign.config import load_campaign
from cold_orbit.campaign.explore import world_sites
from cold_orbit.campaign.orbits import station_position, station_velocity
from cold_orbit.campaign.sim import run_batch, run_campaign, station_zones, zone_covered
from cold_orbit.campaign.state import (
    BattleState,
    Contract,
    FreeFlight,
    LocalOrbit,
    Mission,
    PendingEncounter,
    Transit,
)
from cold_orbit.config import default_config


@pytest.fixture(scope="module")
def cfg():
    return default_config()


@pytest.fixture(scope="module")
def cc(cfg):
    return load_campaign(cfg=cfg)


# ----- CampaignBot & campaign simulation --------------------------------------
def test_campaign_bot_rejects_unknown_style():
    with pytest.raises(ValueError, match="unknown campaign bot style"):
        CampaignBot(0, {}, style="pirate")


@pytest.mark.parametrize("style", STYLES)
def test_run_campaign_is_deterministic_across_styles(cc, cfg, style):
    r1 = run_campaign(cc, cfg, seed=0, style=style, crew_policy="advance")
    r2 = run_campaign(cc, cfg, seed=0, style=style, crew_policy="advance")
    c1 = {k: v for k, v in r1["campaign"].items() if k != "seconds"}
    c2 = {k: v for k, v in r2["campaign"].items() if k != "seconds"}
    assert c1 == c2
    assert r1["missions"] == r2["missions"]
    assert r1["encounters"] == r2["encounters"]
    assert r1["campaign"]["outcome"] in ("campaign_win", "campaign_loss", "unfinished", "stuck")


def test_run_batch_writes_expected_files(tmp_path, cfg):
    out_dir = tmp_path / "campaign_batch"
    progress_calls: list[tuple[int, int]] = []
    summary = run_batch(
        out_dir,
        campaigns=2,
        style="trader",
        crew_policy="advance",
        seed0=1,
        jobs=1,
        cfg=cfg,
        progress=lambda done, total: progress_calls.append((done, total)),
    )
    assert summary["campaigns"] == 2
    assert progress_calls == [(1, 2), (2, 2)]
    for name in ("meta.json", "summary.json", "report.md", "campaigns.csv", "missions.csv", "encounters.csv"):
        assert (out_dir / name).is_file()

    with (out_dir / "campaigns.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    loaded = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert loaded["campaigns"] == 2
    assert "# Campaign batch:" in (out_dir / "report.md").read_text(encoding="utf-8")


def test_station_zones_and_zone_covered(cc, cfg):
    s, _ = new_campaign(cc, seed=0)
    zones = station_zones(cc)
    assert zones.get("ganymede") == "jupiter" or zones.get("callisto") == "jupiter"
    assert not zone_covered(cc, s, "belt")
    s.ship.upgrades.append("whipple")
    assert zone_covered(cc, s, "belt")


# ----- campaign validate() rejection matrix -----------------------------------
def test_validate_top_level_phase_guards(cc):
    s, _ = new_campaign(cc, seed=0)

    s_over = s.clone()
    s_over.outcome = "campaign_loss"
    assert validate(s_over, Wait(1), cc) == ["the campaign is over"]

    s_mis = s.clone()
    s_mis.mission = Mission(map="repossession", guards="ai", seed=0, site=s.station)
    assert validate(s_mis, Wait(1), cc) == ["a mission is waiting: play it, then debrief"]
    assert validate(s_mis, Debrief({}), cc) == []
    assert validate(s, Debrief({}), cc) == ["no mission to debrief"]

    s_enc = s.clone()
    enc_card = next(iter(cc.encounters))
    s_enc.encounter = PendingEncounter(card=enc_card, region="inner", faction=None, leg=1, segment=1)
    assert validate(s_enc, Wait(1), cc) == ["an encounter needs a choice"]
    assert validate(s_enc, Choose(99), cc) == ["no such choice"]

    s_bat = s.clone()
    s_bat.battle = BattleState(ship=next(iter(cc.ships)), faction=None, leg=1, segment=1, range=1, enemy_hull=10)
    assert validate(s_bat, Wait(1), cc) == ["an engagement is on: give your orders or yield"]
    assert validate(s_bat, Yield(), cc) == []
    assert validate(s, Yield(), cc) == ["no engagement"]
    assert validate(s_bat, BattleOrder("bad", "fire"), cc)


def test_validate_flight_dock_and_orbit_rejections(cc):
    s, _ = new_campaign(cc, seed=0)
    assert validate(s, FlyStep(1.0), cc) == ["not in manual flight"]
    assert validate(s, Dock("tycho"), cc) == ["not in manual flight"]

    # Manual flight checks.
    pos = station_position(cc, "tycho", s.day)
    vel = station_velocity(cc, "tycho", s.day)
    s_ff = s.clone()
    s_ff.station = None
    s_ff.free_flight = FreeFlight(pos=pos, vel=vel)
    assert validate(s_ff, FlyStep(0.0), cc)
    assert validate(s_ff, FlyStep(math.nan), cc)
    assert validate(s_ff, FlyStep(0.5, thrust_x=math.inf), cc)
    assert validate(s_ff, FlyStep(0.5), cc) == []

    assert validate(s_ff, Dock("nowhere"), cc) == ["unknown station 'nowhere'"]
    # Too far from Titan to dock directly from Earth orbit.
    assert any("too far" in msg for msg in validate(s_ff, Dock("titan"), cc))
    # Co-located with Tycho but moving much faster than Tycho's velocity.
    s_fast = s_ff.clone()
    s_fast.free_flight = FreeFlight(pos=pos, vel=(vel[0] + 10.0, vel[1]))
    assert any("too fast" in msg for msg in validate(s_fast, Dock("tycho"), cc))

    # Transit blocks docked and Orbit actions.
    s_tr = s.clone()
    s_tr.station = None
    s_tr.transit = Transit("gateway", "cruise", pos, pos, s.day, 1, 1)
    assert validate(s_tr, Orbit("ceres"), cc) == ["the ship is in transit"]
    assert validate(s_tr, Wait(1), cc) == ["the ship is not docked at a station"]

    # Orbit validation.
    assert validate(s, Orbit("nowhere"), cc) == ["unknown body 'nowhere'"]
    assert validate(s, Orbit("jupiter"), cc) == ["Jupiter cannot be orbited for survey"]
    assert validate(s, Orbit("ceres", throttle="ludicrous"), cc) == ["unknown throttle 'ludicrous'"]
    s_dry = s.clone()
    s_dry.ship.fuel = 0
    assert any("fuel" in msg for msg in validate(s_dry, Orbit("ceres"), cc))


def test_validate_local_orbit_survey_skim_and_explore_rejections(cc):
    s, _ = new_campaign(cc, seed=0)
    assert validate(s, Survey(), cc) == ["not in local orbit"]
    assert validate(s, SkimFuel(), cc) == ["not in local orbit"]
    assert validate(s, ExploreSite(slot=0), cc) == ["not in local orbit"]

    # Local orbit around Ceres (has skim_fuel > 0).
    s_orb = s.clone()
    s_orb.station = None
    s_orb.orbit = LocalOrbit(body="ceres", sector=0)
    assert validate(s_orb, Undock(), cc) == []
    assert validate(s_orb, Survey(mode="radar"), cc) == ["unknown survey mode 'radar'"]
    assert any("sector must be" in m for m in validate(s_orb, Survey(mode="drift", sector=99), cc))
    s_low = s_orb.clone()
    s_low.ship.fuel = 0
    assert any("to skim" in m for m in validate(s_low, Survey(mode="skim"), cc))
    assert validate(s_orb, Survey(mode="probe"), cc) == ["no survey probes aboard"]

    # SkimFuel rejections.
    s_mars = s_orb.clone()
    s_mars.orbit = LocalOrbit(body="mars")
    assert any("no harvestable volatiles" in m for m in validate(s_mars, SkimFuel(), cc))
    assert any("sector must be" in m for m in validate(s_orb, SkimFuel(sector=-1), cc))
    s_no_eng = s_orb.clone()
    for m in s_no_eng.crew:
        if m.role == "engineer":
            m.status = "dead"
    assert validate(s_no_eng, SkimFuel(), cc) == ["needs a volatile scoop or a fit engineer"]

    # ExploreSite rejections.
    assert any("to launch the skiff" in m for m in validate(s_low, ExploreSite(slot=0), cc))
    s_dead_all = s_orb.clone()
    for m in s_dead_all.crew:
        m.status = "dead"
    assert validate(s_dead_all, ExploreSite(slot=0), cc) == ["no crew left"]
    assert validate(s_orb, ExploreSite(slot=999), cc) == ["no such site"]

    sites = world_sites(s.seed, "ceres", cc)
    slot = sites[0].slot
    assert validate(s_orb, ExploreSite(slot=slot), cc) == ["site must be pinpointed and uncleared"]
    s_pin = s_orb.clone()
    s_pin.sites_state.setdefault("ceres", {})[str(slot)] = "pinpointed"
    assert validate(s_pin, ExploreSite(slot=slot, entry="rear"), cc) == ["entry must be main or flank"]
    assert validate(s_pin, ExploreSite(slot=slot, entry="flank"), cc) == ["flank entry requires a clean skim or probe"]
    assert validate(s_pin, ExploreSite(slot=slot, crew=()), cc) == ["send at least one crew member"]
    assert validate(s_pin, ExploreSite(slot=slot, crew=("ghost",)), cc) == ["no living crew member 'ghost'"]
    eng_id = next(m.id for m in s_pin.crew)
    assert validate(s_pin, ExploreSite(slot=slot, crew=(eng_id, eng_id)), cc) == ["a crew member is listed twice"]


def test_validate_docked_service_rejections(cc):
    s, _ = new_campaign(cc, seed=0)

    # Travel docked rejections (also covers orbit Travel).
    assert s.station is not None
    assert validate(s, Travel("nowhere"), cc) == ["unknown destination 'nowhere'"]
    assert validate(s, Travel(s.station), cc) == ["already docked there"]
    assert validate(s, Travel("gateway", throttle="warp"), cc) == ["unknown throttle 'warp'"]
    s_no_fuel = s.clone()
    s_no_fuel.ship.fuel = 0
    assert any("fuel" in m for m in validate(s_no_fuel, Travel("titan"), cc))
    s_orb = s.clone()
    s_orb.station = None
    s_orb.orbit = LocalOrbit(body="ceres")
    assert validate(s_orb, Travel("nowhere"), cc) == ["unknown destination 'nowhere'"]

    # Refused faction blocks services cleanly.
    s_ban = s.clone()
    fac = cc.stations[s.station].faction
    assert fac is not None
    s_ban.rep[fac] = cc.rules.dock_rep - 1
    assert any("refuses to deal with you" in m for m in validate(s_ban, Buy("ice", 1), cc))
    assert any("refuses to deal with you" in m for m in validate(s_ban, SellCharts(), cc))
    assert any("refuses to deal with you" in m for m in validate(s_ban, BuyLead(), cc))
    assert any("refuses to deal with you" in m for m in validate(s_ban, Repay(fac), cc))
    assert any("refuses to deal with you" in m for m in validate(s_ban, Skip(), cc))
    assert any("refuses to deal with you" in m for m in validate(s_ban, Take("x"), cc))

    # Market & probe & lead & chart rejections.
    assert any("does not trade" in m for m in validate(s, Buy("unobtanium", 1), cc))
    assert validate(s, Buy("ice", 0), cc) == ["buy at least one"]
    assert validate(s, Buy("ice", 9999), cc) == ["not enough cargo space"]
    s_broke = s.clone()
    s_broke.credits = 0
    assert validate(s_broke, Buy("ice", 1), cc) == ["not enough credits"]
    assert any("does not trade" in m for m in validate(s, Sell("unobtanium", 1), cc))
    assert validate(s, Sell("ice", 1), cc) == ["not that much in the hold"]
    assert validate(s, SellCharts(), cc) == ["no survey charts to sell"]
    assert validate(s_broke, BuyLead(), cc) == ["not enough credits"]

    s_drill9 = s.clone()
    s_drill9.station = "drill9"
    assert any("no brokers" in m for m in validate(s_drill9, BuyLead(), cc))

    # Fuel & repair rejections.
    assert validate(s, Refuel(), cc) == ["the tanks are full"]
    s_empty_tank = s_broke.clone()
    s_empty_tank.ship.fuel = 0
    assert validate(s_empty_tank, Refuel(), cc) == ["not enough credits"]
    assert validate(s, Repair(), cc) == ["the hull is whole"]
    s_dented = s_broke.clone()
    s_dented.ship.hull -= 5
    assert validate(s_dented, Repair(), cc) == ["not enough credits"]

    # Heal, Hire, Outfit, BuyProbe rejections.
    assert validate(s, Heal(s.crew[0].id), cc) == ["no wounded crew member by that id"]
    s_wounded = s_broke.clone()
    s_wounded.crew[0].status = "wounded"
    assert validate(s_wounded, Heal(s_wounded.crew[0].id), cc) == ["not enough credits"]
    assert validate(s, Hire(s.crew[0].id), cc) == ["that post is not empty"]
    s_dead = s_broke.clone()
    s_dead.crew[0].status = "dead"
    assert validate(s_dead, Hire(s_dead.crew[0].id), cc) == ["not enough credits"]

    assert validate(s, Outfit("nobody", "grenades"), cc) == ["no such crew member"]
    assert validate(s, Outfit(s.crew[0].id, "item:raygun"), cc) == ["unknown escape item 'raygun'"]
    assert any("already carries" in m for m in validate(s, Outfit(s.crew[0].id, "item:tether"), cc))
    assert any("no room" in m for m in validate(s, Outfit(s.crew[0].id, "flashbangs", qty=3), cc))  # E1
    leader = next(m for m in s.crew if m.role == "leader")
    assert any("carries at most" in m for m in validate(s, Outfit(leader.id, "flashbangs", qty=99), cc))
    assert validate(s, Outfit(s.crew[0].id, "weird_kit"), cc) == ["unknown kit 'weird_kit'"]
    assert validate(s_broke, Outfit(leader.id, "flashbangs", qty=1), cc) == ["not enough credits"]

    assert any("probes" in m for m in validate(s, BuyProbe(qty=999), cc))
    assert validate(s_broke, BuyProbe(qty=1), cc) == ["not enough credits"]

    # Shipyard & Clinic service missing at Tycho, then tested at Gateway / Phobos.
    assert any("has no shipyard" in m for m in validate(s, Upgrade("plating"), cc))
    assert any("has no clinic" in m for m in validate(s, Augment(s.crew[0].id, "mag_boots"), cc))

    s_phobos = s.clone()
    s_phobos.station = "phobos"
    assert any("does not fit" in m for m in validate(s_phobos, Upgrade("reactor2"), cc))
    assert any("fitted first" in m for m in validate(s_phobos, Upgrade("tanks2"), cc))
    s_phobos.ship.upgrades.append("tanks")
    assert validate(s_phobos, Upgrade("tanks"), cc) == ["already fitted"]
    s_phobos.credits = 0
    assert validate(s_phobos, Upgrade("drive"), cc) == ["not enough credits"]

    # Contracts, Wait and unknown action rejections.
    assert validate(s, Take("not-an-offer"), cc) == ["no such offer here"]
    s_full_jobs = s.clone()
    sample_offer = s.offers[s.station][0]
    s_full_jobs.jobs = [
        Contract(f"j{i}", "J", s.station, s.station, "repossession", "ai", 100, 99)
        for i in range(cc.rules.max_jobs)
    ]
    assert any("already hold" in m for m in validate(s_full_jobs, Take(sample_offer.id), cc))

    assert validate(s, Launch("missing"), cc) == ["no such contract"]
    s_away = s.clone()
    s_away.jobs = [Contract("jaway", "Away", s.station, "gateway", "repossession", "ai", 100, 99)]
    assert any("the job is at" in m for m in validate(s_away, Launch("jaway"), cc))
    s_here_job = s.clone()
    s_here_job.jobs = [Contract("jhere", "Here", s.station, s.station, "repossession", "ai", 100, 99)]
    assert validate(s_here_job, Launch("jhere", crew=()), cc) == ["send at least one crew member"]
    for m in s_here_job.crew:
        m.status = "dead"
    assert validate(s_here_job, Launch("jhere"), cc) == ["no crew left"]

    assert any("wait 1 to" in m for m in validate(s, Wait(0), cc))
    bogus_action: object = "bogus"
    assert any("unknown action" in m for m in validate(s, bogus_action, cc))  # noqa: ARG005
