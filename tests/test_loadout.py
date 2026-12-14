"""Loadouts (rules E1 and E2): any crew member may carry any kit, within a kit capacity."""

import pytest
from helpers import run, scenario

from cold_orbit.config import config_from_dict, default_config
from cold_orbit.engine.abilities import abilities_of, has_ability
from cold_orbit.engine.actions import PlantCharge, PlantDecoy, Throw, validate_plan
from cold_orbit.engine.mission import default_crew
from cold_orbit.engine.state import CREW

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
