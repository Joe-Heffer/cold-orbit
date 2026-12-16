"""Accuracy and aiming (rules A1 to A8)."""

from helpers import kinds, run, scenario

from cold_orbit.engine.actions import Aim, Bank, Move, Overwatch, Shoot, validate_plan
from cold_orbit.engine.combat import hit_chance
from cold_orbit.engine.view import make_view

ON = {"accuracy": True}
ALWAYS = {**ON, "aim_min": 1.0, "aim_max": 1.0}
NEVER = {**ON, "aim_min": 0.0, "aim_max": 0.0}

LANE = """
    ###W###
    #.....#
    #..1..#
    #.....#
    #..G..#
    #######
"""


def test_a1_sure_shot_hits():
    s, cfg = scenario(LANE, rules=ALWAYS)
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 2)), None, None)})
    assert s2.entities["g1"].status == "wounded"
    assert "shot_missed" not in kinds(ev)
    shot = next(e for e in ev if e.kind.value == "shot")
    assert shot.data["chance"] == 1.0


def test_a3_miss_carries_on_and_breaks_the_window_behind():
    s, cfg = scenario(LANE, rules=NEVER)
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 0)), None, None)})
    assert "hit" not in kinds(ev)  # the breach then vents g1, which is not a hit
    assert s2.windows["W1"] == "broken"
    missed = next(e for e in ev if e.kind.value == "shot_missed")
    shot = next(e for e in ev if e.kind.value == "shot")
    assert missed.target == "g1" and missed.caused_by == (shot.id,)
    assert shot.data["end"] == (3, 0)


def test_a3_miss_can_hit_the_unit_behind():
    # A 50% chance; find a seed where the first roll misses and the second hits.
    for seed in range(200):
        s, cfg = scenario(
            """
            #########
            #G..1.2.#
            #########
        """,
            rules={**ON, "aim_max": 0.5, "aim_min": 0.5},
            seed=seed,
        )
        s2, ev = run(s, cfg, crew={"g": (Shoot((7, 1)), None, None)})
        missed = [e.target for e in ev if e.kind.value == "shot_missed"]
        if missed == ["g1"]:
            assert s2.entities["g1"].status == "ok"
            assert s2.entities["g2"].status == "wounded"
            return
    raise AssertionError("no seed in 200 gave a miss then a hit")


def test_a2_chance_falls_with_range_and_is_clamped():
    _, cfg = scenario(LANE, rules=ON)
    r = cfg.rules
    assert hit_chance(r, 1) == r.aim_base
    assert hit_chance(r, r.aim_short_range) == r.aim_base
    assert abs(hit_chance(r, 10) - (r.aim_base - 7 * r.aim_falloff)) < 1e-9
    assert hit_chance(r, 1, aimed=True) == r.aim_max
    assert abs(hit_chance(r, 10, reaction=True) - (hit_chance(r, 10) - r.overwatch_penalty)) < 1e-9
    assert hit_chance(r, 100) == r.aim_min


def test_a2_banked_shot_counts_both_legs():
    layout = """
        #######
        #.....#
        #1....#
        #.G...#
        #######
    """
    s, cfg = scenario(layout, rules={**ON, "aim_falloff": 0.1, "aim_short_range": 1})
    _, ev = run(s, cfg, crew={"g": (Bank((4, 0), (1, 2)), None, None)})
    bank = next(e for e in ev if e.kind.value == "bank_shot")
    # Two squares up to the bounce, two back down: four travelled, one apart (flanking bonus applies).
    assert bank.data["chance"] == round(hit_chance(cfg.rules, 4, flanked=True), 4)
    assert bank.data["chance"] < hit_chance(cfg.rules, 1, flanked=True)


