"""Run many games headlessly, in parallel, and write results to a run directory.

A run directory holds:
  meta.json     what was run (config snapshot and hash, map, policies, seeds)
  games.csv     one row per game
  usage.csv     environment change and ability use per game
  chains.csv    combination chains per game
  turns.csv     per-turn branching factor and predictability
  summary.json  aggregates used by `report` and `compare`
  report.md     the Markdown report
  replays/      one replay per game (gzipped JSON), unless disabled
"""

from __future__ import annotations

import csv
import json
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from .. import replay
from ..ai.policy import make_policy
from ..config import Config, config_from_dict
from ..engine.maploader import parse_map
from ..engine.state import StaticMap
from ..game import play_game
from .experience import experience, feature_rows
from .metrics import chain_rows, game_metrics, turn_rows, usage_rows
from .report import summarise, write_report


def _run_one(args: tuple) -> dict[str, Any]:
    cfg_data, map_text, crew_name, guard_name, seed, replay_dir, measure, probe_every = args
    cfg = config_from_dict(cfg_data)
    smap = _map_cache(map_text)
    crew_ids = {m.id for m in cfg.crew}
    crew = make_policy(crew_name, "crew", seed, cfg)
    guard = make_policy(guard_name, "guard", seed + 7919, cfg)
    t0 = time.perf_counter()
    _state, rec = play_game(smap, cfg, crew, guard, seed=seed, measure=measure, probe_every=probe_every)
    secs = time.perf_counter() - t0
    if replay_dir:
        replay.save(rec, Path(replay_dir) / f"game-{seed:06d}.json.gz")
    g = game_metrics(rec, crew_ids)
    g.update(experience(rec, crew_ids))
    g["seconds"] = round(secs, 3)
    return {
        "game": g,
        "usage": usage_rows(rec, crew_ids),
        "chains": chain_rows(rec, crew_ids, cfg.designed_combos),
        "turns": turn_rows(rec),
        "features": feature_rows(rec),
    }


_MAPS: dict[str, StaticMap] = {}


def _map_cache(text: str) -> StaticMap:
    m = _MAPS.get(text)
    if m is None:
        m = parse_map(text)
        _MAPS[text] = m
    return m


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def run_batch(
    cfg: Config,
    map_text: str,
    out_dir: str | Path,
    crew: str = "greedy",
    guard: str = "ai",
    games: int = 100,
    seed: int = 0,
    jobs: int = 1,
    save_replays: bool = True,
    measure: bool = True,
    parquet: bool = False,
    probe_every: int = 0,
    config_path: str | None = None,
    map_path: str | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rdir = out / "replays" if save_replays else None
    if rdir:
        rdir.mkdir(exist_ok=True)
    cfg_data = cfg.model_dump(mode="json")
    tasks = [(cfg_data, map_text, crew, guard, seed + i, str(rdir) if rdir else None, measure, probe_every) for i in range(games)]
    t0 = time.perf_counter()
    results: list[dict[str, Any]] = []
    if jobs <= 1:
        for i, t in enumerate(tasks):
            results.append(_run_one(t))
            if progress:
                progress(i + 1, games)
    else:
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            for i, r in enumerate(ex.map(_run_one, tasks, chunksize=max(1, games // (jobs * 8)))):
                results.append(r)
                if progress:
                    progress(i + 1, games)
    elapsed = time.perf_counter() - t0
    games_rows = [r["game"] for r in results]
    usage = [u for r in results for u in r["usage"]]
    chains = [c for r in results for c in r["chains"]]
    turns = [t for r in results for t in r["turns"]]
    features = [t for r in results for t in r["features"]]
    _write_csv(out / "games.csv", games_rows)
    _write_csv(out / "usage.csv", usage)
    _write_csv(out / "chains.csv", chains)
    _write_csv(out / "turns.csv", turns)
    _write_csv(out / "features.csv", features)
    if parquet:
        _write_parquet(out, {"games": games_rows, "usage": usage, "chains": chains, "turns": turns})
    meta = {
        "config_name": cfg.name,
        "config_hash": cfg.hash(),
        "config_path": config_path,
        "config": cfg_data,
        "map": parse_map(map_text).name,
        "map_path": map_path,
        "crew_policy": crew,
        "guard_policy": guard,
        "games": games,
        "first_seed": seed,
        "jobs": jobs,
        "probe_every": probe_every,
        "seconds": round(elapsed, 1),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    summary = summarise(games_rows, usage, chains, turns, cfg)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    write_report(out, meta, summary)
    return out


def _write_parquet(out: Path, tables: dict[str, list[dict]]) -> None:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as e:  # pragma: no cover
        raise SystemExit("Parquet output needs the optional extra: uv sync --extra parquet") from e
    for name, rows in tables.items():
        if rows:
            pq.write_table(pa.Table.from_pylist(rows), out / f"{name}.parquet")
