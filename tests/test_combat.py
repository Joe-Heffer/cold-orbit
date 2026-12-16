from helpers import kinds, run, scenario

from cold_orbit.engine.actions import Bank, Move, Overwatch, Shoot, UseItem


def test_s1_shot_hits_first_unit_on_line_and_wounds():
    s, cfg = scenario("""
        ########
        #G..1.2#
        ########
    """)
    s2, ev = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    assert s2.entities["g1"].status == "wounded"
    assert s2.entities["g2"].status == "ok"
    assert "wounded" in kinds(ev)


def test_h1_second_hit_kills_and_h3_wound_costs_ap_next_turn():
    s, cfg = scenario("""
        ########
        #G..1..#
        ########
    """)
    s2, ev = run(s, cfg, crew={"g": (Shoot((4, 1)), None, Shoot((4, 1)))})
    assert s2.entities["g1"].status == "dead"
    assert kinds(ev).count("hit") == 2


def test_h2_two_hits_in_one_phase_kill():
    s, cfg = scenario("""
        #######
        #G.1.L#
        #######
    """)
    s2, _ = run(s, cfg, crew={"g": (Shoot((3, 1)), None, None), "l": (Shoot((3, 1)), None, None)})
    assert s2.entities["g1"].status == "dead"


def test_s2_moving_target_dodges():
    s, cfg = scenario("""
        #######
        #G..1.#
        #.....#
        #######
    """)
    s2, _ = run(s, cfg, crew={"g": (Shoot((4, 1)), None, None)}, guard={"g1": (Move(((4, 2),)), None, None)})
    assert s2.entities["g1"].status == "ok"


def test_s2_target_stepping_into_line_is_hit():
    s, cfg = scenario("""
        #######
        #G....#
        #...1.#
        #######
    """)
    s2, _ = run(s, cfg, crew={"g": (Shoot((5, 1)), None, None)}, guard={"g1": (Move(((4, 1),)), None, None)})
    assert s2.entities["g1"].status == "wounded"


def test_s3_mutual_shots_both_resolve():
    s, cfg = scenario("""
        #######
        #G...1#
        #######
    """)
    s2, _ = run(s, cfg, crew={"g": (Shoot((5, 1)), None, None)}, guard={"g1": (Shoot((1, 1)), None, None)})
    assert s2.entities["g1"].status == "wounded"
    assert s2.entities["g"].status == "wounded"


def test_s7_shot_breaks_window():
    s, cfg = scenario("""
        ###W###
        #.....#
        #..G..#
        #######
    """)
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 0)), None, None)})
    assert s2.windows["W1"] == "broken"
    assert "window_broken" in kinds(ev)


def test_s6_bank_shot_round_a_corner():
    # The gunner cannot see g1 round the corner; a shot off the wall at (5,1) reaches it.
    s, cfg = scenario("""
        #######
        #G....#
        ####..#
        ####1.#
        #######
    """)
    s2, ev = run(s, cfg, crew={"g": (Bank((6, 1), (4, 3)), None, None)})
    assert "bank_shot" in kinds(ev)
    assert s2.entities["g1"].status == "wounded"


def test_h4_medical_foam_treats_wound():
    s, cfg = scenario("""
        #######
        #L.1..#
        #######
    """)
    s2, _ = run(s, cfg, guard={"g1": (Shoot((1, 1)), None, None)})
    assert s2.entities["l"].status == "wounded"
    s3, ev = run(s2, cfg, crew={"l": (UseItem(None), None)})
    assert s3.entities["l"].status == "ok"
    assert "treated" in kinds(ev)
    assert s3.entities["l"].item is None


# ----- overwatch (W1 to W5) -------------------------------------------------
CROSSING = """
    #########
    #.......#
    #G......#
    #.......#
    #...1...#
    #########
"""


def test_w2_guard_walking_across_covered_line_is_hit_mid_path():
    s, cfg = scenario(CROSSING)
    # The guard walks north through (4, 2), on the gunner's covered row, towards (4, 1).
    s2, ev = run(
        s,
        cfg,
        crew={"g": (Overwatch((7, 2)), None, None)},
        guard={"g1": (Move(((4, 3), (4, 2), (4, 1))), None, None)},
    )
    g1 = s2.entities["g1"]
    assert g1.status == "wounded"
    assert g1.pos == (4, 2)  # path cut short where it was hit
    k = kinds(ev)
    assert "overwatch_set" in k and "overwatch_fired" in k
    fired = next(e for e in ev if e.kind.value == "overwatch_fired")
    assert fired.target == "g1" and fired.data["end"] == (4, 2)


def test_s2_still_applies_to_a_plain_shot_on_the_same_walk():
    s, cfg = scenario(CROSSING)
    s2, _ = run(
        s,
        cfg,
        crew={"g": (Shoot((7, 2)), None, None)},
        guard={"g1": (Move(((4, 3), (4, 2), (4, 1))), None, None)},
    )
    assert s2.entities["g1"].status == "ok"


