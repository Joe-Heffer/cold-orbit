"""The playtest checks flag the symptoms they claim to, on hand-built records."""

from pathlib import Path

from cold_orbit.analysis.checks import (
    Cell,
    check_difficulty,
    check_harm,
    check_planning,
    load_thresholds,
)
from cold_orbit.analysis.experience import experience
from cold_orbit.analysis.traces import pacing_stats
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
    rec.unit_sides = {"g1": "guard", **dict.fromkeys(CREW, "crew")}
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
    games = [
        {"seed": str(i), "crew_win": str(w), "turns": "10", "crew_dead": "0", **{k: str(v) for k, v in cols.items()}}
        for i, w in enumerate(wins)
    ]
    return Cell(crew, Path(), "m", crew, "ai", False, games, [], [], {})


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
            feats.append(
                {
                    "seed": str(seed),
                    "turn": str(t),
                    "crew_alive": "4" if seed < 15 else "1",
                    "crew_wounded": "0",
                    "guards_alive": "3",
                    "objective": "0",
                    "goal_dist": "5",
                    "crew_win": "1" if seed < 15 else "0",
                }
            )
    c = _cell("greedy", [1] * 15 + [0] * 15)
    c.features = feats
    st = pacing_stats(c, th)
    assert st["0"]["after_decided"] >= 9 and st["20"]["after_decided"] >= 9


# ----- confidence, new measures and new checks --------------------------------------------

from cold_orbit.analysis import checks as ck  # noqa: E402
from cold_orbit.analysis.checks import (  # noqa: E402
    check_ambush,
    check_exploits,
    check_roles,
    check_snowball,
    check_stuck,
    run_checks,
    wilson,
)
from cold_orbit.analysis.panel import decide  # noqa: E402
from cold_orbit.engine.actions import Move, Wait  # noqa: E402


def test_wilson_bounds_widen_with_small_samples():
    lo10, _ = wilson(7, 10)
    lo100, _ = wilson(70, 100)
    assert lo10 < 0.5 < lo100


def test_small_samples_do_not_fire_rate_findings():
    th = load_thresholds()
    # 7 blindsided of 20 harm is 35%, but the interval reaches below 25%.
    few = _cell("greedy", [1] * 20, crew_harm=1, harm_blindsided=0, harm_self=0)
    for g in few.games[:7]:
        g["harm_blindsided"] = "1"
    assert check_harm([few], th) == []
    many = _cell("greedy", [1] * 100, crew_harm=2, harm_blindsided=0, harm_self=0)
    for g in many.games[:70]:
        g["harm_blindsided"] = "1"
    assert [f.id.split(":")[0] for f in check_harm([many], th)] == ["blindsided"]


def _rec_with_plans(plans: list[dict], moves: list[tuple[int, str, tuple[int, int]]]) -> GameRecord:
    rec = GameRecord("t", "", default_config(), {"crew": "x", "guard": "ai"}, 0, [])
    for i, plan in enumerate(plans, start=1):
        ev = [Event(10 * i + k, i, 1, "move", EK.MOVED, actor=u, pos=p) for k, (t, u, p) in enumerate(moves) if t == i]
        rec.turns.append(TurnRecord(i, {"crew": plan}, ev, {}))
    return rec


def test_idle_units_and_bouncing_are_counted():
    from cold_orbit.analysis.experience import stall_measures

    go = (Move(path=((1, 1), (2, 1))),)
    plans = [{"eng": go, "gun": (Wait(),)}] * 3
    moves = [(1, "eng", (2, 1)), (2, "eng", (4, 1)), (3, "eng", (2, 1))]
    x = stall_measures(_rec_with_plans(plans, moves), {"eng", "gun"})
    assert x == {"idle_unit_turns": 3, "oscillations": 1}


def test_first_blood_and_oneshot_deaths():
    ev = [
        Event(1, 1, 1, "shoot", EK.SHOT, actor="g1", data={"aim": (2, 2)}),
        Event(2, 1, 1, "shoot", EK.HIT, target="gun", pos=(2, 2), caused_by=(1,)),
        Event(3, 1, 1, "shoot", EK.KILLED, target="gun", pos=(2, 2), caused_by=(2,)),
    ]
    rec = GameRecord("t", "", default_config(), {"crew": "x", "guard": "ai"}, 0, [])
    rec.unit_sides = {"g1": "guard", **dict.fromkeys(CREW, "crew")}
    rec.turns.append(TurnRecord(1, {}, ev, {"known_visible": [], "guard_pos": {"g1": [15, 9]}}))
    x = experience(rec, CREW)
    assert (x["first_blood"], x["crew_deaths"], x["deaths_oneshot"], x["deaths_blindsided"]) == ("crew", 1, 1, 1)


