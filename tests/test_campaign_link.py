"""Missions started from a campaign roster (rules C1 to C4)."""

from __future__ import annotations

import json

from cold_orbit import replay
from cold_orbit.ai.policy import make_policy
from cold_orbit.config import default_config
from cold_orbit.engine.actions import unit_ap
from cold_orbit.engine.maploader import load_map
from cold_orbit.engine.mission import debrief, default_crew, new_game
from cold_orbit.engine.state import CREW, GUARD, CrewStart
from cold_orbit.game import play_game

MAP = "maps/repossession.toml"


def test_no_roster_matches_config_crew():
    cfg = default_config()
    smap = load_map(MAP)
    a, _ = new_game(smap, cfg, 3)
    b, _ = new_game(smap, cfg, 3, default_crew(cfg))
    assert {k: e.to_dict() for k, e in a.entities.items()} == {k: e.to_dict() for k, e in b.entities.items()}


def test_roster_sets_status_kit_and_leaves_out_the_dead():
    cfg = default_config()
    crew = [
        CrewStart("eng", "engineer", None, "wounded", charges=0),
        CrewStart("gun", "gunner", "tether", "ok", grenades=3, slow_grenades=0),
        CrewStart("sco", "scout", "smoke", "dead"),
        CrewStart("lea", "leader", "medical_foam"),
    ]
    state, _ = new_game(load_map(MAP), cfg, 0, crew)
    ids = {u.id for u in state.units(CREW)}
    assert ids == {"eng", "gun", "lea"}
    eng, gun = state.entities["eng"], state.entities["gun"]
    assert eng.status == "wounded" and eng.item is None and eng.charges == 0
    assert unit_ap(eng, cfg) == cfg.rules.wounded_ap
    assert gun.grenades == 3 and gun.slow_grenades == 0
    assert state.entities["lea"].decoys == cfg.roles["leader"].decoys


def test_debrief_reports_crew_and_replay_reruns_with_roster():
    cfg = default_config()
    smap = load_map(MAP)
    crew = [CrewStart(m.id, m.role, m.item, "wounded" if m.role == "scout" else "ok") for m in cfg.crew]
    state, rec = play_game(
        smap, cfg, make_policy("advance", CREW, 1, cfg), make_policy("ai", GUARD, 2, cfg), 5, measure=False, crew_start=crew
    )
    res = debrief(state)
    assert res.outcome in ("crew_win", "guard_win")
    assert {c.id for c in res.crew} == {"eng", "gun", "sco", "lea"}
    assert all(c.status in ("ok", "wounded", "dead") for c in res.crew)
    json.dumps(res.to_dict())
    data = json.loads(json.dumps(replay.record_to_dict(rec)))
    assert data["crew_start"][2]["status"] == "wounded"
    ok, msg = replay.verify(data)
    assert ok, msg


def test_crew_names_carry_into_replays_and_change_nothing():
    """C1: a roster's names ride along in the replay for presentation; no rule reads them."""
    from cold_orbit.ui.replay_viewer import crew_line

    cfg = default_config()
    smap = load_map(MAP)
    plain = [CrewStart(m.id, m.role, m.item) for m in cfg.crew]
    named = [CrewStart(m.id, m.role, m.item, name=f"Ada {m.role.title()}") for m in cfg.crew]
    runs = []
    for crew in (plain, named):
        _state, rec = play_game(
            smap, cfg, make_policy("advance", CREW, 1, cfg), make_policy("ai", GUARD, 2, cfg), 5, measure=False, crew_start=crew
        )
        runs.append(json.loads(json.dumps(replay.record_to_dict(rec))))
    a, b = runs
    assert [t["events"] for t in a["turns"]] == [t["events"] for t in b["turns"]]
    assert [c["name"] for c in b["crew_start"]] == [c.name for c in named]
    ok, msg = replay.verify(b)
    assert ok, msg
    assert "Ada Engineer (engineer, eng)" in crew_line(b) and crew_line(a) == ""
    old = {k: v for k, v in named[0].to_dict().items() if k != "name"}
    assert CrewStart.from_dict(old).name == "", "replays from before names still load"