def test_w3_guard_already_on_line_and_still_is_not_hit():
    s, cfg = scenario("""
        #########
        #G..1...#
        #########
    """)
    s2, ev = run(s, cfg, crew={"g": (Overwatch((7, 1)), None, None)})
    assert s2.entities["g1"].status == "ok"
    assert "overwatch_fired" not in kinds(ev)
    assert "shot" not in kinds(ev)


def test_w2_closed_door_before_the_crossing_blocks_overwatch():
    s, cfg = scenario("""
        #########
        #G.+....#
        #.##....#
        #.##.1..#
        #########
    """)
    s.doors["D1"] = False
    s2, ev = run(
        s,
        cfg,
        crew={"g": (Overwatch((7, 1)), None, None)},
        guard={"g1": (Move(((5, 2), (5, 1))), None, None)},
    )
    assert s2.entities["g1"].status == "ok"
    assert "overwatch_fired" not in kinds(ev)


def test_w4_two_watchers_both_fire_on_one_crossing_and_kill():
    s, cfg = scenario("""
        #########
        #G......#
        #.......#
        #...1...#
        #L......#
        #########
    """)
    s2, ev = run(
        s,
        cfg,
        crew={"g": (Overwatch((7, 1)), None, None), "l": (Overwatch((7, 4)), None, None)},
        guard={"g1": (Move(((4, 2), (4, 1))), None, None)},
    )
    # The guard reaches (4, 2) first: on neither line. Then (4, 1): on the gunner's line only.
    assert kinds(ev).count("overwatch_fired") == 1
    assert s2.entities["g1"].pos == (4, 1)

    s3, ev3 = run(
        s,
        cfg,
        crew={"g": (Overwatch((7, 1)), None, None), "l": (Overwatch((4, 1)), None, None)},
        guard={"g1": (Move(((4, 2), (4, 1))), None, None)},
    )
    # The leader's diagonal from (1, 4) to (4, 1) also ends on (4, 1): both fire on the same sub-step.
    assert kinds(ev3).count("overwatch_fired") == 2
    assert s3.entities["g1"].status == "dead"


def test_w2_enemy_behind_a_friend_does_not_trigger():
    s, cfg = scenario("""
        #########
        #G.L....#
        #.......#
        #.....1.#
        #########
    """)
    s2, ev = run(
        s,
        cfg,
        crew={"g": (Overwatch((7, 1)), None, None)},
        guard={"g1": (Move(((6, 2), (6, 1))), None, None)},
    )
    assert "overwatch_fired" not in kinds(ev)
    assert s2.entities["l"].status == "ok"


def test_w4_one_shot_per_watcher_per_beat():
    s, cfg = scenario("""
        #########
        #G......#
        #.......#
        #...1.2.#
        #########
    """)
    _s2, ev = run(
        s,
        cfg,
        crew={"g": (Overwatch((7, 1)), None, None)},
        guard={"g1": (Move(((4, 2), (4, 1))), None, None), "g2": (Move(((6, 2), (6, 1))), None, None)},
    )
    assert kinds(ev).count("overwatch_fired") == 1


def test_overwatch_switch_off_rejects_the_action():
    from cold_orbit.engine.actions import validate_plan

    s, cfg = scenario(CROSSING, rules={"overwatch": False})
    errs = validate_plan(s, "crew", {"g": (Overwatch((7, 2)), None, None)}, cfg)
    assert any("switched off" in e for e in errs)


LEAN = """
    ######
    #G#.1#
    #....#
    ######
"""


def test_y1_unit_beside_a_wall_leans_out_to_shoot_past_the_corner():
    s, cfg = scenario(LEAN)
    s2, ev = run(s, cfg, crew={"g": (Shoot((4, 1)), None, None)})
    assert s2.entities["g1"].status == "wounded"
    assert s2.entities["g"].pos == (1, 1)  # leaning does not move the unit
    shot = next(e for e in ev if e.kind == "shot")
    assert shot.data["lean"] == (1, 2)


def test_y1_lean_can_be_switched_off():
    s, cfg = scenario(LEAN, rules={"lean": False})
    s2, ev = run(s, cfg, crew={"g": (Shoot((4, 1)), None, None)})
    assert s2.entities["g1"].status == "ok"
    assert "lean" not in next(e for e in ev if e.kind == "shot").data


def test_y2_no_lean_without_a_wall_beside_the_shooter():
    # A wall blocks the line but none is next to the shooter: no lean.
    s, cfg = scenario("""
        ########
        #G..#.1#
        #...#..#
        ########
    """)
    s2, _ = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    assert s2.entities["g1"].status == "ok"


def test_y3_lean_square_must_be_open():
    s, cfg = scenario(
        """
        ######
        #G#.1#
        #_...#
        ######
    """.replace("_", "#")
    )
    s2, _ = run(s, cfg, crew={"g": (Shoot((4, 1)), None, None)})
    assert s2.entities["g1"].status == "ok"