def test_a4_aim_adds_the_bonus_to_the_next_shot():
    s, cfg = scenario(LANE, rules=ON)
    _, ev = run(s, cfg, crew={"g": (Aim(), Shoot((3, 2)), None)})
    assert "aimed" in kinds(ev)
    shot = next(e for e in ev if e.kind.value == "shot")
    aimed = next(e for e in ev if e.kind.value == "aimed")
    assert shot.data["chance"] == round(hit_chance(cfg.rules, 2, aimed=True), 4)
    assert aimed.id in shot.caused_by


def test_a4_moving_after_aiming_loses_it():
    s, cfg = scenario(LANE, rules={**ON, "ap": 3, "flank_bonus": 0.0})
    _, ev = run(s, cfg, crew={"g": (Aim(), Move(((2, 4),)), Shoot((3, 2)))})
    shot = next(e for e in ev if e.kind.value == "shot")
    assert shot.data["chance"] == round(hit_chance(cfg.rules, 2), 4)


def test_a4_aim_does_not_carry_into_the_next_turn():
    s, cfg = scenario(LANE, rules={**ON, "flank_bonus": 0.0})
    s2, _ = run(s, cfg, crew={"g": (None, None, Aim())})
    _, ev = run(s2, cfg, crew={"g": (Shoot((3, 2)), None, None)})
    shot = next(e for e in ev if e.kind.value == "shot")
    assert shot.data["chance"] == round(hit_chance(cfg.rules, 2), 4)


def test_a4_aim_is_refused_when_accuracy_is_off():
    s, cfg = scenario(LANE)
    errs = validate_plan(s, "crew", {"g": (Aim(), None, None)}, cfg)
    assert errs and "switched off" in errs[0]


CROSSING = """
    #########
    #.......#
    #G......#
    #.......#
    #...1...#
    #########
"""


def test_a6_overwatch_miss_lets_the_mover_walk_on():
    s, cfg = scenario(CROSSING, rules=NEVER)
    s2, ev = run(
        s,
        cfg,
        crew={"g": (Overwatch((7, 2)), None, None)},
        guard={"g1": (Move(((4, 3), (4, 2), (4, 1))), None, None)},
    )
    g1 = s2.entities["g1"]
    assert g1.status == "ok" and g1.pos == (4, 1)
    assert "overwatch_fired" in kinds(ev) and "shot_missed" in kinds(ev)
    assert kinds(ev).count("overwatch_fired") == 1  # W4: still fires once


def test_a6_overwatch_hit_still_stops_the_mover():
    s, cfg = scenario(CROSSING, rules=ALWAYS)
    s2, _ = run(
        s,
        cfg,
        crew={"g": (Overwatch((7, 2)), None, None)},
        guard={"g1": (Move(((4, 3), (4, 2), (4, 1))), None, None)},
    )
    assert s2.entities["g1"].pos == (4, 2) and s2.entities["g1"].status == "wounded"


def test_a7_same_state_and_plans_give_the_same_rolls():
    s, cfg = scenario(LANE, rules=ON, seed=11)
    plans = {"g": (Shoot((3, 2)), Shoot((3, 2)), None)}
    _, ev1 = run(s, cfg, crew=plans)
    _, ev2 = run(s, cfg, crew=plans)
    assert [(e.kind, e.target, e.data) for e in ev1] == [(e.kind, e.target, e.data) for e in ev2]


def test_a7_the_seed_changes_outcomes():
    outcomes = set()
    for seed in range(40):
        s, cfg = scenario(LANE, rules={**ON, "aim_min": 0.5, "aim_max": 0.5}, seed=seed)
        s2, _ = run(s, cfg, crew={"g": (Shoot((3, 2)), None, None)})
        outcomes.add(s2.entities["g1"].status)
    assert outcomes == {"ok", "wounded"}


def test_a8_views_hide_the_seed():
    s, cfg = scenario(LANE, rules=ON, seed=12345)
    assert s.seed == 12345
    assert make_view(s, "crew", cfg).state.seed == 0
    assert make_view(s, "guard", cfg).state.seed == 0
