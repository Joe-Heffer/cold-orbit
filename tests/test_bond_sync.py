"""Leader Bond/Sync heist cues (rules L5 to L7, engine/abilities.py BOND_ABILITIES)."""

from __future__ import annotations

from helpers import run, scenario

from cold_orbit.engine.actions import (
    Bank,
    Interact,
    Move,
    PlantCharge,
    Shoot,
    SyncOrder,
    Tag,
    action_from_dict,
    action_to_dict,
    validate_plan,
)
from cold_orbit.engine.events import COMBO_KINDS, EK

BREACH_ROOM = """
    ###########
    #...#.....#
    #.E.#..o1.#
    #.G.#.....#
    #.L.#.....#
    ###########
"""


def test_breach_and_clear_pierces_cover_and_links_causes():
    """Engineer plants breach charge Beat 1 -> wall blows Beat 2 -> Gunner fires Beat 3 through the hole."""
    s, cfg = scenario(BREACH_ROOM, rules={"accuracy": False, "cover": True, "bond_sync": True})
    # Wall at (4, 2) separates E at (2, 2) — wait, let's place E adjacent to wall at (3, 2)
    s.entities["e"].pos = (3, 2)
    s.entities["g"].pos = (2, 2)
    s.entities["l"].pos = (2, 4)
    # Guard g1 at (8, 2) behind crate at (7, 2) — covered from the west!
    assert s.entities["g1"].pos == (8, 2)

    # Without SyncOrder: Gunner shoots through the breached wall on Beat 3 -> guard is pinned behind crate
    base_plan = {
        "e": (PlantCharge((4, 2)), Move(((2, 3),)), None),
        "g": (None, None, Shoot((8, 2))),
        "l": (None, None, None),
    }
    s_base, ev_base = run(s, cfg, base_plan)
    assert any(e.kind == EK.WALL_BREACHED and e.pos == (4, 2) for e in ev_base)
    assert any(e.kind == EK.PINNED and e.target == "g1" for e in ev_base)
    assert s_base.entities["g1"].alive

    # With SyncOrder("breach_and_clear"): Gunner's Beat 3 shot syncs and wounds/kills through cover!
    sync_plan = {
        "e": (PlantCharge((4, 2)), Move(((2, 3),)), None),
        "g": (None, None, Shoot((8, 2))),
        "l": (SyncOrder("breach_and_clear"), None, None),
    }
    assert validate_plan(s, "crew", sync_plan, cfg) == []
    s_sync, ev_sync = run(s, cfg, sync_plan)

    ordered = [e for e in ev_sync if e.kind == EK.SYNC_ORDERED]
    breached = [e for e in ev_sync if e.kind == EK.WALL_BREACHED]
    synced = [e for e in ev_sync if e.kind == EK.BOND_SYNC]
    shots = [e for e in ev_sync if e.kind == EK.SHOT and e.actor == "g"]
    assert len(ordered) == 1 and ordered[0].data["cue"] == "breach_and_clear"
    assert len(breached) == 1
    assert len(synced) == 1
    assert synced[0].actor == "g" and synced[0].target == "e"
    assert ordered[0].id in synced[0].caused_by
    assert breached[0].id in synced[0].caused_by
    assert synced[0].id in shots[0].caused_by
    assert not any(e.kind == EK.PINNED and e.target == "g1" for e in ev_sync)
    assert s_sync.entities["g1"].status == "wounded" and s_sync.entities["g1"].hp == 1
    assert EK.BOND_SYNC in COMBO_KINDS


def test_breach_and_clear_triggers_on_door_open_and_adds_accuracy():
    layout = """
        ###########
        #...#.....#
        #.G.+.o.1.#
        #.E.#.....#
        #.L.#.....#
        ###########
    """
    s, cfg = scenario(layout, rules={"accuracy": True, "aim_base": 0.40, "aim_short_range": 10, "cover": False})
    s.doors["D1"] = False
    s.entities["e"].pos = (3, 3)
    s.entities["g"].pos = (2, 2)
    plan = {
        "l": (SyncOrder("breach_and_clear"), None, None),
        "e": (Interact("D1", "open"), None, None),
        "g": (Shoot((8, 2)), None, None),
    }
    assert validate_plan(s, "crew", plan, cfg) == []
    _, evs = run(s, cfg, plan)
    synced = [e for e in evs if e.kind == EK.BOND_SYNC]
    shots = [e for e in evs if e.kind == EK.SHOT and e.actor == "g"]
    assert len(synced) == 1
    # aim_base (0.40) + bond_aim_bonus (0.20) = 0.60
    assert shots[0].data["chance"] == 0.6


