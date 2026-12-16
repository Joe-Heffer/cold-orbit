"""Ship engagements (docs/campaign-rules.md, rules B1 to B12)."""

from __future__ import annotations

import json

import pytest

from cold_orbit.campaign import battle as bt
from cold_orbit.campaign.actions import (
    BattleOrder,
    Choose,
    Travel,
    Wait,
    Yield,
    action_from_dict,
)
from cold_orbit.campaign.apply import apply, new_campaign, validate
from cold_orbit.campaign.bots import CampaignBot
from cold_orbit.campaign.config import CampaignConfig, load_campaign
from cold_orbit.campaign.events import CK
from cold_orbit.campaign.state import BattleState, CampaignState, PendingEncounter
from cold_orbit.campaign.view import make_view, static_info


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def engaged(cc, ship="raider_tugs", seed=0, **kw) -> CampaignState:
    """A fresh campaign with an engagement already on (docked, so it does not fly on)."""
    s, _ = new_campaign(cc, seed)
    sp = cc.ships[ship]
    s.battle = BattleState(ship=ship, faction="belt", leg=7, segment=1, range=sp.start_range, enemy_hull=sp.hull)
    for k, v in kw.items():
        setattr(s.battle, k, v)
    return s


@pytest.fixture
def rolls(monkeypatch):
    """Fix every engagement roll: 0.0 hits every shot, 0.99 misses and never wanders."""

    def set_to(x: float) -> None:
        monkeypatch.setattr(bt, "roll", lambda *keys: x)

    return set_to


def order(m: str, o: str, t: str = "hull") -> BattleOrder:
    return BattleOrder(m, o, t)


def round_event(evs):
    return next(e for e in evs if e.kind == CK.ROUND)


def ended(evs) -> str | None:
    return next((e.data["how"] for e in evs if e.kind == CK.BATTLE_END), None)


# ----- B4: range ----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("mine", "theirs", "expect"),
    [
        ("close", "close", 0),
        ("close", "hold", 1),
        ("hold", "close", 1),
        ("hold", "hold", 2),
        ("break", "hold", 3),
        ("hold", "break", 3),
        ("break", "break", 4),
        ("close", "break", 2),  # helm tie: holds
        ("break", "close", 2),
    ],
)
def test_range_after_both_manoeuvres(mine, theirs, expect):
    assert bt.new_range(2, mine, theirs, 2, 2) == expect


def test_helm_contest_goes_to_the_better_helm():
    assert bt.new_range(2, "break", "close", 3, 2) == 3
    assert bt.new_range(2, "break", "close", 1, 2) == 1
    assert bt.new_range(2, "close", "break", 3, 2) == 1
    assert bt.new_range(0, "close", "close", 2, 2) == 0, "range clamps at Grapple"


# ----- B5: stations -------------------------------------------------------------------------
def test_station_ratings_follow_crew_status_augments_and_upgrades(cc):
    b = cc.rules.battle
    s = engaged(cc)
    assert bt.player_ratings(s, cc) == dict.fromkeys(b.stations, b.rating_fit)
    gunner = next(m for m in s.crew if m.role == b.stations["guns"])
    scout = next(m for m in s.crew if m.role == b.stations["sensors"])
    leader = next(m for m in s.crew if m.role == b.stations["helm"])
    gunner.status = "wounded"
    scout.status = "dead"
    leader.augments = ["wired_reflexes"]
    s.ship.upgrades = ["drive"]
    r = bt.player_ratings(s, cc)
    assert r["guns"] == b.rating_wounded
    assert r["sensors"] == 0
    assert r["helm"] == b.rating_fit + 1 + 1


