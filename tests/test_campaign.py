"""The campaign layer (docs/campaign-rules.md): orbits, travel, encounters, economy, crew."""

from __future__ import annotations

import json
import math

import pytest

from cold_orbit.campaign import economy as eco
from cold_orbit.campaign.actions import (
    Buy,
    Choose,
    Debrief,
    Dock,
    FlyStep,
    Heal,
    Hire,
    Launch,
    Outfit,
    Refuel,
    Repair,
    Sell,
    Take,
    Travel,
    Undock,
    Upgrade,
    Wait,
    action_from_dict,
    action_to_dict,
)
from cold_orbit.campaign.apply import CampaignError, apply, new_campaign, plot, validate
from cold_orbit.campaign.config import load_campaign
from cold_orbit.campaign.events import CK
from cold_orbit.campaign.orbits import (
    body_velocity,
    dist,
    intercept,
    orbital_elements,
    position,
    region_of,
    station_position,
    step_orbit,
)
from cold_orbit.campaign.state import CampaignState, PendingEncounter
from cold_orbit.campaign.view import make_view, routes, static_info


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def start(cc, seed=0) -> CampaignState:
    s, _ = new_campaign(cc, seed)
    return s


def kinds(evs) -> list[str]:
    return [e.kind.value for e in evs]


# ----- T1 to T4: orbits and courses --------------------------------------------------------
def test_orbits_are_periodic_and_moons_follow_parents(cc):
    for bid, b in cc.bodies.items():
        a, z = position(cc, bid, 0), position(cc, bid, b.period)
        if b.parent is None:
            assert dist(a, z) < 1e-9
        else:
            p0, p1 = position(cc, b.parent, 0), position(cc, b.parent, b.period)
            rel0 = (a[0] - p0[0], a[1] - p0[1])
            rel1 = (z[0] - p1[0], z[1] - p1[1])
            assert dist(rel0, rel1) < 1e-9
        if b.orbit > 0:
            parent_pos = (0.0, 0.0) if b.parent is None else position(cc, b.parent, 123)
            r = dist(parent_pos, position(cc, bid, 123))
            lo = b.orbit * (1.0 - b.eccentricity)
            hi = b.orbit * (1.0 + b.eccentricity)
            assert lo - 1e-9 <= r <= hi + 1e-9


def test_elliptical_orbits_hit_periapsis_apoapsis_and_kepler_second_law(cc):
    for bid in ("mercury", "pluto", "eris", "halley"):
        b = cc.bodies[bid]
        direction = -1.0 if b.retrograde else 1.0
        # Days when mean anomaly M = 0 (periapsis) and M = 180 deg (apoapsis).
        d_peri = (-b.phase / 360.0) * b.period * direction
        d_apo = d_peri + 0.5 * b.period
        r_peri = math.hypot(*position(cc, bid, d_peri))
        r_apo = math.hypot(*position(cc, bid, d_apo))
        assert r_peri == pytest.approx(b.orbit * (1.0 - b.eccentricity), rel=1e-9)
        assert r_apo == pytest.approx(b.orbit * (1.0 + b.eccentricity), rel=1e-9)
        # Kepler's second law: faster near periapsis than near apoapsis.
        dt = 0.5
        v_peri = dist(position(cc, bid, d_peri), position(cc, bid, d_peri + dt))
        v_apo = dist(position(cc, bid, d_apo), position(cc, bid, d_apo + dt))
        assert v_peri > v_apo


def test_retrograde_moon_orbits_opposite_to_prograde(cc):
    def angular_step(bid: str) -> float:
        b = cc.bodies[bid]
        p0, m0 = position(cc, b.parent, 0), position(cc, bid, 0)
        p1, m1 = position(cc, b.parent, 0.1), position(cc, bid, 0.1)
        a0 = math.atan2(m0[1] - p0[1], m0[0] - p0[0])
        a1 = math.atan2(m1[1] - p1[1], m1[0] - p1[0])
        return math.remainder(a1 - a0, math.tau)

    assert angular_step("luna") > 0
    assert angular_step("triton") < 0


