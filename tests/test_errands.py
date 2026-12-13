"""Errands (issue #151): multi-turn jobs that let the planner bot use charges and consoles."""

from helpers import run, scenario

from cold_orbit.ai.errands import Errand, apply_errands, errand_done, errand_slots, unit_errands
from cold_orbit.ai.policy import make_policy
from cold_orbit.engine.actions import Interact, Move, PlantCharge, validate_plan
from cold_orbit.engine.view import make_view

# The drill room is a long walk round the bottom of the dividing wall; the wall at x = 6
# beside the engineer is a shortcut.
SHORTCUT = """
#################
#.....#........C#
#E....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#.....#.........#
#...............#
#################
"""


def _walk(s, cfg, er, turns=4):
    """Follow the errand for up to `turns` turns; return the state and every action taken."""
    taken = []
    for _ in range(turns):
        slots = errand_slots(make_view(s, "crew", cfg), "e", er)
        if slots is None:
            break
        assert not validate_plan(s, "crew", {"e": slots}, cfg)
        taken += [a for a in slots if a is not None]
        s, _ = run(s, cfg, crew={"e": slots})
    return s, taken


def test_charge_errand_walks_to_the_shortcut_wall_and_plants():
    s, cfg = scenario(SHORTCUT)
    view = make_view(s, "crew", cfg)
    ers = unit_errands(view, "e", 3)
    walls = [er.wall for er in ers if er.wall is not None]
    assert (6, 1) in walls  # the drill-room walls off the corridor are shortcuts too
    er = Errand(wall=(6, 1))
    s2, taken = _walk(s, cfg, er)
    assert isinstance(taken[0], Move)
    assert PlantCharge(er.wall) in taken
    assert errand_done(s2, er)
    # A finished errand offers nothing more.
    assert errand_slots(make_view(s2, "crew", cfg), "e", er) is None


def test_switch_errand_walks_to_the_gravity_console_and_flips_it():
    s, cfg = scenario(SHORTCUT.replace("C#\n", "V#\n").replace("#.............#", "#............C#"), rules={"remote_control": False})
    er = Errand("gravity", "off")
    assert er in unit_errands(make_view(s, "crew", cfg), "e", 5)
    s2, taken = _walk(s, cfg, er, turns=6)
    assert Interact("gravity", "off") in taken
    assert not s2.gravity and errand_done(s2, er)


def test_only_the_engineer_gets_switch_errands():
    s, cfg = scenario(SHORTCUT.replace("#E....", "#EG...").replace("C#\n", "V#\n").replace("#.............#", "#............C#"))
    view = make_view(s, "crew", cfg)
    assert unit_errands(view, "g", 5) == []
    plan = apply_errands(view, {}, {"g": Errand("gravity", "off")})
    assert plan == {}


def test_planner_blows_the_shortcut():
    s, cfg = scenario(SHORTCUT)
    bot = make_policy("planner", "crew", 3, cfg)
    planted = False
    for _ in range(4):
        plan = bot.plan(make_view(s, "crew", cfg))
        assert not validate_plan(s, "crew", plan, cfg)
        planted |= any(isinstance(a, PlantCharge) for a in plan.get("e", ()))
        s, _ = run(s, cfg, crew=plan)
        if planted:
            break
    assert planted
