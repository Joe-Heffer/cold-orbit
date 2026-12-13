"""Side jobs inside missions: salvage caches (O3), the transmitter job (O4), what they
pay in a campaign (O5, J7), and the opening map of the story arc."""

from __future__ import annotations

from pathlib import Path

import pytest
from helpers import kinds, run, scenario

from cold_orbit.ai.evaluate import PROFILES, W, score, side_value, wants_side_jobs
from cold_orbit.ai.options import unit_options
from cold_orbit.ai.paths import goal_squares, side_squares
from cold_orbit.campaign.actions import Debrief, Launch, Take
from cold_orbit.campaign.apply import apply, new_campaign
from cold_orbit.campaign.config import load_campaign
from cold_orbit.campaign.missions import withdraw
from cold_orbit.config import default_config
from cold_orbit.engine.actions import Interact, validate_plan
from cold_orbit.engine.maploader import load_map
from cold_orbit.engine.mission import debrief, new_game
from cold_orbit.engine.view import make_view

MAPS = Path(__file__).resolve().parents[1] / "maps"
CAMPAIGN_MAPS = ("hollow-vault", "cold-storage", "relay", "derelict", "repossession")

ROOM = """
##########
#.E$....T#
#..S.....#
#........#
#.......1#
##########
"""


def with_job(state, cfg, who="s"):
    """Rebuild the scenario's mission with the transmitter job offered to `who`."""
    cfg = cfg.model_copy(update={"transmitter_job": who})
    s, ev = new_game(state.map, cfg, state.seed)
    return s, cfg, ev


def test_o3_taking_a_cache_is_loud_and_marks_the_carrier():
    s, cfg = scenario(ROOM)
    s2, ev = run(s, cfg, crew={"e": (Interact("cache1", "take"), None, None)})
    assert s2.loot == {"cache1": "e"}
    assert "loot_taken" in kinds(ev)
    taken = next(e for e in ev if e.kind.value == "loot_taken")
    assert any(e.kind.value == "noise" and taken.id in e.caused_by for e in ev)
    assert s.loot == {}, "resolve_turn must not mutate its input"


def test_o3_a_cache_is_taken_once_and_only_from_next_to_it():
    s, cfg = scenario(ROOM)
    far = validate_plan(make_view(s, "crew", cfg).state, "crew", {"s": (Interact("cache1", "take"), None, None)}, cfg)
    assert far == [], "S is diagonal to the cache, which counts as next to it"
    s2, _ = run(s, cfg, crew={"e": (Interact("cache1", "take"), None, None)})
    again = validate_plan(make_view(s2, "crew", cfg).state, "crew", {"s": (Interact("cache1", "take"), None, None)}, cfg)
    assert any("empty" in e for e in again)
    s3, cfg3 = scenario(ROOM.replace("E$", ".$").replace("#........#\n#.......1#", "#E.......#\n#.......1#"))
    errs = validate_plan(make_view(s3, "crew", cfg3).state, "crew", {"e": (Interact("cache1", "take"), None, None)}, cfg3)
    assert any("next to the cache" in e for e in errs)


def test_o3_guards_cannot_take_salvage():
    s, cfg = scenario("""
##########
#..$1...T#
#..S.....#
#E.......#
##########
""")
    errs = validate_plan(make_view(s, "guard", cfg).state, "guard", {"g1": (Interact("cache1", "take"), None, None)}, cfg)
    assert any("only the crew" in e for e in errs)


