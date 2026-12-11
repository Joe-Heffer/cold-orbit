"""Reach: strains and the upgrade ladder (docs/campaign-rules.md, rules R1 to R7)."""

from __future__ import annotations

import math

import pytest

from cold_orbit.campaign import economy as eco
from cold_orbit.campaign.actions import FlyStep, Travel, Undock, Upgrade, Wait
from cold_orbit.campaign.apply import apply, new_campaign, plot, validate
from cold_orbit.campaign.config import campaign_from_texts, campaign_texts, load_campaign
from cold_orbit.campaign.context import Ctx
from cold_orbit.campaign.events import CK
from cold_orbit.campaign.orbits import body_velocity, position, strains_at
from cold_orbit.campaign.travel import fly
from cold_orbit.campaign.view import make_view


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def adrift(cc, pos, vel=None, upgrades=()):
    """A ship in manual flight at `pos`, coasting on a circular heliocentric orbit."""
    s, _ = new_campaign(cc, 0)
    s, _ = apply(s, Undock(), cc)
    if vel is None:
        r = math.hypot(*pos)
        v = math.sqrt(cc.rules.solar_mu / r)
        vel = (-pos[1] / r * v, pos[0] / r * v)
    s.free_flight.pos, s.free_flight.vel = pos, vel
    s.ship.upgrades = list(upgrades)
    return s


def near_jupiter(cc, upgrades=()):
    s, _ = new_campaign(cc, 0)
    p = position(cc, "jupiter", s.day)
    return adrift(cc, (p[0] + 0.3, p[1]), body_velocity(cc, "jupiter", s.day), upgrades)


def days(s, cc, n):
    evs = []
    for _ in range(n):
        s, e = apply(s, FlyStep(1.0, 0.0, 0.0), cc)
        evs += e
    return s, evs


def strain_events(evs):
    return [e for e in evs if e.kind == CK.STRAIN]


def test_regions(cc):
    assert strains_at(cc, (1.0, 0.0), 0) == []
    assert strains_at(cc, (0.4, 0.0), 0) == ["solar"]
    assert strains_at(cc, (0.0, 2.7), 0) == ["debris"]
    assert strains_at(cc, (20.0, 0.0), 0) == ["cold", "deep_cold", "deep_radiation"]
    j = position(cc, "jupiter", 0)
    assert "radiation" in strains_at(cc, (j[0] + 0.3, j[1]), 0)


def test_a_belt_day_costs_hull_unless_shielded(cc):
    s = adrift(cc, (0.0, 2.7))
    s1, evs = apply(s, FlyStep(1.0, 0.0, 0.0), cc)
    (ev,) = strain_events(evs)
    assert s1.ship.hull == s.ship.hull - 1 and ev.data["hull"] == -1 and ev.data["strains"] == ["debris"]
    s2, evs = apply(adrift(cc, (0.0, 2.7), upgrades=["whipple"]), FlyStep(1.0, 0.0, 0.0), cc)
    assert not strain_events(evs) and s2.ship.hull == s.ship.hull


def test_docked_days_are_sheltered(cc):
    s, _ = new_campaign(cc, 0)
    _, evs = apply(s, Wait(5), cc)
    assert not strain_events(evs)


def test_rad_shielding_halves_then_cancels_jovian_radiation_and_the_reactor_stops_heater_drain(cc):
    bare, _ = days(near_jupiter(cc), cc, 2)
    mk1, _ = days(near_jupiter(cc, ["shielding"]), cc, 2)
    mk2, _ = days(near_jupiter(cc, ["shielding", "shielding2", "reactor"]), cc, 2)
    hull0 = near_jupiter(cc).ship.hull
    fuel0 = near_jupiter(cc).ship.fuel
    assert hull0 - bare.ship.hull == 8
    assert hull0 - mk1.ship.hull == 4
    assert mk2.ship.hull == hull0
    assert fuel0 - bare.ship.fuel == 2 and mk2.ship.fuel == fuel0


