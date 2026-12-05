"""Breach charges (rules X1 to X7): the engineer blows holes in walls."""

from helpers import run, scenario

from cold_orbit.engine.actions import Move, PlantCharge, Shove, Stance, Throw, validate_plan
from cold_orbit.engine.view import make_view

TWO_ROOMS = """
#########
#...#...#
#..E#1..#
#...#...#
#########
"""


def _ev(ev, kind):
    return [e for e in ev if e.kind.value == kind]


def test_x3_charge_blows_next_beat_and_opens_the_wall():
    s, cfg = scenario(TWO_ROOMS)
    assert s.entities["e"].charges == 1
    plan = {"e": (PlantCharge((4, 2)), Move(((2, 2), (1, 2))), None)}
    s2, ev = run(s, cfg, crew=plan)
    planted = _ev(ev, "charge_planted")
    breached = _ev(ev, "wall_breached")
    assert planted and planted[0].beat == 1
    assert breached and breached[0].beat == 2 and breached[0].data["hull"] is False
    assert planted[0].id in breached[0].caused_by
    assert s2.entities["e"].charges == 0
    assert (4, 2) in s2.holes and s2.char((4, 2)) == "."
    # X4: the blast wounds the guard beside the wall; the engineer stepped away.
    assert s2.entities["g1"].status == "wounded"
    assert s2.entities["e"].status == "ok"
    # X5: the hole joins the rooms for movement and air.
    assert s2.can_step((3, 2), (4, 2))
    zones = [z for z, _ in s2.air_zones()]
    assert any((1, 1) in z and (7, 3) in z for z in zones)


def test_x5_walk_through_the_hole():
    s, cfg = scenario(TWO_ROOMS.replace("1", "."))
    s2, _ = run(s, cfg, crew={"e": (PlantCharge((4, 2)), Move(((2, 2), (1, 2))), None)})
    s3, ev = run(s2, cfg, crew={"e": (Move(((2, 2), (3, 2), (4, 2))), Move(((5, 2),)), None)})
    assert s3.entities["e"].pos == (5, 2)


def test_x4_blast_hits_both_sides_and_pins_prone():
    s, cfg = scenario(TWO_ROOMS)
    s2, ev = run(s, cfg, crew={"e": (PlantCharge((4, 2)), None, None)}, guard={"g1": (Stance("prone"), None, None)})
    assert s2.entities["e"].status == "wounded"  # stayed beside its own charge
    assert s2.entities["g1"].status == "ok" and s2.entities["g1"].pinned  # B7


def test_x3_beat_three_charge_carries_into_next_turn():
    s, cfg = scenario(TWO_ROOMS)
    s2, ev = run(s, cfg, crew={"e": (None, None, PlantCharge((4, 2)))})
    assert not _ev(ev, "wall_breached")
    assert (4, 2) not in s2.holes
    assert any(e.kind == "charge" and e.present for e in s2.entities.values())
    s3, ev = run(s2, cfg)
    assert _ev(ev, "wall_breached")[0].beat == 1
    assert (4, 2) in s3.holes


def test_x6_hull_hole_vents_and_ejects():
    s, cfg = scenario(
        """
        #####
        #.1.#
        #...#
        #.E.#
        #####
        """,
        rules={"vent_pull": 3, "vent_reach": 10, "vent_rate": 0.1},
    )
    s2, ev = run(s, cfg, crew={"e": (PlantCharge((2, 4)), None, None)})
    breached = _ev(ev, "wall_breached")[0]
    assert breached.data["hull"] is True
    assert s2.is_breach((2, 4)) and s2.char((2, 4)) == "#"
    assert any("hole:2,4" in b for _, b in s2.air_zones())
    ejected = _ev(ev, "ejected")
    assert ejected, "venting through the hull hole should eject something"
    assert breached.id in ejected[0].caused_by


def test_x1_validation():
    s, cfg = scenario(
        """
        #########
        #...+...#
        #..EW#G.#
        #...#...#
        #########
        """
    )
    v = make_view(s, "crew", cfg).state

    def errs(plan):
        return validate_plan(v, "crew", plan, cfg)

    assert errs({"e": (PlantCharge((4, 2)), None, None)})  # window
    assert errs({"e": (PlantCharge((4, 1)), None, None)})  # door
    assert errs({"e": (PlantCharge((4, 3)), None, None)})  # diagonal
    assert errs({"e": (PlantCharge((0, 2)), None, None)})  # too far
    assert errs({"g": (PlantCharge((5, 2)), None, None)})  # gunner lacks the ability
    s.entities["e"].pos = (3, 3)
    v = make_view(s, "crew", cfg).state
    assert errs({"e": (PlantCharge((3, 4)), None, None)}) == []
    assert errs({"e": (PlantCharge((3, 4)), PlantCharge((4, 3)), None)})  # only one charge


def test_x1_floor_is_not_a_wall():
    s, cfg = scenario(TWO_ROOMS)
    v = make_view(s, "crew", cfg).state
    assert validate_plan(v, "crew", {"e": (PlantCharge((2, 2)), None, None)}, cfg)


def test_x1_cannot_charge_a_hole_or_a_charged_wall():
    s, cfg = scenario(TWO_ROOMS)
    s2, _ = run(s, cfg, crew={"e": (None, None, PlantCharge((4, 2)))})
    s2.entities["e"].charges = 1
    v = make_view(s2, "crew", cfg).state
    assert validate_plan(v, "crew", {"e": (PlantCharge((4, 2)), None, None)}, cfg)
    s3, _ = run(s2, cfg)
    v = make_view(s3, "crew", cfg).state
    assert validate_plan(v, "crew", {"e": (PlantCharge((4, 2)), None, None)}, cfg)


def test_x2_charge_cannot_be_shoved():
    s, cfg = scenario(TWO_ROOMS.replace("..E#", ".GE#"))
    s2, ev = run(s, cfg, crew={"e": (PlantCharge((4, 2)), None, None), "g": (None, Move(((2, 3), (3, 3))), Shove((1, -1)))})
    charge = next(e for e in s2.entities.values() if e.kind == "charge")
    assert charge.pos == (4, 2)


def test_x4_grenade_sets_charge_off_early():
    s, cfg = scenario(TWO_ROOMS.replace("#...#...#\n#..E", "#.G.#...#\n#..E"))
    s.entities["g"].grenades = 1
    s2, ev = run(s, cfg, crew={"e": (PlantCharge((4, 2)), None, None), "g": (Throw((3, 1)), None, None)})
    breached = _ev(ev, "wall_breached")
    assert breached and breached[0].beat == 1
    det = _ev(ev, "detonated")[0]
    assert det.id in breached[0].caused_by


def test_charge_turn_is_pure():
    s, cfg = scenario(TWO_ROOMS)
    run(s, cfg, crew={"e": (PlantCharge((4, 2)), None, None)})
    assert s.holes == set()
    assert s.entities["e"].charges == 1
