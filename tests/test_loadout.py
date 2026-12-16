"""Loadouts (rules E1 to E3): any crew member may carry any kit, within a kit capacity,
and any weapon."""

import pytest
from helpers import run, scenario

from cold_orbit.config import config_from_dict, default_config
from cold_orbit.engine.abilities import abilities_of, has_ability
from cold_orbit.engine.actions import (
    Overwatch,
    PlantCharge,
    PlantDecoy,
    Shoot,
    Throw,
    validate_plan,
)
from cold_orbit.engine.combat import hit_chance
from cold_orbit.engine.mission import default_crew
from cold_orbit.engine.state import CREW, GUARD
from cold_orbit.engine.weapons import gun, gun_of, shot_range

ROOM = """
    #########
    #S..1...#
    #E......#
    #########
"""


def _cfg_with_crew(**over):
    data = default_config().model_dump(mode="json")
    for m in data["crew"]:
        m.update(over.get(m["id"], {}))
    return config_from_dict(data)


def test_e1_default_loadouts_fit_and_match_the_roles():
    cfg = default_config()
    for m in cfg.crew:
        assert cfg.rules.kit_load(cfg.crew_kit(m)) <= cfg.rules.kit_capacity
    gun = next(c for c in default_crew(cfg) if c.id == "gun")
    assert gun.grenades is None  # role default


def test_e1_a_crew_entry_overrides_the_role_kit():
    cfg = _cfg_with_crew(sco={"grenades": 2, "decoys": 0})
    sco = next(c for c in default_crew(cfg) if c.id == "sco")
    assert (sco.grenades, sco.decoys) == (2, 0)


def test_e1_a_loadout_over_capacity_is_refused():
    with pytest.raises(ValueError, match="kit_capacity"):
        _cfg_with_crew(eng={"charges": 2, "grenades": 1})  # 2 x 2 + 1 = 5 > 4


def test_e2_a_scout_with_grenades_can_throw_one():
    s, cfg = scenario(ROOM)
    s.entities["s"].grenades = 1
    assert has_ability(s.entities["s"], "grenade", cfg)
    assert not validate_plan(s, CREW, {"s": (Throw((5, 2)), None, None)}, cfg)
    s2, ev = run(s, cfg, crew={"s": (Throw((5, 2)), None, None)})
    assert s2.entities["s"].grenades == 0
    assert any(e.kind.value == "detonated" for e in ev)


def test_e2_kit_abilities_follow_the_kit_not_the_role():
    s, cfg = scenario(ROOM)
    eng, sco = s.entities["e"], s.entities["s"]
    assert "breach_charge" in abilities_of(eng, cfg) and "control" in abilities_of(eng, cfg)
    eng.charges = 0
    assert "breach_charge" not in abilities_of(eng, cfg)
    errs = validate_plan(s, CREW, {"e": (PlantCharge((0, 2)), None, None)}, cfg)
    assert any("no breach charges left" in m for m in errs)
    sco.decoys, eng.decoys = 0, 1
    assert any("no decoys left" in m for m in validate_plan(s, CREW, {"s": (PlantDecoy((3, 1)), None, None)}, cfg))
    assert not validate_plan(s, CREW, {"e": (PlantDecoy((3, 2)), None, None)}, cfg)


def test_e2_signature_abilities_stay_with_the_role():
    s, cfg = scenario(ROOM)
    s.entities["e"].decoys = 1
    assert "listen" not in abilities_of(s.entities["e"], cfg)
    assert has_ability(s.entities["s"], "listen", cfg)


# ----- E3: weapons --------------------------------------------------------------------------

HALL = """
    ##############
    #G..........1#
    ##############
"""

CORNER = """
    #########
    #G......#
    #######.#
    #######.#
    #######.#
    #######1#
    #########
"""


def test_e3_the_carbine_is_the_rules_gun():
    cfg = default_config()
    g, r = gun(cfg, "carbine"), cfg.rules
    assert (g.shot_range, g.aim_base, g.aim_short_range, g.aim_falloff, g.noise) == (
        r.shot_range,
        r.aim_base,
        r.aim_short_range,
        r.aim_falloff,
        r.noise["shot"],
    )
    s, _ = scenario(HALL)
    assert {gun_of(u, cfg).id for u in s.units(CREW) + s.units(GUARD)} == {"carbine"}


def test_e3_a_crew_entry_chooses_a_weapon():
    cfg = _cfg_with_crew(gun={"weapon": "marksman"})
    assert next(c for c in default_crew(cfg) if c.id == "gun").weapon == "marksman"
    with pytest.raises(ValueError, match="unknown weapon"):
        _cfg_with_crew(gun={"weapon": "raygun"})


def test_e3_a_shotgun_cannot_reach_past_its_range():
    s, cfg = scenario(HALL)
    s.entities["g"].weapon = "shotgun"
    assert shot_range(s.entities["g"], cfg) == 5
    errs = validate_plan(s, CREW, {"g": (Shoot((7, 1)), None, None)}, cfg)
    assert any("beyond shot range 5" in m for m in errs)
    assert any("beyond shot range 5" in m for m in validate_plan(s, CREW, {"g": (Overwatch((8, 1)), None, None)}, cfg))
    assert not validate_plan(s, CREW, {"g": (Shoot((6, 1)), None, None)}, cfg)


def test_e3_a_shot_rolls_on_its_weapons_curve():
    s, cfg = scenario(HALL, rules={"accuracy": True})
    s.entities["g"].weapon = "marksman"
    _s2, ev = run(s, cfg, crew={"g": (Shoot((12, 1)), None, None)})
    shot = next(e for e in ev if e.kind.value == "shot")
    assert shot.data["weapon"] == "marksman"
    want = hit_chance(cfg.rules, 11, flanked=True, gun=gun(cfg, "marksman"))
    assert shot.data["chance"] == round(want, 4)
    assert want > hit_chance(cfg.rules, 11, flanked=True)  # the carbine is worse at 11 squares


def test_e3_a_weapon_belongs_to_the_body_not_the_side():
    s, cfg = scenario(HALL)
    s.entities["g1"].weapon = "shotgun"
    errs = validate_plan(s, GUARD, {"g1": (Shoot((2, 1)), None, None)}, cfg)
    assert any("beyond shot range 5" in m for m in errs)  # 10 squares away


@pytest.mark.parametrize(("weapon", "heard"), [("carbine", True), ("sidearm", False)])
def test_e3_a_sidearm_is_heard_half_as_far(weapon, heard):
    s, cfg = scenario(CORNER)
    s.entities["g"].weapon = weapon
    _, ev = run(s, cfg, crew={"g": (Shoot((3, 1)), None, None)})
    assert any(e.kind.value == "heard" and e.data.get("side") == GUARD for e in ev) is heard
