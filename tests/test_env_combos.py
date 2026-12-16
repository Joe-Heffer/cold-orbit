"""Environment combinations from the design brief (issue #152).

Each test sets up one pairing from the “Should combine with” column of the
environment table in `docs/design-brief.md` on purpose, from a fresh mission
start, using only the crew’s planned actions. It then records the setup cost
(beats spanned, AP spent, crew used) and the payoff, and checks a control run
without the setup to show the payoff comes from the combination.

The results are tabulated in `docs/resolution-rules.md` (“Environment
combinations”). Every run is also recorded as a replay and re-verified; set
`COLD_ORBIT_COMBO_REPLAYS=DIR` to save them for `cold-orbit replay view`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pytest
from helpers import scenario_with_source

from cold_orbit import replay
from cold_orbit.ai.guards import GuardAI
from cold_orbit.engine.actions import (
    Interact,
    Move,
    Plan,
    PlantDecoy,
    Shoot,
    Shove,
    Throw,
    costs_ap,
)
from cold_orbit.engine.events import Event
from cold_orbit.engine.resolve import resolve_turn
from cold_orbit.engine.state import GameState
from cold_orbit.engine.view import make_view
from cold_orbit.game import GameRecord, TurnRecord

AI = "ai"  # guard plan placeholder: let the guard bot plan from its own view


@dataclass(frozen=True)
class Cost:
    setup_beats: int  # first to last setup beat, inclusive
    ap: int  # AP the crew spent on setup
    crew: tuple[str, ...]  # crew members who took part


# One turn of the script: the crew plan, then the guard plan or a guard policy name.
Turns = list[tuple[Plan, Plan | str]]


@dataclass
class Played:
    state: GameState
    events: list[Event]
    record: GameRecord
    beats: int

    def abs_beat(self, e: Event) -> int:
        return int((e.turn - 1) * self.beats + e.beat)

    def first(self, kind: str, **match) -> Event | None:
        for e in self.events:
            if e.kind.value == kind and all(getattr(e, k) == v for k, v in match.items()):
                return e
        return None


def play(
    name: str,
    layout: str,
    turns: Turns,
    circuits: dict | None = None,
) -> Played:
    """Run the turns from a fresh start, record a replay and check it re-runs exactly."""
    state, cfg, source = scenario_with_source(layout, circuits=circuits)
    rec = GameRecord(
        map_name=f"combo-{name}",
        map_source=source,
        cfg=cfg,
        policies={"crew": "scripted", "guard": "scripted"},
        seed=0,
        setup_events=[],
    )
    events: list[Event] = []
    for crew, guard in turns:
        if guard == AI:
            guard = GuardAI(0, cfg).plan(make_view(state, "guard", cfg))
        plans = {"crew": crew, "guard": guard}
        turn = state.turn
        state, evs = resolve_turn(state, plans, cfg)
        rec.turns.append(TurnRecord(turn, plans, evs))
        events.extend(evs)
    rec.outcome = state.outcome
    data = replay.record_to_dict(rec)
    ok, msg = replay.verify(data)
    assert ok, msg
    out = os.environ.get("COLD_ORBIT_COMBO_REPLAYS")
    if out:
        replay.save(data, Path(out) / f"{name}.json.gz")
    return Played(state, events, rec, cfg.rules.beats)


def setup_cost(turns: Turns, beats: int = 3) -> Cost:
    slots = [
        ((t * beats) + b + 1, uid)
        for t, (crew, _guard) in enumerate(turns)
        for uid, plan in crew.items()
        for b, a in enumerate(plan)
        if costs_ap(a)
    ]
    first = min(b for b, _ in slots)
    last = max(b for b, _ in slots)
    return Cost(last - first + 1, len(slots), tuple(sorted({u for _, u in slots})))


def status(p: Played, uid: str) -> str:
    return str(p.state.entities[uid].status)


def caused(p: Played, effect: Event, cause: Event) -> bool:
    """True when `cause` is an ancestor of `effect` through `caused_by` links."""
    by_id = {e.id: e for e in p.events}
    todo, seen = list(effect.caused_by), set()
    while todo:
        i = todo.pop()
        if i == cause.id:
            return True
        if i in seen or i not in by_id:
            continue
        seen.add(i)
        todo.extend(by_id[i].caused_by)
    return False


# ----- gravity off -----------------------------------------------------------
GRAVITY_SHOVE = """
##########
#V.......#
#E.L1....#
##########
"""


def test_gravity_off_and_shove():
    """Gravity off + shove: a one-square shove becomes a drift into the far wall,
    and the impact wounds the guard at the start of the next turn."""
    turns: Turns = [({"e": (Interact("gravity", "off"), None, None), "l": (None, Shove((1, 0)), None)}, {}), ({}, {})]
    p = play("gravity-shove", GRAVITY_SHOVE, turns)
    assert setup_cost(turns) == Cost(2, 2, ("e", "l"))
    hit = p.first("collided", actor="g1")
    assert hit is not None and p.abs_beat(hit) == 4
    assert caused(p, hit, p.first("shoved"))
    assert status(p, "g1") == "wounded"
    # Control: with gravity on the shove moves the guard one square and nothing more.
    c = play("gravity-shove-control", GRAVITY_SHOVE, [({"l": (None, Shove((1, 0)), None)}, {}), ({}, {})])
    assert c.state.entities["g1"].pos == (5, 2) and status(c, "g1") == "ok"


GRAVITY_GRENADE = """
##############
#............#
#.G.........1#
#............#
#V.E.........#
##############
"""


def test_gravity_off_and_grenade():
    """Gravity off + grenade: a grenade thrown at full range keeps flying and
    goes off beside a guard twice the throw range away."""
    turns: Turns = [({"e": (Interact("gravity", "off"), None, None), "g": (None, Throw((7, 2)), None)}, {})]
    p = play("gravity-grenade", GRAVITY_GRENADE, turns)
    assert setup_cost(turns) == Cost(2, 2, ("e", "g"))
    det = p.first("detonated")
    assert det is not None and det.pos == (11, 2) and p.abs_beat(det) == 2
    assert status(p, "g1") == "wounded"
    c = play("gravity-grenade-control", GRAVITY_GRENADE, [({"g": (None, Throw((7, 2)), None)}, {})])
    det = c.first("detonated")
    assert det is not None and det.pos == (7, 2) and status(c, "g1") == "ok"


GRAVITY_VENT = """
############
#V..#.1....W
#.EG+......#
############
"""


def test_gravity_off_and_venting():
    """Gravity off + window broken: the air runs out while the guard is still a
    square from the breach. With gravity on it stops there; with gravity off the
    pull left it moving and it drifts out. The payoff needs the guard near the
    edge of `vent_reach` in a room that drains within about two beats."""
    turns: Turns = [
        ({"e": (Interact("gravity", "off"), None, None), "g": (Shoot((11, 1)), Interact("D1", "closed"), None)}, {}),
    ]
    p = play("gravity-vent", GRAVITY_VENT, turns)
    assert setup_cost(turns) == Cost(2, 3, ("e", "g"))
    out = p.first("ejected", target="g1")
    assert out is not None and p.abs_beat(out) <= 3
    assert status(p, "g1") == "gone"
    assert all(status(p, u) == "ok" for u in ("e", "g"))
    c = play("gravity-vent-control", GRAVITY_VENT, [({"g": (Shoot((11, 1)), Interact("D1", "closed"), None)}, {})])
    assert c.first("ejected") is None and c.state.entities["g1"].pos == (10, 1)


# ----- windows and doors -----------------------------------------------------
SEALED_DOOR = """
#W###########
#...........#
#.......1...#
####+########
#V.EG.......#
#############
"""


def test_window_broken_and_sealed_door_protects_crew():
    """Window broken + door sealed: the gunner vents the guard’s room through
    the doorway, then shuts the door. The guard suffocates next turn while the
    crew keep their air; left open, the whole station vents and both sides die."""
    turns: Turns = [({"g": (Shoot((1, 0)), Interact("D1", "closed"), None)}, {}), ({}, AI)]
    p = play("window-sealed-door", SEALED_DOOR, turns)
    assert setup_cost(turns) == Cost(2, 2, ("g",))
    dead = p.first("killed", target="g1")
    assert dead is not None and p.abs_beat(dead) == 6
    assert caused(p, dead, p.first("window_broken"))
    assert all(status(p, u) == "ok" for u in ("e", "g"))
    c = play("window-sealed-door-control", SEALED_DOOR, [({"g": (Shoot((1, 0)), None, None)}, {}), ({}, AI)])
    assert all(status(c, u) == "dead" for u in ("e", "g", "g1"))
    assert c.state.outcome == "guard_win"


TRAP = """
#W##########
#..........#
#........1.#
####+####+##
#K.EG#.....#
############
"""
# The guard bot does not react to venting (see the tuning log), so the guard’s
# escape is scripted: run for the side room, then shut its door behind it.
ESCAPE: Plan = {"g1": (None, Move(((9, 3), (9, 4), (8, 4))), Interact("D2", "closed"))}


def test_door_sealed_traps_guard_in_vented_room():
    """Door sealed + trapping: the engineer shuts the side room from the door
    control as the gunner breaks the window, so the guard cannot run for air."""
    turns: Turns = [
        (
            {
                "e": (Interact("D2", "closed"), None, None),
                "g": (Shoot((1, 0)), Interact("D1", "closed"), None),
            },
            ESCAPE,
        ),
        ({}, {}),
    ]
    p = play("door-trap", TRAP, turns)
    assert setup_cost(turns) == Cost(2, 3, ("e", "g"))
    dead = p.first("killed", target="g1")
    assert dead is not None and p.abs_beat(dead) == 5
    assert all(status(p, u) == "ok" for u in ("e", "g"))
    # Control: without the trap the guard reaches the side room and keeps its air.
    c = play(
        "door-trap-control",
        TRAP,
        [({"g": (Shoot((1, 0)), Interact("D1", "closed"), None)}, ESCAPE), ({}, {})],
    )
    assert c.state.entities["g1"].pos == (8, 4) and status(c, "g1") == "ok"


# ----- power -----------------------------------------------------------------
DARK_ROOM = """
##############
#............#
#......1.....#
#............#
#............#
#PES.........#
##############
"""


def _power_decoy(name: str, power: bool, decoy: bool) -> tuple[Played, list]:
    crew: Plan = {}
    if power:
        crew["e"] = (Interact("power:main", "off"), None, None)
    if decoy:
        crew["s"] = (None, PlantDecoy((8, 3)), None)
    turns: Turns = [(crew, {}), ({}, AI), ({}, AI)]
    return play(name, DARK_ROOM, turns, circuits={"main": (["r1"], (1, 5))}), turns


def test_power_cut_and_decoy():
    """Power cut + decoy: in the dark the guard bot follows the decoy and finds
    nobody. Power cut alone, it walks to the crew’s last known squares and
    shoots; decoy alone, it can still see the crew and shoots at once."""
    p, turns = _power_decoy("power-decoy", True, True)
    assert setup_cost(turns) == Cost(2, 2, ("e", "s"))
    assert p.first("decoy_placed") is not None
    assert p.first("shot") is None
    assert all(status(p, u) == "ok" for u in ("e", "s"))
    for name, power, decoy in (("power-only", True, False), ("decoy-only", False, True)):
        c, _ = _power_decoy(name, power, decoy)
        assert c.first("killed") is not None, name


# ----- coolant pipe and ice dust ---------------------------------------------
def test_pipe_and_shove_do_not_combine_yet():
    """Coolant pipe broken + shove: the brief pairs them, but ice only makes a
    runner slide (M8). A guard shoved onto ice moves one square and stops. This
    test pins that gap; see the open question in docs/resolution-rules.md."""
    layout = """
        ###~####
        #......#
        #...1L.#
        #.G....#
        ########
    """
    turns: Turns = [({"g": (Shoot((3, 0)), None, None), "l": (None, Shove((-1, 0)), None)}, {})]
    p = play("pipe-shove", layout, turns)
    assert setup_cost(turns) == Cost(2, 2, ("g", "l"))
    assert (3, 2) in p.state.ice
    assert p.first("shoved") is not None and p.first("ice_slid") is None
    assert p.state.entities["g1"].pos == (3, 2)


DUST = """
##########
#.....#..#
#G....*1.#
#.....#2.#
##########
"""


def test_ice_dust_and_spark():
    """Ice dust + spark: a second shot through the cloud ignites it and hits a
    guard the gunner cannot see round the corner."""
    turns: Turns = [({"g": (Shoot((6, 2)), Shoot((7, 2)), None)}, {})]
    p = play("dust-spark", DUST, turns)
    assert setup_cost(turns) == Cost(2, 2, ("g",))
    ign = p.first("ignited")
    assert ign is not None and p.abs_beat(ign) == 2
    assert status(p, "g1") == "dead" and status(p, "g2") == "wounded"
    c = play("dust-spark-control", DUST.replace("*", "."), [({"g": (Shoot((7, 2)), Shoot((7, 2)), None)}, {})])
    assert status(c, "g1") == "dead" and status(c, "g2") == "ok"


def test_ice_dust_and_grenade():
    """Ice dust + grenade: a grenade short of both guards ignites the cloud,
    which reaches them both."""
    turns: Turns = [({"g": (Shoot((6, 2)), Throw((5, 2)), None)}, {})]
    p = play("dust-grenade", DUST, turns)
    assert setup_cost(turns) == Cost(2, 2, ("g",))
    ign = p.first("ignited")
    assert ign is not None and caused(p, ign, p.first("detonated"))
    assert status(p, "g1") == "wounded" and status(p, "g2") == "wounded"
    c = play("dust-grenade-control", DUST.replace("*", "."), [({"g": (None, Throw((5, 2)), None)}, {})])
    assert all(status(c, u) == "ok" for u in ("g1", "g2"))


@pytest.mark.parametrize("partner", ["torches (power cut)", "heat (coolant pipe)"])
def test_brief_pairings_without_a_mechanic(partner):
    """The brief also pairs power cuts with torches and coolant with heat. The
    engine has neither, so there is nothing to set up: recorded as gaps."""
    from cold_orbit.engine.actions import ACTION_TYPES
    from cold_orbit.engine.events import EK

    words = ("torch", "heat", "melt")
    assert not any(w in n.lower() for n in ACTION_TYPES for w in words)
    assert not any(w in k.value for k in EK for w in words)