# ----- B6: shots ----------------------------------------------------------------------------
def test_hit_chance_by_band_and_modifiers(cc):
    b = cc.rules.battle
    assert bt.hit_chance(b, 0, 2, False, 0, 0.0, False) == 0.0, "no shots at Grapple"
    assert bt.hit_chance(b, len(b.bands), 2, False, 0, 0.0, False) == 0.0
    base = bt.hit_chance(b, 2, 0, False, 0, 0.0, False)
    assert base == pytest.approx(b.hit[2])
    assert bt.hit_chance(b, 2, 2, False, 0, 0.0, False) == pytest.approx(base + 2 * b.guns_per)
    assert bt.hit_chance(b, 2, 0, True, 2, 0.0, False) == pytest.approx(base - b.jam - 2 * b.sensors_per)
    assert bt.hit_chance(b, 2, 0, False, 0, 0.15, True) == pytest.approx(base - 0.15 + b.vent_exposure)
    assert bt.hit_chance(b, 3, 0, True, 50, 0.0, False) == 0.0, "clamped"
    assert bt.hit_chance(b, 1, 1, False, 0, 0.0, True) <= b.hit[1] + b.guns_per + b.vent_exposure
    assert all(b.hit[i] >= b.hit[i + 1] for i in range(1, len(b.bands) - 1)), "closer is easier"


