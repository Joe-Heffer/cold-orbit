"""Chrome and debt (campaign rules U5 to U11): clinics, financing, instalments, repossession,
the creditor taking over cash debt, and skipping out on it."""

from __future__ import annotations

import json
import math

import pytest

from cold_orbit.campaign.actions import (
    Augment,
    Debrief,
    Hire,
    Launch,
    Repay,
    Skip,
    Take,
    Travel,
    Wait,
    action_from_dict,
    action_to_dict,
)
from cold_orbit.campaign.apply import apply, new_campaign, validate
from cold_orbit.campaign.chrome import augment_price, finance_amount
from cold_orbit.campaign.config import load_campaign
from cold_orbit.campaign.state import CampaignState, Contract, Financed, Loan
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
    s.station = "gateway"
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


# ----- U10: the creditor takes over cash debt --------------------------------------------
def test_u10_cash_debt_past_the_limit_passes_to_the_creditor(cc):
    r = cc.rules
    s, _ = new_campaign(cc, 0)
    s.credits = -r.debt_limit
    s.next_wage_day = s.day + 1
    s2, evs = apply(s, Wait(1), cc)
    assert s2.outcome is None, "going broke no longer ends the campaign"
    cleared = r.debt_limit + r.wage * len(s.living())
    owed = math.ceil(cleared * (1 + r.debt_fee) - 1e-9)
    assert s2.credits == 0
    assert s2.loans[r.debt_creditor].balance == owed
    assert s2.loans[r.debt_creditor].due_day == s2.day + r.loan_days
    ev = next(e for e in evs if e.kind.value == "debt_taken_over")
    wages = next(e for e in evs if e.kind.value == "wages_paid")
    assert wages.id in ev.caused_by and ev.data["cleared"] == cleared


def test_u10_creditor_debt_ignores_the_cap_and_adds_to_an_existing_loan(cc):
    r = cc.rules
    s, _ = new_campaign(cc, 0)
    s.loans[r.debt_creditor] = Loan(r.loan_cap, s.day + 5)
    s.credits = -r.debt_limit
    s.next_wage_day = s.day + 1
    s2, _ = apply(s, Wait(1), cc)
    loan = s2.loans[r.debt_creditor]
    assert loan.balance > r.loan_cap
    assert loan.due_day == s.day + 5, "the existing schedule stands"


def test_u8_missed_fees_stop_at_the_cap(cc):
    r = cc.rules
    s, _ = new_campaign(cc, 0)
    s.credits = 0
    s.loans["inner"] = Loan(r.loan_missed_cap - 10, s.day + 1)
    s2, evs = apply(s, Wait(1), cc)
    assert s2.loans["inner"].balance == r.loan_missed_cap, "the fee is cut to reach the cap exactly"
    s3, evs = apply(s2, Wait(r.loan_days), cc)
    missed = [e for e in evs if e.kind.value == "loan_instalment_missed"]
    assert missed and missed[0].data["fee"] == 0
    assert s3.loans["inner"].balance == r.loan_missed_cap
    assert s3.rep["inner"] < s2.rep["inner"], "a miss still costs reputation"
    s4 = s.clone()
    s4.loans["inner"] = Loan(r.loan_missed_cap + 500, s.day + 1)
    s5, _ = apply(s4, Wait(1), cc)
    assert s5.loans["inner"].balance == r.loan_missed_cap + 500, (
        "no fee above the cap, and nothing taken off"
    )


def test_u10_misses_on_creditor_debt_cost_reputation_but_not_the_campaign(cc):
    r = cc.rules
    s, _ = new_campaign(cc, 0)
    s.credits = -r.debt_limit
    s.next_wage_day = s.day + 1
    rep0 = s.rep[r.debt_creditor]
    s2, evs = apply(s, Wait(r.loan_days * 3), cc)
    assert s2.outcome is None
    assert "loan_instalment_missed" in kinds(evs)
    assert "augment_repossessed" not in kinds(evs), "nothing financed to take back"
    assert s2.rep[r.debt_creditor] < rep0


# ----- U11: skipping out on the creditor at a Free Port -----------------------------------
def in_debt_at(cc, station="hollow", arc_stage=1) -> CampaignState:
    """Owing the Compact 2,000 cr, docked at a station, past the first story job."""
    s, _ = new_campaign(cc, 0)
    s.station = station
    s.arc_stage = arc_stage
    s.loans[cc.rules.debt_creditor] = Loan(2000, s.day + 5)
    return s


def test_u11_skip_wipes_the_creditor_debt_and_its_goodwill(cc):
    r = cc.rules
    s = in_debt_at(cc)
    s.member("eng").augments.append("mag_boots")
    s.loans[r.debt_creditor].financed.append(Financed("eng", "mag_boots", 600))
    credits = s.credits
    s2, evs = apply(s, Skip(), cc)
    assert r.debt_creditor not in s2.loans and s2.skipped
    assert s2.rep[r.debt_creditor] == r.skip_rep
    assert s2.credits == credits
    assert s2.member("eng").augments == ["mag_boots"], "the chrome stays"
    s.credits = -900
    s3, evs3 = apply(s, Skip(), cc)
    assert s3.credits == 0, "cash debt is cleared too"
    assert next(e for e in evs3 if e.kind.value == "debt_skipped").data["cash"] == 900
    assert kinds(evs)[:2] == ["debt_skipped", "rep_changed"]
    assert any("refuse" in e for e in validate(s2, Travel("tycho"), cc)), (
        "Compact stations close (F2)"
    )
    assert validate(s2, Skip(), cc), "once per campaign"


def test_u11_skip_needs_a_free_port_a_debt_and_a_reachable_story(cc):
    r = cc.rules
    assert validate(in_debt_at(cc, station="phobos"), Skip(), cc), "Ares do not shelter debtors"
    s = in_debt_at(cc)
    del s.loans[r.debt_creditor]
    assert validate(s, Skip(), cc), "nothing owed"
    s = in_debt_at(cc, arc_stage=0)
    assert any("story" in e for e in validate(s, Skip(), cc)), (
        "the first story job is offered at Tycho"
    )
    s.jobs.append(
        Contract(
            id="arc-0",
            title="Cold Ledger",
            offer="tycho",
            site="hollow",
            map="hollow-vault",
            guards="ai",
            pay=900,
            deadline=99,
            arc_stage=0,
        )
    )
    assert not validate(s, Skip(), cc), "once the story job is held, the skip is open"


def test_u11_after_a_skip_going_broke_loses(cc):
    r = cc.rules
    s, _ = apply(in_debt_at(cc), Skip(), cc)
    s.credits = -r.debt_limit
    s.next_wage_day = s.day + 1
    s2, evs = apply(s, Wait(1), cc)
    assert s2.outcome == "campaign_loss" and "skipped" in s2.outcome_reason
    assert "debt_taken_over" not in kinds(evs)


def test_u11_the_view_offers_the_skip_only_at_free_ports(cc):
    s = in_debt_at(cc)
    v = make_view(s, cc)
    assert v["dock"]["skip"] == {"owed": 2000, "cash": 0, "blocked": None}
    assert "skip" not in make_view(in_debt_at(cc, station="phobos"), cc)["dock"]
    assert action_from_dict(action_to_dict(Skip())) == Skip()
