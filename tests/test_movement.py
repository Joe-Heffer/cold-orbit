from helpers import kinds, run, scenario

from cold_orbit.engine.actions import Interact, Move


def test_simple_move():
    s, cfg = scenario("""
        #######
        #E....#
        #######
    """)
    s2, ev = run(s, cfg, crew={"e": (Move(((2, 1), (3, 1), (4, 1))), None, None)})
    assert s2.entities["e"].pos == (4, 1)
    assert s.entities["e"].pos == (1, 1), "input state must not change"
    assert "moved" in kinds(ev)
    assert s2.turn == 2


def test_m2_same_square_both_blocked():
    s, cfg = scenario("""
        #######
        #E.1..#
        #######
    """)
    s2, ev = run(s, cfg, crew={"e": (Move(((2, 1),)), None, None)}, guard={"g1": (Move(((2, 1),)), None, None)})
    assert s2.entities["e"].pos == (1, 1)
    assert s2.entities["g1"].pos == (3, 1)
    reasons = [e.data["reason"] for e in ev if e.kind.value == "blocked"]
    assert reasons == ["contest", "contest"]


def test_m3_swap_blocked():
    s, cfg = scenario("""
        #####
        #E1.#
        #####
    """)
    s2, _ = run(s, cfg, crew={"e": (Move(((2, 1),)), None, None)}, guard={"g1": (Move(((1, 1),)), None, None)})
    assert s2.entities["e"].pos == (1, 1)
    assert s2.entities["g1"].pos == (2, 1)


def test_m4_follow_into_vacated_square():
    s, cfg = scenario("""
        ######
        #EG..#
        ######
    """)
    plan = {
        "e": (Move(((2, 1), (3, 1))), None, None),
        "g": (Move(((3, 1), (4, 1))), None, None),
    }
    s2, _ = run(s, cfg, crew=plan)
    assert s2.entities["g"].pos == (4, 1)
    assert s2.entities["e"].pos == (3, 1)


def test_m4_follower_blocked_when_leader_blocked():
    s, cfg = scenario("""
        #####
        #EG1#
        #####
    """)
    plan = {"e": (Move(((2, 1),)), None, None), "g": (Move(((3, 1),)), None, None)}
    s2, _ = run(s, cfg, crew=plan)
    assert s2.entities["e"].pos == (1, 1)
    assert s2.entities["g"].pos == (2, 1)


def test_m5_rotation_of_three():
    s, cfg = scenario("""
        #####
        #EG.#
        #.S.#
        #####
    """)
    # e (1,1) -> (2,1); g (2,1) -> (2,2); s (2,2) -> (1,1)
    plan = {
        "e": (Move(((2, 1),)), None, None),
        "g": (Move(((2, 2),)), None, None),
        "s": (Move(((1, 1),)), None, None),
    }
    s2, _ = run(s, cfg, crew=plan)
    assert s2.entities["e"].pos == (2, 1)
    assert s2.entities["g"].pos == (2, 2)
    assert s2.entities["s"].pos == (1, 1)


def test_m6_blocked_by_hidden_stationary_unit():
    s, cfg = scenario(
        """
        #######
        #E..1.#
        #######
    """,
        rules={"sight_range": 1},
    )
    s2, ev = run(s, cfg, crew={"e": (Move(((2, 1), (3, 1), (4, 1))), None, None)})
    assert s2.entities["e"].pos == (3, 1)
    assert any(e.kind.value == "blocked" and e.target == "g1" for e in ev)


def test_m7_door_closed_same_beat_blocks_move():
    s, cfg = scenario("""
        #########
        #E..+.1.#
        #########
    """)
    s2, ev = run(
        s,
        cfg,
        crew={"e": (Move(((2, 1), (3, 1), (4, 1))), None, None)},
        guard={"g1": (Move(((5, 1),)), Interact("D1", "closed"), None)},
    )
    # beat 1: e reaches the door square; beat 2: guard tries to close it on e -> jams
    assert s2.entities["e"].pos == (4, 1)
    assert "door_jammed" in kinds(ev)


