"""Edge-case coverage for engine actions, map loading, events and environment rules."""

from __future__ import annotations

import pytest
from helpers import kinds, run, scenario

from cold_orbit.engine.actions import (
    Aim,
    Bank,
    Command,
    Interact,
    Listen,
    Move,
    Overwatch,
    PlantCharge,
    PlantDecoy,
    Shoot,
    Shove,
    Stance,
    SyncOrder,
    Tag,
    Throw,
    UseItem,
    interact_requirement,
    validate_plan,
)
from cold_orbit.engine.events import EK, Event, describe
from cold_orbit.engine.maploader import MapError, parse_map
from cold_orbit.engine.state import CREW


# ----- environment & items ---------------------------------------------------
def test_gravity_on_clears_drift_and_redundant_on_is_noop():
    s, cfg = scenario(
        """
        #######
        #EV...#
        #.....#
        #######
        """,
    )
    s.gravity = False
    e = s.entities["e"]
    assert not s.gravity
    e.vel = (1, 0)
    s1, evs1 = run(s, cfg, crew={"e": (Interact("gravity", "on"), None, None)})
    assert s1.gravity is True
    assert s1.entities["e"].vel == (0, 0)
    assert "gravity_changed" in kinds(evs1)
    grav_ev = next(ev for ev in evs1 if ev.kind == EK.GRAVITY_CHANGED)
    assert grav_ev.data["on"] is True

    # Switching gravity "on" again while already on is a no-op.
    s2, evs2 = run(s1, cfg, crew={"e": (Interact("gravity", "on"), None, None)})
    assert s2.gravity is True
    assert "gravity_changed" not in kinds(evs2)


def test_power_on_sparks_ice_dust_and_redundant_on_is_noop():
    s, cfg = scenario(
        """
        #######
        #EP*..#
        #.....#
        #######
        """,
        circuits={"c1": (["r1"], (2, 1))},
    )
    # Turn power off first, spread ice dust on r1, then turn power back on.
    s.power["c1"] = False
    s.dust[(3, 1)] = 3
    s.causes["dust:3,1"] = 0
    s1, evs1 = run(s, cfg, crew={"e": (Interact("power:c1", "on"), None, None)})
    assert s1.power["c1"] is True
    assert "power_changed" in kinds(evs1)
    assert "ignited" in kinds(evs1)

    # Switching power "on" again while already on emits nothing.
    _s2, evs2 = run(s1, cfg, crew={"e": (Interact("power:c1", "on"), None, None)})
    assert "power_changed" not in kinds(evs2)


def test_medical_foam_treats_adjacent_wounded_ally_and_rejects_bad_targets():
    s, cfg = scenario(
        """
        #######
        #LE...#
        #.....#
        #######
        """
    )
    e_pos = s.entities["e"].pos
    l_pos = s.entities["l"].pos
    s.entities["e"].hp = 1
    s.entities["e"].status = "wounded"

    # Heal adjacent wounded ally.
    s1, evs1 = run(s, cfg, crew={"l": (UseItem(aim=e_pos), None, None)})
    assert "treated" in kinds(evs1)
    assert s1.entities["e"].status == "ok"
    assert s1.entities["e"].hp == s1.entities["e"].max_hp
    assert s1.entities["l"].item is None

    # No ally on empty adjacent square.
    empty_adj = (l_pos[0], l_pos[1] + 1)
    s_bad1, evs_bad1 = run(s, cfg, crew={"l": (UseItem(aim=empty_adj), None, None)})
    fail1 = next(ev for ev in evs_bad1 if ev.kind == EK.INTERACT_FAILED)
    assert fail1.data["reason"] == "no ally there"
    assert s_bad1.entities["l"].item == "medical_foam"

    # Unwounded ally cannot be treated.
    s.entities["e"].hp = s.entities["e"].max_hp
    s.entities["e"].status = "ok"
    s_bad2, evs_bad2 = run(s, cfg, crew={"l": (UseItem(aim=e_pos), None, None)})
    fail2 = next(ev for ev in evs_bad2 if ev.kind == EK.INTERACT_FAILED)
    assert fail2.data["reason"] == "not wounded"
    assert s_bad2.entities["l"].item == "medical_foam"


