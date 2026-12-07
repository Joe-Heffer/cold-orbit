"""Scenario tests for Slice 2: sealed security frames, world physics and orbital recon setup."""

from __future__ import annotations

from pathlib import Path

from cold_orbit.config import default_config
from cold_orbit.engine.actions import Shoot, empty_plan
from cold_orbit.engine.maploader import load_map, parse_map
from cold_orbit.engine.mission import new_game
from cold_orbit.engine.resolve import resolve_turn
from cold_orbit.engine.state import CREW, GUARD, CrewStart

MAPS = Path(__file__).resolve().parents[1] / "maps"


def _simple_window_map() -> str:
    return """
name = "Test Room"
extraction_room = "bay"
crew_spawns = [[1, 1], [2, 1]]
flank_spawns = [[4, 1], [4, 2]]
layout = \"\"\"
######
#....W
#..C.#
######
\"\"\"
[rooms]
bay = [1, 1]

[[guards]]
id = "g1"
role = "guard"
pos = [4, 2]
"""


def test_sealed_frames_and_sealed_crew_resist_vacuum_symmetrically() -> None:
    cfg = default_config()
    smap = parse_map(_simple_window_map())
    crew = [
        CrewStart("e", "engineer", sealed=True),
        CrewStart("g", "gunner", sealed=False),
    ]
    # Unpressurised outer vault guarded by machine-mind frames.
    s, _ = new_game(smap, cfg, seed=1, crew=crew, env={"unpressurised": True, "frames": True})
    assert s.entities["g1"].role == "frame"
    assert s.entities["e"].sealed is True
    assert s.entities["g"].sealed is False

    # Run two empty turns (6 beats > suit_air=2) in hard vacuum.
    plans = {CREW: empty_plan(s, CREW, cfg), GUARD: empty_plan(s, GUARD, cfg)}
    s, _ = resolve_turn(s, plans, cfg)
    s, _ = resolve_turn(s, plans, cfg)

    # Sealed crew member and sealed frame take zero vacuum asphyxiation; unsealed gunner is harmed.
    assert s.entities["e"].status == "ok"
    assert s.entities["g1"].status == "ok"
    assert s.entities["g"].status != "ok"


def test_sealed_frame_is_still_ejected_by_decompression_pull() -> None:
    cfg = default_config()
    smap = parse_map(_simple_window_map())
    crew = [CrewStart("g", "gunner", sealed=True)]
    s, _ = new_game(smap, cfg, seed=1, crew=crew, env={"frames": True})
    # Gunner at (1, 1) shoots window at (5, 1) while frame stands at (4, 2): decompression pull still works!
    cp = empty_plan(s, CREW, cfg)
    cp["g"] = (Shoot((5, 1)), None, None)
    gp = empty_plan(s, GUARD, cfg)
    s2, _ = resolve_turn(s, {CREW: cp, GUARD: gp}, cfg)
    assert s2.windows[next(iter(s2.windows))] == "broken"
    # Frame was pulled towards or ejected through the broken window.
    g1 = s2.entities["g1"]
    assert g1.status == "gone" or g1.pos != (4, 2)


def test_dense_dust_exterior_floods_inward_instead_of_venting() -> None:
    cfg = default_config()
    smap = parse_map(_simple_window_map())
    crew = [CrewStart("g", "gunner")]
    s, _ = new_game(smap, cfg, seed=1, crew=crew, env={"exterior": "dust"})
    cp = empty_plan(s, CREW, cfg)
    cp["g"] = (Shoot((5, 1)), None, None)
    gp = empty_plan(s, GUARD, cfg)
    s2, _ = resolve_turn(s, {CREW: cp, GUARD: gp}, cfg)
    assert s2.windows[next(iter(s2.windows))] == "broken"
    # Pressure remains intact (no vacuum pull), and flammable exterior dust floods into the room!
    assert s2.pressure[(4, 1)] == 1.0
    assert (4, 1) in s2.dust


def test_world_env_zero_g_flank_spawns_and_recon_pre_noise() -> None:
    cfg = default_config()
    smap = load_map(MAPS / "derelict.toml")
    s, _ = new_game(smap, cfg, seed=2, env={"gravity": False, "entry": "flank", "pre_noise": True})
    assert s.gravity is False
    # Crew spawned on derelict's flank_spawns (upper quarters) instead of dock.
    assert s.entities["eng"].pos == smap.flank_spawns[0]
    # Scout orbital recon populated Turn-0 noise markers for guard starting rooms.
    assert len(s.knowledge[CREW].markers) >= 1
    assert all(m.noise == "recon" for m in s.knowledge[CREW].markers)