def test_fractional_rates_spread_over_days_without_chance(cc):
    s, _ = new_campaign(cc, 0)
    s.ship.upgrades = ["shielding"]
    lost = sum(eco.strain_day(s, cc, ["debris", "deep_radiation"], d)[0] for d in range(10))
    assert lost == 10 + 10  # debris 1/day; cosmic rays 2/day halved to 1/day


def test_heater_drain_stops_at_an_empty_tank(cc):
    s = adrift(cc, (20.0, 0.0), vel=(0.0, 0.0), upgrades=["shielding", "shielding2"])
    s.ship.fuel = 2
    s1, _ = days(s, cc, 3)
    assert s1.ship.fuel == 0 and s1.outcome is None


def test_strain_can_break_the_hull(cc):
    s = near_jupiter(cc)
    s.ship.hull = 3
    s1, evs = apply(s, FlyStep(1.0, 0.0, 0.0), cc)
    assert s1.outcome == "campaign_loss" and "radiation" in s1.outcome_reason
    assert evs[-1].kind == CK.OVER and evs[-1].caused_by == (strain_events(evs)[0].id,)


def test_course_preview_reports_strain_and_fatal_legs(cc):
    s, _ = new_campaign(cc, 0)
    p = plot(s, "ganymede", "cruise", cc)
    assert p["strain_hull"] > 0 and "radiation" in p["strains"] and not p["strain_fatal"]
    s.ship.hull = p["strain_hull"]
    assert plot(s, "ganymede", "cruise", cc)["strain_fatal"]
    s.ship.upgrades = ["whipple", "shielding", "shielding2", "reactor"]
    p2 = plot(s, "ganymede", "cruise", cc)
    assert p2["strain_hull"] == 0 and p2["strain_fuel"] == 0
    assert plot(s, "gateway", "cruise", cc)["strain_hull"] == 0


def test_flying_the_previewed_course_costs_what_was_shown(cc):
    s, _ = new_campaign(cc, 0)
    s.ship.upgrades = ["tanks"]
    s.ship.fuel = eco.fuel_max(s, cc)
    p = plot(s, "hollow", "cruise", cc)
    s1, evs = apply(s, Travel("hollow", "cruise"), cc)
    while s1.encounter is not None or s1.transit is not None:
        if s1.encounter is not None:
            s1.encounter = None  # take the strain alone: skip whatever was met
        ctx = Ctx(s1, cc)
        fly(ctx)
        evs += ctx.events
    lost = -sum(e.data["hull"] for e in strain_events(evs))
    assert lost == p["strain_hull"] > 0


def test_upgrade_ladder_needs_the_earlier_tier(cc):
    s, _ = new_campaign(cc, 0)
    s.station, s.credits = "phobos", 10_000
    assert any("first" in e for e in validate(s, Upgrade("tanks2"), cc))
    s1, _ = apply(s, Upgrade("tanks"), cc)
    s2, _ = apply(s1, Upgrade("tanks2"), cc)
    assert eco.fuel_max(s2, cc) == cc.rules.fuel_max + 120
    s.station = "gateway"
    assert validate(s, Upgrade("shielding2"), cc)  # not sold here


def test_view_shows_cover_and_locked_tiers(cc):
    s, _ = new_campaign(cc, 0)
    s.station = "phobos"
    s.ship.upgrades = ["whipple"]
    v = make_view(s, cc)
    assert v["ship"]["strain_cover"]["debris"] == 0.0 and v["ship"]["strain_cover"]["radiation"] == 1.0
    ups = {u["id"]: u for u in v["dock"]["upgrades"]}
    assert ups["tanks2"]["locked"] and not ups["tanks"]["locked"]


@pytest.mark.parametrize(
    ("needle", "patch", "error"),
    [
        ('trait = "debris"', 'trait = "nonsense"', "no upgrade has trait"),
        ('requires = "tanks"', 'requires = "nowhere"', "unknown requirement"),
        ('near_body = "jupiter"', 'near_body = "vulcan"', "unknown body"),
    ],
)
def test_config_links_are_checked(needle, patch, error):
    texts = campaign_texts()
    texts = {k: v.replace(needle, patch, 1) if k == "rules" else v for k, v in texts.items()}
    with pytest.raises(ValueError, match=error):
        campaign_from_texts(texts)
