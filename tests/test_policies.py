"""Every player plays legally from a SideView, and guards hold fire on allies."""

from helpers import scenario

from cold_orbit.ai.guards import GuardAI
from cold_orbit.ai.policy import make_policy
from cold_orbit.config import default_config
from cold_orbit.engine.actions import Shoot, validate_plan
from cold_orbit.engine.maploader import load_map
from cold_orbit.engine.mission import new_game
from cold_orbit.engine.view import make_view

PLAYERS = [
    "random",
    "advance",
    "novice",
    "greedy",
    "greedy:cautious",
    "greedy:aggressive",
    "greedy:saboteur",
    "greedy:rusher",
    "lookahead",
    "planner",
    "hunter:window_broken",
]


def test_every_crew_player_makes_a_legal_plan_from_its_view():
    cfg = default_config()
    state, _ = new_game(load_map("maps/repossession.toml"), cfg)
    view = make_view(state, "crew", cfg)
    hidden = {g.id for g in state.units("guard")} - set(view.state.entities)
    assert hidden, "some guards should start out of sight"
    for name in PLAYERS:
        plan = make_policy(name, "crew", 1, cfg).plan(view)
        assert not validate_plan(view.state, "crew", plan, cfg), name
        # The view the player saw is unchanged: no hidden guard was added to it.
        assert not hidden & set(view.state.entities)


def test_guard_players_and_bad_names():
    cfg = default_config()
    assert make_policy("ai:alert", "guard", 0, cfg).name == "ai:alert"
    for bad in ("greedy:reckless", "hunter", "teleport"):
        try:
            make_policy(bad, "crew", 0, cfg)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_guard_does_not_shoot_through_an_ally():
    s, cfg = scenario("""
        #########
        #1.2..E.#
        #########
    """)
    plan = GuardAI(0, cfg).plan(make_view(s, "guard", cfg))
    for a in plan["g1"]:
        assert not isinstance(a, Shoot)
    assert any(isinstance(a, Shoot) for a in plan["g2"])
