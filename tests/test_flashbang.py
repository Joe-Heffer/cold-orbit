"""Flashbangs (rules F1 to F7): stun a room, then storm it."""

from helpers import kinds, run, scenario

from cold_orbit.ai.crew_beam import BeamCrew
from cold_orbit.ai.crew_greedy import GreedyCrew
from cold_orbit.ai.guards import GuardAI
from cold_orbit.ai.options import flash_aims
from cold_orbit.analysis.chains import contributions
from cold_orbit.engine.actions import (
    Interact,
    Move,
    Overwatch,
    PlantCharge,
    Shoot,
    Stance,
    Throw,
    action_from_dict,
    action_to_dict,
    validate_plan,
)
from cold_orbit.engine.resolve import iter_turn
from cold_orbit.engine.view import make_view
from cold_orbit.game import room_entries


def _ev(ev, kind):
    return [e for e in ev if e.kind.value == kind]


# The leader throws into a room: g1 is in the open, g2 is round the corner.
ROOM = """
    #########
    #L..1#2.#
    #G...#..#
    #########
"""


def test_f1_leader_carries_two_flashbangs():
    s, cfg = scenario(ROOM)
    assert s.entities["l"].flashbangs == 2
    assert s.entities["g"].flashbangs == 0


def test_f2_stuns_units_in_sight_of_the_flash_but_not_round_a_wall():
    s, cfg = scenario(ROOM)
    s2, ev = run(s, cfg, crew={"l": (Throw((4, 2), flash=True), None, None)})
    stunned = {e.target for e in _ev(ev, "stunned")}
    assert stunned == {"g1"}  # g2 is two squares away, but behind the wall
    assert _ev(ev, "flashed") and not _ev(ev, "detonated")
    assert s2.entities["l"].flashbangs == 1
    # F3: no harm to anyone.
    assert all(s2.entities[u].status == "ok" for u in ("l", "g", "g1", "g2"))


def test_f2_the_thrower_is_not_spared():
    s, cfg = scenario(ROOM)
    _, ev = run(s, cfg, crew={"l": (Throw((2, 1), flash=True), None, None)})
    assert {"l", "g"} <= {e.target for e in _ev(ev, "stunned")}


def test_f4_stunned_guard_loses_its_shots_and_overwatch():
    s, cfg = scenario(ROOM)
    guard = {"g1": (None, Overwatch((2, 1)), Shoot((1, 1)))}
    s2, ev = run(s, cfg, crew={"l": (Throw((4, 2), flash=True), Move(((2, 1),)), None)}, guard=guard)
    dropped = _ev(ev, "stun_dropped")
    assert [(e.actor, e.beat, e.data["action"]) for e in dropped] == [("g1", 2, "Overwatch"), ("g1", 3, "Shoot")]
    assert "overwatch_fired" not in kinds(ev) and "shot" not in kinds(ev)
    assert s2.entities["l"].status == "ok"
    assert s2.entities["g1"].stunned == 0  # spent by the end of the turn


def test_f4_without_the_flash_the_guard_fires():
    s, cfg = scenario(ROOM)
    guard = {"g1": (None, Overwatch((2, 1)), Shoot((1, 1)))}
    _, ev = run(s, cfg, crew={"l": (None, Move(((2, 1),)), None)}, guard=guard)
    assert "overwatch_fired" in kinds(ev)


def test_f4_a_beat_three_flash_carries_into_the_next_turn():
    s, cfg = scenario(ROOM)
    s2, _ = run(s, cfg, crew={"l": (None, None, Throw((4, 2), flash=True))})
    assert s2.entities["g1"].stunned == 2  # beats 1 and 2 of the next turn
    s3, ev = run(s2, cfg, guard={"g1": (Shoot((1, 1)), Shoot((1, 1)), None)})
    assert [e.beat for e in _ev(ev, "stun_dropped")] == [1, 2]
    assert s3.entities["l"].status == "ok"
    _, ev = run(s3, cfg, guard={"g1": (Shoot((1, 1)), None, None)})
    assert not _ev(ev, "stun_dropped") and _ev(ev, "shot")


