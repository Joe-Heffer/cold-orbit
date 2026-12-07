"""Playing a campaign's pending mission headlessly (for bots, batches and tests)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..ai.policy import make_policy
from ..config import Config
from ..engine.maploader import load_map
from ..engine.mission import MissionResult, debrief
from ..engine.state import CREW, GUARD, GameState
from ..game import GameRecord, play_game
from .state import Mission

MAPS_DIR = Path(__file__).resolve().parents[3] / "maps"
GUARD_SEED_OFFSET = 7919


def map_path(name: str, maps_dir: str | Path = MAPS_DIR) -> Path:
    return Path(maps_dir) / f"{name}.toml"


def play_mission(
    mission: Mission, cfg: Config, crew_policy: str = "greedy", maps_dir: str | Path = MAPS_DIR
) -> tuple[dict[str, Any], GameRecord]:
    """Play the mission with a crew bot against its guards; return the debrief dict
    (what `Debrief` takes) and the game record (a replay)."""
    smap = load_map(map_path(mission.map, maps_dir))
    crew = make_policy(crew_policy, CREW, mission.seed, cfg)
    guard = make_policy(mission.guards, GUARD, mission.seed + GUARD_SEED_OFFSET, cfg)
    state, rec = play_game(
        smap, cfg, crew, guard, mission.seed, measure=False, crew_start=list(mission.crew), env=mission.env or None
    )
    return debrief(state).to_dict(), rec


def withdraw(state: GameState) -> MissionResult:
    """C8: end a campaign mission early. Crew in the extraction room get away as they
    are; anyone outside it is left behind and counts as dead. The mission is lost."""
    res = debrief(state)
    room = state.map.rooms[state.map.extraction_room]
    out = []
    for c, u in zip(res.crew, state.units(CREW, alive=False), strict=True):
        left = c.status != "dead" and u.pos not in room
        out.append(type(c)(**{**c.to_dict(), "status": "dead" if left else c.status}))
    res.crew = out
    res.outcome, res.reason, res.withdrawn = "guard_win", "withdrew", True
    return res