def test_brace_halves_damage_rounding_up(cc):
    b = cc.rules.battle
    assert bt.damage(b, 1, False) == b.damage[1]
    assert bt.damage(b, 1, True) == -(-b.damage[1] * b.brace // 1)


def test_shots_hit_both_ships_at_once(cc, rolls):
    rolls(0.0)
    s = engaged(cc, range=2)
    s2, evs = apply(s, order("hold", "fire"), cc)
    shots = [e for e in evs if e.kind == CK.SHOT]
    assert {e.data["side"] for e in shots} >= {"player"}
    mine = next(e for e in shots if e.data["side"] == "player")
    assert mine.data["hit"] and mine.data["damage"] == cc.rules.battle.damage[s2.battle.range]
    assert s2.battle.enemy_hull == cc.ships["raider_tugs"].hull - mine.data["damage"]
    assert all(e.caused_by for e in shots)


# ----- B7, B8: heat ---------------------------------------------------------------------------
def test_heat_costs_and_venting(cc):
    b = cc.rules.battle
    assert bt.heat_after(b, 0, "close", "fire", 0) == b.burn_heat + b.fire_heat - b.passive_cool
    assert bt.heat_after(b, 0, "hold", "jam", 0) == b.jam_heat - b.passive_cool
    assert bt.heat_after(b, 8, "hold", "vent", 2) == max(0, 8 - b.vent - 2 - b.passive_cool)
    assert bt.heat_after(b, 0, "hold", "brace", 0) == 0


def test_venting_ship_cannot_burn(cc, rolls):
    rolls(0.99)
    s = engaged(cc, "gunship", range=2)
    _, evs = apply(s, order("close", "vent"), cc)
    assert round_event(evs).data["mine"] == ["hold", "vent", "hull"]


def test_scram_costs_hull_and_forces_hold_and_vent(cc, rolls):
    rolls(0.99)
    b = cc.rules.battle
    s = engaged(cc, "gunship", range=2, heat=b.heat_max)
    hull = s.ship.hull
    s2, evs = apply(s, order("close", "fire"), cc)
    assert s2.battle.scram and any(e.kind == CK.SCRAM and e.data["side"] == "player" for e in evs)
    assert s2.ship.hull == hull - b.scram_hull
    _s3, evs = apply(s2, order("close", "fire"), cc)
    assert round_event(evs).data["mine"] == ["hold", "vent", "hull"] and round_event(evs).data["forced"]


def test_burns_cost_fuel_and_need_it(cc):
    b = cc.rules.battle
    s = engaged(cc, range=2)
    s2, _ = apply(s, order("break", "jam"), cc)
    assert s2.ship.fuel == s.ship.fuel - b.burn_fuel
    s.ship.fuel = 0
    assert validate(s, order("break", "jam"), cc)
    assert not validate(s, order("hold", "jam"), cc)


# ----- B9: what the player sees ---------------------------------------------------------------
def test_view_hides_seed_plan_and_blurs_heat_without_a_scout(cc):
    s = engaged(cc, enemy_heat=5)
    v = make_view(s, cc)["battle"]
    text = json.dumps(v)
    assert "seed" not in text and "plan" not in text
    assert v["enemy"]["heat"] == 5 and v["sensed"]
    scout = next(m for m in s.crew if m.role == cc.rules.battle.stations["sensors"])
    scout.status = "wounded"
    v = make_view(s, cc)["battle"]
    assert v["enemy"]["heat"] is None and v["enemy"]["heat_band"] == bt.heat_band(cc.rules.battle, 5)
    assert v["enemy"]["last_order"] is None


# ----- B10, B11: how it ends ----------------------------------------------------------------
def test_destroying_the_enemy_pays_the_win(cc, rolls):
    rolls(0.0)
    s = engaged(cc, range=2, enemy_hull=1)
    s2, evs = apply(s, order("hold", "fire"), cc)
    assert ended(evs) == "win" and s2.battle is None
    assert s2.credits == s.credits + cc.ships["raider_tugs"].win.credits


def test_breaking_past_long_range_escapes(cc, rolls):
    rolls(0.99)
    s = engaged(cc, range=3)
    s.ship.upgrades = ["drive"]  # helm 3 against the tugs' 2
    s2, evs = apply(s, order("break", "jam"), cc)
    assert ended(evs) == "escape" and s2.battle is None


def test_grapple_starts_a_boarding_mission(cc, rolls):
    rolls(0.99)
    s = engaged(cc, range=1)
    s2, evs = apply(s, order("close", "brace"), cc)
    assert ended(evs) == "board"
    assert s2.mission is not None and s2.mission.title == cc.ships["raider_tugs"].name
    # O8: the tugs grapple the player's ship, so the crew defend the Kittiwake.
    assert s2.mission.map == "kittiwake" and s2.mission.env.get("defend") is True


def test_grappling_a_gunship_stays_an_offensive_boarding(cc):
    o = cc.ships["gunship"].board
    assert o.board == "derelict" and not o.board_defend


def test_only_boardings_of_the_players_ship_are_defensive(cc):
    """O8: exactly the outcomes where the enemy comes aboard the Kittiwake play as defence."""
    outcomes = [(f"ship:{k}", sp.board) for k, sp in cc.ships.items()]
    for k, enc in cc.encounters.items():
        for ch in enc.choices:
            for name in ("success", "failure"):
                o = getattr(ch, name, None)
                if o is not None:
                    outcomes.append((f"{k}:{ch.label}:{name}", o))
    defend = sorted(where for where, o in outcomes if o.board and o.board_defend)
    assert defend == sorted(
        [
            "ship:raider_tugs",
            "raiders:Let them dock, then take their ship:success",
            "beacon:Look closer first:failure",
            "boarders:Repel boarders:success",
        ]
    )
    assert all(o.board == "kittiwake" for where, o in outcomes if o.board and o.board_defend)


def test_the_enemy_breaks_off_after_max_rounds(cc, rolls):
    rolls(0.99)
    s = engaged(cc, "gunship", range=2, round=cc.rules.battle.max_rounds - 1)
    _, evs = apply(s, order("hold", "jam"), cc)
    assert ended(evs) == "standoff"


def test_yield_takes_the_enemy_terms(cc):
    s = engaged(cc)
    s.cargo = {"parts": 4}
    s2, evs = apply(s, Yield(), cc)
    assert ended(evs) == "surrender" and s2.battle is None
    assert s2.cargo.get("parts", 0) == 2 and s2.credits == s.credits + cc.ships["raider_tugs"].surrender.credits


def test_losing_the_hull_loses_the_campaign(cc, rolls):
    rolls(0.0)
    s = engaged(cc, range=1)
    s.ship.hull = 1
    s2, _ = apply(s, order("hold", "jam"), cc)
    assert s2.outcome == "campaign_loss" and s2.battle is None


# ----- B1: starting, purity and the rest of the campaign ---------------------------------------
def test_fight_choice_starts_an_engagement_and_flight_resumes_after(cc):
    for seed in range(40):
        s, _ = new_campaign(cc, seed)
        s, _ = apply(s, Travel("hollow"), cc)
        if s.encounter is not None:
            break
    e = s.encounter
    s.encounter = PendingEncounter("raiders", e.region, e.faction or "belt", e.leg, e.segment)
    i = next(i for i, c in enumerate(cc.encounters["raiders"].choices) if c.success.battle)
    s2, evs = apply(s, Choose(i), cc)
    assert s2.battle is not None and s2.encounter is None and CK.BATTLE in [e.kind for e in evs]
    assert validate(s2, Wait(1), cc), "only orders while an engagement is on"
    s3, evs = apply(s2, Yield(), cc)
    assert s3.battle is None
    assert s3.station == "hollow" or s3.encounter is not None or s3.transit.progress > s2.transit.progress


def test_rounds_are_deterministic_and_pure(cc):
    s = engaged(cc, "gunship", seed=9)
    before = json.dumps(s.to_dict(), sort_keys=True)
    a = apply(s, order("hold", "fire"), cc)
    b = apply(s, order("hold", "fire"), cc)
    assert [e.to_dict() for e in a[1]] == [e.to_dict() for e in b[1]]
    assert json.dumps(s.to_dict(), sort_keys=True) == before
    assert CampaignState.from_dict(a[0].to_dict()).battle == a[0].battle


def test_bad_orders_are_refused(cc):
    s = engaged(cc)
    assert validate(s, order("spin", "fire"), cc)
    assert validate(s, order("hold", "ram"), cc)
    s.battle = None
    assert validate(s, order("hold", "fire"), cc) and validate(s, Yield(), cc)


def test_unknown_ship_in_an_encounter_is_rejected(cc):
    data = cc.model_dump()
    data["encounters"]["raiders"]["choices"][0]["success"]["battle"] = "nowhere"
    with pytest.raises(ValueError, match="unknown ship"):
        CampaignConfig.model_validate(data)


@pytest.mark.parametrize("style", ["mercenary", "trader", "cautious"])
def test_bots_finish_engagements_with_a_spread_of_endings(cc, style):
    endings = set()
    for seed in range(40):
        s = engaged(cc, ("raider_tugs", "gunship")[seed % 2], seed=seed)
        bot = CampaignBot(seed, static_info(cc), style)
        for _ in range(cc.rules.battle.max_rounds + 1):
            if s.battle is None:
                break
            s, evs = apply(s, action_from_dict(bot.fight(make_view(s, cc))), cc)
            endings.add(ended(evs) or s.outcome)
        assert s.battle is None
    assert len(endings - {None}) >= 2


# ----- Bot policy: choosing engagements (issue 93) ---------------------------------------------
def _encounter_view(cc, card, ship_hull=None, fuel=None):
    s, _ = new_campaign(cc, 3)
    s.encounter = PendingEncounter(card, "open", "belt", 1, 1)
    if ship_hull is not None:
        s.ship.hull = ship_hull
    if fuel is not None:
        s.ship.fuel = fuel
    return make_view(s, cc), static_info(cc)


def test_view_shows_the_enemy_profile_on_fight_choices_only(cc):
    v, _ = _encounter_view(cc, "gunship")
    by_label = {c["label"]: c for c in v["encounter"]["choices"]}
    en = by_label["Fight"]["engagement"]
    sp = cc.ships["gunship"]
    assert (en["hull"], en["helm"], en["guns"], en["preferred"]) == (sp.hull, sp.helm, sp.guns, list(sp.preferred))
    assert by_label["Run for it"]["engagement"] is None
    assert "seed" not in json.dumps(v)
    assert v["ship"]["ratings"]["helm"] >= 0


def test_bots_weigh_the_enemy_and_their_own_ship_when_choosing_to_fight(cc):
    v, info = _encounter_view(cc, "raiders")
    fight = next(i for i, c in enumerate(v["encounter"]["choices"]) if c["engagement"])
    merc = CampaignBot(1, info, "mercenary")
    cautious = CampaignBot(1, info, "cautious")
    en = v["encounter"]["choices"][fight]["engagement"]
    assert merc._engage_score(v, en) > cautious._engage_score(v, en)
    assert merc.choose(v) == fight
    # A battered, dry ship against the same tugs is a worse bet for every style.
    weak, _ = _encounter_view(cc, "raiders", ship_hull=10, fuel=1)
    for style in ("mercenary", "trader", "cautious", "prospector"):
        bot = CampaignBot(1, info, style)
        assert bot._engage_score(weak, en) < bot._engage_score(v, en)
    assert CampaignBot(1, info, "trader").choose(weak) != fight
    # A tougher, better-gunned enemy lowers the score.
    gun = cc.ships["gunship"]
    hard = {"hull": gun.hull * 3, "helm": gun.helm + 2, "guns": gun.guns + 2, "preferred": [2, 3]}
    assert merc._engage_score(v, hard) < merc._engage_score(v, en)


# ----- B6 to B14: Lock, Jam vs Lock, subsystems, upgrades, new ships, CLI ---------------------
def test_lock_adds_hit_and_damage_then_consumes_on_fire(cc, monkeypatch):
    b = cc.rules.battle
    s = engaged(cc, "gunship", range=3)  # Long band
    # Fix enemy to hold and brace while locking so enemy does not shoot or jam us.
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("hold", "brace", "hull"))
    s2, evs1 = apply(s, order("hold", "lock"), cc)
    assert s2.battle.locked is True
    assert s2.battle.heat == max(0, b.lock_heat - b.passive_cool)
    assert any(e.kind == CK.LOCK and e.data["side"] == "player" and e.data["active"] for e in evs1)

    # Next Fire sees higher hit chance in view, consumes lock, and clears it for the round after.
    v = make_view(s2, cc)["battle"]
    assert v["locked"] is True
    # Choose roll between base hit and locked hit so lock converts a miss into a hit.
    base_guns = bt.player_ratings(s2, cc)["guns"]
    base_p = bt.hit_chance(b, 3, base_guns, False, 0, 0.0, False)
    locked_p = bt.hit_chance(b, 3, base_guns, False, 0, 0.0, False, locked=True)
    assert locked_p == pytest.approx(min(1.0, base_p + b.lock_hit))
    monkeypatch.setattr(bt, "roll", lambda *_: base_p + 0.05)
    # Enemy locking leaves unbraced/unjammed/unvented target state cleanly.
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("hold", "lock", "hull"))
    s3, evs2 = apply(s2, order("hold", "fire"), cc)
    shot = next(e for e in evs2 if e.kind == CK.SHOT and e.data["side"] == "player")
    assert shot.data["hit"] and shot.data["locked"]
    assert shot.data["damage"] == b.damage[3] + b.lock_damage
    assert s3.battle.locked is False

    # Following round has no residual lock bonus.
    _, evs3 = apply(s3, order("hold", "fire"), cc)
    shot2 = next(e for e in evs3 if e.kind == CK.SHOT and e.data["side"] == "player")
    assert not shot2.data["hit"] and not shot2.data["locked"]