def test_f4_a_second_flash_extends_but_does_not_stack():
    s, cfg = scenario(ROOM)
    s2, ev = run(s, cfg, crew={"l": (Throw((4, 2), flash=True), Throw((4, 2), flash=True), None)})
    assert len(_ev(ev, "stunned")) == 2
    assert s2.entities["g1"].stunned == 1  # flashed on beat 2: beat 3 and beat 1 of the next turn


def test_f5_a_stunned_unit_sees_and_hears_nothing():
    s, cfg = scenario(ROOM.replace("2", "."))
    assert "l" in s.knowledge["guard"].visible
    plans = {"crew": {"l": (Throw((4, 2), flash=True), Shoot((7, 2)), None)}, "guard": {}}
    seen = {}
    events = []
    for beat, st, evs in iter_turn(s, plans, cfg):
        seen[beat] = set(st.knowledge["guard"].visible)
        events += evs
    assert seen[1] == seen[2] == set()
    assert "l" in seen[3]  # came round at the end of beat 3 (see the next test)
    assert not [e for e in events if e.kind.value == "heard" and e.data.get("side") == "guard"]


def test_f5_a_unit_that_comes_round_at_turn_end_sees_before_planning():
    s, cfg = scenario(ROOM.replace("2", "."))
    s2, ev = run(s, cfg, crew={"l": (Throw((4, 2), flash=True), None, None)})
    assert s2.entities["g1"].stunned == 0
    assert "l" in s2.knowledge["guard"].visible
    assert (1, 1) in make_view(s2, "guard", cfg).visible


GUARD_BEHIND_LOW_WALL = """
    ##########
    #L...._1.#
    #G.......#
    ##########
"""


def _shoot_crouched_guard(flash: bool):
    s, cfg = scenario(GUARD_BEHIND_LOW_WALL)
    s.entities["g1"].stance = "crouch"
    first = Throw((7, 2), flash=True) if flash else None
    return run(s, cfg, crew={"l": (first, None, None), "g": (None, Shoot((7, 1)), None)})


def test_f6_a_stunned_unit_keeps_no_cover_or_screen():
    s2, ev = _shoot_crouched_guard(flash=False)
    assert s2.entities["g1"].status == "ok"  # screened (B5) or pinned (K4)
    s2, ev = _shoot_crouched_guard(flash=True)
    assert s2.entities["g1"].status == "wounded"
    assert not _ev(ev, "screened") and not _ev(ev, "pinned")


def test_f6_the_wound_on_a_stunned_unit_links_back_to_the_flash():
    s2, ev = _shoot_crouched_guard(flash=True)
    stun = next(e for e in _ev(ev, "stunned") if e.target == "g1")
    hit = next(e for e in _ev(ev, "hit") if e.target == "g1")
    assert stun.id in hit.caused_by
    # The checks credit the flash with the wound (pointless:flashed reads this).
    flash = _ev(ev, "flashed")[0]
    crew = {u for u, e in s2.entities.items() if e.side == "crew"}
    assert "crew" in contributions(ev, crew).get(flash.id, set())


def test_f4_a_dropped_action_links_back_to_the_stun():
    s, cfg = scenario(ROOM)
    guard = {"g1": (None, Overwatch((2, 1)), Shoot((1, 1)))}
    _, ev = run(s, cfg, crew={"l": (Throw((4, 2), flash=True), Move(((2, 1),)), None)}, guard=guard)
    stun = next(e for e in _ev(ev, "stunned") if e.target == "g1")
    assert all(stun.id in e.caused_by for e in _ev(ev, "stun_dropped"))


def test_f4_no_stun_link_once_the_unit_has_come_round():
    s, cfg = scenario(ROOM)
    s2, _ = run(s, cfg, crew={"l": (Throw((4, 2), flash=True), None, None)})
    assert s2.entities["g1"].stunned == 0
    guard = {"g1": (None, None, Shoot((1, 1)))}
    _, ev = run(s2, cfg, guard=guard)
    assert not _ev(ev, "stun_dropped")


