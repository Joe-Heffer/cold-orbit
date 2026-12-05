"""Stance (rules B1 to B7): stand and run, crouch and sneak, go prone and crawl."""

from helpers import kinds, run, scenario

from cold_orbit.engine.actions import (
    Move,
    Overwatch,
    Shoot,
    Stance,
    Throw,
    action_from_dict,
    action_to_dict,
    validate_plan,
)
from cold_orbit.engine.state import Entity

CORRIDOR = """
    ############
    #G.........#
    ############
"""


def test_b2_gait_ranges_are_validated():
    s, cfg = scenario(CORRIDOR)
    ok = {"g": (Move(((2, 1), (3, 1), (4, 1)), "run"), Move(((5, 1), (6, 1)), "sneak"), None)}
    assert validate_plan(s, "crew", ok, cfg) == []
    too_far = {"g": (Move(((2, 1), (3, 1), (4, 1)), "sneak"), Move(((5, 1), (6, 1)), "crawl"), None)}
    errs = validate_plan(s, "crew", too_far, cfg)
    assert any("sneak covers at most 2" in e for e in errs)
    assert any("crawl covers at most 1" in e for e in errs)
    assert validate_plan(s, "crew", {"g": (Move(((2, 1),), "hop"), None, None)}, cfg)
    assert validate_plan(s, "crew", {"g": (Stance("kneel"), None, None)}, cfg)


def test_stance_switch_off_rejects_gaits_and_stances():
    s, cfg = scenario(CORRIDOR, rules={"stance": False})
    assert validate_plan(s, "crew", {"g": (Move(((2, 1),), "crawl"), None, None)}, cfg)
    assert validate_plan(s, "crew", {"g": (Stance("prone"), None, None)}, cfg)
    assert validate_plan(s, "crew", {"g": (Move(((2, 1),)), None, None)}, cfg) == []


def test_b1_b2_b3_gait_sets_stance_and_stance_persists():
    s, cfg = scenario(CORRIDOR)
    assert s.entities["g"].stance == "stand"
    s2, ev = run(s, cfg, crew={"g": (Move(((2, 1), (3, 1)), "sneak"), None, None)})
    assert s2.entities["g"].stance == "crouch"
    assert s2.entities["g"].pos == (3, 1)
    change = next(e for e in ev if e.kind.value == "stance_changed")
    assert change.data == {"from": "stand", "to": "crouch"}
    s3, _ = run(s2, cfg)
    assert s3.entities["g"].stance == "crouch"
    s4, ev = run(s3, cfg, crew={"g": (Stance("prone"), Stance("prone"), None)})
    assert s4.entities["g"].stance == "prone"
    assert kinds(ev).count("stance_changed") == 1  # sets, never toggles
    s5, _ = run(s4, cfg, crew={"g": (Move(((4, 1), (5, 1), (6, 1)), "run"), None, None)})
    assert s5.entities["g"].stance == "stand" and s5.entities["g"].pos == (6, 1)


def test_b2_engine_caps_a_path_at_its_gait_range():
    s, cfg = scenario(CORRIDOR)
    s2, _ = run(s, cfg, crew={"g": (Move(((2, 1), (3, 1), (4, 1)), "crawl"), None, None)})
    assert s2.entities["g"].pos == (2, 1)


def test_b4_only_running_makes_running_noise():
    layout = """
        ##############
        #S...........#
        #...........1#
        ##############
    """
    s, cfg = scenario(layout, rules={"sneak_range": 3})
    path = ((11, 2), (10, 2), (9, 2))
    _, ev = run(s, cfg, guard={"g1": (Move(path, "run"), None, None)})
    assert any(e.kind.value == "noise" and e.data["noise"] == "run" for e in ev)
    _, ev = run(s, cfg, guard={"g1": (Move(path, "sneak"), None, None)})
    assert not any(e.kind.value == "noise" for e in ev)


LOW = """
    #########
    #G..._1.#
    #########
"""


def test_b5_crouched_unit_behind_low_wall_is_screened_from_shots():
    s, cfg = scenario(LOW)
    s2, ev = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)}, guard={"g1": (Stance("crouch"), None, None)})
    g1 = s2.entities["g1"]
    assert g1.status == "ok" and not g1.pinned
    scr = next(e for e in ev if e.kind.value == "screened")
    assert scr.target == "g1" and scr.pos == (5, 1)
    shot = next(e for e in ev if e.kind.value == "shot")
    assert shot.data["end"] == (5, 1)
    assert "g1" not in s2.knowledge["crew"].visible


def test_b5_standing_unit_behind_low_wall_is_only_pinned_as_before():
    s, cfg = scenario(LOW)
    s2, ev = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    assert s2.entities["g1"].pinned and "screened" not in kinds(ev)
    assert "g1" in s2.knowledge["crew"].visible