def test_jam_breaks_existing_lock_before_shots_and_spoofs_new_lock(cc, monkeypatch):
    b = cc.rules.battle
    s = engaged(cc, "raider_tugs", range=2, enemy_locked=True)
    # Enemy fires with an existing lock, while player jams -> breaks enemy lock before shot resolves!
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("hold", "fire", "hull"))
    monkeypatch.setattr(bt, "roll", lambda *_: 0.0)
    s2, evs = apply(s, order("hold", "jam"), cc)
    assert any(e.kind == CK.LOCK and e.data["side"] == "enemy" and e.data["broken"] for e in evs)
    eshot = next(e for e in evs if e.kind == CK.SHOT and e.data["side"] == "enemy")
    assert not eshot.data["locked"]
    assert eshot.data["damage"] == b.damage[2]  # No lock_damage added
    assert s2.battle.enemy_locked is False

    # Simultaneous Lock vs Jam spoofs lock acquisition without acquiring lock.
    s3 = engaged(cc, "raider_tugs", range=2)
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("hold", "jam", "hull"))
    s4, evs2 = apply(s3, order("hold", "lock"), cc)
    assert s4.battle.locked is False
    assert any(e.kind == CK.LOCK and e.data["side"] == "player" and e.data["spoofed"] and not e.data["active"] for e in evs2)


