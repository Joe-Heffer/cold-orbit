"""Cover (rules K1 to K5): a covered hit pins instead of wounding."""

from helpers import kinds, run, scenario

from cold_orbit.engine.actions import Bank, Move, Overwatch, Shoot, Throw, unit_ap
from cold_orbit.engine.cover import covered
from cold_orbit.engine.vision import can_see

# g1 at (3, 4) with a low wall at (3, 3) to its north.
ROOM = """
    #######
    #.....#
    #.....#
    #.._..#
    #..1..#
    #######
"""


def room_with(shooter: str, at: tuple[int, int]):
    rows = [r.strip() for r in ROOM.strip("\n").split("\n")]
    x, y = at
    rows[y] = rows[y][:x] + shooter + rows[y][x + 1 :]
    return scenario("\n".join(rows))


def test_k4_shot_at_unit_behind_low_wall_pins_not_wounds():
    s, cfg = scenario("""
        #########
        #G..._1.#
        #########
    """)
    s2, ev = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    g1 = s2.entities["g1"]
    assert g1.status == "ok"
    assert g1.pinned
    assert "pinned" in kinds(ev) and "wounded" not in kinds(ev)
    pin = next(e for e in ev if e.kind.value == "pinned")
    hit = next(e for e in ev if e.kind.value == "hit")
    assert pin.data["cover"] == (5, 1)
    assert hit.id in pin.caused_by


def test_k4_console_gives_cover():
    s, cfg = scenario("""
        #########
        #G...K1.#
        #########
    """)
    s2, _ = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    assert s2.entities["g1"].status == "ok" and s2.entities["g1"].pinned


def test_k2_shot_from_the_cover_side_pins():
    s, cfg = room_with("G", (3, 1))
    s2, _ = run(s, cfg, crew={"g": (Shoot((3, 4)), None, None)})
    assert s2.entities["g1"].status == "ok" and s2.entities["g1"].pinned


def test_k2_flanking_shot_wounds():
    s, cfg = room_with("G", (1, 4))
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 4)), None, None)})
    assert s2.entities["g1"].status == "wounded"
    assert not s2.entities["g1"].pinned
    assert "pinned" not in kinds(ev)


def test_k2_cone_boundary():
    s, _ = scenario(ROOM)
    assert covered(s, (1, 2), (3, 4)) == (3, 3)  # 45°: inside the cone
    assert covered(s, (1, 3), (3, 4)) is None  # just outside
    assert covered(s, (5, 2), (3, 4)) == (3, 3)  # mirrored
    assert covered(s, (3, 4), (3, 4)) is None


def test_k2_two_covers_at_a_corner_pick_the_lowest_square():
    # g1 at (4, 3) with low walls to its west (3, 3) and north (4, 2).
    s, _ = scenario("""
        #######
        #.....#
        #..._.#
        #.._1.#
        #.....#
        #######
    """)
    assert covered(s, (2, 1), (4, 3)) == (3, 3)  # both cones; the lowest (x, y) wins
    assert covered(s, (4, 1), (4, 3)) == (4, 2)  # north only
    assert covered(s, (1, 3), (4, 3)) == (3, 3)  # west only
    assert covered(s, (5, 4), (4, 3)) is None  # from the open corner: flanked


def test_k3_banked_shot_from_the_open_side_wounds():
    layout = """
        #########
        #...._1.#
        #G......#
        #########
    """
    s, cfg = scenario(layout)
    direct, _ = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    assert direct.entities["g1"].status == "ok" and direct.entities["g1"].pinned
    banked, ev = run(s, cfg, crew={"g": (Bank((8, 2), (6, 1)), None, None)})
    assert "bank_shot" in kinds(ev)
    assert banked.entities["g1"].status == "wounded"


def test_k3_overwatch_on_a_mover_ending_behind_cover_pins_and_stops_it():
    s, cfg = scenario("""
        #########
        #.......#
        #G._....#
        #.......#
        #...1...#
        #########
    """)
    s2, ev = run(
        s,
        cfg,
        crew={"g": (Overwatch((7, 2)), None, None)},
        guard={"g1": (Move(((4, 3), (4, 2), (4, 1))), None, None)},
    )
    g1 = s2.entities["g1"]
    assert "overwatch_fired" in kinds(ev)
    assert g1.status == "ok" and g1.pinned
    assert g1.pos == (4, 2)


