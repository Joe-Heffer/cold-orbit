"""Guard archetypes (patroller, suppressor, breacher) and telegraphed intent (I8)."""

from __future__ import annotations

import json
import textwrap

import pytest
from helpers import scenario

from cold_orbit import web_api
from cold_orbit.ai.guards import GuardAI
from cold_orbit.config import DEFAULT_CONFIG_PATH, default_config
from cold_orbit.engine.actions import Aim, Move, Overwatch, Shoot, Throw, validate_plan
from cold_orbit.engine.maploader import load_map, parse_map
from cold_orbit.engine.mission import new_game
from cold_orbit.engine.view import make_view


def _set_role(state, gid: str, role: str, cfg) -> None:
    g = state.entities[gid]
    g.role = role
    r = cfg.roles[role]
    g.grenades = r.grenades
    g.slow_grenades = r.slow_grenades
    g.decoys = r.decoys
    g.charges = r.charges


def test_map_loads_guard_roles_and_kit():
    cfg = default_config()
    smap = load_map("maps/repossession.toml")
    state, _ = new_game(smap, cfg)
    roles = {g.id: g.role for g in state.units("guard")}
    assert roles["g1"] == "patroller"
    assert roles["g2"] == "breacher"
    assert roles["g5"] == "suppressor"
    assert state.entities["g2"].grenades == 1
    assert state.entities["g1"].grenades == 0
    assert state.entities["g5"].grenades == 0


def test_unknown_guard_role_rejected():
    text = textwrap.dedent("""
        name = "bad"
        extraction_room = "r1"
        crew_spawns = [[1, 1], [2, 1], [1, 2], [2, 2]]
        layout = \"\"\"
        #######
        #.....#
        #.....#
        #######
        \"\"\"
        [rooms]
        r1 = [1, 1]
        [[guards]]
        id = "g1"
        role = "sniper"
        pos = [5, 1]
    """)
    smap = parse_map(text)
    with pytest.raises(ValueError, match="unknown role"):
        new_game(smap, default_config())


def test_suppressor_sets_overwatch_lane_when_crew_in_sight():
    s, cfg = scenario("""
        ###########
        #.E.....1.#
        ###########
    """)
    _set_role(s, "g1", "suppressor", cfg)
    gv = make_view(s, "guard", cfg)
    plan = GuardAI(0, cfg).plan(gv)
    assert not validate_plan(gv.state, "guard", plan, cfg)
    assert isinstance(plan["g1"][0], Overwatch)
    assert isinstance(plan["g1"][1], Shoot)
    # Overwatch lane extends down the corridor towards the crew.
    assert plan["g1"][0].aim[0] <= 2


def test_suppressor_watches_approach_lane_on_ally_sighting():
    s, cfg = scenario("""
        #############
        #.E...#...1.#
        #.....+.....#
        #..2..#.....#
        #############
    """)
    # g2 sees E; g1 (suppressor) cannot see E around the corner, so it watches or moves to watch.
    _set_role(s, "g1", "suppressor", cfg)
    _set_role(s, "g2", "patroller", cfg)
    gv = make_view(s, "guard", cfg)
    plan = GuardAI(0, cfg).plan(gv)
    assert not validate_plan(gv.state, "guard", plan, cfg)
    assert any(isinstance(a, Overwatch) for a in plan["g1"])


def test_breacher_rushes_at_long_range_instead_of_aiming():
    s, cfg = scenario(
        """
        ###########
        #.E.....1.#
        ###########
        """,
        rules={"accuracy": True},
    )
    _set_role(s, "g1", "breacher", cfg)
    gv = make_view(s, "guard", cfg)
    plan = GuardAI(0, cfg).plan(gv)
    assert not validate_plan(gv.state, "guard", plan, cfg)
    assert isinstance(plan["g1"][0], Move)
    assert plan["g1"][0].gait == "run"
    assert isinstance(plan["g1"][1], Shoot)
    assert not any(isinstance(a, Aim) for a in plan["g1"])


def test_breacher_flushes_covered_target_with_grenade_when_safe():
    s, cfg = scenario("""
        #######
        #.E...#
        #.#...#
        #.....#
        #...1.#
        #######
    """)
    _set_role(s, "g1", "breacher", cfg)
    gv = make_view(s, "guard", cfg)
    plan = GuardAI(0, cfg).plan(gv)
    assert not validate_plan(gv.state, "guard", plan, cfg)
    assert isinstance(plan["g1"][0], Throw)
    assert plan["g1"][0].aim == (2, 1)


def test_breacher_holds_grenade_when_ally_in_blast():
    s, cfg = scenario("""
        #######
        #.E2..#
        #.#...#
        #.....#
        #...1.#
        #######
    """)
    _set_role(s, "g1", "breacher", cfg)
    _set_role(s, "g2", "patroller", cfg)
    gv = make_view(s, "guard", cfg)
    plan = GuardAI(0, cfg).plan(gv)
    assert not validate_plan(gv.state, "guard", plan, cfg)
    assert not any(isinstance(a, Throw) for a in plan["g1"])