def test_drives_disruption_wins_helm_contest_and_expires_after_disrupt_rounds(cc, monkeypatch):
    b = cc.rules.battle
    s = engaged(cc, "drone_skiff", range=2)  # Kittiwake helm 2 == drone_skiff helm 2 (ties without disruption)
    monkeypatch.setattr(bt, "roll", lambda *_: 0.0)
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("hold", "vent", "hull"))
    s1, evs1 = apply(s, order("hold", "fire", "drives"), cc)
    sh = next(e for e in evs1 if e.kind == CK.SYSTEM_HIT)
    assert sh.data == {"side": "enemy", "system": "drives", "blocked": False, "heat_delta": 0, "rounds": b.disrupt_rounds}
    assert s1.battle.enemy_disrupt["drives"] == b.disrupt_rounds

    # Round 1 of disruption (2 -> 1 after resolution): enemy loses helm contest!
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("break", "jam", "hull"))
    s2, evs2 = apply(s1, order("close", "jam"), cc)
    assert round_event(evs2).data["contest"] == "won"
    assert s2.battle.range == 1
    assert s2.battle.enemy_disrupt["drives"] == 1

    # Round 2 of disruption (1 -> expired after resolution): still disrupted!
    s3, evs3 = apply(s2, order("close", "jam"), cc)
    assert round_event(evs3).data["contest"] == "won"
    assert s3.battle is None or s3.battle.enemy_disrupt == {}

    # Verify exact expiry at range 3 without ending battle on board:
    s_b = engaged(cc, "corsair", range=3, enemy_disrupt={"drives": b.disrupt_rounds})
    assert make_view(s_b, cc)["battle"]["their_helm"] == cc.ships["corsair"].helm - b.disrupt_penalty
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("hold", "vent", "hull"))
    s_b1, _ = apply(s_b, order("hold", "vent"), cc)
    assert s_b1.battle.enemy_disrupt == {"drives": 1}
    s_b2, _ = apply(s_b1, order("hold", "vent"), cc)
    assert s_b2.battle.enemy_disrupt == {}
    assert make_view(s_b2, cc)["battle"]["their_helm"] == cc.ships["corsair"].helm


