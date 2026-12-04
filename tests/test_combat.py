from helpers import kinds, run, scenario

from perihelion.engine.actions import Bank, Move, Shoot, UseItem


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