def test_solar_system_has_all_planets_dwarfs_and_major_moons(cc):
    planets = {bid for bid, b in cc.bodies.items() if b.kind == "planet"}
    assert planets == {"mercury", "venus", "earth", "mars", "jupiter", "saturn", "uranus", "neptune"}
    dwarfs = {bid for bid, b in cc.bodies.items() if b.kind == "dwarf"}
    assert {"ceres", "pluto", "haumea", "makemake", "eris"} <= dwarfs
    moons = {bid for bid, b in cc.bodies.items() if b.kind == "moon"}
    assert {
        "luna",
        "phobos",
        "deimos",
        "io",
        "europa",
        "ganymede",
        "callisto",
        "enceladus",
        "titan",
        "titania",
        "triton",
        "charon",
    } <= moons


def test_intercept_meets_the_target_on_arrival(cc):
    start_pos = station_position(cc, "tycho", 10)
    sp = cc.rules.throttles["cruise"].speed
    for sid in ("phobos", "hollow", "titan", "caloris"):
        days, target, au = intercept(cc, start_pos, sid, 10, sp)
        assert dist(target, station_position(cc, sid, 10 + days)) < 1e-9
        assert au / sp <= days < au / sp + 1 + 1e-9


def test_burn_is_faster_and_costs_more_fuel(cc):
    s = start(cc)
    c, b = plot(s, "titan", "cruise", cc), plot(s, "titan", "burn", cc)
    assert b["days"] < c["days"] and b["fuel"] > c["fuel"]


def test_travel_takes_days_and_fuel_and_arrives(cc):
    s = start(cc)
    p = plot(s, "gateway", "cruise", cc)
    s2, evs = apply(s, Travel("gateway"), cc)
    assert s2.station == "gateway" and s2.day == s.day + p["days"]
    assert s2.ship.fuel == s.ship.fuel - p["fuel"]
    assert "departed" in kinds(evs) and "arrived" in kinds(evs)


def test_no_travel_without_fuel(cc):
    s = start(cc)
    s.ship.fuel = 0
    assert validate(s, Travel("titan"), cc)
    with pytest.raises(CampaignError):
        apply(s, Travel("titan"), cc)


def test_apply_never_mutates_its_input(cc):
    s = start(cc, 4)
    before = json.dumps(s.to_dict(), sort_keys=True)
    for a in (Take("arc-0"), Refuel(), Travel("hollow"), Wait(3)):
        if not validate(s, a, cc):
            apply(s, a, cc)
    assert json.dumps(s.to_dict(), sort_keys=True) == before


# ----- E1 to E7: encounters ----------------------------------------------------------------
def fly_until_encounter(cc, seed):
    s = start(cc, seed)
    s, evs = apply(s, Travel("hollow"), cc)
    return s, evs


def test_encounters_are_deterministic(cc):
    a = fly_until_encounter(cc, 11)
    b = fly_until_encounter(cc, 11)
    assert kinds(a[1]) == kinds(b[1]) and a[0].day == b[0].day
    found = {fly_until_encounter(cc, seed)[0].encounter is not None for seed in range(12)}
    assert found == {True, False}, "some seeds meet an encounter on the way to Ceres, some do not"


def test_choice_resolves_encounter_and_flight_continues(cc):
    for seed in range(30):
        s, _ = fly_until_encounter(cc, seed)
        if s.encounter is None:
            continue
        card = cc.encounters[s.encounter.card]
        i = next(i for i, c in enumerate(card.choices) if not c.success.board and not c.needs_credits)
        s2, evs = apply(s, Choose(i), cc)
        assert s2.encounter is None or (s2.encounter.leg == s.encounter.leg and s2.encounter.segment > s.encounter.segment)
        assert "choice_made" in kinds(evs)
        assert all(e.caused_by for e in evs if e.kind == CK.CHECK)
        return
    pytest.fail("no encounter in 30 seeds")


def test_boarding_launches_a_mission_and_debrief_pays_the_reward(cc):
    s = next(s for s, _ in (fly_until_encounter(cc, seed) for seed in range(40)) if s.encounter is not None)
    s.encounter = PendingEncounter("silent", s.encounter.region, s.encounter.faction, s.encounter.leg, s.encounter.segment)
    s2, evs = apply(s, Choose(0), cc)
    assert s2.mission is not None and s2.mission.map == "derelict" and s2.transit is not None
    assert validate(s2, Wait(1), cc), "nothing but a debrief while a mission waits"
    res = {"outcome": "crew_win", "reason": "won", "crew": [c.to_dict() for c in s2.mission.crew]}
    s3, evs = apply(s2, Debrief(res), cc)
    assert s3.mission is None
    assert any(e.kind == CK.CREDITS and e.data["delta"] == 300 for e in evs)
    assert s3.cargo.get("medicine") == 5
    assert s3.station == "hollow" or s3.encounter is not None, "the flight carries on after the boarding"