def test_weapons_and_radiators_targeting_and_brace_blocks_disruption(cc, monkeypatch):
    b = cc.rules.battle
    # Weapons disruption reduces enemy hit chance and shows in view.
    s = engaged(cc, "gunship", range=2)
    v_before = make_view(s, cc)["battle"]
    monkeypatch.setattr(bt, "roll", lambda *_: 0.0)
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("hold", "vent", "hull"))
    s_w, evs_w = apply(s, order("hold", "fire", "weapons"), cc)
    assert any(e.kind == CK.SYSTEM_HIT and e.data["system"] == "weapons" and not e.data["blocked"] for e in evs_w)
    v_after = make_view(s_w, cc)["battle"]
    assert v_after["their_hit"][2] < v_before["their_hit"][2]

    # Radiators strike pushes enemy past heat_max into reactor scram.
    s_r = engaged(cc, "corsair", range=2, enemy_heat=b.heat_max - 1)
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("hold", "jam", "hull"))  # +1 jam -1 passive +2 rad hit -> heat_max + 1
    s_r2, evs_r = apply(s_r, order("hold", "fire", "radiators"), cc)
    assert any(e.kind == CK.SYSTEM_HIT and e.data["system"] == "radiators" and e.data["heat_delta"] == b.radiator_heat for e in evs_r)
    assert s_r2.battle.enemy_scram and any(e.kind == CK.SCRAM and e.data["side"] == "enemy" for e in evs_r)

    # Brace halves damage and blocks subsystem disruption and radiator spikes.
    s_br = engaged(cc, "gunship", range=2, enemy_heat=b.heat_max)
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("hold", "brace", "hull"))
    s_br2, evs_br = apply(s_br, order("hold", "fire", "drives"), cc)
    sh_br = next(e for e in evs_br if e.kind == CK.SYSTEM_HIT)
    assert sh_br.data["blocked"] is True
    assert s_br2.battle.enemy_disrupt == {}
    import math

    assert next(e for e in evs_br if e.kind == CK.SHOT).data["damage"] == math.ceil(
        math.ceil(b.damage[2] * b.subsystem_damage_mult) * b.brace
    )