def test_f3_a_frag_blast_sets_off_a_flashbang():
    s, cfg = scenario(ROOM)
    s.entities["g"].grenades = 1
    s.entities["l"].flashbangs = 1
    # The gunner's grenade lands beside where the flashbang lands; both go off on beat 1.
    _, ev = run(s, cfg, crew={"l": (Throw((3, 2), flash=True), None, None), "g": (Throw((3, 1)), None, None)})
    frag = _ev(ev, "detonated")[0]
    flash = _ev(ev, "flashed")[0]
    assert frag.id in flash.caused_by


def test_f1_validation():
    s, cfg = scenario(ROOM)
    assert not validate_plan(s, "crew", {"l": (Throw((4, 2), flash=True), None, None)}, cfg)
    errs = validate_plan(s, "crew", {"g": (Throw((4, 2), flash=True), None, None)}, cfg)
    assert any("flashbang" in e for e in errs)  # gunner lacks the ability
    s.entities["l"].flashbangs = 1
    errs = validate_plan(s, "crew", {"l": (Throw((4, 2), flash=True), Throw((4, 2), flash=True), None)}, cfg)
    assert any("no flashbangs left" in e for e in errs)
    errs = validate_plan(s, "crew", {"l": (Throw((4, 2), slow=True, flash=True), None, None)}, cfg)
    assert any("cannot be slow" in e for e in errs)
    s, cfg = scenario(ROOM, rules={"flashbang": False})
    errs = validate_plan(s, "crew", {"l": (Throw((4, 2), flash=True), None, None)}, cfg)
    assert any("switched off" in e for e in errs)


def test_f1_serialisation_keeps_plain_throws_unchanged():
    assert "flash" not in action_to_dict(Throw((1, 2)))
    a = Throw((1, 2), flash=True)
    assert action_from_dict(action_to_dict(a)) == a


def test_f7_telegraph_shows_a_flashbang_throw():
    s, cfg = scenario(ROOM)
    v = make_view(s, "guard", cfg, enemy_plan={"l": (Throw((4, 2), flash=True), None, None)})
    t = [t for t in v.telegraphs if t.kind == "flash"]
    assert t and (4, 1) in t[0].squares


# ----- storming --------------------------------------------------------------
# The engineer opens the door while the leader throws through it; the gunner and
# leader then go in, and the gunner shoots a guard who cannot shoot back.
DOOR = """
    ###########
    #...GL+...#
    #....E#.1.#
    #.....#...#
    ###########
"""


def _storm(flash: bool):
    s, cfg = scenario(DOOR)
    door = next(iter(s.doors))
    s.doors[door] = False
    first = Throw((8, 1), flash=True) if flash else None
    crew = {
        "e": (Interact(door, "open"), None, None),
        "l": (first, Move(((6, 1), (7, 1))), None),
        "g": (None, Move(((5, 1), (6, 1))), Shoot((8, 2))),
    }
    guard = {"g1": (None, Overwatch((6, 1)), Shoot((6, 1)))}
    return run(s, cfg, crew=crew, guard=guard)


def test_storm_through_a_door():
    s2, ev = _storm(flash=True)
    assert s2.entities["l"].pos == (7, 1) and s2.entities["g"].pos == (6, 1)
    assert s2.entities["l"].status == s2.entities["g"].status == "ok"
    assert s2.entities["g1"].status == "wounded"
    assert "overwatch_fired" not in kinds(ev)
    # Causal chain: thrown -> flashed -> stunned.
    thrown, flashed, stunned = _ev(ev, "thrown")[0], _ev(ev, "flashed")[0], _ev(ev, "stunned")[0]
    assert thrown.id in flashed.caused_by and flashed.id in stunned.caused_by


def test_storm_without_a_flash_walks_into_overwatch():
    s2, ev = _storm(flash=False)
    assert "overwatch_fired" in kinds(ev)


BREACH = """
    #########
    #...#...#
    #L.E#1..#
    #...#...#
    #########
"""


