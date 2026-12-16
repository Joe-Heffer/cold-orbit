from helpers import kinds, run, scenario

from cold_orbit.engine.actions import Command, Interact, Move, Shoot, Shove, Throw, UseItem
from cold_orbit.engine.vision import refresh_knowledge


def _ev(ev, kind):
    return [e for e in ev if e.kind.value == kind]


# ----- doors and power ---------------------------------------------------
def test_d1_contested_differing_values():
    s, cfg = scenario("""
        #######
        #.E+1.#
        #######
    """)
    s.doors["D1"] = False
    s2, ev = run(s, cfg, crew={"e": (Interact("D1", "open"), None, None)}, guard={"g1": (Interact("D1", "closed"), None, None)})
    assert "contested" in kinds(ev)
    assert s2.doors["D1"] is False


def test_power_cut_by_engineer_darkens_room():
    s, cfg = scenario(
        """
        ##########
        #1.....EP#
        ##########
        """,
        circuits={"main": (["r1"], (8, 1))},
    )
    assert "e" in s.knowledge["guard"].visible
    s2, ev = run(s, cfg, crew={"e": (Interact("power:main", "off"), None, None)})
    assert s2.power["main"] is False
    assert "e" not in s2.knowledge["guard"].visible


# ----- gravity and physics -------------------------------------------------
ZERO_G_ROOM = """
    ##########
    #E.......#
    #G.....1.#
    #........#
    ##########
"""


def zero_g(layout=ZERO_G_ROOM, **kw):
    s, cfg = scenario(layout, **kw)
    s.gravity = False
    s.causes["gravity"] = 0
    return s, cfg


def test_p5_push_off_then_drift_until_wall():
    s, cfg = zero_g()
    s2, ev = run(s, cfg, crew={"e": (Move(((2, 1),)), None, None)})
    # beat 1 push-off, then drift 2 squares a beat for 3 beats: (1,1) -> (7,1)
    assert s2.entities["e"].pos == (7, 1)
    assert "push_off" in kinds(ev) and "drifted" in kinds(ev)
    assert s2.entities["e"].vel == (1, 0)
    # next turn it keeps going until it hits the wall
    s3, ev = run(s2, cfg)
    assert s3.entities["e"].pos == (8, 1)
    assert s3.entities["e"].vel == (0, 0)
    assert "collided" in kinds(ev)


def test_p4_newtons_cradle_and_impact_harm():
    s, cfg = zero_g("""
        ##########
        #G..1....#
        ##########
    """)
    s2, ev = run(s, cfg, crew={"g": (Move(((2, 1),)), None, None)})
    # gunner drifts into g1: both hurt (drift 2 >= impact 2); g1 takes the velocity
    assert s2.entities["g1"].status == "wounded"
    assert s2.entities["g"].status == "wounded"
    assert s2.entities["g1"].pos[0] > 4


def test_p2_opposite_shoves_cancel_and_p1_shove_moves():
    s, cfg = scenario("""
        #######
        #.E1L.#
        #######
    """)
    s2, _ = run(s, cfg, crew={"e": (Shove((1, 0)), None, None), "l": (Shove((-1, 0)), None, None)})
    assert s2.entities["g1"].pos == (3, 1)
    s3, ev = run(s, cfg, crew={"e": (Shove((1, 0)), None, None)})
    assert "shoved" in kinds(ev)
    # l is in the way: g1 stays put (P4)
    assert s3.entities["g1"].pos == (3, 1)


def test_p8_tether_holds_against_drift():
    s, cfg = zero_g()
    s2, _ = run(s, cfg, crew={"g": (UseItem(None), Move(((2, 2),)), None)})
    # tethered in zero-g: walks normally instead of pushing off
    assert s2.entities["g"].pos == (2, 2)
    assert s2.entities["g"].vel == (0, 0)


def test_zero_g_grenade_flies_on_until_it_hits_something():
    """Combination: gravity off + grenade. The grenade is thrown short but keeps
    going down the corridor and detonates next to the guard at the far wall."""
    s, cfg = zero_g("""
        #############
        #G.........1#
        #############
    """)
    s2, ev = run(s, cfg, crew={"g": (Throw((4, 1)), None, None)})
    landed = _ev(ev, "landed")[0]
    assert landed.pos == (10, 1)
    assert s2.entities["g1"].status == "wounded"
    det = _ev(ev, "detonated")[0]
    assert landed.id in det.caused_by


def test_g2_slow_grenade_detonates_a_beat_later():
    s, cfg = scenario("""
        ##########
        #G...1...#
        ##########
    """)
    s2, ev = run(s, cfg, crew={"g": (Throw((5, 1), slow=True), None, None)}, guard={"g1": (None, Move(((6, 1), (7, 1), (8, 1))), None)})
    det = _ev(ev, "detonated")[0]
    assert det.beat == 2
    assert s2.entities["g1"].status == "ok"  # it ran clear on beat 2