def test_o4_only_the_job_holder_plants_the_transmitter():
    base, cfg0 = scenario("""
##########
#.E.....T#
#......S.#
#........#
#.......1#
##########
""")
    s, cfg, ev = with_job(base, cfg0, "s")
    assert [e.kind.value for e in ev] == ["job_offered"] and ev[0].actor == "s"
    assert s.transmitter_job == "s"
    view = make_view(s, "crew", cfg).state
    assert validate_plan(view, "crew", {"s": (Interact("transmitter", "plant"), None, None)}, cfg) == []
    s2, ev2 = run(s, cfg, crew={"s": (Interact("transmitter", "plant"), None, None)})
    assert s2.transmitter == "s" and "transmitter_planted" in kinds(ev2)
    # Nobody else may plant it, and it is planted only once.
    s3, cfg3, _ = with_job(base, cfg0, "e")
    s3.entities["s"].pos, s3.entities["e"].pos = s3.entities["e"].pos, (7, 2)
    errs = validate_plan(make_view(s3, "crew", cfg3).state, "crew", {"s": (Interact("transmitter", "plant"), None, None)}, cfg3)
    assert any("only the crew member who took the transmitter job" in e for e in errs)


def test_o4_no_job_without_a_transmitter_point_or_its_crew_member():
    base, cfg = scenario(ROOM.replace("T", "."))
    s, _, ev = with_job(base, cfg, "s")
    assert ev == [] and s.transmitter_job is None
    base, cfg = scenario(ROOM)
    s, _, ev = with_job(base, cfg, "l")  # no leader on this mission
    assert ev == [] and s.transmitter_job is None


def test_o5_side_jobs_count_only_if_the_one_responsible_gets_out():
    s, cfg = scenario(ROOM)
    s, _ = run(s, cfg, crew={"e": (Interact("cache1", "take"), None, None)})
    assert debrief(s).side_jobs() == (1, False)
    s.entities["e"].status = "dead"
    assert debrief(s).side_jobs() == (0, False)
    s.entities["e"].status = "wounded"
    assert debrief(s).to_dict()["loot"] == {"cache1": "e"}


def test_o5_withdrawing_keeps_the_salvage_of_crew_in_the_dock():
    state, _ = new_game(load_map(MAPS / "repossession.toml"), default_config(), 0)
    state.loot = {"cache1": "eng"}
    state.transmitter = "sco"
    state.entities["sco"].pos = (10, 6)  # left behind in the corridor
    res = withdraw(state)
    assert res.side_jobs() == (1, False)


@pytest.fixture(scope="module")
def cc():
    return load_campaign()


def _launch(cc):
    s, _ = new_campaign(cc, 0)
    s, _ = apply(s, Take("arc-0"), cc)
    s.station = "gateway"
    s, _ = apply(s, Launch("arc-0"), cc)
    return s


def test_j7_side_jobs_pay_win_or_lose(cc):
    s = _launch(cc)
    crew = [c.to_dict() for c in s.mission.crew]
    res = {"outcome": "guard_win", "reason": "withdrew", "crew": crew, "loot": {"cache1": "eng"}, "transmitter": "sco"}
    s2, evs = apply(s, Debrief(res), cc)
    assert s2.credits == s.credits + cc.rules.cache_pay + cc.rules.transmitter_pay
    assert [e.kind.value for e in evs].count("side_job_paid") == 2
    assert s2.arc_stage == 0, "a lost mission does not move the story on"


def test_j7_nothing_for_salvage_whose_carrier_died(cc):
    s = _launch(cc)
    crew = [c.to_dict() for c in s.mission.crew]
    for c in crew:
        if c["id"] == "eng":
            c["status"] = "dead"
    res = {"outcome": "crew_win", "reason": "won", "crew": crew, "loot": {"cache1": "eng"}}
    s2, evs = apply(s, Debrief(res), cc)
    assert s2.credits == s.credits + cc.arc[0].pay
    assert "side_job_paid" not in [e.kind.value for e in evs]


def test_campaign_maps_offer_side_jobs_and_the_story_opens_on_hollow_vault(cc):
    assert cc.arc[0].map == "hollow-vault"
    cfg = default_config()
    for name in CAMPAIGN_MAPS:
        m = load_map(MAPS / f"{name}.toml")
        assert any(c.kind == "cache" for c in m.consoles.values()), name
        assert "transmitter" in m.consoles, name
        s, ev = new_game(m, cfg, 0)
        assert s.transmitter_job == cfg.transmitter_job and "job_offered" in [e.kind.value for e in ev]
        for uid in ("eng", "sco"):
            assert side_squares(s, uid), f"{name}: {uid} has no side job in reach"


