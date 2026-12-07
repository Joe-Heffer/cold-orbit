"""Chrome and debt (campaign rules U5 to U9): clinics, financing, instalments, repossession."""

from __future__ import annotations

import json

import pytest

from cold_orbit.campaign.actions import (
    Augment,
    Debrief,
    Hire,
    Launch,
    Repay,
    Take,
    Wait,
    action_from_dict,
    action_to_dict,
)
from cold_orbit.campaign.apply import apply, new_campaign, validate
from cold_orbit.campaign.chrome import augment_price, finance_amount
from cold_orbit.campaign.config import load_campaign
from cold_orbit.campaign.state import CampaignState
from cold_orbit.campaign.view import make_view, static_info


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def at_clinic(cc, station="gateway", credits=5000) -> CampaignState:
    s, _ = new_campaign(cc, 0)
    s.station = station
    s.credits = credits
    return s


def kinds(evs) -> list[str]:
    return [e.kind.value for e in evs]


def test_u5_cash_purchase_fits_the_augment(cc):
    s = at_clinic(cc)
    price = augment_price(s, cc, "gateway", "mag_boots")
    s2, evs = apply(s, Augment("eng", "mag_boots"), cc)
    assert s2.member("eng").augments == ["mag_boots"]
    assert s2.credits == s.credits - price
    assert "crew_augmented" in kinds(evs)
    assert not s2.loans


def test_u5_clinic_limits(cc):
    s = at_clinic(cc)
    assert validate(s, Augment("eng", "optic_link"), cc), "Gateway does not fit optic links"
    s.station = "tycho"
    assert validate(s, Augment("eng", "mag_boots"), cc), "Tycho has no clinic"
    s.station = "hollow"
    s, _ = apply(s, Augment("eng", "mag_boots"), cc)
    assert validate(s, Augment("eng", "mag_boots"), cc), "one of each"
    s, _ = apply(s, Augment("eng", "air_tank"), cc)
    assert validate(s, Augment("eng", "optic_link"), cc), f"at most {cc.rules.augment_slots}"
    s.member("sco").status = "dead"
    assert validate(s, Augment("sco", "air_tank"), cc)
    s.credits = 0
    assert validate(s, Augment("gun", "air_tank"), cc) == ["not enough credits"]


def test_u6_financing_costs_nothing_now_and_owes_the_stations_faction(cc):
    s = at_clinic(cc, credits=0)
    owed = finance_amount(s, cc, "gateway", "wired_reflexes")
    assert owed > augment_price(s, cc, "gateway", "wired_reflexes")
    s2, _ = apply(s, Augment("gun", "wired_reflexes", finance=True), cc)
    assert s2.credits == 0
    assert s2.loans["inner"].balance == owed
    assert s2.loans["inner"].due_day == s.day + cc.rules.loan_days
    assert s2.member("gun").augments == ["wired_reflexes"]


def test_u6_lenders_need_reputation_and_cap_the_debt(cc):
    s = at_clinic(cc, credits=0)
    s.rep["inner"] = cc.rules.loan_rep - 1
    assert validate(s, Augment("gun", "mag_boots", finance=True), cc)
    s.rep["inner"] = 10
    s.station = "hollow"
    for cid, aug in (("eng", "wired_reflexes"), ("gun", "mag_boots")):
        s, _ = apply(s, Augment(cid, aug, finance=True), cc)
    errs = validate(s, Augment("sco", "optic_link", finance=True), cc)
    assert errs and "beyond" in errs[0]


def test_u7_instalments_are_collected_wherever_the_ship_is(cc):
    s = at_clinic(cc, credits=0)
    s, _ = apply(s, Augment("eng", "mag_boots", finance=True), cc)
    owed = s.loans["inner"].balance
    s.station = "titan"  # a Union port: the Compact still collects
    s.credits = 5000
    s2, evs = apply(s, Wait(cc.rules.loan_days), cc)
    assert "loan_instalment_paid" in kinds(evs)
    assert s2.loans["inner"].balance == owed - cc.rules.loan_instalment
    assert s2.loans["inner"].due_day == s.loans["inner"].due_day + cc.rules.loan_days