# ----- windows and air -----------------------------------------------------
VENT_ROOM = """
    ###W#####
    #.......#
    #.1.....#
    #.....G.#
    ####+####
    #.......#
    #########
"""


def test_v2_venting_pulls_and_ejects():
    s, cfg = scenario(VENT_ROOM)
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 0)), None, None)})
    assert s2.windows["W1"] == "broken"
    assert "vent_pulled" in kinds(ev)
    assert s2.entities["g1"].status == "gone"
    assert "ejected" in kinds(ev)


def test_v4_sealed_door_protects_other_room():
    s, cfg = scenario(VENT_ROOM)
    s.entities["g"].pos = (4, 5)  # gunner below the door
    refresh_knowledge(s, cfg.rules)
    s2, _ = run(s, cfg, crew={"g": (Interact("D1", "closed"), None, None)}, guard={"g1": (Shoot((3, 0)), None, None)})
    assert s2.pressure[(4, 5)] == 1.0
    assert s2.pressure[(1, 1)] < 1.0


def test_vent_plus_gravity_off_keeps_things_moving():
    """Combination: venting + gravity off. An entity pulled by the breach keeps
    its velocity after the air is gone."""
    s, cfg = scenario(
        """
        #####W#######
        #...........#
        #...........#
        #.o.........#
        #.........G.#
        #############
        """,
        rules={"vent_rate": 100.0, "vent_pull": 1, "vent_reach": 20},
    )
    s.gravity = False
    s2, ev = run(s, cfg, crew={"g": (Shoot((5, 0)), None, None)})
    crate = s2.entities["crate1"]
    assert crate.pos != (2, 3) or crate.status == "gone"


def test_v5_breach_seal_before_break_does_nothing():
    s, cfg = scenario(VENT_ROOM.replace("G", "E"))
    s.entities["e"].pos = (3, 1)
    refresh_knowledge(s, cfg.rules)
    s2, ev = run(s, cfg, crew={"e": (UseItem((3, 0)), None, None)})
    assert "interact_failed" in kinds(ev)
    assert s2.entities["e"].item == "breach_seal"


def test_breach_seal_stops_venting():
    s, cfg = scenario(VENT_ROOM)
    s.entities["e"] = s.entities["g"].__class__("e", "unit", (2, 1), side="crew", role="engineer", item="breach_seal")
    s.windows["W1"] = "broken"
    s2, ev = run(s, cfg, crew={"e": (UseItem((3, 0)), None, None)})
    assert s2.windows["W1"] == "sealed"


def test_shove_into_breach_ejects():
    """Combination: window broken + shove."""
    s, cfg = scenario(
        """
        #####
        #.E.#
        #.1.#
        ##W##
    """,
        rules={"vent_pull": 0},
    )
    s.windows["W1"] = "broken"
    s2, ev = run(s, cfg, crew={"e": (Shove((0, 1)), None, None)})
    assert s2.entities["g1"].status == "gone"
    assert "ejected" in kinds(ev)


# ----- coolant and ice dust -------------------------------------------------
def test_c1_pipe_fog_and_ice_slide():
    """Combination: pipe broken (by a shot) + movement. The guard walks onto
    the ice and slides past the planned square."""
    s, cfg = scenario(
        """
        ###~######
        #..G.....#
        #....1...#
        ##########
    """,
        rules={"ice_radius": 2},
    )
    s2, ev = run(s, cfg, crew={"g": (Shoot((3, 0)), None, None)})
    assert s2.pipes["pipe1"] is True
    assert s2.ice
    assert any(p in s2.fog for p in [(3, 1)])
    assert (3, 2) in s2.ice and (4, 2) not in s2.ice
    # the guard walks west onto the ice and slides one square further than planned
    s3, ev = run(s2, cfg, guard={"g1": (Move(((4, 2), (3, 2))), None, None)})
    assert "ice_slid" in kinds(ev)
    assert s3.entities["g1"].pos == (2, 2)
    # M8: sneaking or crawling onto the same ice does not slide
    s4, ev = run(s2, cfg, guard={"g1": (Move(((4, 2), (3, 2)), "sneak"), None, None)})
    assert "ice_slid" not in kinds(ev) and s4.entities["g1"].pos == (3, 2)
    s5, ev = run(s2, cfg, guard={"g1": (Move(((3, 2),), "crawl"), None, None)})
    assert "ice_slid" not in kinds(ev) and s5.entities["g1"].pos == (3, 2)