def test_hostile_patrols_only_below_hostile_rep(cc):
    assert cc.encounters["gunship"].rep_max == cc.rules.hostile_rep
    assert cc.encounters["customs"].rep_min == cc.rules.hostile_rep


def test_region_detection(cc):
    assert region_of(cc, position(cc, "earth", 0), 0) == ("faction", "inner")
    r = (cc.rules.belt_inner + cc.rules.belt_outer) / 2
    assert region_of(cc, (0.0, -r), 0)[0] in ("belt", "faction")
    assert region_of(cc, (0.0, 4.2), 0) == ("open", None)


# ----- M, F: economy and reputation --------------------------------------------------------
def test_buy_and_sell_round_trip_loses_the_spread(cc):
    s = start(cc)
    s2, _ = apply(s, Buy("parts", 5), cc)
    assert s2.cargo == {"parts": 5}
    s3, _ = apply(s2, Sell("parts", 5), cc)
    assert s3.cargo == {} and s3.credits < s.credits


def test_prices_drift_within_bounds_and_change_by_period(cc):
    s = start(cc)
    seen = set()
    for day in range(0, 200, cc.rules.price_period):
        s.day = day
        p = eco.buy_price(s, cc, "tycho", "ice")
        base = cc.goods["ice"].price * cc.stations["tycho"].goods["ice"] * eco.rep_factor(s, cc, "inner")
        assert base * (1 - cc.rules.price_drift) - 1 <= p <= base * (1 + cc.rules.price_drift) + 1
        seen.add(p)
    assert len(seen) > 3


def test_good_reputation_lowers_prices(cc):
    s = start(cc)
    s.rep["inner"] = 0
    a = eco.buy_price(s, cc, "tycho", "medicine")
    s.rep["inner"] = 100
    assert eco.buy_price(s, cc, "tycho", "medicine") < a


def test_docking_refused_at_low_reputation(cc):
    s = start(cc)
    s.rep["ares"] = cc.rules.dock_rep - 1
    assert any("refuse" in e for e in validate(s, Travel("phobos"), cc))


def test_cargo_space_and_credits_limit_buying(cc):
    s = start(cc)
    assert validate(s, Buy("ice", eco.cargo_max(s, cc) + 1), cc)
    s.credits = 0
    assert validate(s, Buy("ice", 1), cc)


def test_wages_are_paid_and_debt_loses_without_a_creditor(cc):
    s = start(cc)
    s2, evs = apply(s, Wait(cc.rules.wage_days), cc)
    assert s2.credits == s.credits - cc.rules.wage * 4
    assert "wages_paid" in kinds(evs)
    s.credits = -cc.rules.debt_limit
    no_creditor = cc.model_copy(update={"rules": cc.rules.model_copy(update={"debt_creditor": None})})
    s3, _ = apply(s, Wait(cc.rules.wage_days), no_creditor)
    assert s3.outcome == "campaign_loss"


def test_refuel_repair_and_upgrade(cc):
    s = start(cc)
    s.ship.hull -= 10
    s.ship.fuel -= 20
    s2, _ = apply(s, Refuel(), cc)
    assert s2.ship.fuel == eco.fuel_max(s2, cc)
    s3, _ = apply(s2, Repair(), cc)
    assert s3.ship.hull == eco.hull_max(s3, cc)
    s3.station = "gateway"
    s3.credits = 5000
    s4, _ = apply(s3, Upgrade("plating"), cc)
    assert eco.hull_max(s4, cc) == cc.rules.hull_max + 40 and s4.ship.hull == s3.ship.hull + 40
    assert validate(s4, Upgrade("plating"), cc)


# ----- C: the crew -------------------------------------------------------------------------
def test_outfit_respects_kit_capacity_and_limits(cc):
    s = start(cc)
    s.credits = 5000
    assert not validate(s, Outfit("sco", "grenades"), cc), "E1: anyone may carry any kit"
    s2, _ = apply(s, Outfit("sco", "grenades", 2), cc)
    assert s2.member("sco").grenades == 2  # 2 decoys + 2 grenades fill the scout's 4
    assert any("no room" in m for m in validate(s2, Outfit("sco", "flashbangs"), cc))
    s3, _ = apply(s, Outfit("gun", "grenades", 1), cc)
    assert s3.member("gun").grenades == 2
    assert any("no room" in m for m in validate(s3, Outfit("gun", "grenades"), cc))
    assert validate(s, Outfit("gun", "grenades", 3), cc), "carries at most 3"
    assert validate(s2, Outfit("eng", "item:smoke"), cc), "already carries an item"