def test_leader_command_noise_in_area_none_and_named_room():
    # Two rooms separated by an open door: guard fires in r2 on beat 1 (emitting loud shot noise).
    layout = """
    ###########
    #L.G#....1#
    #...+.....#
    ###########
    """
    s, cfg = scenario(layout, rules={"telegraph": False})
    g1_pos = s.entities["g1"].pos
    crew_plan_any = {
        "l": (Command("g", from_beat=2, to_beat=3, condition="noise_in_area", area=None), None, None),
        "g": (None, Shoot(aim=g1_pos), None),
    }
    guard_plan = {"g1": (Shoot(aim=(g1_pos[0] - 1, g1_pos[1])), None, None)}

    # Guard firing on beat 1 creates noise; area=None fires for any heard noise.
    _, evs_any = run(s, cfg, crew=crew_plan_any, guard=guard_plan)
    assert "heard" in kinds(evs_any)
    assert "command_fired" in kinds(evs_any)

    # Named room r2 matches noise originating in r2.
    crew_r2 = {
        "l": (Command("g", from_beat=2, to_beat=3, condition="noise_in_area", area="r2"), None, None),
        "g": (None, Shoot(aim=g1_pos), None),
    }
    _, evs_r2 = run(s, cfg, crew=crew_r2, guard=guard_plan)
    assert "command_fired" in kinds(evs_r2)

    # Named room r1 does not match shot noise whose block lies strictly inside r2.
    s_wide, cfg_wide = scenario(
        """
        ##############
        #L..G#......1#
        #....+.......#
        ##############
        """,
        rules={"noise_cell": 2, "telegraph": False},
    )
    g1_wide = s_wide.entities["g1"].pos
    _, evs_r1 = run(
        s_wide,
        cfg_wide,
        crew={
            "l": (Command("g", from_beat=2, to_beat=3, condition="noise_in_area", area="r1"), None, None),
            "g": (None, Shoot(aim=g1_wide), None),
        },
        guard={"g1": (Shoot(aim=(g1_wide[0] - 1, g1_wide[1])), None, None)},
    )
    assert "heard" in kinds(evs_r1)
    assert "command_fired" not in kinds(evs_r1)