def test_stuck_check_flags_bouncing_and_long_quiet_runs():
    th = load_thresholds()
    bad = _cell("greedy", [1] * 30, oscillations=4, idle_unit_turns=0, longest_dead_run=5, crew_acts_eng=1)
    clean = _cell("greedy", [1] * 30, oscillations=0, idle_unit_turns=0, longest_dead_run=1, crew_acts_eng=1)
    assert {f.id.split(":")[0] for f in check_stuck([bad], th)} == {"oscillating", "dead-run"}
    assert check_stuck([clean], th) == []


def test_ambush_deaths_need_enough_blindsided_deaths():
    th = load_thresholds()
    bad = _cell("greedy", [1] * 40, crew_deaths=1, deaths_blindsided=1, deaths_oneshot=1)
    ok = _cell("greedy", [1] * 40, crew_deaths=1, deaths_blindsided=0, deaths_oneshot=0)
    assert [f.check for f in check_ambush([bad], th)] == ["ambush"]
    assert check_ambush([ok], th) == []


def test_first_blood_lock_in():
    th = load_thresholds()
    c = _cell("greedy", [0] * 30)
    for i, g in enumerate(c.games):
        g["first_blood"] = "guard" if i < 15 else "crew"
        g["crew_win"] = "0" if i < 15 else "1"
    assert [f.check for f in check_snowball([c], th)] == ["snowball"]
    even = _cell("greedy", [1, 0] * 15)
    for i, g in enumerate(even.games):
        g["first_blood"] = "guard" if i % 4 < 2 else "crew"
    assert check_snowball([even], th) == []


def test_degenerate_play_ignores_walking():
    th = load_thresholds()
    bad = _cell("greedy", [1] * 30, action_mix="Move:900|Shoot:95|Throw:5")
    ok = _cell("greedy", [1] * 30, action_mix="Move:50|Shoot:50|Throw:30|Interact:25")
    assert [f.id.split(":")[0] for f in check_exploits([bad], th)] == ["degenerate"]
    assert check_exploits([ok], th) == []


def test_a_role_that_never_contributes_is_flagged():
    th = load_thresholds()
    cols = {
        "crew_contrib_eng": 5,
        "crew_contrib_gun": 5,
        "crew_contrib_sco": 5,
        "crew_contrib_lea": 0,
        "crew_acts_eng": 9,
        "crew_acts_gun": 9,
        "crew_acts_sco": 9,
        "crew_acts_lea": 9,
    }
    assert [f.id for f in check_roles([_cell("greedy", [1] * 30, **cols)], th)] == ["role:lea"]
    cols["crew_contrib_lea"] = 5
    assert check_roles([_cell("greedy", [1] * 30, **cols)], th) == []


def test_every_combo_kind_is_judged_or_exempt():
    assert ck.unclassified_kinds() == []


def test_rounds_from_before_the_new_columns_still_check():
    c = _cell("greedy", [1] * 30)
    assert run_checks([c]) is not None


def _round(wins: dict[str, list[int]], held: bool = False) -> list[Cell]:
    return [_cell(n, w) for n, w in wins.items()] if not held else []


def _finding(rank: float) -> dict:
    return {"rank": rank}


def test_verdict_keeps_a_target_that_improved_without_regressions():
    th = load_thresholds()
    cells = [_cell("greedy", [1, 0] * 15)]
    decision, _ = decide(cells, cells, {"dead-time:x": _finding(0.5)}, {}, "dead-time:x", th)
    assert decision == "KEEP"


def test_verdict_is_inconclusive_when_nothing_moved_and_reverts_on_new_problems():
    th = load_thresholds()
    cells = [_cell("greedy", [1, 0] * 15)]
    same = {"dead-time:x": _finding(0.5)}
    assert decide(cells, cells, same, same, "dead-time:x", th)[0] == "INCONCLUSIVE"
    worse = {**same, "blindsided:y": _finding(0.6)}
    assert decide(cells, cells, same, worse, "dead-time:x", th)[0] == "REVERT"


def test_verdict_reverts_a_paired_win_rate_drop():
    th = load_thresholds()
    before = [_cell("greedy", [1] * 30)]
    after = [_cell("greedy", [0] * 30)]
    decision, gates = decide(before, after, {"dead-time:x": _finding(0.5)}, {}, "dead-time:x", th)
    assert decision == "REVERT" and any(not ok for ok, _ in gates)


def test_verdict_does_not_gate_the_walking_floor():
    th = load_thresholds()
    before = [_cell("advance", [1] * 30), _cell("greedy", [1, 0] * 15)]
    after = [_cell("advance", [0] * 30), _cell("greedy", [1, 0] * 15)]
    decision, gates = decide(before, after, {"skill-gap:m:ai": _finding(0.5)}, {}, "skill-gap:m:ai", th)
    assert decision == "KEEP"
    assert any(ok and "advance" in text for ok, text in gates)