def test_flashbangs_are_a_leader_kit_carried_into_the_mission(cc):
    s = start(cc)
    s.credits = 5000
    assert s.member("lea").flashbangs == 2  # F1: the leader's starting kit
    assert not validate(s, Outfit("gun", "flashbangs"), cc), "E1: any crew member may carry flashbangs"
    s2, _ = apply(s, Outfit("lea", "flashbangs"), cc)
    assert s2.member("lea").flashbangs == 3
    assert validate(s2, Outfit("lea", "flashbangs"), cc), "at the limit"
    assert s2.member("lea").start().flashbangs == 3


def test_wounds_heal_with_time_or_medbay(cc):
    s = start(cc)
    m = s.member("eng")
    m.status, m.heal_day = "wounded", s.day + cc.rules.heal_days
    s2, _ = apply(s, Heal("eng"), cc)
    assert s2.member("eng").status == "ok" and s2.credits < s.credits
    s3, _ = apply(s, Wait(cc.rules.heal_days), cc)
    assert s3.member("eng").status == "ok"


def test_hire_replaces_the_dead_in_the_same_post(cc):
    s = start(cc)
    s.member("sco").status = "dead"
    s2, evs = apply(s, Hire("sco"), cc)
    m = s2.member("sco")
    assert m.status == "ok" and m.name != s.member("sco").name and m.item is None and m.decoys == 0
    assert "crew_hired" in kinds(evs)


def test_contract_mission_debrief_pays_and_moves_reputation(cc):
    s = start(cc)
    s, _ = apply(s, Take("arc-0"), cc)
    s.station = "gateway"
    s2, _ = apply(s, Launch("arc-0", ("eng", "gun", "lea")), cc)
    assert [c.id for c in s2.mission.crew] == ["eng", "gun", "lea"]
    crew = [c.to_dict() for c in s2.mission.crew]
    crew[0]["status"] = "wounded"
    crew[1]["status"] = "dead"
    crew[2]["item"] = None
    s3, _evs = apply(s2, Debrief({"outcome": "crew_win", "reason": "won", "crew": crew}), cc)
    assert s3.arc_stage == 1 and s3.credits == s2.credits + cc.arc[0].pay
    assert s3.rep["inner"] == s2.rep["inner"] + cc.rules.contract_rep_gain
    assert s3.rep["belt"] == s2.rep["belt"] - cc.rules.contract_rep_loss
    assert s3.member("eng").status == "wounded" and s3.member("lea").item is None
    assert s3.member("gun").status in ("dead", "wounded"), "C7 may carry the fallen out"
    assert s3.member("sco").missions == 0 and s3.member("eng").missions == 1


def test_failed_mission_with_everyone_dead_loses(cc):
    s = start(cc)
    s, _ = apply(s, Take("arc-0"), cc)
    s.station = "gateway"
    s2, _ = apply(s, Launch("arc-0"), cc)
    crew = [{**c.to_dict(), "status": "dead"} for c in s2.mission.crew]
    s3, _ = apply(s2, Debrief({"outcome": "guard_win", "reason": "crew eliminated", "crew": crew}), cc)
    assert s3.outcome == "campaign_loss"


def test_arc_completion_wins(cc):
    s = start(cc)
    s.arc_stage = len(cc.arc) - 1
    a = cc.arc[-1]
    s.station = a.offer
    s.offers_period.pop(a.offer, None)
    s, _ = apply(s, Wait(1), cc)
    cid = f"arc-{len(cc.arc) - 1}"
    s, _ = apply(s, Take(cid), cc)
    s.station = a.site
    s, _ = apply(s, Launch(cid), cc)
    crew = [c.to_dict() for c in s.mission.crew]
    s, evs = apply(s, Debrief({"outcome": "crew_win", "reason": "won", "crew": crew}), cc)
    assert s.outcome == "campaign_win" and "campaign_over" in kinds(evs)


# ----- saves, views, actions ---------------------------------------------------------------
def test_save_round_trip(cc):
    s, _ = fly_until_encounter(cc, 3)
    d = json.loads(json.dumps(s.to_dict()))
    assert CampaignState.from_dict(d).to_dict() == s.to_dict()