# ----- validation rejection matrix ------------------------------------------
def test_validate_plan_rejection_matrix():
    s, cfg = scenario(
        """
        #########
        #EGSL..1#
        #.......#
        #########
        """,
        rules={"accuracy": True, "stance": True, "overwatch": True, "flashbang": True, "bond_sync": True},
    )
    e = s.entities["e"]
    g = s.entities["g"]
    s_unit = s.entities["s"]
    l_unit = s.entities["l"]
    g1 = s.entities["g1"]

    # Unknown unit / wrong beat count / AP exceeded.
    assert any("not one of your units" in m for m in validate_plan(s, CREW, {"bogus": (None, None, None)}, cfg))
    assert any("exactly" in m for m in validate_plan(s, CREW, {"e": (None, None)}, cfg))
    assert any("AP" in m for m in validate_plan(s, CREW, {"e": (Listen(), Listen(), Listen())}, cfg))

    # Dead unit cannot take AP actions.
    s_dead = s.clone()
    s_dead.entities["e"].status = "dead"
    assert any("is dead" in m for m in validate_plan(s_dead, CREW, {"e": (Stance("crouch"), None, None)}, cfg))

    # Missing ability & unknown action object.
    assert any("ability" in m for m in validate_plan(s, CREW, {"g": (Tag("g1"), None, None)}, cfg))
    assert any("unknown action" in m for m in validate_plan(s, CREW, {"e": ("nope", None, None)}, cfg))

    # Move rejections.
    assert any("empty path" in m for m in validate_plan(s, CREW, {"e": (Move(path=()), None, None)}, cfg))
    assert any("gait" in m for m in validate_plan(s, CREW, {"e": (Move(path=(e.pos,), gait="sprint"), None, None)}, cfg))
    assert any("at most" in m for m in validate_plan(s, CREW, {"e": (Move(path=((2, 1), (3, 1), (4, 1), (5, 1))), None, None)}, cfg))
    assert any("not adjacent" in m for m in validate_plan(s, CREW, {"e": (Move(path=((4, 1),)), None, None)}, cfg))
    assert any("blocked" in m for m in validate_plan(s, CREW, {"e": (Move(path=((1, 0),)), None, None)}, cfg))

    cfg_no_stance = cfg.model_copy(
        update={
            "rules": cfg.rules.model_copy(
                update={"stance": False, "accuracy": False, "overwatch": False, "flashbang": False, "bond_sync": False}
            )
        }
    )
    assert any("stances" in m for m in validate_plan(s, CREW, {"e": (Move(path=((1, 2),), gait="sneak"), None, None)}, cfg_no_stance))
    assert any("stances" in m for m in validate_plan(s, CREW, {"e": (Stance("crouch"), None, None)}, cfg_no_stance))
    assert any("stance must" in m for m in validate_plan(s, CREW, {"e": (Stance("hover"), None, None)}, cfg))
    assert any("aiming" in m for m in validate_plan(s, CREW, {"g": (Aim(), None, None)}, cfg_no_stance))
    assert any("overwatch" in m for m in validate_plan(s, CREW, {"g": (Overwatch(aim=g1.pos), None, None)}, cfg_no_stance))
    assert any(
        "flashbangs are switched off" in m
        for m in validate_plan(s, CREW, {"l": (Throw(aim=(3, 1), flash=True), None, None)}, cfg_no_stance)
    )
    assert any(
        "heist cues are switched off" in m for m in validate_plan(s, CREW, {"l": (SyncOrder("pin_and_flank"), None, None)}, cfg_no_stance)
    )

    # Combat & bank checks.
    assert any("own square" in m for m in validate_plan(s, CREW, {"g": (Shoot(aim=g.pos), None, None)}, cfg))
    assert any("beyond shot range" in m for m in validate_plan(s, CREW, {"g": (Shoot(aim=(g.pos[0] + 50, g.pos[1])), None, None)}, cfg))
    assert any("own square" in m for m in validate_plan(s, CREW, {"g": (Overwatch(aim=g.pos), None, None)}, cfg))
    assert any("beyond shot range" in m for m in validate_plan(s, CREW, {"g": (Overwatch(aim=(g.pos[0] + 50, g.pos[1])), None, None)}, cfg))
    assert any("not a wall" in m for m in validate_plan(s, CREW, {"g": (Bank(bounce=(2, 2), aim=g1.pos), None, None)}, cfg))
    assert any("banked shot longer" in m for m in validate_plan(s, CREW, {"g": (Bank(bounce=(2, 0), aim=(30, 0)), None, None)}, cfg))

    # Throw variants & ammo exhaustion.
    assert any("cannot be slow" in m for m in validate_plan(s, CREW, {"l": (Throw(aim=(3, 1), slow=True, flash=True), None, None)}, cfg))
    s_empty = s.clone()
    s_empty.entities["l"].flashbangs = 0
    s_empty.entities["g"].grenades = 0
    s_empty.entities["g"].slow_grenades = 0
    s_empty.entities["s"].decoys = 0
    s_empty.entities["e"].charges = 0
    s_empty.entities["e"].item = None
    assert any("no flashbangs left" in m for m in validate_plan(s_empty, CREW, {"l": (Throw(aim=(3, 1), flash=True), None, None)}, cfg))
    assert any("no slow grenades left" in m for m in validate_plan(s_empty, CREW, {"g": (Throw(aim=(3, 1), slow=True), None, None)}, cfg))
    assert any("no grenades left" in m for m in validate_plan(s_empty, CREW, {"g": (Throw(aim=(3, 1)), None, None)}, cfg))
    assert any("beyond throw range" in m for m in validate_plan(s, CREW, {"g": (Throw(aim=(50, 1)), None, None)}, cfg))

    # Shove, Tag, Decoy, Charge, Item, Command, SyncOrder.
    assert any("eight directions" in m for m in validate_plan(s, CREW, {"e": (Shove(dir=(2, 0)), None, None)}, cfg))
    assert any("not in sight" in m for m in validate_plan(s, CREW, {"s": (Tag(target="ghost"), None, None)}, cfg))
    assert any("no decoys left" in m for m in validate_plan(s_empty, CREW, {"s": (PlantDecoy(aim=(3, 2)), None, None)}, cfg))
    assert any("beyond decoy range" in m for m in validate_plan(s, CREW, {"s": (PlantDecoy(aim=(50, 2)), None, None)}, cfg))
    assert any("no breach charges left" in m for m in validate_plan(s_empty, CREW, {"e": (PlantCharge(wall=(1, 0)), None, None)}, cfg))
    assert any("plain wall" in m for m in validate_plan(s, CREW, {"e": (PlantCharge(wall=(1, 2)), None, None)}, cfg))
    assert any("no escape item left" in m for m in validate_plan(s_empty, CREW, {"e": (UseItem(aim=(1, 0)), None, None)}, cfg))
    assert any("adjacent window" in m for m in validate_plan(s, CREW, {"e": (UseItem(aim=(2, 2)), None, None)}, cfg))
    assert any("throw range" in m for m in validate_plan(s, CREW, {"s": (UseItem(aim=(50, 1)), None, None)}, cfg))
    assert any("medical foam reaches" in m for m in validate_plan(s, CREW, {"l": (UseItem(aim=(7, 2)), None, None)}, cfg))
    assert any("not an ally" in m for m in validate_plan(s, CREW, {"l": (Command("g1", 2, 3, "enemy_seen"), None, None)}, cfg))
    assert any(
        "unknown room" in m for m in validate_plan(s, CREW, {"l": (Command("e", 2, 3, "noise_in_area", area="nowhere"), None, None)}, cfg)
    )
    assert any("must differ" in m for m in validate_plan(s, CREW, {"l": (Command("e", 2, 2, "enemy_seen"), None, None)}, cfg))
    assert any("unknown heist cue" in m for m in validate_plan(s, CREW, {"l": (SyncOrder("bad_cue"), None, None)}, cfg))
    # Verify non-empty valid unit slots didn't raise and check decoy/tag/use paths.
    assert "already carries" not in " ".join(validate_plan(s, CREW, {"e": (Stance("stand"), None, None)}, cfg))
    assert s_unit.pos != g1.pos and l_unit.pos != g1.pos


