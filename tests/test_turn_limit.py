"""O7: the turn allowance depends on the route the crew must walk, and the browser view carries it."""

from __future__ import annotations

import math

from helpers import scenario
from test_web_api import session

from cold_orbit.engine.mission import check_turn_end, new_game
from cold_orbit.engine.routes import route_length

# The crew start in the dock (r1, the left room). The drill console is in the right room.
SHORT = """
#########
#S.#...C#
#..+....#
#########
"""

LONG = """
#####################
#S.#................#
#..+...............C#
#####################
"""

TIGHT = {"turn_pace": 1.0, "turn_slack": 0, "min_turns": 1, "max_turns": 100}


def test_o7_the_limit_is_the_walk_at_turn_pace_plus_slack():
    s, _cfg = scenario(SHORT, rules={"turn_pace": 2.0, "turn_slack": 3, "min_turns": 1, "max_turns": 100})
    assert s.turn_limit == math.ceil(route_length(s, extraction=False) / 2.0) + 3


def test_o7_a_longer_route_gives_more_turns():
    short, _ = scenario(SHORT, rules=TIGHT)
    long, _ = scenario(LONG, rules=TIGHT)
    assert route_length(long, extraction=False) > route_length(short, extraction=False)
    assert long.turn_limit == route_length(long, extraction=False)
    assert short.turn_limit == route_length(short, extraction=False)
    assert long.turn_limit > short.turn_limit


def test_o7_with_extraction_the_route_includes_the_walk_back_to_the_dock():
    s, _ = scenario(LONG, rules={**TIGHT, "extraction": True})
    assert route_length(s) > route_length(s, extraction=False)
    assert s.turn_limit == route_length(s)


def test_o7_the_limit_is_clamped_between_min_and_max_turns():
    low, _ = scenario(SHORT, rules={**TIGHT, "min_turns": 30, "max_turns": 40})
    assert low.turn_limit == 30
    high, _ = scenario(LONG, rules={**TIGHT, "max_turns": 7})
    assert high.turn_limit == 7


def test_o7_a_map_without_a_drill_keeps_max_turns():
    s, _ = scenario("#####\n#S.##\n#...#\n#####", rules={"max_turns": 13})
    assert route_length(s) is None
    assert s.turn_limit == 13


def test_o7_the_environment_can_set_its_own_clock_up_to_max_turns():
    s, cfg = scenario(SHORT, rules={"max_turns": 20})
    tight, _ = new_game(s.map, cfg, 0, env={"turn_limit": 12})
    assert tight.turn_limit == 12
    capped, _ = new_game(s.map, cfg, 0, env={"turn_limit": 99})
    assert capped.turn_limit == 20


def test_o7_clone_keeps_the_limit_and_the_same_setup_gives_the_same_limit():
    s, cfg = scenario(LONG)
    assert s.clone().turn_limit == s.turn_limit
    again, _ = new_game(s.map, cfg, 0)
    assert again.turn_limit == s.turn_limit


def test_o2_the_state_limit_ends_the_mission_not_the_cap():
    s, cfg = scenario(SHORT, rules={"max_turns": 20})
    s.turn_limit = 4
    s.turn = 3
    assert check_turn_end(s, cfg) is None
    s.turn = 4
    outcome, reason = check_turn_end(s, cfg)
    assert outcome == "guard_win" and "out of time" in reason


def test_o2_extracting_on_the_final_turn_still_wins():
    s, cfg = scenario(SHORT, rules={"extraction": True})
    s.turn_limit = s.turn = 5
    s.objective_done = True
    assert check_turn_end(s, cfg) == ("crew_win", "objective complete and crew extracted")


def test_o2_without_extraction_the_objective_alone_wins_wherever_the_crew_stand():
    # The crew start in the dock: walk the scout out of it, then finish the objective.
    s, cfg = scenario(SHORT)
    s.entities["s"].pos = (6, 1)
    assert check_turn_end(s, cfg) is None
    s.objective_done = True
    assert check_turn_end(s, cfg) == ("crew_win", "objective complete")
    _, ext = scenario(SHORT, rules={"extraction": True})
    assert check_turn_end(s, ext) is None


def test_the_browser_view_reports_the_limit_and_the_turns_left():
    sess = session()
    sess.cfg = sess.cfg.model_copy(update={"rules": sess.cfg.rules.model_copy(update={"max_turns": 20})})
    sess.state.turn_limit = 12
    v = sess.view_dict()
    assert v["turn_limit"] == 12
    assert v["turns_left"] == 12 - v["turn"]
    assert sess.info()["rules"]["max_turns"] == 20
    sess.cfg = sess.cfg.model_copy(update={"rules": sess.cfg.rules.model_copy(update={"max_turns": 0})})
    sess.state.turn_limit = 0
    v = sess.view_dict()
    assert v["turn_limit"] == 0 and v["turns_left"] is None


def test_o7_short_first_job_gets_min_turns():
    """Hollow Vault playtest (seed 2137131732): the last guard fell on turn 14 of 15 and
    the crew lost on time. Its 13-square route now gets `min_turns` (18) turns."""
    from pathlib import Path

    from cold_orbit.config import default_config
    from cold_orbit.engine.maploader import parse_map

    cfg = default_config()
    cfg = cfg.model_copy(update={"rules": cfg.rules.model_copy(update={"max_turns": 20})})
    smap = parse_map((Path(__file__).parent.parent / "maps" / "hollow-vault.toml").read_text())
    s, _ = new_game(smap, cfg, 0)
    assert cfg.rules.min_turns == 18
    assert s.turn_limit == 18


def test_o7_max_turns_zero_means_no_limit():
    s, cfg = scenario(SHORT, rules={"max_turns": 0})
    assert s.turn_limit == 0
    s.turn = 500
    assert check_turn_end(s, cfg) is None