def test_manifest_identity_names_the_crew_and_ship(cc):
    ident = {
        "ship": "  Petrel   Two ",
        "crew": {
            "engineer": {"name": "Ada  Quell", "look": {"skin": 3, "hair": 1}, "bio": "Ice hauler."},
            "gunner": {"name": "   "},
            "scout": {"name": "X" * 60},
        },
    }
    s, evs = new_campaign(cc, 1, ident)
    assert s.ship.name == "Petrel Two" and "Petrel Two" in evs[0].text and "{ship}" not in evs[0].text
    eng, gun, sco, lea = (s.member(i) for i in ("eng", "gun", "sco", "lea"))
    assert eng.name == "Ada Quell" and eng.look == {"skin": 3, "hair": 1} and eng.bio == "Ice hauler."
    assert gun.name == cc.rules.crew_names["gunner"][0], "a blank name keeps the default"
    assert len(sco.name) == 24
    assert lea.name == cc.rules.crew_names["leader"][0] and lea.look == {}
    assert set(s.names_used) == {m.name for m in s.crew}
    d = json.loads(json.dumps(s.to_dict()))
    assert CampaignState.from_dict(d).member("eng").look == {"skin": 3, "hair": 1}


def test_manifest_changes_no_rules(cc):
    plain, _ = new_campaign(cc, 4)
    named, _ = new_campaign(cc, 4, {"ship": "Petrel", "crew": {"gunner": {"name": "Rook", "look": {"face": 2}}}})
    a, b = plain.to_dict(), named.to_dict()
    for d in (a, b):
        d.pop("ship")["name"]
        d.pop("names_used")
        for m in d["crew"]:
            m.pop("name"), m.pop("look"), m.pop("bio")
    assert a == b
    assert new_campaign(cc, 4)[0].to_dict() == plain.to_dict()


def test_manifest_names_carry_into_the_mission(cc):
    s, _ = new_campaign(cc, 0, {"crew": {"gunner": {"name": "Rook Avery"}}})
    s, _ = apply(s, Take("arc-0"), cc)
    s.station = "gateway"
    s2, _ = apply(s, Launch("arc-0"), cc)
    names = {c.id: c.name for c in s2.mission.crew}
    assert names["gun"] == "Rook Avery" and names == {m.id: m.name for m in s2.crew}
    d = json.loads(json.dumps(s2.to_dict()))
    assert CampaignState.from_dict(d).mission.crew[1].name == "Rook Avery"


def test_duplicate_names_on_the_manifest_stay_distinct(cc):
    same = {"name": "Kit Vale"}
    s, _ = new_campaign(cc, 0, {"crew": dict.fromkeys(("engineer", "gunner", "scout", "leader"), same)})
    assert len({m.name for m in s.crew}) == 4


def test_hire_after_a_manifest_takes_a_fresh_name_and_face(cc):
    first = cc.rules.crew_names["scout"][1]
    s, _ = new_campaign(cc, 0, {"crew": {"scout": {"name": first, "look": {"face": 1}, "bio": "x"}}})
    s.member("sco").status = "dead"
    s2, _ = apply(s, Hire("sco"), cc)
    m = s2.member("sco")
    assert m.name != first and m.look == {} and m.bio == ""


def test_view_is_json_safe_and_hides_the_seed(cc):
    s = start(cc, 987654)
    v = make_view(s, cc)
    text = json.dumps(v) + json.dumps(routes(s, cc)) + json.dumps(static_info(cc))
    assert "987654" not in text
    assert v["dock"]["offers"] and v["arc"]["title"] == cc.arc[0].title


def test_actions_round_trip_through_dicts():
    for a in (
        Travel("titan", "burn"),
        Undock(),
        FlyStep(0.5, 0.002, -0.001, 1.2, True),
        Dock("tycho"),
        Launch("x", ("eng",)),
        Outfit("gun", "grenades", 2),
        Debrief({"outcome": "crew_win"}),
    ):
        assert action_from_dict(json.loads(json.dumps(action_to_dict(a)))) == a


def test_offers_change_by_period_and_are_reproducible(cc):
    a, b = start(cc, 1), start(cc, 1)
    assert [c.id for c in a.offers["tycho"]] == [c.id for c in b.offers["tycho"]]
    c, _ = apply(a, Wait(cc.rules.contract_period), cc)
    assert {x.id for x in c.offers["tycho"]} != {x.id for x in a.offers["tycho"]}