def test_hollow_vault_is_small_and_has_a_pipe_in_sight_of_the_spawn():
    from cold_orbit.engine.vision import can_see

    cfg = default_config()
    m = load_map(MAPS / "hollow-vault.toml")
    assert len(m.guard_spawns) == 3
    s, _ = new_game(m, cfg, 0)
    pipe = next(iter(m.pipes.values()))
    assert any(can_see(s, p, pipe, cfg.rules) for p in m.crew_spawns)


def test_bots_value_side_jobs_and_the_looter_goes_for_them():
    s, cfg = scenario(ROOM)
    view = make_view(s, "crew", cfg)
    rng = __import__("random").Random
    assert Interact("cache1", "take") in unit_options(view, "e", s.entities["e"].pos, rng(0), side_jobs=True)
    assert Interact("cache1", "take") not in unit_options(view, "e", s.entities["e"].pos, rng(0))
    assert not wants_side_jobs(W) and wants_side_jobs(PROFILES["looter"])
    s2, ev = run(s, cfg, crew={"e": (Interact("cache1", "take"), None, None)})
    looter = PROFILES["looter"]
    assert W["loot"] == W["transmitter"] == W["side_distance"] == 0, "the default crew ignores side jobs"
    assert side_value(s2) == side_value(s) == 0
    assert side_value(s2, looter) - side_value(s, looter) == looter["loot"]
    assert score(s, s2, cfg.rules, looter, ev) > score(s, run(s, cfg)[0], cfg.rules, looter)
    s2.entities["e"].status = "dead"
    assert side_value(s2, looter) == 0, "salvage is worth nothing once its carrier is dead"
    far, _ = scenario(ROOM.replace("E$", ".$").replace("..S", "...").replace("#........#\n#.......1#", "#E..S....#\n#.......1#"))
    assert looter["side_distance"] < 0 and side_value(far, looter) < side_value(s, looter) == 0


def test_after_the_objective_the_goal_is_a_step_inside_the_dock():
    m = load_map(MAPS / "hollow-vault.toml")
    s, _ = new_game(m, default_config(), 0)
    s.objective_done = True
    goal = goal_squares(s)
    dock = m.rooms[m.extraction_room]
    assert goal and set(goal) <= dock
    for p in goal:
        for w in m.doors.values():
            assert max(abs(p[0] - w[0]), abs(p[1] - w[1])) >= 2


def test_browser_session_shows_side_jobs_and_offers_them_from_next_to_them():
    from cold_orbit import web_api

    root = Path(__file__).resolve().parents[1]
    sess = web_api.Session((MAPS / "hollow-vault.toml").read_text(), (root / "config" / "default.toml").read_text(), 0)
    env = sess.view_dict()["env"]
    assert env["caches"] == [{"id": "cache1", "pos": [15, 2], "taken_by": None}]
    assert env["transmitter"] == {"pos": [12, 10], "job": "sco", "planted_by": None}
    assert {"feature": "cache1", "value": "take"} in sess.options("eng", [14, 3])["interacts"]
    assert {"feature": "transmitter", "value": "plant"} in sess.options("sco", [11, 9])["interacts"]
    assert {"feature": "transmitter", "value": "plant"} not in sess.options("eng", [11, 9])["interacts"]


TWO_ROOMS = """
#######
#..#S.#
#..+..#
#######
"""


def test_o2_running_out_of_time_says_what_was_left_undone():
    s, cfg = scenario(TWO_ROOMS, rules={"max_turns": 1, "extraction": True})  # a set limit still applies
    s2, _ = run(s, cfg)
    assert s2.outcome == "guard_win"
    assert "out of time" in s2.outcome_reason and "never started" in s2.outcome_reason
    done = s.clone()
    done.objective_done = True
    s3, _ = run(done, cfg)
    assert "out of time" in s3.outcome_reason and "dock" in s3.outcome_reason