def test_ship_upgrades_boost_battle_stations_and_heat_ceiling(cc, rolls):
    rolls(0.99)
    b = cc.rules.battle
    up_cfg = cc.rules.upgrades
    base = engaged(cc, "gunship", range=2)
    base_r = bt.player_ratings(base, cc)

    upgraded = engaged(cc, "gunship", range=2)
    upgraded.ship.upgrades = ["drive2", "turret", "reactor", "radiators", "array"]
    up_r = bt.player_ratings(upgraded, cc)
    assert up_r["helm"] == base_r["helm"] + up_cfg["drive2"].helm
    assert up_r["guns"] == base_r["guns"] + up_cfg["turret"].guns
    assert up_r["engines"] == base_r["engines"] + up_cfg["reactor"].engines + up_cfg["radiators"].engines
    assert up_r["sensors"] == base_r["sensors"] + up_cfg["array"].sensors

    v_up = make_view(upgraded, cc)["battle"]
    assert v_up["heat_max"] == b.heat_max + up_cfg["radiators"].heat_max
    assert v_up["scram_hull"] == b.scram_hull
    assert v_up["your_jam"] > make_view(base, cc)["battle"]["your_jam"]

    # Radiator bank keeps ship from scramming at base heat_max + 2, then scrams at ceiling + 1.
    upgraded.battle.heat = b.heat_max
    s_hot, _ = apply(upgraded, order("hold", "fire"), cc)
    assert s_hot.battle.heat == b.heat_max + b.fire_heat - b.passive_cool
    assert not s_hot.battle.scram
    s_scram, _ = apply(s_hot, order("hold", "fire"), cc)
    assert s_scram.battle.scram


def test_new_ships_encounters_legacy_from_dict_and_no_shot_out_of_range(cc, monkeypatch):
    # New encounters exist and expose enriched scanner fields without exposing secrets.
    for card, ship in (("corsair", "corsair"), ("picket", "drone_skiff")):
        v, _ = _encounter_view(cc, card)
        assert "seed" not in json.dumps(v)
        fight = next(c for c in v["encounter"]["choices"] if c["engagement"])
        en = fight["engagement"]
        assert en["ship"] == ship
        assert en["silhouette"] == cc.ships[ship].silhouette
        assert en["weapon_style"] == cc.ships[ship].weapon_style

    # Legacy BattleState save dict without new fields loads cleanly and builds view.
    s = engaged(cc, "raider_tugs", range=2)
    raw = s.to_dict()
    for k in ("locked", "enemy_locked", "disrupt", "enemy_disrupt"):
        raw["battle"].pop(k, None)
    loaded = CampaignState.from_dict(raw)
    bv = make_view(loaded, cc)["battle"]
    assert bv["locked"] is False and bv["disrupt"] == {}

    # No phantom CK.SHOT when round ends at Grapple (range 0) or Clear (range >= len(bands)).
    monkeypatch.setattr(bt, "roll", lambda *_: 0.0)
    monkeypatch.setattr(bt, "enemy_plan", lambda *_: ("close", "fire", "hull"))
    s_grap = engaged(cc, "raider_tugs", range=1)
    _, evs_g = apply(s_grap, order("hold", "fire"), cc)
    assert any(e.kind == CK.BATTLE_END and e.data["how"] == "board" for e in evs_g)
    assert not any(e.kind == CK.SHOT for e in evs_g)

    # Invalid target rejected at validation.
    errs = validate(s, BattleOrder("hold", "fire", "bridge"), cc)
    assert errs and "target" in errs[0]


def test_cli_battle_orders_and_yield(cc, monkeypatch):
    from cold_orbit.config import default_config
    from cold_orbit.ui.campaign_cli import CampaignCLI

    monkeypatch.setattr(bt, "roll", lambda *_: 0.99)
    cli = CampaignCLI(cc, default_config(), seed=0, colour=False)
    sp = cc.ships["corsair"]
    cli.state.battle = BattleState("corsair", "belt", 1, 1, sp.start_range, sp.hull)
    lines: list[str] = []
    cmds = iter(["order hold lock", "order close fire drives", "yield", "quit"])
    cli.input = lambda _prompt="": next(cmds)
    cli.out = lines.append
    cli.run()
    assert cli.state.battle is None
    assert any("Belt corsair" in x or "Engagement" in x for x in lines)


@pytest.mark.parametrize("ship", ["raider_tugs", "gunship", "corsair", "drone_skiff"])
def test_bots_resolve_all_four_ship_types(cc, ship):
    endings = set()
    for seed in range(25):
        s = engaged(cc, ship, seed=seed)
        bot = CampaignBot(seed, static_info(cc), "trader" if seed % 2 == 0 else "mercenary")
        for _ in range(cc.rules.battle.max_rounds + 1):
            if s.battle is None:
                break
            s, evs = apply(s, action_from_dict(bot.fight(make_view(s, cc))), cc)
            endings.add(ended(evs) or s.outcome)
        assert s.battle is None
    assert endings - {None}