def test_patroller_aims_at_long_range():
    s, cfg = scenario(
        """
        ###########
        #.E.....1.#
        ###########
        """,
        rules={"accuracy": True},
    )
    _set_role(s, "g1", "patroller", cfg)
    gv = make_view(s, "guard", cfg)
    plan = GuardAI(0, cfg).plan(gv)
    assert not validate_plan(gv.state, "guard", plan, cfg)
    assert isinstance(plan["g1"][0], Aim)
    assert isinstance(plan["g1"][1], Shoot)


@pytest.mark.parametrize("path", ["maps/repossession.toml", "maps/cold-storage.toml", "maps/derelict.toml", "maps/relay.toml"])
def test_guard_ai_plans_legally_on_all_maps(path):
    cfg = default_config()
    state, _ = new_game(load_map(path), cfg)
    gv = make_view(state, "guard", cfg)
    plan = GuardAI(0, cfg).plan(gv)
    assert not validate_plan(gv.state, "guard", plan, cfg)


def test_telegraphs_reveal_visible_overwatch_aim_rush_and_throw():
    s, cfg = scenario(
        """
        ###########
        #.E.....1.#
        #.......2.#
        #.......3.#
        ###########
        """,
        rules={"accuracy": True, "telegraph": True},
    )
    _set_role(s, "g1", "suppressor", cfg)
    _set_role(s, "g2", "patroller", cfg)
    _set_role(s, "g3", "breacher", cfg)
    gp = {
        "g1": (Overwatch((2, 1)), Overwatch((2, 1)), None),
        "g2": (Aim(), Shoot((2, 1)), None),
        "g3": (Move(((7, 3), (6, 3), (5, 3)), "run"), Throw((2, 1), False), None),
    }
    cv = make_view(s, "crew", cfg, enemy_plan=gp)
    by_unit = {(t.unit, t.kind): t for t in cv.telegraphs}
    assert ("g1", "overwatch") in by_unit
    assert by_unit[("g1", "overwatch")].beats == (1, 2)
    assert (2, 1) in by_unit[("g1", "overwatch")].squares
    assert ("g2", "aim") in by_unit
    assert by_unit[("g2", "aim")].beat == 2
    assert by_unit[("g2", "aim")].target == (2, 1)
    assert ("g3", "rush") in by_unit
    assert by_unit[("g3", "rush")].target == (5, 3)
    assert ("g3", "throw") in by_unit
    assert by_unit[("g3", "throw")].beat == 2


def test_hidden_or_tagged_out_of_sight_guards_do_not_telegraph():
    s, cfg = scenario("""
        ###########
        #.E.#...1.#
        ###########
    """)
    _set_role(s, "g1", "suppressor", cfg)
    # Tag g1 through the wall: exact position known, but not visible.
    s.knowledge["crew"].tags["g1"] = 5
    gp = {"g1": (Overwatch((6, 1)), None, None)}
    cv = make_view(s, "crew", cfg, enemy_plan=gp)
    assert cv.telegraphs == ()


def test_telegraph_switch_off_hides_all_telegraphs():
    s, cfg = scenario(
        """
        ###########
        #.E.....1.#
        ###########
        """,
        rules={"telegraph": False},
    )
    _set_role(s, "g1", "suppressor", cfg)
    gp = {"g1": (Overwatch((2, 1)), None, None)}
    cv = make_view(s, "crew", cfg, enemy_plan=gp)
    assert cv.telegraphs == ()


def test_quiet_patrol_and_snap_shot_are_not_telegraphed():
    s, cfg = scenario("""
        ###########
        #.E.....1.#
        #.......2.#
        ###########
    """)
    gp = {
        "g1": (Move(((7, 1),), "run"), None, None),
        "g2": (Shoot((2, 1)), None, None),
    }
    cv = make_view(s, "crew", cfg, enemy_plan=gp)
    assert cv.telegraphs == ()


def test_web_api_exposes_guard_roles_and_honest_telegraphs():
    text = textwrap.dedent("""
        name = "arena"
        extraction_room = "r1"
        crew_spawns = [[1, 1], [2, 1], [1, 2], [2, 2]]
        layout = \"\"\"
        ###########
        #.........#
        #.........#
        ###########
        \"\"\"
        [rooms]
        r1 = [1, 1]
        [[guards]]
        id = "g1"
        role = "suppressor"
        pos = [8, 1]
    """)
    cfg_text = DEFAULT_CONFIG_PATH.read_text()
    sess = web_api.Session(text, cfg_text, seed=0)
    assert sess.info()["rules"]["telegraph"] is True
    v = sess.view_dict()
    json.dumps(v)
    g1 = next(e for e in v["entities"] if e["id"] == "g1")
    assert g1["role"] == "suppressor"
    assert any(t["unit"] == "g1" and t["kind"] == "overwatch" for t in v["telegraphs"])
    # Resolving executes the exact telegraphed overwatch and returns next turn's view.
    out = sess.resolve({})
    json.dumps(out)
    kinds = [e["kind"] for b in out["beats"] for e in b["events"]]
    assert "overwatch_set" in kinds
    assert "view" in out
    assert isinstance(out["view"]["telegraphs"], list)
