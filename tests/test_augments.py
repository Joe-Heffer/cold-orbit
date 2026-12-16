"""Augments (rules U1 to U4): chrome a unit carries for good. Each belongs to the entity,
never to a side, so a guard fitted with one behaves the same."""

from helpers import kinds, run, scenario

from cold_orbit.engine.actions import Move, Shoot, Shove, validate_plan
from cold_orbit.engine.mission import debrief, new_game
from cold_orbit.engine.state import CrewStart
from cold_orbit.engine.vision import refresh_knowledge

ZERO_G_ROOM = """
    ##########
    #E.......#
    #G.....1.#
    #........#
    ##########
"""


def _zero_g(layout=ZERO_G_ROOM, **kw):
    s, cfg = scenario(layout, **kw)
    s.gravity = False
    s.causes["gravity"] = 0
    return s, cfg


# ----- U1 mag boots ----------------------------------------------------------
def test_u1_mag_boots_walk_in_zero_g_instead_of_drifting():
    s, cfg = _zero_g()
    s.entities["e"].augments = ("mag_boots",)
    plan = {"e": (Move(((2, 1), (3, 1))), None, None)}
    assert validate_plan(s, "crew", plan, cfg) == []
    s2, ev = run(s, cfg, crew=plan)
    assert s2.entities["e"].pos == (3, 1)
    assert s2.entities["e"].vel == (0, 0)
    assert "push_off" not in kinds(ev) and "drifted" not in kinds(ev)


def test_u1_mag_boots_shoved_one_square_in_zero_g():
    s, cfg = _zero_g("""
        ##########
        #E1......#
        ##########
    """)
    s.entities["g1"].augments = ("mag_boots",)  # a guard in chrome: same physics
    s2, _ = run(s, cfg, crew={"e": (Shove((1, 0)), None, None)})
    assert s2.entities["g1"].pos == (3, 1)
    assert s2.entities["g1"].vel == (0, 0)
    # without boots the same shove sets it drifting to the far wall
    s, cfg = _zero_g("""
        ##########
        #E1......#
        ##########
    """)
    s3, _ = run(s, cfg, crew={"e": (Shove((1, 0)), None, None)})
    assert s3.entities["g1"].pos[0] > 3


def test_u1_mag_boots_do_not_slide_on_ice():
    layout = """
        ##########
        #..G.....#
        #....1...#
        ##########
    """
    s, cfg = scenario(layout)
    s.ice = {(3, 2), (2, 2)}
    s.causes["ice:3,2"] = 0
    s.entities["g1"].augments = ("mag_boots",)
    s2, ev = run(s, cfg, guard={"g1": (Move(((4, 2), (3, 2))), None, None)})
    assert "ice_slid" not in kinds(ev)
    assert s2.entities["g1"].pos == (3, 2)


# ----- U2 air tank -----------------------------------------------------------
def test_u2_air_tank_adds_beats_of_air():
    s, cfg = scenario(
        """
        #######
        #.E.1.#
        #######
        """,
        rules={"suit_air": 2, "air_tank_beats": 2},
    )
    s.entities["e"].augments = ("air_tank",)
    for p in s.pressure:
        s.pressure[p] = 0.0
    s2, ev = run(s, cfg)
    assert [e.data["remaining"] for e in ev if e.kind.value == "suit_air" and e.target == "e"] == [3, 2, 1]
    assert s2.entities["e"].status == "ok"
    assert s2.entities["g1"].status == "wounded"  # suit air alone runs out on beat 3
    _s3, ev = run(s2, cfg)
    assert [e.beat for e in ev if e.kind.value == "vacuum" and e.target == "e"] == [2, 3]


# ----- U3 optic link ---------------------------------------------------------
SMOKE_ROOM = """
    #########
    #E.....1#
    #########
"""


def test_u3_optic_link_sees_through_smoke_one_way():
    s, cfg = scenario(SMOKE_ROOM)
    for x in (3, 4, 5):
        s.fog[(x, 1)] = 3
    refresh_knowledge(s, cfg.rules)
    assert "g1" not in s.knowledge["crew"].visible
    s.entities["e"].augments = ("optic_link",)
    refresh_knowledge(s, cfg.rules)
    assert "g1" in s.knowledge["crew"].visible
    assert "e" not in s.knowledge["guard"].visible  # sight is no longer symmetric


def test_u3_optic_link_inside_smoke_sees_out_unseen():
    s, cfg = scenario(SMOKE_ROOM)
    s.fog[(1, 1)] = 3
    s.entities["e"].augments = ("optic_link",)
    refresh_knowledge(s, cfg.rules)
    assert "g1" in s.knowledge["crew"].visible
    assert "e" not in s.knowledge["guard"].visible


def test_u3_optic_link_does_not_see_in_the_dark_or_through_walls():
    s, cfg = scenario("""
        #########
        #E..#..1#
        #########
    """)
    s.entities["e"].augments = ("optic_link",)
    refresh_knowledge(s, cfg.rules)
    assert "g1" not in s.knowledge["crew"].visible


# ----- U4 wired reflexes -----------------------------------------------------
CORRIDOR = """
    ##########
    #E.......#
    #.......1#
    ##########
"""


def test_u4_wired_reflexes_add_a_square_on_beat_1_only():
    s, cfg = scenario(CORRIDOR)
    path4 = ((2, 1), (3, 1), (4, 1), (5, 1))
    assert validate_plan(s, "crew", {"e": (Move(path4), None, None)}, cfg)
    s.entities["e"].augments = ("wired_reflexes",)
    assert validate_plan(s, "crew", {"e": (Move(path4), None, None)}, cfg) == []
    assert validate_plan(s, "crew", {"e": (None, Move(path4), None)}, cfg)
    sneak3 = ((2, 1), (3, 1), (4, 1))
    assert validate_plan(s, "crew", {"e": (Move(sneak3, "sneak"), None, None)}, cfg) == []
    s2, ev = run(s, cfg, crew={"e": (Move(path4), None, None)})
    assert s2.entities["e"].pos == (5, 1)
    moved = next(e for e in ev if e.kind.value == "moved")
    assert moved.beat == 1 and moved.data["steps"] == 4


def test_u4_reflex_beats_and_squares_come_from_config():
    s, cfg = scenario(CORRIDOR, rules={"reflex_squares": 2, "reflex_beats": 2})
    s.entities["e"].augments = ("wired_reflexes",)
    path5 = ((2, 1), (3, 1), (4, 1), (5, 1), (6, 1))
    assert validate_plan(s, "crew", {"e": (None, Move(path5), None)}, cfg) == []
    assert validate_plan(s, "crew", {"e": (None, None, Move(path5))}, cfg)


# ----- carrying augments into and out of a mission ---------------------------
def test_augments_enter_with_crew_start_and_come_back_in_the_debrief():
    s, cfg = scenario(CORRIDOR)
    crew = [CrewStart("e", "engineer", None, "ok", augments=("air_tank", "mag_boots"))]
    s2, _ = new_game(s.map, cfg, 0, crew)
    assert s2.entities["e"].augments == ("air_tank", "mag_boots")
    back = debrief(s2).crew[0]
    assert back.augments == ("air_tank", "mag_boots")
    assert CrewStart.from_dict(back.to_dict()) == back


def test_shots_ignore_optic_link():
    """U3 only changes sight; a shot into smoke still flies and hits."""
    s, cfg = scenario(SMOKE_ROOM)
    for x in (3, 4, 5):
        s.fog[(x, 1)] = 3
    s2, _ = run(s, cfg, crew={"e": (Shoot((7, 1)), None, None)})
    assert s2.entities["g1"].status == "wounded"