def test_storm_through_a_blown_hole():
    s, cfg = scenario(BREACH)
    crew = {
        "e": (PlantCharge((4, 2)), Move(((2, 3), (1, 3))), None),
        "l": (Stance("crouch"), None, Throw((6, 2), flash=True)),
    }
    s2, ev = run(s, cfg, crew=crew, guard={"g1": (Stance("prone"), None, None)})
    assert (4, 2) in s2.holes
    assert "g1" in {e.target for e in _ev(ev, "stunned")}
    assert not {"l", "e"} & {e.target for e in _ev(ev, "stunned")}
    s3, ev = run(s2, cfg, guard={"g1": (Shoot((1, 2)), None, None)})
    assert _ev(ev, "stun_dropped") and s3.entities["l"].status == "ok"


# ----- throwing round a door jamb (Y5) and at a unit (G1) --------------------
# Hollow Vault playtest (seed 2137131732, turn 3): the leader stood round the jamb
# at (4, 7), as the hint says, and threw at the guard in the doorway at (6, 6). The
# throw could not cut the wall corner at (5, 7), landed at her feet and stunned the
# whole crew.
JAMB = """
    ##################
    #....#.......#...#
    #....#.......#...#
    #....#.......#...#
    #....###+#####...#
    #...E~.......#...#
    #..G.+1......+...#
    #...L#.......#...#
    #....#########...#
    ##################
"""


def test_flashbang_leans_round_the_jamb_and_lands_on_its_target():
    s, cfg = scenario(JAMB)
    s2, ev = run(s, cfg, crew={"l": (Throw((6, 6), flash=True), None, None)})
    thrown = _ev(ev, "thrown")[0]
    assert thrown.data["lean"] == (4, 6)
    assert _ev(ev, "landed")[0].pos == (6, 6)
    assert {e.target for e in _ev(ev, "stunned")} == {"g1"}
    assert s2.entities["l"].stunned == 0


def test_a_throw_that_cannot_leave_the_thrower_is_kept():
    s, cfg = scenario("""
        ######
        #L#..#
        #.#..#
        #.+..#
        ######
    """)
    before = s.entities["l"].flashbangs
    s2, ev = run(s, cfg, crew={"l": (Throw((3, 1), flash=True), None, None)})
    assert "thrown" not in kinds(ev) and "flashed" not in kinds(ev)
    assert _ev(ev, "blocked")[0].data["reason"] == "no throw line"
    assert s2.entities["l"].flashbangs == before
    assert s2.entities["l"].stunned == 0


# Y5: the leader stands beside the door frame and cannot throw straight down at g1.
DOORWAY = """
    #######
    #.L...#
    ###+###
    #.....#
    #..1..#
    #.....#
    #######
"""


def test_y5_throw_leans_round_a_doorway():
    s, cfg = scenario(DOORWAY)
    _, ev = run(s, cfg, crew={"l": (Throw((3, 4), flash=True), None, None)})
    thrown = _ev(ev, "thrown")[0]
    assert thrown.data["lean"] == (3, 1)
    assert {e.target for e in _ev(ev, "stunned")} >= {"g1"}

    # Without lean the throw cannot leave the leader's square, so it is not thrown (G1).
    off, cfg2 = scenario(DOORWAY, rules={"lean": False})
    s2, ev2 = run(off, cfg2, crew={"l": (Throw((3, 4), flash=True), None, None)})
    assert "thrown" not in kinds(ev2) and _ev(ev2, "blocked")[0].data["reason"] == "no throw line"
    assert not _ev(ev2, "stunned")
    assert s2.entities["l"].flashbangs == off.entities["l"].flashbangs


# ----- crew bots flash a room before storming it (issue #87) ------------------
# The leader waits beside the door frame, out of the suppressor's sight; the
# suppressor knows where the crew is and watches the doorway.
STACK = """
    #########
    #GL..E..#
    ###+#####
    #.......#
    #..1..C.#
    #.......#
    #########
"""


def _stack(flashbangs: int = 2, rules: dict | None = None):
    s, cfg = scenario(STACK, rules=rules)
    s.entities["g1"].role = "suppressor"
    s.entities["l"].flashbangs = flashbangs
    for c in s.units("crew"):
        s.knowledge["guard"].last_known[c.id] = (c.pos, s.turn, 1)
    return s, cfg