def test_o4_use_next_to_the_transmitter_explains_who_can_plant_it():
    from cold_orbit import web_api
    from cold_orbit.config import DEFAULT_CONFIG_PATH

    sess = web_api.Session((MAPS / "hollow-vault.toml").read_text(), DEFAULT_CONFIG_PATH.read_text(), 0)
    tx = sess.state.map.consoles["transmitter"].pos
    beside = [tx[0] - 1, tx[1]]
    lead = sess.options("lea", beside)
    assert not any(i["feature"] == "transmitter" for i in lead["interacts"])
    assert any(b["feature"] == "transmitter" and "only the crew member" in b["reason"] for b in lead["blocked"])
    scout = sess.options("sco", beside)
    assert {"feature": "transmitter", "value": "plant"} in scout["interacts"]
    assert not scout["blocked"]


STORE = """
###########
#E$...#...#
#.....+1..#
#.....#...#
###########
"""


def test_i9_a_guard_that_sees_an_emptied_cache_grows_suspicious():
    s, cfg = scenario(STORE)
    s.doors["D1"] = False  # the closed door keeps out both the sight and the noise of the take
    s2, ev = run(s, cfg, crew={"e": (Interact("cache1", "take"), None, None)})
    taken = next(e for e in ev if e.kind.value == "loot_taken")
    assert "heard" not in kinds(ev) and "cache_noticed" not in kinds(ev)
    assert not s2.knowledge["guard"].markers
    # The guard opens the door and sees the empty cache.
    s3, ev = run(s2, cfg, guard={"g1": (Interact("D1", "open"), None, None)})
    noticed = [e for e in ev if e.kind.value == "cache_noticed"]
    assert len(noticed) == 1
    n = noticed[0]
    assert (n.actor, n.target, n.pos, n.data["side"]) == ("g1", "cache1", (2, 1), "guard")
    assert n.caused_by == (taken.id,)
    k = s3.knowledge["guard"]
    assert [m.noise for m in k.markers] == ["cache_empty"] and k.markers[0].contains((2, 1))
    assert not s3.knowledge["crew"].suspicions, "a side never notices a cache it emptied itself"
    # Noticed once; the marker is in cache_alert_turns (2) plannings, then gone.
    s4, ev = run(s3, cfg)
    assert "cache_noticed" not in kinds(ev)
    assert [m.noise for m in s4.knowledge["guard"].markers] == ["cache_empty"]
    s5, _ = run(s4, cfg)
    assert not s5.knowledge["guard"].markers
    assert "cache1" not in s2.knowledge["guard"].suspicions, "resolve_turn must not mutate its input"


def test_i9_switched_off_or_unseen_nothing_is_noticed():
    s, cfg = scenario(STORE, rules={"cache_alert": False})
    s.doors["D1"] = False
    s2, _ = run(s, cfg, crew={"e": (Interact("cache1", "take"), None, None)})
    _, ev = run(s2, cfg, guard={"g1": (Interact("D1", "open"), None, None)})
    assert "cache_noticed" not in kinds(ev)
    s, cfg = scenario(STORE)
    s.doors["D1"] = False
    s2, _ = run(s, cfg, crew={"e": (Interact("cache1", "take"), None, None)})
    s3, ev = run(s2, cfg)
    assert "cache_noticed" not in kinds(ev) and not s3.knowledge["guard"].suspicions


def test_i9_the_guard_policy_reads_the_suspicion_as_a_clue():
    from cold_orbit.ai.guards import _clue

    s, cfg = scenario(STORE)
    s.doors["D1"] = False
    s2, _ = run(s, cfg, crew={"e": (Interact("cache1", "take"), None, None)})
    s3, _ = run(s2, cfg, guard={"g1": (Interact("D1", "open"), None, None)})
    clue = _clue(make_view(s3, "guard", cfg), s3.entities["g1"].pos)
    assert clue is not None and s3.knowledge["guard"].markers[0].contains(clue)
