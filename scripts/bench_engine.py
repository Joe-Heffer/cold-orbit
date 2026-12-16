"""Time the engine calls the browser build makes, to check performance work.

Plays each tuning map (never the held-out map) on fixed seeds through `web_api`,
the same bridge the page calls under Pyodide, with the greedy crew bot planning every
turn, and prints the mean and worst time per call. `--profile` adds a cProfile summary.
Times are native CPython; Pyodide is a few times slower.

    uv run python scripts/bench_engine.py [--seeds 3] [--turns 40] [--profile]
"""

from __future__ import annotations

import argparse
import cProfile
import json
import pstats
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cold_orbit import web_api

ROOT = Path(__file__).resolve().parents[1]
MAPS = ["cold-storage", "derelict", "hollow-vault", "relay", "repossession"]  # held-out `salvage` left out


def run(seeds: int, turns: int) -> dict[str, list[float]]:
    times: dict[str, list[float]] = {}

    def timed(name: str, fn: Callable[..., str], *args: Any) -> str:
        t0 = time.perf_counter()
        out = fn(*args)
        times.setdefault(name, []).append(time.perf_counter() - t0)
        return out

    cfg = (ROOT / "config" / "default.toml").read_text()
    for name in MAPS:
        text = (ROOT / "maps" / f"{name}.toml").read_text()
        for seed in range(seeds):
            timed("start", web_api.start, text, cfg, seed)
            for _ in range(turns):
                view = json.loads(timed("view", web_api.view))
                plan = timed("auto_plan", web_api.auto_plan)
                timed("project", web_api.project, plan)
                timed("validate", web_api.validate, plan)
                for unit in view["units"][:2]:
                    timed("options", web_api.options, unit["id"])
                timed("resolve", web_api.resolve, plan)
                if json.loads(web_api.view()).get("outcome"):
                    break
    return times


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--turns", type=int, default=40)
    ap.add_argument("--profile", action="store_true", help="print the 40 costliest functions (cumulative)")
    args = ap.parse_args()
    prof = cProfile.Profile() if args.profile else None
    if prof:
        prof.enable()
    times = run(args.seeds, args.turns)
    if prof:
        prof.disable()
        pstats.Stats(prof).sort_stats("cumulative").print_stats(40)
    print(f"{'call':<10} {'n':>5} {'mean ms':>9} {'max ms':>9} {'total s':>8}")
    for name, ts in times.items():
        print(f"{name:<10} {len(ts):>5} {1000 * sum(ts) / len(ts):>9.1f} {1000 * max(ts):>9.1f} {sum(ts):>8.2f}")


if __name__ == "__main__":
    main()