def test_m7_close_then_move_through_blocked():
    s, cfg = scenario("""
        #########
        #.E.+1..#
        #########
    """)
    s2, _ = run(
        s,
        cfg,
        crew={"e": (Move(((3, 1), (4, 1), (5, 1))), None, None)},
        guard={"g1": (Interact("D1", "closed"), None, None)},
    )
    assert s2.entities["e"].pos == (3, 1)
    assert s2.doors["D1"] is False


def test_run_makes_noise_walk_does_not():
    s, cfg = scenario(
        """
        ############
        #E......1..#
        ############
    """,
        rules={"sight_range": 2},
    )
    _, ev = run(s, cfg, crew={"e": (Move(((2, 1),)), None, None)})
    assert not any(e.kind.value == "heard" for e in ev)
    _, ev = run(s, cfg, crew={"e": (Move(((2, 1), (3, 1), (4, 1))), None, None)})
    heard = [e for e in ev if e.kind.value == "heard"]
    assert heard and heard[0].data["side"] == "guard"


def test_m3_allies_swap_squares():
    s, cfg = scenario("""
        #####
        #EG.#
        #####
    """)
    plan = {"e": (Move(((2, 1),)), None, None), "g": (Move(((1, 1),)), None, None)}
    s2, ev = run(s, cfg, crew=plan)
    assert s2.entities["e"].pos == (2, 1)
    assert s2.entities["g"].pos == (1, 1)
    assert "blocked" not in kinds(ev)


def test_m3_allies_swap_blocked_with_ally_pass_off():
    s, cfg = scenario(
        """
        #####
        #EG.#
        #####
    """,
        rules={"ally_pass": False},
    )
    plan = {"e": (Move(((2, 1),)), None, None), "g": (Move(((1, 1),)), None, None)}
    s2, _ = run(s, cfg, crew=plan)
    assert s2.entities["e"].pos == (1, 1)
    assert s2.entities["g"].pos == (2, 1)


def test_m9_walk_through_standing_allies():
    s, cfg = scenario("""
        #######
        #EGS..#
        #######
    """)
    s2, ev = run(s, cfg, crew={"e": (Move(((2, 1), (3, 1), (4, 1))), None, None)})
    assert s2.entities["e"].pos == (4, 1)
    assert s2.entities["g"].pos == (2, 1)
    assert s2.entities["s"].pos == (3, 1)
    moved = next(e for e in ev if e.kind.value == "moved" and e.actor == "e")
    assert moved.data["path"] == ((2, 1), (3, 1), (4, 1))
    assert moved.data["steps"] == 3


def test_m9_cannot_finish_on_an_ally():
    s, cfg = scenario("""
        ######
        #E.G.#
        ######
    """)
    s2, ev = run(s, cfg, crew={"e": (Move(((2, 1), (3, 1))), None, None)})
    assert s2.entities["e"].pos == (2, 1)
    blocked = [e for e in ev if e.kind.value == "blocked"]
    assert [(b.actor, b.target, b.data["reason"]) for b in blocked] == [("e", "g", "ally")]


def test_m9_pass_stops_short_when_the_square_beyond_is_held():
    s, cfg = scenario("""
        ######
        #EG1.#
        ######
    """)
    s2, ev = run(s, cfg, crew={"e": (Move(((2, 1), (3, 1), (4, 1))), None, None)})
    assert s2.entities["e"].pos == (1, 1), "never left standing on the ally"
    assert any(e.kind.value == "blocked" and e.actor == "e" and e.target == "g1" for e in ev)


def test_m9_enemies_still_block():
    s, cfg = scenario("""
        ######
        #E1..#
        ######
    """)
    s2, _ = run(s, cfg, crew={"e": (Move(((2, 1), (3, 1))), None, None)})
    assert s2.entities["e"].pos == (1, 1)


def test_m9_guards_pass_each_other_too():
    s, cfg = scenario("""
        #######
        #.12..#
        #######
    """)
    s2, _ = run(s, cfg, guard={"g1": (Move(((3, 1), (4, 1))), None, None)})
    assert s2.entities["g1"].pos == (4, 1)
    assert s2.entities["g2"].pos == (3, 1)
