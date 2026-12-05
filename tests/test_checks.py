"""The playtest checks flag the symptoms they claim to, on hand-built records."""

from pathlib import Path

from cold_orbit.analysis.checks import (
    Cell,
    check_difficulty,
    check_harm,
    check_planning,
    load_thresholds,
    pacing_stats,
)
from cold_orbit.analysis.experience import experience
from cold_orbit.config import default_config
from cold_orbit.engine.events import EK, Event
from cold_orbit.game import GameRecord, TurnRecord

CREW = {"eng", "gun", "sco", "lea"}


def _record(meta: dict, extra_turns: int = 0) -> GameRecord:
    ev = [
        Event(1, 1, 1, "shoot", EK.SHOT, actor="g1", data={"aim": (2, 2)}),
        Event(2, 1, 1, "shoot", EK.HIT, target="gun", pos=(2, 2), caused_by=(1,)),
        Event(3, 1, 1, "shoot", EK.WOUNDED, target="gun", pos=(2, 2), caused_by=(2,)),
    ]
    rec = GameRecord("t", "", default_config(), {"crew": "x", "guard": "ai"}, 0, [])
    rec.unit_sides = {"g1": "guard", **{c: "crew" for c in CREW}}
    rec.turns.append(TurnRecord(1, {}, ev, meta))
    for t in range(extra_turns):
        rec.turns.append(TurnRecord(2 + t, {}, [], {}))
    return rec


def test_harm_from_an_unseen_unheard_guard_is_blindsided():
    meta = {"known_visible": [], "known_lkp": [], "known_markers": [], "guard_pos": {"g1": [15, 9]}}
    x = experience(_record(meta), CREW)
    assert (x["crew_harm"], x["harm_blindsided"]) == (1, 1)


def test_harm_from_a_seen_or_heard_guard_is_foreseen():
    seen = {"known_visible": ["g1"], "guard_pos": {"g1": [15, 9]}}
    heard = {"known_visible": [], "known_markers": [[12, 6, 14, 8]], "guard_pos": {"g1": [15, 9]}}
    assert experience(_record(seen), CREW)["harm_foreseen"] == 1
    assert experience(_record(heard), CREW)["harm_foreseen"] == 1


def test_quiet_turns_are_dead_time_and_early_wounds_are_counted():
    x = experience(_record({}, extra_turns=3), CREW)
    assert x["dead_turns"] == 3 and x["longest_dead_run"] == 3
    assert x["early_setback"] == 0


def _cell(crew: str, wins: list[int], **cols) -> Cell:
    games = [{"seed": str(i), "crew_win": str(w), "turns": "10", "crew_dead": "0", **{k: str(v) for k, v in cols.items()}} for i, w in enumerate(wins)]
    return Cell(crew, Path("."), "m", crew, "ai", False, games, [], [], {})


def test_difficulty_and_skill_gap():
    th = load_thresholds()
    adv = _cell("advance", [1] * 15 + [0] * 15)
    grd = _cell("greedy", [1] * 18 + [0] * 12)
    ids = {f.id.split(":")[0] for f in check_difficulty([adv, grd], th) + check_planning([adv, grd], th)}
    assert ids == {"too-easy", "skill-gap"}


def test_blindsided_threshold():
    th = load_thresholds()
    c = _cell("greedy", [1] * 30, crew_harm=2, harm_blindsided=1, harm_self=0)
    assert [f.check for f in check_harm([c], th)] == ["harm"]


def test_settled_games_count_turns_after_decided():
    th = load_thresholds()["pacing"]
    feats = []
    for seed in range(30):
        for t in range(1, 11):
            feats.append({"seed": str(seed), "turn": str(t), "crew_alive": "4" if seed < 15 else "1", "crew_wounded": "0",
                          "guards_alive": "3", "objective": "0", "goal_dist": "5", "crew_win": "1" if seed < 15 else "0"})
    c = _cell("greedy", [1] * 15 + [0] * 15)
    c.features = feats
    st = pacing_stats(c, th)
    assert st["0"]["after_decided"] >= 9 and st["20"]["after_decided"] >= 9