ROOM = """
    #######
    #.....#
    #.....#
    #.._..#
    #..1..#
    #######
"""


def _room(shooter_at):
    rows = [r.strip() for r in ROOM.strip("\n").split("\n")]
    x, y = shooter_at
    rows[y] = rows[y][:x] + "G" + rows[y][x + 1 :]
    return scenario("\n".join(rows))


def test_b5_flanking_shot_hits_a_crouched_unit():
    s, cfg = _room((1, 4))
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 4)), None, None)}, guard={"g1": (Stance("crouch"), None, None)})
    assert s2.entities["g1"].status == "wounded"
    assert "screened" not in kinds(ev)


def test_b5_shot_from_the_wall_side_is_screened():
    s, cfg = _room((3, 1))
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 4)), None, None)}, guard={"g1": (Stance("prone"), None, None)})
    assert s2.entities["g1"].status == "ok"
    assert "screened" in kinds(ev)


def test_b5_screened_unit_cannot_shoot_over_its_own_low_wall():
    s, cfg = scenario("""
        #########
        #G_...1.#
        #########
    """)
    s2, ev = run(s, cfg, crew={"g": (Stance("crouch"), Shoot((6, 1)), None)})
    assert s2.entities["g1"].status == "ok"
    scr = next(e for e in ev if e.kind.value == "screened")
    assert scr.target == "g" and scr.pos == (2, 1)
    s3, _ = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    assert s3.entities["g1"].status == "wounded"


def test_b6_prone_unit_is_seen_only_close():
    far, cfg = scenario("""
        ###########
        #G...1....#
        ###########
    """)
    s2, _ = run(far, cfg, guard={"g1": (Stance("prone"), None, None)})
    assert "g1" not in s2.knowledge["crew"].visible
    assert "g" in s2.knowledge["guard"].visible  # the prone unit sees normally
    near, cfg = scenario("""
        ###########
        #G..1.....#
        ###########
    """)
    s3, _ = run(near, cfg, guard={"g1": (Stance("prone"), None, None)})
    assert "g1" in s3.knowledge["crew"].visible


def test_b7_prone_unit_off_centre_is_pinned_by_a_blast():
    s, cfg = scenario("""
        ##########
        #G...1...#
        ##########
    """)
    s2, ev = run(s, cfg, crew={"g": (Throw((4, 1)), None, None)}, guard={"g1": (Stance("prone"), None, None)})
    assert s2.entities["g1"].status == "ok" and s2.entities["g1"].pinned
    s3, _ = run(s, cfg, crew={"g": (Throw((4, 1)), None, None)})
    assert s3.entities["g1"].status == "wounded"


def test_b5_overwatch_ignores_a_screened_mover():
    layout = """
        ###########
        #....G....#
        #...___...#
        #..1......#
        ###########
    """
    s, cfg = scenario(layout)
    watch = {"g": (Overwatch((5, 3)), None, None)}
    path = ((4, 3), (5, 3))
    _, ev = run(s, cfg, crew=watch, guard={"g1": (Move(path, "run"), None, None)})
    assert "overwatch_fired" in kinds(ev)
    s2, ev = run(s, cfg, crew=watch, guard={"g1": (Move(path, "sneak"), None, None)})
    assert "overwatch_fired" not in kinds(ev)
    assert s2.entities["g1"].pos == (5, 3)


def test_serialisation_round_trips_gait_and_stance():
    for a in (Move(((1, 1), (2, 1)), "crawl"), Stance("crouch"), Move(((1, 1),))):
        assert action_from_dict(action_to_dict(a)) == a
    d = Entity("x", "unit", (1, 1), side="crew", stance="prone").to_dict()
    assert Entity.from_dict(d).stance == "prone"
    del d["stance"]
    assert Entity.from_dict(d).stance == "stand"  # replays from before stances load


def test_playback_hides_an_enemy_hidden_by_its_stance():
    from cold_orbit.engine.view import make_view
    from cold_orbit.ui.eventlog import visible_to

    s, cfg = scenario("""
        ###########
        #G........#
        ###########
    """)
    s.entities["g1"] = Entity("g1", "unit", (7, 1), side="guard", role="guard", stance="prone")
    s2, ev = run(s, cfg, guard={"g1": (Move(((6, 1),), "crawl"), None, None)})
    tiles = make_view(s2, "crew", cfg).visible
    assert (6, 1) in tiles and "g1" not in s2.knowledge["crew"].visible
    moved = next(e for e in ev if e.kind.value == "moved")
    assert not visible_to(moved, "crew", s2, tiles)
    assert visible_to(moved, "guard", s2, tiles)