def test_withdraw_leaves_behind_crew_outside_the_dock():
    from cold_orbit.campaign.missions import withdraw
    from cold_orbit.config import default_config
    from cold_orbit.engine.maploader import load_map
    from cold_orbit.engine.mission import new_game

    state, _ = new_game(load_map("maps/repossession.toml"), default_config(), 0)
    state.entities["gun"].pos = (10, 6)  # out in the corridor
    res = withdraw(state)
    st = {c.id: c.status for c in res.crew}
    assert st == {"eng": "ok", "gun": "dead", "sco": "ok", "lea": "ok"}
    assert res.withdrawn and res.outcome == "guard_win"


def test_terminal_choose_without_a_number_asks_again(cc):
    """A bare `choose` is a typing slip: the terminal says so instead of crashing."""
    from cold_orbit.config import default_config
    from cold_orbit.ui.campaign_cli import CampaignCLI

    cmds = iter(["choose", "quit"])
    out: list[str] = []
    CampaignCLI(cc, default_config(), 0, input_fn=lambda _p: next(cmds), output_fn=out.append, colour=False).run()
    assert any("Did not understand that" in line for line in out)


def test_terminal_campaign_flies_and_plays_a_bot_mission(cc, tmp_path):
    from cold_orbit.config import default_config
    from cold_orbit.ui.campaign_cli import CampaignCLI

    cmds = iter(
        [
            "map",
            "jobs",
            "take arc-0",
            "fuel",
            "go gateway",
            *["choose 2"] * 6,
            "launch arc-0",
            "status",
            f"save {tmp_path / 's.json'}",
            "quit",
        ]
    )
    out: list[str] = []
    cli = CampaignCLI(cc, default_config(), 2, crew="advance", input_fn=lambda _p: next(cmds), output_fn=out.append, colour=False)
    s = cli.run()
    text = "\n".join(out)
    assert "Gateway Ring" in text and "Cold Ledger" in text
    assert (s.station == "gateway" and s.stats.get("missions", 0) == 1) or s.outcome
    assert (tmp_path / "s.json").exists() or s.outcome


# ----- T6 to T10: manual orbital flight ----------------------------------------------------
def test_body_velocity_matches_kepler_derivative_and_moons_inherit_parent(cc):
    dt = 1e-4
    for bid in ("mercury", "earth", "mars", "jupiter"):
        p0 = position(cc, bid, 42.0 - dt)
        p1 = position(cc, bid, 42.0 + dt)
        num_v = ((p1[0] - p0[0]) / (2 * dt), (p1[1] - p0[1]) / (2 * dt))
        vx, vy = body_velocity(cc, bid, 42.0)
        assert vx == pytest.approx(num_v[0], rel=1e-5)
        assert vy == pytest.approx(num_v[1], rel=1e-5)
    # Moons inherit their root planet's heliocentric velocity so undocking stays in stable solar orbit.
    assert body_velocity(cc, "luna", 10.0) == body_velocity(cc, "earth", 10.0)
    assert body_velocity(cc, "titan", 10.0) == body_velocity(cc, "saturn", 10.0)


def test_step_orbit_conserves_energy_and_angular_momentum(cc):
    # Circular 1 AU orbit around the Sun (far from any planet).
    mu = cc.rules.solar_mu
    pos = (1.0, 0.0)
    v_circ = math.sqrt(mu / 1.0)
    vel = (0.0, v_circ)
    el0 = orbital_elements(pos, vel, mu)
    assert el0["a"] == pytest.approx(1.0, rel=1e-6)
    assert el0["e"] == pytest.approx(0.0, abs=1e-6)
    assert el0["period"] == pytest.approx(365.256, rel=1e-3)
    assert not el0["escaped"]

    # Coast a full year in 5-day steps.
    day = 0.0
    p, v = pos, vel
    for _ in range(73):
        p, v = step_orbit(cc, p, v, day, 5.0)
        day += 5.0
    el1 = orbital_elements(p, v, mu)
    assert el1["energy"] == pytest.approx(el0["energy"], rel=2e-3)
    assert el1["h"] == pytest.approx(el0["h"], rel=2e-3)
    assert dist(p, pos) < 0.08


def test_orbital_elements_detects_escape_trajectory(cc):
    mu = cc.rules.solar_mu
    v_esc = math.sqrt(2.0 * mu / 1.0)
    el = orbital_elements((1.0, 0.0), (0.0, v_esc * 1.2), mu)
    assert el["escaped"] is True
    assert el["e"] > 1.0
    assert el["aphelion"] is None


