"""Tactical combat: role HP, cover/flank accuracy, low-box cover, and doorway peeking."""

from __future__ import annotations

from helpers import kinds, run, scenario

from cold_orbit.config import default_config
from cold_orbit.engine.actions import Move, Overwatch, Shoot, Stance, UseItem, unit_ap
from cold_orbit.engine.combat import hit_chance
from cold_orbit.engine.view import make_view


def test_default_crew_takes_three_hits_and_medical_foam_heals_bruised_crew():
    cfg = default_config()
    s, c = scenario(
        """
        #########
        #L..1...#
        #########
        """,
        cfg=cfg,
        rules={"accuracy": False},
    )
    assert s.entities["l"].hp == 3 and s.entities["l"].max_hp == 3
    # First hit: 3 -> 2 HP, still ok with full AP.
    s2, ev1 = run(s, c, guard={"g1": (Shoot((1, 1)), None, None)})
    assert s2.entities["l"].hp == 2 and s2.entities["l"].status == "ok"
    assert unit_ap(s2.entities["l"], c) == c.rules.ap
    assert "wounded" in kinds(ev1)
    # Medical foam can top up a bruised (2/3 HP) unit.
    healed, _ = run(s2, c, crew={"l": (UseItem(), None, None)})
    assert healed.entities["l"].hp == 3 and healed.entities["l"].status == "ok"
    # Second hit: 2 -> 1 HP, wounded (-1 AP).
    s3, _ = run(s2, c, guard={"g1": (Shoot((1, 1)), None, None)})
    assert s3.entities["l"].hp == 1 and s3.entities["l"].status == "wounded"
    assert unit_ap(s3.entities["l"], c) == c.rules.wounded_ap
    # Third hit: 1 -> 0 HP, killed.
    s4, ev3 = run(s3, c, guard={"g1": (Shoot((1, 1)), None, None)})
    assert s4.entities["l"].hp == 0 and s4.entities["l"].status == "dead"
    assert "killed" in kinds(ev3)


def test_default_patroller_drops_in_one_flanked_hit_but_cover_pins():
    cfg = default_config()
    s, c = scenario(
        """
        #########
        #G...1..#
        #########
        """,
        cfg=cfg,
        rules={"accuracy": False},
    )
    assert s.entities["g1"].hp == 1
    s2, ev = run(s, c, crew={"g": (Shoot((5, 1)), None, None)})
    assert s2.entities["g1"].status == "dead"
    assert "killed" in kinds(ev)

    # Behind cover, the same guard is pinned instead of killed.
    cov, c2 = scenario(
        """
        #########
        #G.._1..#
        #########
        """,
        cfg=cfg,
        rules={"accuracy": False},
    )
    cov2, ev2 = run(cov, c2, crew={"g": (Shoot((5, 1)), None, None)})
    assert cov2.entities["g1"].status == "ok" and cov2.entities["g1"].pinned
    assert "killed" not in kinds(ev2)