def test_u7_repay_early_clears_the_loan(cc):
    s = at_clinic(cc, credits=0)
    s, _ = apply(s, Augment("eng", "air_tank", finance=True), cc)
    s.credits = 5000
    s2, evs = apply(s, Repay("inner"), cc)
    assert "inner" not in s2.loans and "loan_repaid" in kinds(evs)
    assert s2.credits == 5000 - s.loans["inner"].balance
    assert validate(s2, Repay("inner"), cc)
    s.credits = 100
    s3, _ = apply(s, Repay("inner"), cc)
    assert s3.loans["inner"].balance == s.loans["inner"].balance - 100 and s3.credits == 0


def test_u8_missed_instalment_grows_the_debt_and_costs_reputation(cc):
    s = at_clinic(cc, credits=0)
    s, _ = apply(s, Augment("eng", "mag_boots", finance=True), cc)
    owed = s.loans["inner"].balance
    s2, evs = apply(s, Wait(cc.rules.loan_days), cc)
    assert "loan_instalment_missed" in kinds(evs)
    loan = s2.loans["inner"]
    assert loan.missed == 1
    assert loan.balance > owed
    assert s2.rep["inner"] == s.rep["inner"] - cc.rules.loan_missed_rep


def test_u9_repeated_misses_repossess_the_last_financed_augment(cc):
    s = at_clinic(cc, credits=0)
    s, _ = apply(s, Augment("eng", "mag_boots", finance=True), cc)
    s, _ = apply(s, Augment("gun", "air_tank", finance=True), cc)
    s2, evs = apply(s, Wait(cc.rules.loan_days * cc.rules.loan_repossess), cc)
    assert "augment_repossessed" in kinds(evs)
    assert s2.member("gun").augments == [] and s2.member("gun").status == "wounded"
    assert s2.member("eng").augments == ["mag_boots"]
    assert s2.loans["inner"].missed == 0


def test_dead_crew_lose_their_chrome_but_not_the_debt(cc):
    s = at_clinic(cc, credits=5000)
    s.station = "hollow"
    s, _ = apply(s, Augment("sco", "optic_link", finance=True), cc)
    owed = s.loans["belt"].balance
    s.member("sco").status = "dead"
    s2, _ = apply(s, Hire("sco"), cc)
    assert s2.member("sco").augments == []
    assert s2.loans["belt"].balance == owed
    assert s2.loans["belt"].financed == []


def test_augments_go_on_missions_and_survive_the_debrief(cc):
    s = at_clinic(cc, station="tycho")
    s, _ = apply(s, Take("arc-0"), cc)
    s.station = "hollow"
    s, _ = apply(s, Augment("eng", "mag_boots"), cc)
    s2, _ = apply(s, Launch("arc-0", ("eng", "gun")), cc)
    assert s2.mission.crew[0].augments == ("mag_boots",)
    crew = [c.to_dict() for c in s2.mission.crew]
    s3, _ = apply(s2, Debrief({"outcome": "crew_win", "reason": "won", "crew": crew}), cc)
    assert s3.member("eng").augments == ["mag_boots"]


def test_view_save_and_actions_round_trip(cc):
    s = at_clinic(cc, credits=0)
    s, _ = apply(s, Augment("eng", "mag_boots", finance=True), cc)
    v = make_view(s, cc)
    json.dumps(v)
    assert v["loans"]["inner"]["balance"] == s.loans["inner"].balance
    assert v["debt"] == s.debt()
    assert v["crew"][0]["augments"] == ["mag_boots"]
    assert {a["id"] for a in v["dock"]["clinic"]} == {"mag_boots", "air_tank", "wired_reflexes"}
    assert "mag_boots" in static_info(cc)["augments"]
    d = json.loads(json.dumps(s.to_dict()))
    assert CampaignState.from_dict(d).to_dict() == s.to_dict()
    for a in (Augment("eng", "air_tank", True), Repay("inner", 50)):
        assert action_from_dict(action_to_dict(a)) == a