def test_jupiter_gravity_well_bends_flyby_trajectory(cc):
    jp = position(cc, "jupiter", 0.0)
    # Start 0.08 AU outside Jupiter, moving tangentially past it.
    pos = (jp[0] + 0.08, jp[1])
    vel = (0.0, 0.01)
    _, v_after = step_orbit(cc, pos, vel, 0.0, 3.0)
    # Jupiter sits in the -x direction relative to the ship, so Jupiter's gravity pulls vx strongly negative.
    sun_only_ax = -cc.rules.solar_mu * pos[0] / (math.hypot(*pos) ** 3)
    assert v_after[0] < sun_only_ax * 3.0 - 1e-4


def test_undock_thrust_dock_and_autopilot_resume(cc):
    s = start(cc, 7)
    before_json = json.dumps(s.to_dict(), sort_keys=True)
    s1, evs = apply(s, Undock(), cc)
    assert json.dumps(s.to_dict(), sort_keys=True) == before_json
    assert s1.station is None and s1.free_flight is not None
    assert "undocked" in kinds(evs)

    # Immediately after undocking from Tycho, Tycho is in docking range.
    v1 = make_view(s1, cc)
    assert v1["free_flight"]["dockable"][0]["can_dock"] is True
    assert any(d["id"] == "tycho" for d in v1["free_flight"]["dockable"])

    # Burn prograde to raise aphelion and consume fuel.
    vx, vy = s1.free_flight.vel
    vmag = math.hypot(vx, vy)
    el_before = orbital_elements(s1.free_flight.pos, s1.free_flight.vel, cc.rules.solar_mu)
    accel = cc.rules.manual_thrust
    s2, _ = apply(s1, FlyStep(1.0, accel * vx / vmag, accel * vy / vmag, math.atan2(vy, vx), False), cc)
    el_after = orbital_elements(s2.free_flight.pos, s2.free_flight.vel, cc.rules.solar_mu)
    assert el_after["aphelion"] is None or el_after["aphelion"] > el_before["aphelion"]
    assert s2.ship.fuel < s1.ship.fuel
    assert s2.day == s1.day + 1

    # Save/load round-trip preserves free_flight.
    restored = CampaignState.from_dict(s2.to_dict())
    assert restored.free_flight == s2.free_flight

    # Re-engaging autopilot via Travel works directly from free flight.
    s_auto, evs_auto = apply(s2, Travel("gateway", "cruise"), cc)
    assert s_auto.free_flight is None
    assert s_auto.station == "gateway" or s_auto.encounter is not None
    assert "departed" in kinds(evs_auto)

    # Docking back at Tycho from right beside it succeeds.
    s_docked, evs_dock = apply(s1, Dock("tycho"), cc)
    assert s_docked.station == "tycho" and s_docked.free_flight is None
    assert "arrived" in kinds(evs_dock)


def test_dock_rejects_too_far_too_fast_or_refused(cc):
    s, _ = apply(start(cc), Undock(), cc)
    assert validate(s, Dock("titan"), cc), "Titan is far away"
    s_fast = s.clone()
    s_fast.free_flight.vel = (s_fast.free_flight.vel[0] + cc.rules.dock_max_speed * 2, s_fast.free_flight.vel[1])
    assert validate(s_fast, Dock("tycho"), cc), "moving too fast relative to Tycho"
    s_bad_rep = s.clone()
    s_bad_rep.rep["inner"] = cc.rules.dock_rep - 1
    assert validate(s_bad_rep, Dock("tycho"), cc), "Inner Compact refuses docking"


def test_manual_flight_cuts_thrust_without_fuel_and_crashes_into_sun(cc):
    s, _ = apply(start(cc), Undock(), cc)
    s.ship.fuel = 0
    s_coast, _ = apply(s, FlyStep(1.0, 0.01, 0.0), cc)
    s_zero, _ = apply(s, FlyStep(1.0, 0.0, 0.0), cc)
    assert s_coast.free_flight.pos == pytest.approx(s_zero.free_flight.pos)
    assert s_coast.ship.fuel == 0

    # Falling into the Sun ends the campaign.
    s_sun = s.clone()
    s_sun.free_flight.pos = (cc.rules.sun_crash_au * 1.1, 0.0)
    s_sun.free_flight.vel = (-0.1, 0.0)
    s_dead, evs = apply(s_sun, FlyStep(0.5, 0.0, 0.0), cc)
    assert s_dead.outcome == "campaign_loss"
    assert "Sun" in (s_dead.outcome_reason or "")
    assert "campaign_over" in kinds(evs)