def test_interact_requirement_rejection_matrix():
    s, cfg = scenario(
        """
        #########
        #E+G.VPK#
        #.+S.$T.#
        #.+..C..#
        #########
        """,
        circuits={"c1": (["r1", "r2"], (6, 1))},
    )
    s.transmitter_job = "s"
    e = s.entities["e"]
    g = s.entities["g"]
    from cold_orbit.engine.state import Entity

    guard_unit = Entity("gx", "unit", g.pos, side="guard", role="patroller")

    assert "open or closed" in (interact_requirement(s, e, "D1", "ajar", (1, 1), cfg) or "")
    assert "must stand next to" in (interact_requirement(s, g, "D1", "closed", (3, 3), cfg) or "")
    assert "on or off" in (interact_requirement(s, e, "gravity", "half", (5, 1), cfg) or "")
    assert "only the engineer" in (interact_requirement(s, g, "gravity", "on", (5, 1), cfg) or "")
    cfg_no_remote = cfg.model_copy(update={"rules": cfg.rules.model_copy(update={"remote_control": False})})
    assert "must stand next to" in (interact_requirement(s, e, "gravity", "on", (1, 3), cfg_no_remote) or "")
    assert "on or off" in (interact_requirement(s, e, "power:c1", "dim", (6, 1), cfg) or "")
    assert "no console power:missing" in (interact_requirement(s, e, "power:missing", "on", (6, 1), cfg) or "")
    assert "only the engineer" in (interact_requirement(s, g, "power:c1", "off", (6, 1), cfg) or "")
    assert "drill takes start" in (interact_requirement(s, e, "drill", "stop", (5, 3), cfg) or "")
    assert "only the crew" in (interact_requirement(s, guard_unit, "drill", "start", (5, 3), cfg) or "")
    assert "must stand next to the drill" in (interact_requirement(s, e, "drill", "start", (1, 1), cfg) or "")
    assert "cache takes take" in (interact_requirement(s, e, "cache1", "open", (5, 2), cfg) or "")
    assert "only the crew" in (interact_requirement(s, guard_unit, "cache1", "take", (5, 2), cfg) or "")
    assert "must stand next to the cache" in (interact_requirement(s, e, "cache1", "take", (1, 1), cfg) or "")
    s.loot["cache1"] = "e"
    assert "empty" in (interact_requirement(s, e, "cache1", "take", (5, 2), cfg) or "")
    assert "takes plant" in (interact_requirement(s, s.entities["s"], "transmitter", "drop", (6, 2), cfg) or "")
    assert "who took" in (interact_requirement(s, e, "transmitter", "plant", (6, 2), cfg) or "")
    assert "must stand next to the transmitter" in (interact_requirement(s, s.entities["s"], "transmitter", "plant", (1, 1), cfg) or "")
    s.transmitter = "s"
    assert "already planted" in (interact_requirement(s, s.entities["s"], "transmitter", "plant", (6, 2), cfg) or "")
    assert "unknown feature" in (interact_requirement(s, e, "widget", "go", (1, 1), cfg) or "")