def test_pin_and_flank_syncs_scout_after_gunner_fires():
    layout = """
        ###########
        #.........#
        #.G...o1..#
        #.S.......#
        #.L.......#
        ###########
    """
    s, cfg = scenario(layout, rules={"accuracy": False, "cover": True})
    # Guard g1 at (7, 2) is covered from the west by crate at (6, 2)
    plan = {
        "l": (SyncOrder("pin_and_flank"), None, None),
        "g": (Shoot((7, 2)), None, None),
        "s": (None, Shoot((7, 2)), None),
    }
    assert validate_plan(s, "crew", plan, cfg) == []
    s2, evs = run(s, cfg, plan)
    synced = [e for e in evs if e.kind == EK.BOND_SYNC]
    assert len(synced) == 1
    assert synced[0].actor == "s" and synced[0].target == "g"
    assert synced[0].data["bond"] == "pin_and_flank"
    assert s2.entities["g1"].status == "wounded" and s2.entities["g1"].hp == 1


def test_mark_and_bank_syncs_gunner_against_tagged_guard():
    layout = """
        #########
        #.......#
        #.S...1.#
        #.G.....#
        #.L.....#
        #########
    """
    s, cfg = scenario(layout, rules={"accuracy": True, "aim_base": 0.40, "aim_short_range": 10, "cover": False})
    plan = {
        "l": (SyncOrder("mark_and_bank"), None, None),
        "s": (Tag("g1"), None, None),
        "g": (None, Bank((6, 0), (6, 2)), None),
    }
    assert validate_plan(s, "crew", plan, cfg) == []
    _, evs = run(s, cfg, plan)
    synced = [e for e in evs if e.kind == EK.BOND_SYNC]
    banks = [e for e in evs if e.kind == EK.BANK_SHOT and e.actor == "g"]
    assert len(synced) == 1
    assert synced[0].actor == "g" and synced[0].target == "s"
    assert synced[0].data["bond"] == "mark_and_bank"
    assert banks[0].data["chance"] == 0.6


def test_leader_killed_cancels_heist_cue():
    """L7: if the leader dies before the payoff beat, the active cue is cancelled."""
    layout = """
        #########
        #.......#
        #.G...1.#
        #.S.....#
        #.L...2.#
        #########
    """
    s, cfg = scenario(layout, rules={"accuracy": False, "cover": False})
    s.entities["l"].hp = 1  # one shot kills the leader on Beat 1
    crew_plan = {
        "l": (SyncOrder("pin_and_flank"), None, None),
        "g": (Shoot((6, 2)), None, None),
        "s": (None, Shoot((6, 4)), None),
    }
    guard_plan = {
        "g2": (Shoot((2, 4)), None, None),
    }
    s2, evs = run(s, cfg, crew_plan, guard_plan)
    assert not s2.entities["l"].alive
    assert not any(e.kind == EK.BOND_SYNC for e in evs)


def test_sync_order_validation_and_serialisation():
    s, cfg = scenario(BREACH_ROOM)
    act = SyncOrder("breach_and_clear")
    assert action_from_dict(action_to_dict(act)) == act

    # Unknown cue rejected
    errs = validate_plan(s, "crew", {"l": (SyncOrder("nope"), None, None)}, cfg)
    assert any("unknown heist cue" in e for e in errs)

    # Dead partner rejected
    s.entities["e"].status = "dead"
    s.entities["e"].hp = 0
    errs = validate_plan(s, "crew", {"l": (SyncOrder("breach_and_clear"), None, None)}, cfg)
    assert any("engineer" in e for e in errs)

    # Non-leader rejected
    errs = validate_plan(s, "crew", {"g": (SyncOrder("pin_and_flank"), None, None)}, cfg)
    assert any("command" in e for e in errs)

    # Disabled config rejected
    s2, cfg_off = scenario(BREACH_ROOM, rules={"bond_sync": False})
    errs = validate_plan(s2, "crew", {"l": (SyncOrder("breach_and_clear"), None, None)}, cfg_off)
    assert any("switched off" in e for e in errs)