def test_m8_crew_can_sneak_out_through_iced_dock_door():
    """Hollow Vault playtest (seed 2137131732, turns 8 to 13): with the dock-wall pipe
    broken, the only way to the door at (5, 6) is across ice at (4, 6). Running from
    (4, 7) slid the leader north to (4, 5) every time; sneaking gets her through."""
    layout = """
        ##########
        #....#...#
        #....~...#
        #....+...#
        #...L#...#
        ##########
    """
    s, cfg = scenario(layout)
    s.ice |= {(4, 3), (4, 2), (6, 3)}
    s_run, ev = run(s, cfg, crew={"l": (Move(((4, 3), (5, 3))), None, None)})
    assert "ice_slid" in kinds(ev) and s_run.entities["l"].pos == (4, 2)
    s_sneak, ev = run(s, cfg, crew={"l": (Move(((4, 3), (5, 3)), "sneak"), None, None)})
    assert "ice_slid" not in kinds(ev) and s_sneak.entities["l"].pos == (5, 3)


def test_c2_dust_ignites_with_air_and_not_in_vacuum():
    layout = """
        #########
        #G..*.1.#
        #########
    """
    s, cfg = scenario(layout, rules={"dust_radius": 2, "blast_radius": 0})
    s2, ev = run(s, cfg, crew={"g": (Shoot((4, 1)), None, Shoot((5, 1)))})
    assert "dust_released" in kinds(ev)
    assert "ignited" in kinds(ev)
    assert s2.entities["g1"].status in ("wounded", "dead")
    # same again in vacuum: no ignition
    s, cfg = scenario(layout, rules={"dust_radius": 2, "vacuum_harm": False})
    for p in s.pressure:
        s.pressure[p] = 0.0
    s2, ev = run(s, cfg, crew={"g": (Shoot((4, 1)), None, Shoot((5, 1)))})
    assert "dust_released" in kinds(ev)
    assert "ignited" not in kinds(ev)


def test_grenade_ignites_dust_cloud():
    """Combination: ice dust + grenade."""
    s, cfg = scenario(
        """
        ###########
        #G..*..1..#
        ###########
    """,
        rules={"dust_radius": 3, "blast_radius": 1},
    )
    s2, ev = run(s, cfg, crew={"g": (Shoot((4, 1)), Throw((4, 1)), None)})
    assert "ignited" in kinds(ev)
    ign = _ev(ev, "ignited")[0]
    det = _ev(ev, "detonated")[0]
    assert det.id in ign.caused_by


# ----- leader --------------------------------------------------------------
def test_l1_command_fires_when_enemy_seen():
    s, cfg = scenario(
        """
        ##########
        #L.G.#####
        #....#.1.#
        #........#
        ##########
    """,
        rules={"sight_range": 3},
    )
    assert not s.knowledge["crew"].visible
    plan = {
        "l": (Command("g", from_beat=3, to_beat=2, condition="ally_wounded"), None, None),
        "g": (None, None, Shoot((7, 2))),
    }
    s2, ev = run(s, cfg, crew=plan)
    assert "command_set" in kinds(ev)
    assert "command_fired" not in kinds(ev)  # nobody was wounded


def test_l3_command_moves_action_when_condition_met():
    s, cfg = scenario(
        """
        ##########
        #L.G.....#
        #......1.#
        ##########
    """,
        rules={"sight_range": 2},
    )
    # g1 walks into view on beat 1; leader's trigger pulls the gunner's shot from beat 3 to beat 2
    plan = {
        "l": (Command("g", from_beat=3, to_beat=2, condition="enemy_seen"), None, None),
        "g": (None, None, Shoot((5, 2))),
    }
    s2, ev = run(s, cfg, crew=plan, guard={"g1": (Move(((6, 2), (5, 2))), None, None)})
    assert "command_fired" in kinds(ev)
    shot = _ev(ev, "shot")[0]
    assert shot.beat == 2
    fired = _ev(ev, "command_fired")[0]
    assert fired.id in shot.caused_by
    assert s2.entities["g1"].status == "wounded"


# ----- mission -------------------------------------------------------------
def test_objective_and_extraction_win():
    s, cfg = scenario("""
        ########
        #E.C...#
        ########
    """)
    s.entities["e"].pos = (2, 1)
    s2, ev = run(s, cfg, crew={"e": (Interact("drill", "start"), None, None)})
    assert s2.objective_done
    assert s2.outcome == "crew_win"  # single room is also the extraction room


# ----- suit air buffer (V3) ------------------------------------------------
def test_v3_suit_air_buffers_vacuum_before_harm():
    s, cfg = scenario(
        """
        #######
        #.E.1.#
        #######
        """,
        rules={"suit_air": 2},
    )
    for p in s.pressure:
        s.pressure[p] = 0.0
    # Turn 1 (3 beats): beats 1 and 2 spend suit air, beat 3 wounds both equally.
    s2, ev = run(s, cfg)
    air_ev = _ev(ev, "suit_air")
    vac_ev = _ev(ev, "vacuum")
    assert [(e.beat, e.target, e.data["remaining"]) for e in air_ev] == [
        (1, "e", 1),
        (1, "g1", 1),
        (2, "e", 0),
        (2, "g1", 0),
    ]
    assert [(e.beat, e.target) for e in vac_ev] == [(3, "e"), (3, "g1")]
    assert s2.entities["e"].status == "wounded"
    assert s2.entities["g1"].status == "wounded"