# ----- parse_map error paths --------------------------------------------------
BASE_VALID_MAP = """
name = "ok"
extraction_room = "r1"
crew_spawns = [[1, 1]]
layout = \"\"\"
######
#....#
#..C.#
######
\"\"\"
[rooms]
r1 = [1, 1]
"""


@pytest.mark.parametrize(
    ("toml_text", "match"),
    [
        (BASE_VALID_MAP.replace("#....#", "#...#"), "differs|differ"),
        (BASE_VALID_MAP.replace('name = "ok"', 'name = "ok"\nwidth = 99'), "wide"),
        (BASE_VALID_MAP.replace('name = "ok"', 'name = "ok"\nheight = 99'), "tall"),
        (BASE_VALID_MAP.replace("#....#", "#.?..#"), "unknown layout character"),
        (BASE_VALID_MAP.replace("######\n#....#", "#.####\n#....#"), "open square on the map edge"),
        (BASE_VALID_MAP.replace("r1 = [1, 1]", "r1 = [0, 0]"), "not a floor square"),
        (BASE_VALID_MAP + "r2 = [2, 1]\n", "already inside room"),
        (
            BASE_VALID_MAP.replace("#....#\n#..C.#", "#.#..#\n#.#C.#"),
            "floor squares outside any room",
        ),
        (BASE_VALID_MAP.replace('extraction_room = "r1"', 'extraction_room = "missing"'), "is not a room"),
        (
            BASE_VALID_MAP + '[circuits.bad]\nrooms = ["nope"]\n',
            "unknown room",
        ),
        (BASE_VALID_MAP.replace("#..C.#", "#.PC.#"), "not the console of any circuit"),
        (BASE_VALID_MAP.replace("#..C.#", "#.CC.#"), "more than one drill"),
        (
            BASE_VALID_MAP + '[circuits.c1]\nrooms = ["r1"]\nconsole = [1, 2]\n',
            "is not a P square",
        ),
        (
            """
name = "win"
extraction_room = "r1"
crew_spawns = [[1, 1]]
layout = \"\"\"
#######
#.....#
#..C..#
#######
###W###
#######
\"\"\"
[rooms]
r1 = [1, 1]
""",
            "does not face a room",
        ),
        (BASE_VALID_MAP.replace("crew_spawns = [[1, 1]]", "crew_spawns = [[0, 0]]"), "crew spawn"),
        (
            BASE_VALID_MAP + '[[guards]]\nid = "g1"\npos = [0, 0]\n',
            "guard g1 spawn",
        ),
        (
            BASE_VALID_MAP + '[[guards]]\nid = "g1"\npos = [2, 1]\npatrol = [[0, 0]]\n',
            "patrol point",
        ),
        (
            BASE_VALID_MAP + '[[guards]]\nid = "g1"\npos = [1, 1]\n',
            "share a square",
        ),
    ],
)
def test_parse_map_error_paths(toml_text, match):
    with pytest.raises(MapError, match=match):
        parse_map(toml_text)


