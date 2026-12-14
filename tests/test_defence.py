"""O8: defence missions. The enemy boards the crew's own ship; the crew hold the helm."""

from __future__ import annotations

from pathlib import Path

from helpers import kinds, run, scenario

from cold_orbit.ai.guards import GuardAI
from cold_orbit.engine.actions import Interact, Move, interact_requirement
from cold_orbit.engine.events import EK
from cold_orbit.engine.maploader import load_map
from cold_orbit.engine.mission import check_turn_end, new_game
from cold_orbit.engine.state import GUARD
from cold_orbit.engine.view import make_view

MAPS = Path(__file__).resolve().parents[1] / "maps"

# Crew on the left, helm (C) in the middle, one boarder on the right.
HELM_ROOM = """
##########
#E..C..1.#
##########
"""


def defend(layout: str = HELM_ROOM, **kw):
    s, cfg = scenario(layout, **kw)
    s.defend = True
    s.turn_limit = cfg.rules.defend_turns
    return s, cfg


def test_a_boarder_at_the_helm_takes_it_and_wins():
    s, cfg = defend()
    s.entities["g1"].pos = (5, 1)
    s2, ev = run(s, cfg, guard={"g1": (Interact("drill", "start"), None, None)})
    taken = [e for e in ev if e.kind == EK.HELM_TAKEN]
    assert taken and taken[0].actor == "g1" and taken[0].pos == (4, 1)
    assert s2.helm_taken and not s2.objective_done
    assert (s2.outcome, s2.outcome_reason) == ("guard_win", "the boarders took the helm")
    assert not s.helm_taken, "resolve_turn does not mutate its input"


def test_the_crew_cannot_work_their_own_helm():
    s, cfg = defend()
    e = s.entities["e"]
    assert interact_requirement(s, e, "drill", "start", (3, 1), cfg) == "the crew hold the helm: keep the boarders off it"
    s2, ev = run(s, cfg, crew={"e": (Move(((2, 1), (3, 1))), Interact("drill", "start"), None)})
    assert "interact_failed" in kinds(ev)
    assert not s2.objective_done and s2.outcome is None


def test_offence_still_keeps_guards_off_the_drill():
    s, cfg = scenario(HELM_ROOM)
    assert interact_requirement(s, s.entities["g1"], "drill", "start", (5, 1), cfg) == "only the crew can start the drill"


def test_downing_every_boarder_wins():
    s, cfg = defend()
    s.entities["g1"].status = "dead"
    assert check_turn_end(s, cfg) == ("crew_win", "boarders repelled")


def test_holding_out_to_the_turn_limit_wins():
    s, cfg = defend()
    s.turn = s.turn_limit
    assert check_turn_end(s, cfg) == ("crew_win", "held the helm until the boarders gave up")
    s.turn = s.turn_limit - 1
    assert check_turn_end(s, cfg) is None


def test_losing_the_crew_loses_even_on_the_last_turn():
    s, cfg = defend()
    s.entities["e"].status = "dead"
    s.turn = s.turn_limit
    assert check_turn_end(s, cfg) == ("guard_win", "crew eliminated")


def test_helm_taken_beats_the_clock():
    s, cfg = defend()
    s.helm_taken = True
    s.turn = s.turn_limit
    assert check_turn_end(s, cfg) == ("guard_win", "the boarders took the helm")


def _guard_plan(s, cfg):
    return GuardAI(0, cfg).plan(make_view(s, GUARD, cfg))


def test_a_boarder_beside_the_helm_takes_it():
    s, cfg = defend()
    s.entities["g1"].pos = (5, 1)
    assert _guard_plan(s, cfg)["g1"][0] == Interact("drill", "start")


def test_an_idle_boarder_runs_for_the_helm():
    layout = """
        ##############
        #E..C#......1#
        #....+.......#
        ##############
    """
    s, cfg = defend(layout)
    plan = _guard_plan(s, cfg)["g1"]
    assert isinstance(plan[0], Move)
    assert plan[0].path[-1][0] < s.entities["g1"].pos[0], "heads west, towards the helm"


def test_a_boarder_opens_a_sealed_door_on_the_way():
    layout = """
        ##########
        #E..C#1..#
        #....+...#
        ##########
    """
    s, cfg = defend(layout)
    s.doors["D1"] = False
    s.entities["g1"].pos = (6, 2)
    plan = _guard_plan(s, cfg)["g1"]
    assert plan[0] == Interact("D1", "open")
    assert isinstance(plan[1], Move) and plan[1].path[0] == (5, 2)


def test_kittiwake_defence_game_starts_with_a_clock():
    smap = load_map(MAPS / "kittiwake.toml")
    from cold_orbit.config import load_config

    cfg = load_config(Path(__file__).resolve().parents[1] / "config" / "default.toml")
    s, _ = new_game(smap, cfg, seed=3, env={"defend": True})
    assert s.defend and s.turn_limit == cfg.rules.defend_turns
    assert s.clone().defend
    s2, _ = new_game(smap, cfg, seed=3, env={"defend": True, "turn_limit": 5})
    assert s2.turn_limit == 5


def test_kittiwake_boarders_reach_the_helm_against_an_idle_crew():
    """Boarders who meet no resistance take the helm well inside the clock."""
    smap = load_map(MAPS / "kittiwake.toml")
    from cold_orbit.config import load_config
    from cold_orbit.engine.resolve import resolve_turn

    cfg = load_config(Path(__file__).resolve().parents[1] / "config" / "default.toml")
    s, _ = new_game(smap, cfg, seed=1, env={"defend": True})
    # Move the crew out of the way into the galley's far corner, unseen and harmless.
    for e in s.units("crew"):
        e.status = "dead"
    e = s.entities[sorted(x.id for x in s.units("crew", alive=False))[0]]
    e.status, e.pos = "ok", (6, 7)
    ai = GuardAI(0, cfg)
    for _ in range(cfg.rules.defend_turns):
        s, _ev = resolve_turn(s, {"crew": {}, "guard": ai.plan(make_view(s, GUARD, cfg))}, cfg)
        if s.outcome:
            break
    assert (s.outcome, s.outcome_reason) == ("guard_win", "the boarders took the helm")
