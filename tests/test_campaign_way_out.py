"""M8 preview: every course says whether the ship would have a way out on arrival,
and campaign bots do not fly one-way."""

from __future__ import annotations

import pytest

from cold_orbit.campaign.apply import new_campaign
from cold_orbit.campaign.bots import CampaignBot
from cold_orbit.campaign.config import load_campaign
from cold_orbit.campaign.context import Ctx
from cold_orbit.campaign.state import Contract
from cold_orbit.campaign.station import check_stranded, has_way_out
from cold_orbit.campaign.view import make_view, routes, static_info


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def docked(cc, station="titan", stage=2, credits=2000, fuel=None):
    s, _ = new_campaign(cc, 0)
    s.station, s.arc_stage, s.credits = station, stage, credits
    if fuel is not None:
        s.ship.fuel = fuel
    return s


def course(s, cc, dest, throttle="cruise"):
    return next(r for r in routes(s, cc) if r["dest"] == dest and r["throttle"] == throttle)


def hulk_job(cc, pay=1000):
    return Contract(
        id="arc-2",
        title="The Long Patience",
        offer="titan",
        site="hulk",
        map=cc.stations["hulk"].maps[0],
        guards="ai",
        pay=pay,
        deadline=10**6,
        client="ring",
        target=None,
        arc_stage=2,
    )


def test_a_course_that_empties_the_tank_at_a_fuel_less_site_is_one_way(cc):
    s = docked(cc, "titan", credits=5000)
    r = course(s, cc, "hulk")
    assert "fuel" not in cc.stations["hulk"].services
    assert r["affordable"] and r["arrive_fuel"] < course(docked(cc, "hulk"), cc, "hollow")["fuel"]
    assert r["way_out"] is False


def test_a_short_hop_with_fuel_and_money_to_spare_has_a_way_out(cc):
    s = docked(cc, "tycho", stage=0, credits=2000)
    r = course(s, cc, "gateway")
    assert r["way_out"] is True
    assert r["arrive_fuel"] == s.ship.fuel - r["fuel"] - r["strain_fuel"]


def test_wages_on_the_way_and_held_pay_at_the_site_count(cc):
    s = docked(cc, "titan", credits=0)
    r = course(s, cc, "hollow")
    bill = cc.rules.wage * len(s.living())
    assert r["days"] > cc.rules.wage_days and r["arrive_credits"] <= -bill  # at least one payday on the way
    before = r["arrive_credits"]
    s.jobs.append(hulk_job(cc))
    s.jobs[-1].site = "hollow"
    assert course(s, cc, "hollow")["arrive_credits"] == before + 1000


def test_stranding_check_is_unchanged(cc):
    s = docked(cc, "hulk", credits=0, fuel=0)
    assert not has_way_out(s, cc, "hulk")
    s.jobs.append(hulk_job(cc))  # a job here: not stranded yet
    ctx = Ctx(s, cc)
    check_stranded(ctx)
    assert s.outcome is None
    s.jobs.clear()
    check_stranded(ctx)
    assert s.outcome == "campaign_loss" and "stranded at Long Patience" in (s.outcome_reason or "")


def test_bots_will_not_fly_one_way(cc):
    for style in ("cautious", "mercenary", "trader"):
        bot = CampaignBot(0, static_info(cc), style)
        s = docked(cc, "titan", credits=5000)
        s.jobs.append(hulk_job(cc))
        v = make_view(s, cc)
        rs = routes(s, cc)
        assert next(r for r in rs if r["dest"] == "hulk" and r["throttle"] == "cruise")["way_out"] is False
        a = bot.travel(v, rs, s.station)
        assert a != {"type": "Travel", "dest": "hulk", "throttle": "cruise"}
        assert a["type"] in ("Jump", "Travel")  # stages through the gate or a fuel stop


def test_a_broke_cautious_bot_takes_paying_work(cc):
    bot = CampaignBot(0, static_info(cc), "cautious")
    s = docked(cc, "titan", credits=0)
    assert bot._works(make_view(s, cc))
    s.credits = 5000
    assert not bot._works(make_view(s, cc))