def test_flash_aims_lean_into_the_next_room_and_spare_the_stack():
    s, cfg = _stack()
    aims = flash_aims(make_view(s, "crew", cfg), "l", s.entities["l"].pos)
    assert aims, "the leader should have a flash into the guard's room"
    for _aim, land, enemy in aims:
        assert s.map.room_of[land] == s.map.room_of[(3, 4)] != s.map.room_of[(2, 1)]
        assert enemy == (3, 4)
    # Y5: the throw leans out of the doorway, and the flash reaches nobody in the stack.
    s2, ev = run(s, cfg, crew={"l": (Throw(aims[0][0], flash=True), None, None)})
    assert _ev(ev, "thrown")[0].data["lean"] == (3, 1)
    assert {e.target for e in _ev(ev, "stunned")} == {"g1"}


def test_flash_aims_need_another_room_and_no_ally_in_reach():
    s, cfg = scenario(ROOM)  # g1 shares the leader's room: no door or breach to go through
    assert flash_aims(make_view(s, "crew", cfg), "l", s.entities["l"].pos) == []
    s, cfg = _stack()
    s.entities["e"].pos = (3, 3)  # the engineer already stands in the room, in reach of any flash at g1
    assert flash_aims(make_view(s, "crew", cfg), "l", s.entities["l"].pos) == []


def _bot_turn(bot, s, cfg, seed=0):
    plan = bot.plan(make_view(s, "crew", cfg))
    guard = GuardAI(seed, cfg).plan(make_view(s, "guard", cfg))
    return plan, guard, run(s, cfg, crew=plan, guard=guard)


def test_greedy_crew_flashes_on_beat_1_then_storms():
    for seed in range(3):
        s, cfg = _stack()
        plan, guard, (s2, ev) = _bot_turn(GreedyCrew(seed, cfg), s, cfg, seed)
        assert isinstance(guard["g1"][0], Overwatch)  # the doorway is watched
        first = plan["l"][0]
        assert isinstance(first, Throw) and first.flash
        # The rest of the stack holds back on beat 1, then goes in while g1 is stunned.
        assert all(not isinstance(sl[0], Move) for uid, sl in plan.items() if uid != "l")
        movers = [uid for uid, sl in plan.items() if any(isinstance(a, Move) for a in sl[1:])]
        assert movers and any(s.map.room_of.get(s2.entities[u].pos) == s.map.room_of[(3, 4)] for u in movers)
        assert {e.target for e in _ev(ev, "stunned")} == {"g1"}
        assert "overwatch_fired" not in kinds(ev)
        assert all(s2.entities[u.id].status == "ok" for u in s.units("crew"))


def test_beam_crew_flashes_too():
    s, cfg = _stack()
    plan, _, (_, ev) = _bot_turn(BeamCrew(0, cfg), s, cfg)
    assert isinstance(plan["l"][0], Throw) and plan["l"][0].flash
    assert {e.target for e in _ev(ev, "stunned")} == {"g1"}


def test_without_a_flashbang_the_bot_does_not_try():
    s, cfg = _stack(flashbangs=0)
    plan = GreedyCrew(0, cfg).plan(make_view(s, "crew", cfg))
    assert not any(isinstance(a, Throw) and a.flash for sl in plan.values() for a in sl)
    s, cfg = _stack(rules={"flashbang": False})
    plan = GreedyCrew(0, cfg).plan(make_view(s, "crew", cfg))
    assert not any(isinstance(a, Throw) and a.flash for sl in plan.values() for a in sl)


def test_room_entries_count_flashed_storms():
    s, cfg = _stack()
    plan = GreedyCrew(0, cfg).plan(make_view(s, "crew", cfg))
    after, ev = run(s, cfg, crew=plan)
    m = room_entries(s, after, ev)
    assert m["room_entries"] >= 1 and m["flashed_entries"] == m["room_entries"]
    # The same storm without the flash is an entry, but not a flashed one.
    bare = {uid: (sl if uid != "l" else (None,) * len(sl)) for uid, sl in plan.items()}
    after, ev = run(s, cfg, crew=bare)
    m = room_entries(s, after, ev)
    assert m["room_entries"] >= 1 and m["flashed_entries"] == 0
