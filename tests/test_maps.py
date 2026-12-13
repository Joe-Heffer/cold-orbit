"""Layout properties that tuning rounds kept on purpose (see docs/tuning-log.md)."""

from __future__ import annotations

from pathlib import Path

from cold_orbit.engine.maploader import load_map

MAPS = Path(__file__).resolve().parents[1] / "maps"


def _rooms_beside(m, pos) -> set[str]:
    x, y = pos
    return {m.room_of[n] for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if n in m.room_of}


def test_repossession_drill_room_is_reached_only_through_the_quarters():
    # 2026-12-13 (D11): walking straight down the corridor into drill control won every game,
    # so the corridor door was walled up and the drill room opens off the quarters.
    m = load_map(MAPS / "repossession.toml")
    joins = [_rooms_beside(m, p) for p in m.doors.values()]
    assert [j for j in joins if "drill" in j] == [{"drill", "quarters"}]
    assert sum(j == {"quarters", "corridor"} for j in joins) == 2