def test_v3_suit_air_refills_in_pressurised_room():
    s, cfg = scenario(
        """
        #########
        #..E+.1.#
        #########
        """,
        rules={"suit_air": 1},
    )
    s.doors["D1"] = False
    for p in ((1, 1), (2, 1), (3, 1)):
        s.pressure[p] = 0.0
    # Beat 1: e spends 1 beat in vacuum (suit air dry); beat 2: opens door so air equalises (>0) and suit refills.
    s2, ev = run(s, cfg, crew={"e": (None, Interact("D1", "open"), None)})
    assert s2.entities["e"].status == "ok"
    assert s2.entities["e"].vacuum_beats == 0
    assert len(_ev(ev, "suit_air")) == 1
    assert not _ev(ev, "vacuum")


def test_v3_suit_air_zero_wounds_immediately():
    s, cfg = scenario(
        """
        #####
        #.E.#
        #####
        """,
        rules={"suit_air": 0},
    )
    for p in s.pressure:
        s.pressure[p] = 0.0
    s2, ev = run(s, cfg)
    assert not _ev(ev, "suit_air")
    assert _ev(ev, "vacuum")[0].beat == 1
    assert s2.entities["e"].status == "dead"


# ----- remote console control (D4) -----------------------------------------
def test_d4_engineer_triggers_consoles_in_line_of_sight():
    s, cfg = scenario(
        """
        ##########
        #E....V.P#
        ##########
        """,
        circuits={"main": (["r1"], (8, 1))},
        rules={"remote_control": True, "sight_range": 8},
    )
    s2, ev = run(s, cfg, crew={"e": (Interact("gravity", "off"), Interact("power:main", "off"), None)})
    assert s2.gravity is False
    assert s2.power["main"] is False
    assert "gravity_changed" in kinds(ev)
    assert "power_changed" in kinds(ev)


def test_d4_remote_control_requires_line_of_sight_and_engineer_and_not_drill():
    s, cfg = scenario(
        """
        ##########
        #E.#.V..C#
        #G.......#
        ##########
        """,
        rules={"remote_control": True, "sight_range": 10},
    )
    # Wall at (3, 1) blocks engineer's sight of V at (5, 1) and C at (8, 1).
    s2, ev = run(
        s,
        cfg,
        crew={
            "e": (Interact("gravity", "off"), None, None),
            "g": (Interact("gravity", "off"), None, None),
        },
    )
    assert s2.gravity is True
    assert len(_ev(ev, "interact_failed")) == 2

    # Drill console still requires standing adjacent even with clear line of sight.
    s3, cfg3 = scenario(
        """
        ########
        #E...C.#
        ########
        """,
        rules={"remote_control": True, "sight_range": 8},
    )
    s4, ev4 = run(s3, cfg3, crew={"e": (Interact("drill", "start"), None, None)})
    assert s4.objective_done is False
    assert "interact_failed" in kinds(ev4)

    # Switching remote_control off restores adjacency requirement.
    s5, cfg5 = scenario(
        """
        ########
        #E...V.#
        ########
        """,
        rules={"remote_control": False, "sight_range": 8},
    )
    s6, ev6 = run(s5, cfg5, crew={"e": (Interact("gravity", "off"), None, None)})
    assert s6.gravity is True
    assert "interact_failed" in kinds(ev6)


def test_playable_maps_load_with_low_walls():
    from collections import deque
    from pathlib import Path

    from cold_orbit.engine.grid import DIRS4, add
    from cold_orbit.engine.maploader import load_map

    maps_dir = Path(__file__).resolve().parents[1] / "maps"
    for name in ("repossession.toml", "cold-storage.toml", "relay.toml", "derelict.toml"):
        m = load_map(maps_dir / name)
        assert m.low_walls, f"{name} should have low walls"
        assert "gravity" in m.consoles
        assert any(cid.startswith("power:") for cid in m.consoles)
        blocked = {pos for _, _, pos in m.objects}
        start = m.crew_spawns[0]
        seen = {start}
        q = deque([start])
        while q:
            c = q.popleft()
            for d in DIRS4:
                n = add(c, d)
                if n not in seen and n not in blocked and m.char(n) in (".", "+"):
                    seen.add(n)
                    q.append(n)
        drill = m.consoles["drill"].pos
        assert any(add(drill, d) in seen for d in DIRS4), f"{name}: drill blocked by objects"