def test_k4_pin_costs_ap_next_turn_only():
    s, cfg = room_with("G", (3, 1))
    s2, _ = run(s, cfg, crew={"g": (Shoot((3, 4)), None, None)})
    g1 = s2.entities["g1"]
    assert unit_ap(g1, cfg) == cfg.rules.ap - 1
    # The pinned turn: two moves are planned, only the first is kept.
    s3, _ev = run(s2, cfg, guard={"g1": (Move(((4, 4),)), Move(((5, 4),)), None)})
    assert s3.entities["g1"].pos == (4, 4)
    assert not s3.entities["g1"].pinned
    assert unit_ap(s3.entities["g1"], cfg) == cfg.rules.ap


def test_k4_wounded_and_pinned_unit_has_no_ap():
    s, cfg = room_with("G", (3, 1))
    s = s.clone()
    s.entities["g1"].status = "wounded"
    s2, _ = run(s, cfg, crew={"g": (Shoot((3, 4)), None, None)})
    g1 = s2.entities["g1"]
    assert g1.status == "wounded" and g1.pinned
    assert unit_ap(g1, cfg) == 0


def test_k4_covered_hit_does_not_count_towards_h2():
    rows = [r.strip() for r in ROOM.strip("\n").split("\n")]
    rows[1] = "#..G..#"
    rows[4] = "#L.1..#"
    s, cfg = scenario("\n".join(rows))
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 4)), None, None), "l": (Shoot((3, 4)), None, None)})
    g1 = s2.entities["g1"]
    assert g1.status == "wounded"  # the flanking hit wounds, the covered one pins
    assert g1.pinned
    assert "killed" not in kinds(ev)


def test_k4_grenade_ignores_cover():
    # From (1, 1) a shot at g1 would be covered by the low wall; a blast next to it is not.
    s, cfg = room_with("G", (1, 1))
    assert covered(s, (1, 1), (3, 4)) == (3, 3)
    s2, ev = run(s, cfg, crew={"g": (Throw((2, 4)), None, None)})
    assert "detonated" in kinds(ev)
    assert s2.entities["g1"].status == "wounded"
    assert not s2.entities["g1"].pinned


def test_cover_switch_off_restores_wounds():
    s, cfg = scenario(
        """
        #########
        #G..._1.#
        #########
    """,
        rules={"cover": False},
    )
    s2, ev = run(s, cfg, crew={"g": (Shoot((6, 1)), None, None)})
    assert s2.entities["g1"].status == "wounded"
    assert "pinned" not in kinds(ev)


def test_k5_low_wall_blocks_movement_not_sight_and_stays_in_the_room():
    s, cfg = scenario("""
        #########
        #G..._1.#
        #########
    """)
    assert can_see(s, (1, 1), (6, 1), cfg.rules)
    assert s.air_tile((5, 1))
    room = next(r for r in s.map.rooms.values() if (1, 1) in r)
    assert (5, 1) in room and (6, 1) in room
    s2, _ = run(s, cfg, guard={"g1": (Move(((5, 1), (4, 1))), None, None)})
    assert s2.entities["g1"].pos == (6, 1)


# K4: cover saves a unit once. Hollow Vault playtest (seed 1003800793, turns 4 to 17):
# a 1-HP guard at (6, 7), covered by the wall beside the dock door, took nine
# covered hits and was only ever pinned, while it shot back every turn.
def test_k4_covered_hit_on_a_unit_pinned_last_turn_wounds():
    s, cfg = room_with("G", (3, 1))
    s2, _ = run(s, cfg, crew={"g": (Shoot((3, 4)), None, None)})
    assert s2.entities["g1"].status == "ok" and s2.entities["g1"].pinned
    s3, ev = run(s2, cfg, crew={"g": (Shoot((3, 4)), None, None)})
    g1 = s3.entities["g1"]
    assert g1.status == "wounded"
    hit = next(e for e in ev if e.kind.value == "hit")
    assert hit.data["cover"] == (3, 3) and hit.data["pinned"] is True
    assert "pinned" not in kinds(ev)


def test_k4_covered_hit_later_in_the_same_turn_wounds():
    s, cfg = room_with("G", (3, 1))
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 4)), Shoot((3, 4)), None)})
    assert s2.entities["g1"].status == "wounded"
    assert kinds(ev).count("pinned") == 1


def test_k4_a_pin_wears_off_after_a_quiet_turn():
    s, cfg = room_with("G", (3, 1))
    s2, _ = run(s, cfg, crew={"g": (Shoot((3, 4)), None, None)})
    s3, _ = run(s2, cfg)  # nobody shoots: still pinned down this turn, then it ends
    assert not s3.entities["g1"].pinned
    s4, _ = run(s3, cfg, crew={"g": (Shoot((3, 4)), None, None)})
    assert s4.entities["g1"].status == "ok" and s4.entities["g1"].pinned
