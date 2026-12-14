"""Invariants checked with Hypothesis: determinism, purity and symmetry."""

from __future__ import annotations

import copy

from helpers import run, scenario
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from cold_orbit.engine.actions import Interact, Move, Overwatch, Shoot, Shove, Stance
from cold_orbit.engine.grid import DIRS8, add

ARENA = """
    ###W#######
    #.........#
    #.E..o..1.#
    #...###...#
    #.G.+.+.2.#
    #...###...#
    #.L.......#
    ##~########
"""


def _walk(state, start, steps):
    path = []
    p = start
    for d in steps:
        n = add(p, d)
        if not state.can_step(p, n):
            break
        path.append(n)
        p = n
    return tuple(path)


@st.composite
def plans(draw, state, side):
    out = {}
    floor = [p for p in state.map.floor_positions()]
    for u in state.units(side):
        slots = []
        for _ in range(3):
            kind = draw(st.sampled_from(["none", "move", "shoot", "overwatch", "shove", "door", "stance"]))
            if kind == "move":
                gait, reach = draw(st.sampled_from([("run", 3), ("sneak", 2), ("crawl", 1)]))
                steps = draw(st.lists(st.sampled_from(DIRS8), min_size=1, max_size=reach))
                path = _walk(state, u.pos, steps)
                slots.append(Move(path, gait) if path else None)
            elif kind == "stance":
                slots.append(Stance(draw(st.sampled_from(["stand", "crouch", "prone"]))))
            elif kind == "shoot":
                slots.append(Shoot(draw(st.sampled_from(floor + [(3, 0), (2, 7)]))))
            elif kind == "overwatch":
                aim = draw(st.sampled_from(floor))
                slots.append(Overwatch(aim) if aim != u.pos else None)
            elif kind == "shove":
                slots.append(Shove(draw(st.sampled_from(DIRS8))))
            elif kind == "door":
                slots.append(Interact(draw(st.sampled_from(["D1", "D2"])), draw(st.sampled_from(["open", "closed"]))))
            else:
                slots.append(None)
        # respect AP
        used = 0
        for i, a in enumerate(slots):
            if a is not None:
                used += 1
                if used > 2:
                    slots[i] = None
        out[u.id] = tuple(slots)
    return out


SETTINGS = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@SETTINGS
@given(st.data(), st.booleans())
def test_determinism_and_purity(data, gravity):
    s, cfg = scenario(ARENA)
    s.gravity = gravity
    crew = data.draw(plans(s, "crew"))
    guard = data.draw(plans(s, "guard"))
    before = copy.deepcopy(s.entities), dict(s.doors), dict(s.windows), dict(s.pressure)
    a, ev_a = run(s, cfg, crew, guard)
    b, ev_b = run(s, cfg, crew, guard)
    assert [e.to_dict() for e in ev_a] == [e.to_dict() for e in ev_b]
    assert {k: v.to_dict() for k, v in a.entities.items()} == {k: v.to_dict() for k, v in b.entities.items()}
    assert (s.entities, s.doors, s.windows, s.pressure) == before


@SETTINGS
@given(st.data(), st.booleans())
def test_no_solids_share_a_square_and_none_in_walls(data, gravity):
    s, cfg = scenario(ARENA)
    s.gravity = gravity
    for _ in range(3):
        s, _ = run(s, cfg, data.draw(plans(s, "crew")), data.draw(plans(s, "guard")))
        solid = [e.pos for e in s.entities.values() if e.solid]
        assert len(solid) == len(set(solid))
        for e in s.entities.values():
            if e.present and e.status != "dead":
                assert not s.blocks_move(e.pos), f"{e.id} inside a wall at {e.pos}"
        if s.outcome:
            break


SYM = """
    #########
    #..._...#
    #.A...B.#
    #.......#
    #########
"""


@SETTINGS
@given(st.data(), st.booleans())
def test_crew_guard_symmetry(data, gravity):
    """Swap which side owns each body: the physical outcome must be identical."""
    s1, cfg = scenario(SYM.replace("A", "E").replace("B", "1"))
    s2, _ = scenario(SYM.replace("A", "1").replace("B", "E"))
    for s in (s1, s2):
        s.gravity = gravity
    pa = data.draw(plans(s1, "crew"))["e"]
    pb = data.draw(plans(s1, "guard"))["g1"]
    r1, _ = run(s1, cfg, {"e": pa}, {"g1": pb})
    r2, _ = run(s2, cfg, {"e": pb}, {"g1": pa})
    def body(e):
        return e.pos, e.status, e.stance, e.pinned

    assert body(r1.entities["e"]) == body(r2.entities["g1"])
    assert body(r1.entities["g1"]) == body(r2.entities["e"])


@SETTINGS
@given(st.sampled_from(DIRS8), st.booleans(), st.booleans())
def test_object_and_unit_move_alike(direction, gravity, vent):
    """A crate and a guard in the same place react to shoves, drift and venting the same way."""
    layout = """
        ####W####
        #.......#
        #...E...#
        #...X...#
        #.......#
        #########
    """
    results = []
    for body in ("o", "1"):
        s, cfg = scenario(layout.replace("X", body), rules={"vacuum_harm": False})
        s.gravity = gravity
        if vent:
            s.windows["W1"] = "broken"
        d = (0, 1)
        r, _ = run(s, cfg, {"e": (Shove(d), None, None)})
        target = "crate1" if body == "o" else "g1"
        results.append((r.entities[target].pos, r.entities[target].status == "gone"))
    del direction
    assert results[0] == results[1]