def test_parse_map_door_and_unreachable_drill_errors():
    bad_door = """
name = "d"
extraction_room = "r1"
crew_spawns = [[1, 1]]
layout = \"\"\"
######
#.+C.#
#....#
######
\"\"\"
[rooms]
r1 = [1, 1]
"""
    with pytest.raises(MapError, match="does not join two rooms"):
        parse_map(bad_door)

    unreachable_drill = """
name = "u"
extraction_room = "r1"
crew_spawns = [[1, 1]]
layout = \"\"\"
#########
#...#...#
#...#.C.#
#########
\"\"\"
[rooms]
r1 = [1, 1]
r2 = [6, 1]
"""
    with pytest.raises(MapError, match="the drill console cannot be reached"):
        parse_map(unreachable_drill)


# ----- describe() over every EK ----------------------------------------------
def test_describe_covers_every_event_kind():
    variants: dict[EK, list[dict]] = {
        EK.MOVED: [{"from": (1, 1)}],
        EK.BLOCKED: [{"reason": "wall"}],
        EK.PUSH_OFF: [{"dir": (1, 0)}],
        EK.DRIFTED: [{"from": (1, 1)}],
        EK.COLLIDED: [{"with": "wall"}],
        EK.SHOVED: [{"dir": (0, 1)}],
        EK.VENT_PULLED: [{"from": (1, 1)}],
        EK.SHOT: [{"aim": (3, 1)}, {"aim": (3, 1), "lean": (2, 1)}],
        EK.BANK_SHOT: [{"bounce": (2, 0), "aim": (4, 1)}],
        EK.OVERWATCH_SET: [{"aim": (4, 1)}],
        EK.SHOT_MISSED: [{"chance": 0.65}],
        EK.THROWN: [{"aim": (3, 1)}, {"aim": (3, 1), "slow": True}, {"aim": (3, 1), "flash": True}],
        EK.STUNNED: [{"until_turn": 2, "until_beat": 1}],
        EK.STUN_DROPPED: [{"action": "Shoot"}],
        EK.PINNED: [{"cover": None}, {"cover": (2, 1)}],
        EK.STANCE_CHANGED: [{"to": "crouch"}, {"to": "other"}],
        EK.DOOR_CHANGED: [{"state": "closed"}],
        EK.DOOR_JAMMED: [{"by": "e"}],
        EK.GRAVITY_CHANGED: [{"on": True}, {"on": False}],
        EK.POWER_CHANGED: [{"on": True}, {"on": False}],
        EK.INTERACT_FAILED: [{"reason": "too far"}],
        EK.WALL_BREACHED: [{"hull": True}, {"hull": False}],
        EK.SUIT_AIR: [{"remaining": 2}, {"remaining": 1}, {"remaining": 0}],
        EK.NOISE: [{"noise": "shot"}],
        EK.HEARD: [{"side": "crew", "noise": "shot", "area": [0, 0, 2, 2]}],
        EK.SPOTTED: [{"side": "crew"}],
        EK.LOST_SIGHT: [{"side": "crew"}],
        EK.COMMAND_SET: [{"condition": "enemy_seen", "from_beat": 2, "to_beat": 3}],
        EK.COMMAND_FIRED: [{"to_beat": 3}],
        EK.SYNC_ORDERED: [{"label": "Pin and flank"}],
        EK.BOND_SYNC: [{"label": "Pin and flank"}],
        EK.MISSION_END: [{"outcome": "crew_win", "reason": "objective"}],
    }
    for kind in EK:
        payloads = variants.get(kind, [{}])
        for data in payloads:
            ev = Event(id=1, turn=1, beat=1, phase="test", kind=kind, actor="e", target="g1", pos=(1, 1), data=data)
            text = describe(ev)
            assert isinstance(text, str) and text.strip()