def test_cover_penalty_and_flank_bonus_shift_hit_chance():
    s_cov, cfg = scenario(
        """
        #########
        #G..._1.#
        #########
        """,
        rules={"accuracy": True},
    )
    _, ev_cov = run(s_cov, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    shot_cov = next(e for e in ev_cov if e.kind.value == "shot")
    expected_cov = round(hit_chance(cfg.rules, 5, covered=True), 4)
    assert shot_cov.data["chance"] == expected_cov

    s_flank, cfg2 = scenario(
        """
        #########
        #G....1.#
        #########
        """,
        rules={"accuracy": True},
    )
    _, ev_flank = run(s_flank, cfg2, crew={"g": (Shoot((6, 1)), None, None)})
    shot_flank = next(e for e in ev_flank if e.kind.value == "shot")
    expected_flank = round(hit_chance(cfg2.rules, 5, flanked=True), 4)
    assert shot_flank.data["chance"] == expected_flank
    assert shot_flank.data["chance"] > shot_cov.data["chance"] + 0.3


def test_role_aim_offset_makes_guards_less_accurate_than_crew():
    cfg = default_config()
    s, c = scenario(
        """
        ###########
        #G.....1..#
        ###########
        """,
        cfg=cfg,
        rules={"accuracy": True},
    )
    _, ev = run(
        s,
        c,
        crew={"g": (Shoot((7, 1)), None, None)},
        guard={"g1": (Shoot((1, 1)), None, None)},
    )
    shots = {e.actor: e.data["chance"] for e in ev if e.kind.value == "shot"}
    assert shots["g"] > shots["g1"]


def test_shoot_over_crate_and_hide_behind_crate_when_crouched():
    # Standing behind a crate: you can shoot over it at an enemy.
    s, cfg = scenario(
        """
        #########
        #Go...1.#
        #########
        """
    )
    s2, ev = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    assert s2.entities["g1"].status == "wounded"
    assert "screened" not in kinds(ev)

    # Crouched behind a crate: screened from frontal fire, hidden from enemy, and still shoots over it.
    s3, ev3 = run(
        s,
        cfg,
        crew={"g": (Stance("crouch"), Shoot((6, 1)), None)},
        guard={"g1": (Shoot((1, 1)), None, None)},
    )
    assert s3.entities["g"].status == "ok" and not s3.entities["g"].pinned
    assert "screened" in kinds(ev3)
    assert s3.entities["g1"].status == "wounded"
    assert "g" not in s3.knowledge["guard"].visible


def test_peek_shoot_and_overwatch_round_a_doorway():
    # G at (2, 1) is tucked behind wall (2, 2) beside the open door at (3, 2);
    # g1 at (2, 4) stands in the open room (not beside a wall), so direct LOS
    # between (2, 1) and (2, 4) is blocked by wall (2, 2).
    tucked = """
        #######
        #.G...#
        ###+###
        #.....#
        #.1...#
        #.....#
        #######
    """
    s, cfg = scenario(tucked)
    # G at (2, 1) peeks into (3, 1) above door (3, 2) and sees g1, while g1 cannot see G.
    assert "g1" in s.knowledge["crew"].visible
    assert "g" not in s.knowledge["guard"].visible
    assert (2, 4) in make_view(s, "crew", cfg).visible

    # G can lean out to shoot g1 through the doorway without leaving cover.
    s2, ev = run(s, cfg, crew={"g": (Shoot((2, 4)), None, None)})
    assert s2.entities["g1"].status == "wounded"
    assert s2.entities["g"].pos == (2, 1)
    shot = next(e for e in ev if e.kind.value == "shot")
    assert shot.data["lean"] == (3, 1)

    # G can also lean out to Overwatch a guard walking past the doorway in the open room.
    ow_layout = """
        #######
        #.G...#
        ###+###
        #.....#
        #..1..#
        #.....#
        #######
    """
    s3, cfg3 = scenario(ow_layout)
    s4, ev4 = run(
        s3,
        cfg3,
        crew={"g": (Overwatch((2, 4)), None, None)},
        guard={"g1": (Move(((2, 4),)), None, None)},
    )
    assert "overwatch_fired" in kinds(ev4)
    ow = next(e for e in ev4 if e.kind.value == "overwatch_fired")
    assert ow.data["lean"] == (3, 1)
    assert s4.entities["g1"].status == "wounded"
    assert s4.entities["g"].pos == (2, 1)


DOORWAY = """
    #######
    #.G...#
    ###+###
    #...1.#
    #.....#
    #######
"""


def test_y4_door_frame_is_heavy_cover():
    # G at (2, 1) sits behind frame wall (2, 2) beside the open door (3, 2).
    # g1 at (4, 3) shoots through the doorway on the 45° edge of the frame's cone.
    s, cfg = scenario(DOORWAY, rules={"accuracy": True})
    assert s.door_frame((2, 2)) and not s.door_frame((1, 0))
    _, ev = run(s, cfg, guard={"g1": (Shoot((2, 1)), None, None)})
    shot = next(e for e in ev if e.kind.value == "shot" and e.actor == "g1")
    assert shot.data["chance"] == round(hit_chance(cfg.rules, 2, covered=True, heavy=True), 4)

    # Switched off, the same wall is ordinary cover.
    s2, cfg2 = scenario(DOORWAY, rules={"accuracy": True, "doorway_cover": False})
    _, ev2 = run(s2, cfg2, guard={"g1": (Shoot((2, 1)), None, None)})
    shot2 = next(e for e in ev2 if e.kind.value == "shot" and e.actor == "g1")
    assert shot2.data["chance"] == round(hit_chance(cfg2.rules, 2, covered=True), 4)
    assert shot.data["chance"] < shot2.data["chance"]


def test_y4_shot_events_tag_doorways_for_the_doorway_metric():
    # The doorway metric reads only events: a shot at G, tucked beside the frame, is
    # tagged `at_doorway` and `heavy`; g1 stands beside the far frame (4, 2), so it is
    # `from_doorway` too. With the switch off both are still in doorways but heavy
    # cover no longer applies.
    from cold_orbit.analysis.metrics import doorway_shots

    s, cfg = scenario(DOORWAY, rules={"accuracy": True})
    assert s.in_doorway((2, 1)) and s.in_doorway((4, 3)) and not s.in_doorway((5, 4))
    _, ev = run(s, cfg, guard={"g1": (Shoot((2, 1)), None, None)})
    shot = next(e for e in ev if e.kind.value == "shot" and e.actor == "g1")
    assert shot.data["first"] == "g" and shot.data["heavy"] and shot.data["at_doorway"]
    assert shot.data["from_doorway"]
    m = doorway_shots(ev)
    assert m["shots"] == m["door_shots"] == m["door_at"] == m["door_from"] == m["heavy_shots"] == 1
    assert m["shot_hits"] == m["door_hits"] == m["heavy_hits"]

    s2, cfg2 = scenario(DOORWAY, rules={"accuracy": True, "doorway_cover": False})
    _, ev2 = run(s2, cfg2, guard={"g1": (Shoot((2, 1)), None, None)})
    m2 = doorway_shots(ev2)
    assert m2["door_at"] == 1 and m2["heavy_shots"] == 0


def test_s2_dodge_metric_counts_a_shot_at_a_square_its_target_walked_off():
    # g1 shoots G's square while G steps away in phase 2 (S2): the shot finds nobody
    # and the dodge metric counts it for the guard side. Overwatch on G's new square
    # (W2) fires instead, and the metric counts that separately.
    from cold_orbit.analysis.metrics import dodged_shots

    room = """
        #######
        #.....#
        #.G..1#
        #.....#
        #######
    """
    s, cfg = scenario(room)
    sides = {u: e.side for u, e in s.entities.items()}
    s2, ev = run(s, cfg, crew={"g": (Move(((2, 3),)), None, None)}, guard={"g1": (Shoot((2, 2)), None, None)})
    assert s2.entities["g"].pos == (2, 3) and s2.entities["g"].status != "wounded"
    m = dodged_shots(ev, sides)
    assert m["aimed_shots"] == m["dodges"] == m["dodges_guard"] == 1
    assert m["dodges_crew"] == m["ow_fired"] == 0

    _, ev2 = run(s, cfg, crew={"g": (Move(((2, 3),)), None, None)}, guard={"g1": (Overwatch((2, 3)), None, None)})
    m2 = dodged_shots(ev2, sides)
    assert m2["dodges"] == 0 and m2["ow_fired"] == 1

    # A guard standing still is not a dodge.
    _, ev3 = run(s, cfg, crew={"g": (Shoot((5, 2)), None, None)})
    assert dodged_shots(ev3, sides)["dodges"] == 0
