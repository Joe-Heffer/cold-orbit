"""Jump gates (campaign rules G1 to G4)."""

from __future__ import annotations

import pytest

from cold_orbit.campaign.actions import Jump
from cold_orbit.campaign.apply import apply, new_campaign, validate
from cold_orbit.campaign.bots import CampaignBot
from cold_orbit.campaign.config import campaign_from_texts, campaign_texts, load_campaign
from cold_orbit.campaign.context import Ctx
from cold_orbit.campaign.contracts import advance_arc
from cold_orbit.campaign.events import CK
from cold_orbit.campaign.view import make_view, routes, static_info


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def docked(cc, station="gateway", stage=0, credits=2000):
    s, _ = new_campaign(cc, 0)
    s.station, s.arc_stage, s.credits = station, stage, credits
    return s


def test_gates_are_shut_until_the_arc_opens_them(cc):
    s = docked(cc, stage=0)
    assert validate(s, Jump("jovian"), cc) == ["the Jovian gate is shut"]
    s.arc_stage = 1
    assert validate(s, Jump("jovian"), cc) == []
    assert validate(s, Jump("saturnian"), cc) == ["the Saturnian gate is shut"]
    s.arc_stage = 2
    assert validate(s, Jump("saturnian"), cc) == []


def test_a_jump_costs_its_toll_fuel_and_days_and_docks_at_the_far_end(cc):
    g = cc.gates["jovian"]
    s = docked(cc, stage=1)
    before = s.clone()
    s2, evs = apply(s, Jump("jovian"), cc)
    assert s2.station == "callisto"
    assert s2.day == before.day + g.days
    assert s2.ship.fuel == before.ship.fuel - g.fuel
    jumped = next(e for e in evs if e.kind == CK.JUMPED)
    assert jumped.data["toll"] > 0 and jumped.data["dest"] == "callisto"
    assert s2.stats["jumps"] == 1
    # G2: the ship is inside the gate, so no strain and no encounter reaches it.
    assert not [e for e in evs if e.kind in (CK.STRAIN, CK.ENCOUNTER)]
    assert s2.encounter is None
    # The input is never modified, and the gate works both ways.
    assert s.station == "gateway" and s.day == before.day
    s3, _ = apply(s2, Jump("jovian"), cc)
    assert s3.station == "gateway"


def test_a_jump_needs_the_gate_station_the_fuel_and_the_toll(cc):
    assert validate(docked(cc, "tycho", 1), Jump("jovian"), cc) == ["the Jovian gate does not open from here"]
    s = docked(cc, stage=1, credits=10)
    assert validate(s, Jump("jovian"), cc)[0].startswith("the toll is")
    s = docked(cc, stage=1)
    s.ship.fuel = cc.gates["jovian"].fuel - 1
    assert validate(s, Jump("jovian"), cc)[0].startswith("needs")
    assert validate(s, Jump("nowhere"), cc) == ["unknown gate 'nowhere'"]


def test_winning_a_stage_announces_the_gates_it_opens(cc):
    s = docked(cc, stage=0)
    ctx = Ctx(s, cc)
    advance_arc(ctx, ctx.emit(CK.PAID, "paid"))
    opened = [e for e in ctx.events if e.kind == CK.GATE_OPENED]
    assert [e.data["gate"] for e in opened] == ["jovian"]
    assert opened[0].caused_by


def test_the_view_shows_gates_open_and_shut(cc):
    s = docked(cc, stage=1)
    v = make_view(s, cc)
    assert v["gates_open"] == ["jovian"]
    here = {g["id"]: g for g in v["dock"]["gates"]}
    assert here["jovian"]["open"] and here["jovian"]["blocked"] is None
    assert not here["saturnian"]["open"] and here["saturnian"]["opens_with"] == cc.arc[1].title
    assert static_info(cc)["gates"]["saturnian"]["ends"] == ["gateway", "titan"]
    assert make_view(docked(cc, "tycho", 1), cc)["dock"]["gates"] == []


def test_bots_route_through_an_open_gate(cc):
    bot = CampaignBot(0, static_info(cc))
    s = docked(cc, stage=2)  # the next arc job is offered at Titan
    v = make_view(s, cc)
    assert bot.travel(v, routes(s, cc), s.station) == {"type": "Jump", "gate": "saturnian"}
    s = docked(cc, "tycho", stage=2)
    v = make_view(s, cc)
    assert bot.travel(v, routes(s, cc), s.station) == {"type": "Travel", "dest": "gateway", "throttle": "cruise"}
    s = docked(cc, "tycho", stage=0)  # no gate open: the bot flies the long way
    v = make_view(s, cc)
    assert bot.travel(v, routes(s, cc), s.station)["type"] != "Jump"


@pytest.mark.parametrize(
    ("needle", "patch", "error"),
    [
        ('ends = ["gateway", "callisto"]', 'ends = ["gateway", "gateway"]', "two different stations"),
        ('ends = ["gateway", "callisto"]', 'ends = ["gateway", "vulcan"]', "two different stations"),
        ("opens_after = 1 ", "opens_after = 9 ", "past the last arc stage"),
    ],
)
def test_gate_config_is_checked(needle, patch, error):
    texts = campaign_texts()
    assert needle in texts["system"]
    texts = {k: v.replace(needle, patch, 1) if k == "system" else v for k, v in texts.items()}
    with pytest.raises(ValueError, match=error):
        campaign_from_texts(texts)