def test_veteran_promotion_and_replacement_reset(cc):
    """C9: surviving veteran_missions promotes a crew member once; a dead crew member
    is not promoted, and a replacement starts back at zero missions."""
    from cold_orbit.campaign.state import Mission

    s = start(cc)
    need = cc.rules.veteran_missions
    eng = next(m for m in s.crew if m.role == "engineer")
    gun = next(m for m in s.crew if m.role == "gunner")
    eng.missions = need - 1
    gun.missions = need - 1

    # Debrief: engineer survives, gunner dies (withdrawn=True so C7 does not apply).
    s.mission = Mission(
        "hollow-vault",
        "ai",
        1,
        s.station,
        None,
        None,
        "Test drop",
        [eng.start(), gun.start()],
    )
    res = {
        "outcome": "crew_loss",
        "withdrawn": True,
        "crew": [
            {"id": eng.id, "status": "ok"},
            {"id": gun.id, "status": "dead"},
        ],
    }
    s2, evs = apply(s, Debrief(res), cc)
    vet_evs = [e for e in evs if e.kind == "crew_veteran"]
    assert [e.data["crew"] for e in vet_evs] == [eng.id]
    assert s2.stats["veterans"] == 1
    v2 = make_view(s2, cc)
    by_id = {m["id"]: m for m in v2["crew"]}
    assert by_id[eng.id]["veteran"] is True
    assert by_id[gun.id]["veteran"] is False

    # A further mission does not emit crew_veteran a second time for the engineer.
    s2.mission = Mission("hollow-vault", "ai", 2, s2.station, None, None, "Test drop 2", [s2.member(eng.id).start()])
    s3, evs3 = apply(s2, Debrief({"outcome": "crew_win", "crew": [{"id": eng.id, "status": "ok"}]}), cc)
    assert not any(e.kind == "crew_veteran" for e in evs3)

    # Hiring a replacement for the gunner resets missions to 0 and veteran to False.
    s3.credits = 2000
    s4, _ = apply(s3, Hire(gun.id), cc)
    assert s4.member(gun.id).missions == 0
    assert {m["id"]: m for m in make_view(s4, cc)["crew"]}[gun.id]["veteran"] is False


def test_veteran_bonuses_in_encounters_and_ship_battles(cc):
    """C9, E4, B5: a fit veteran adds veteran_check_bonus to role checks and
    veteran_station_bonus to ship station ratings; wounding removes both."""
    from cold_orbit.campaign.apply import choice_chance
    from cold_orbit.campaign.battle import battle_view, player_ratings
    from cold_orbit.campaign.state import BattleState

    s = start(cc)
    r = cc.rules
    # Encounter card with an engineer role check (beacon -> "Go to help").
    choice = cc.encounters["beacon"].choices[0]
    assert choice.check is not None and choice.check.role == "engineer"

    base_p = choice_chance(s, choice, cc)
    base_ratings = player_ratings(s, cc)

    # Promote engineer to veteran while fit.
    eng = next(m for m in s.crew if m.role == "engineer")
    eng.missions = r.veteran_missions
    assert choice_chance(s, choice, cc) == pytest.approx(min(1.0, base_p + r.veteran_check_bonus))
    vet_ratings = player_ratings(s, cc)
    assert vet_ratings["engines"] == base_ratings["engines"] + r.veteran_station_bonus

    # Battle view reports the veteran flag on engines and boosts vent cooling.
    s.battle = BattleState("raider_tugs", None, 1, 1, 2, cc.ships["raider_tugs"].hull)
    bv = battle_view(s, cc)
    assert bv["stations"]["engines"]["veteran"] is True
    assert bv["stations"]["guns"]["veteran"] is False
    assert bv["stations"]["engines"]["rating"] == vet_ratings["engines"]

    # Wounding the veteran removes both veteran bonuses.
    eng.status = "wounded"
    assert choice_chance(s, choice, cc) == pytest.approx(choice.check.chance)
    wounded_ratings = player_ratings(s, cc)
    assert wounded_ratings["engines"] == r.battle.rating_wounded
    assert battle_view(s, cc)["stations"]["engines"]["veteran"] is False
