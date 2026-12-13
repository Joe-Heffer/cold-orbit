"""Replay files: everything needed to re-run a game and step through it beat by beat.

Format (JSON, optionally gzipped):
  format, engine_version, config_hash, config, map_name, map_source,
  policies, seed, setup_events, turns[{turn, plans{crew,guard}, events, meta}],
  outcome, outcome_reason
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .config import Config, config_from_dict
from .engine.actions import plan_from_dict, plan_to_dict
from .engine.events import Event
from .engine.maploader import parse_map
from .engine.mission import new_game
from .engine.resolve import iter_turn
from .engine.state import CrewStart, GameState
from .game import GameRecord

FORMAT = 1


def record_to_dict(rec: GameRecord) -> dict[str, Any]:
    return {
        "format": FORMAT,
        "engine_version": rec.engine_version,
        "config_hash": rec.cfg.hash(),
        "config": rec.cfg.model_dump(mode="json"),
        "map_name": rec.map_name,
        "map_source": rec.map_source,
        "policies": rec.policies,
        "seed": rec.seed,
        "setup_events": [e.to_dict() for e in rec.setup_events],
        "turns": [
            {
                "turn": t.turn,
                "plans": {side: plan_to_dict(p) for side, p in t.plans.items()},
                "events": [e.to_dict() for e in t.events],
                "meta": t.meta,
            }
            for t in rec.turns
        ],
        "outcome": rec.outcome,
        "outcome_reason": rec.outcome_reason,
        **({"crew_start": [c.to_dict() for c in rec.crew_start]} if rec.crew_start is not None else {}),
    }


def save(rec: GameRecord | dict, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = record_to_dict(rec) if isinstance(rec, GameRecord) else rec
    blob = json.dumps(data, separators=(",", ":")).encode()
    if path.suffix == ".gz":
        path.write_bytes(gzip.compress(blob, mtime=0))
    else:
        path.write_bytes(blob)
    return path


def load(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    data = json.loads(raw)
    if data.get("format") != FORMAT:
        raise ValueError(f"unsupported replay format {data.get('format')}")
    return data


def record_from_dict(data: dict[str, Any]) -> GameRecord:
    """Rebuild a GameRecord (for metrics) from replay data."""
    from .engine.events import Event
    from .game import TurnRecord

    cfg = replay_config(data)
    state, _ = start_state(data)
    rec = GameRecord(
        data["map_name"],
        data["map_source"],
        cfg,
        data["policies"],
        data["seed"],
        [Event.from_dict(e) for e in data["setup_events"]],
        outcome=data["outcome"],
        outcome_reason=data["outcome_reason"],
        engine_version=data["engine_version"],
    )
    rec.unit_sides = {u.id: u.side for u in state.units(alive=False) if u.side is not None}
    rec.crew_start = crew_start_of(data)
    for t in data["turns"]:
        rec.turns.append(
            TurnRecord(
                t["turn"],
                {side: plan_from_dict(p) for side, p in t["plans"].items()},
                [Event.from_dict(e) for e in t["events"]],
                t.get("meta", {}),
            )
        )
    return rec


def replay_config(data: dict[str, Any]) -> Config:
    cfg = dict(data["config"])
    rules = dict(cfg.get("rules", {}))
    # Replays saved before rules A1 to A8 had no rolls to hit; re-run them without.
    rules.setdefault("accuracy", False)
    cfg["rules"] = rules
    return config_from_dict(cfg)


def start_state(data: dict[str, Any]) -> tuple[GameState, Config]:
    cfg = replay_config(data)
    smap = parse_map(data["map_source"])
    state, _ = new_game(smap, cfg, int(data.get("seed", 0)), crew_start_of(data))
    return state, cfg


def crew_start_of(data: dict[str, Any]) -> list[CrewStart] | None:
    """C1: the campaign roster a replay started from, if any."""
    cs = data.get("crew_start")
    return None if cs is None else [CrewStart.from_dict(c) for c in cs]


def iter_beats(data: dict[str, Any]) -> Iterator[tuple[int, int, GameState, list[Event]]]:
    """Re-run a replay, yielding (turn, beat, state after beat, events of beat).
    Each yielded state is a snapshot."""
    state, cfg = start_state(data)
    for t in data["turns"]:
        plans = {side: plan_from_dict(p) for side, p in t["plans"].items()}
        turn = state.turn
        last = state
        for beat, s, evs in iter_turn(state, plans, cfg):
            last = s.clone()
            yield turn, beat, last, list(evs)
        state = last


def verify(data: dict[str, Any]) -> tuple[bool, str]:
    """Re-simulate and compare events with the recorded ones."""
    cfg = replay_config(data)
    if cfg.hash() != data["config_hash"]:
        return False, "config hash does not match the stored config"
    recorded = [e for t in data["turns"] for e in t["events"]]
    produced = [e.to_dict() for _t, _b, _s, evs in iter_beats(data) for e in evs]
    if len(recorded) != len(produced):
        return False, f"event count differs: recorded {len(recorded)}, re-run {len(produced)}"
    for i, (a, b) in enumerate(zip(recorded, produced, strict=True)):
        if a != b:
            return False, f"event {i} differs:\n  recorded {a}\n  re-run   {b}"
    return True, f"ok: {len(data['turns'])} turns, {len(produced)} events, outcome {data['outcome']}"