@SETTINGS
@given(st.data(), st.booleans())
def test_crew_guard_symmetry_with_rolls_to_hit(data, gravity):
    """A7: rolls depend on squares, not on who owns a body, so symmetry holds with dice."""
    rules = {"accuracy": True, "aim_min": 0.5, "aim_max": 0.5}
    s1, cfg = scenario(SYM.replace("A", "E").replace("B", "1"), rules=rules, seed=7)
    s2, _ = scenario(SYM.replace("A", "1").replace("B", "E"), rules=rules, seed=7)
    for s in (s1, s2):
        s.gravity = gravity
    pa = data.draw(plans(s1, "crew"))["e"]
    pb = data.draw(plans(s1, "guard"))["g1"]
    r1, _ = run(s1, cfg, {"e": pa}, {"g1": pb})
    r2, _ = run(s2, cfg, {"e": pb}, {"g1": pa})
    assert (r1.entities["e"].pos, r1.entities["e"].status) == (r2.entities["g1"].pos, r2.entities["g1"].status)
    assert (r1.entities["g1"].pos, r1.entities["g1"].status) == (r2.entities["e"].pos, r2.entities["e"].status)


def _flash_cfg():
    """Both bodies carry a flashbang and share HP and aim, so only ownership differs."""
    from cold_orbit.config import Config, default_config

    data = default_config().model_dump()
    for name in ("engineer", "guard"):
        role = data["roles"][name]
        data["roles"][name] = {**role, "hp": 2, "aim_offset": 0.0, "flashbangs": 1,
                               "abilities": [*role["abilities"], "flashbang"]}
    data["rules"] = {**data["rules"], "accuracy": False}
    return Config.model_validate(data)


@SETTINGS
@given(st.data(), st.integers(1, 3))
def test_crew_guard_symmetry_with_flashbangs(data, flash_beat):
    """F7: stun belongs to the body. Each side throws a flashbang somewhere, then plays on."""
    from cold_orbit.engine.actions import Throw

    cfg = _flash_cfg()
    s1, _ = scenario(SYM.replace("A", "E").replace("B", "1"), cfg=cfg)
    s2, _ = scenario(SYM.replace("A", "1").replace("B", "E"), cfg=cfg)
    floor = s1.map.floor_positions()
    pa = list(data.draw(plans(s1, "crew"))["e"])
    pb = list(data.draw(plans(s1, "guard"))["g1"])
    pa[flash_beat - 1] = Throw(data.draw(st.sampled_from(floor)), flash=True)
    if sum(a is not None for a in pa) > 2:  # keep to 2 AP: drop the first other action
        pa[next(i for i, a in enumerate(pa) if a is not None and i != flash_beat - 1)] = None
    pa, pb = tuple(pa), tuple(pb)
    r1, _ = run(s1, cfg, {"e": pa}, {"g1": pb})
    r2, _ = run(s2, cfg, {"e": pb}, {"g1": pa})

    def body(e):
        return e.pos, e.status, e.stance, e.pinned, e.stunned

    assert body(r1.entities["e"]) == body(r2.entities["g1"])
    assert body(r1.entities["g1"]) == body(r2.entities["e"])


CACHE_ROOM = """
    #########
    #.$.._..#
    #.A...B.#
    #.......#
    #########
"""


@SETTINGS
@given(st.data())
def test_crew_guard_symmetry_noticing_an_emptied_cache(data):
    """I9: noticing an emptied cache reads the loot state and sight, never the side. Whoever
    emptied it (body A), the other body notices it the same way, wherever both move."""
    s1, cfg = scenario(CACHE_ROOM.replace("A", "E").replace("B", "1"))
    s2, _ = scenario(CACHE_ROOM.replace("A", "1").replace("B", "E"))
    for s, taker in ((s1, "e"), (s2, "g1")):
        s.loot["cache1"] = taker  # O3 lets only the crew take one, so empty it by hand
    pa = data.draw(plans(s1, "crew"))["e"]
    pb = data.draw(plans(s1, "guard"))["g1"]
    r1, ev1 = run(s1, cfg, {"e": pa}, {"g1": pb})
    r2, ev2 = run(s2, cfg, {"e": pb}, {"g1": pa})

    def noticed(ev):
        return [(e.beat, e.pos, e.target) for e in ev if e.kind.value == "cache_noticed"]

    def suspicion(k):
        return {c: (m.area, until) for c, (m, until) in k.suspicions.items()}

    assert noticed(ev1) == noticed(ev2) != []
    assert suspicion(r1.knowledge["guard"]) == suspicion(r2.knowledge["crew"])
    assert suspicion(r1.knowledge["crew"]) == suspicion(r2.knowledge["guard"]) == {}


@SETTINGS
@given(st.data(), st.sampled_from(["shotgun", "marksman", "sidearm"]))
def test_crew_guard_symmetry_with_weapons(data, weapon):
    """E3: a weapon belongs to the body. Both bodies carry the same gun; only ownership differs."""
    rules = {"accuracy": True, "aim_min": 0.5, "aim_max": 0.5}
    s1, cfg = scenario(SYM.replace("A", "E").replace("B", "1"), rules=rules, seed=3)
    s2, _ = scenario(SYM.replace("A", "1").replace("B", "E"), rules=rules, seed=3)
    for s in (s1, s2):
        for u in ("e", "g1"):
            s.entities[u].weapon = weapon
            s.entities[u].hp = s.entities[u].max_hp = 2
    pa = data.draw(plans(s1, "crew"))["e"]
    pb = data.draw(plans(s1, "guard"))["g1"]
    r1, _ = run(s1, cfg, {"e": pa}, {"g1": pb})
    r2, _ = run(s2, cfg, {"e": pb}, {"g1": pa})
    assert (r1.entities["e"].pos, r1.entities["e"].status) == (r2.entities["g1"].pos, r2.entities["g1"].status)
    assert (r1.entities["g1"].pos, r1.entities["g1"].status) == (r2.entities["e"].pos, r2.entities["e"].status)
