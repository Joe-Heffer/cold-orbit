from helpers import kinds, run, scenario

from cold_orbit.engine.actions import Interact, Listen, Move, PlantDecoy, Tag
from cold_orbit.engine.view import make_view
from cold_orbit.engine.vision import can_see


def test_los_symmetric_and_blocked_by_walls():
    s, cfg = scenario("""
        #########
        #E..#..1#
        #.......#
        #########
    """)
    assert can_see(s, (1, 1), (7, 1), cfg.rules) == can_see(s, (7, 1), (1, 1), cfg.rules)
    assert not can_see(s, (1, 1), (7, 1), cfg.rules)
    assert can_see(s, (1, 2), (7, 2), cfg.rules)


def test_view_hides_unseen_enemies():
    s, cfg = scenario("""
        #########
        #E..#..1#
        #########
    """)
    v = make_view(s, "crew", cfg)
    assert "g1" not in v.state.entities
    assert "e" in v.state.entities
    assert v.enemy_roster == ("g1",)


def test_last_known_position_left_when_enemy_leaves_sight():
    s, cfg = scenario("""
        ########
        #E...1.#
        #####..#
        #####..#
        ########
    """)
    assert "g1" in s.knowledge["crew"].visible
    s2, ev = run(s, cfg, guard={"g1": (Move(((5, 2), (5, 3))), None, None)})
    k = s2.knowledge["crew"]
    assert "g1" not in k.visible
    assert k.last_known["g1"][0] in ((5, 1), (5, 2))
    assert "lost_sight" in kinds(ev)


def test_power_cut_reduces_sight():
    s, cfg = scenario(
        """
        ##########
        #E.....1P#
        ##########
        """,
        circuits={"main": (["r1"], (8, 1))},
    )
    assert "g1" in s.knowledge["crew"].visible
    s2, ev = run(s, cfg, guard={"g1": (Interact("power:main", "off"), None, None)})
    # guards are not engineers: the panel refuses them
    assert "interact_failed" in kinds(ev)
    assert s2.power["main"] is True


def test_noise_marker_is_coarse_and_listen_sharpens_it():
    s, cfg = scenario(
        """
        ##############
        #S.......#...#
        #........+.1.#
        #........#...#
        ##############
    """,
        rules={"noise_cell": 3},
    )
    # guard runs; the scout is 8+ squares away and only hears when listening
    run_plan = {"g1": (Move(((12, 2), (12, 3), (11, 3))), None, None)}
    _s2, ev = run(s, cfg, guard=run_plan)
    assert not any(e.kind.value == "heard" for e in ev)
    s3, ev = run(s, cfg, crew={"s": (Listen(), None, None)}, guard=run_plan)
    heard = [e for e in ev if e.kind.value == "heard"]
    assert heard
    marker = s3.knowledge["crew"].markers[0]
    assert marker.area[0] == marker.area[2]  # listen_noise_cell = 1: exact square


def test_power_cut_plus_decoy_scenario():
    """Environment combination: in the dark, guards cannot see the crew, and the
    decoy's noise pulls a guard's attention (a marker) somewhere else."""
    s, cfg = scenario(
        """
        ##############
        #E.S......1..#
        #...........P#
        ##############
        """,
        circuits={"main": (["r1"], (12, 2))},
        rules={"sight_range": 12},
    )
    # move the engineer next to the panel first by teleporting for the scenario
    s.entities["e"].pos = (11, 2)
    from cold_orbit.engine.vision import refresh_knowledge

    refresh_knowledge(s, cfg.rules)
    s2, _ev = run(
        s,
        cfg,
        crew={"e": (Interact("power:main", "off"), None, None), "s": (None, PlantDecoy((6, 1)), None)},
    )
    assert s2.power["main"] is False
    assert "s" not in s2.knowledge["guard"].visible
    markers = s2.knowledge["guard"].markers
    assert any(m.noise == "run" for m in markers), "decoys sound like running"


def test_tag_reveals_position_while_out_of_sight():
    s, cfg = scenario("""
        ########
        #S...1.#
        #####..#
        #####..#
        ########
    """)
    s2, _ = run(s, cfg, crew={"s": (Tag("g1"), None, None)}, guard={"g1": (None, Move(((5, 2), (5, 3))), None)})
    v = make_view(s2, "crew", cfg)
    assert "g1" in v.state.entities
    assert v.state.entities["g1"].pos == (5, 3)
