"""Win-probability traces: the crew's estimated chance of winning after each turn of
each game, and the pacing measures read from them (swings, lead changes and turns
played after the game was decided). A rough instrument for pacing, not a model of
the game. Used by the pacing check in `analysis/checks.py` and the round panel."""

from __future__ import annotations

import itertools
from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .checks import Cell


def as_int(v: object) -> int:
    """A table value as an int; blank or missing values count as 0."""
    try:
        return int(float(v))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _bucket(f: dict, max_turns: int) -> tuple:
    d = as_int(f.get("goal_dist"))
    # O7: each game carries its own limit; features from older runs fall back to `max_turns`.
    left = (as_int(f.get("turn_limit")) or max_turns) - as_int(f["turn"])
    return (
        as_int(f["crew_alive"]),
        as_int(f["crew_wounded"]),
        min(as_int(f["guards_alive"]), 4) // 2,
        as_int(f["objective"]),
        0 if d <= 2 else 1 if d <= 6 else 2,
        0 if left <= 2 else 1 if left <= 6 else 2,
    )


def win_traces(cell: Cell, max_turns: int = 20) -> dict[str, list[float]]:
    """Estimated crew win chance after each turn of each game, from how often games
    in a similar position were won in this cell (leave-one-game-out, with fall-back
    to a coarser position and a prior). A rough instrument for pacing, not a model
    of the game."""
    fine: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])
    coarse: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])
    for f in cell.features:
        b = _bucket(f, max_turns)
        w = as_int(f["crew_win"])
        fine[b][0] += w
        fine[b][1] += 1
        coarse[b[:1] + b[3:4]][0] += w
        coarse[b[:1] + b[3:4]][1] += 1
    prior = cell.win_rate
    by_seed: dict[str, list[dict]] = defaultdict(list)
    for f in cell.features:
        by_seed[f["seed"]].append(f)
    out = {}
    for seed, rows in by_seed.items():
        rows.sort(key=lambda f: as_int(f["turn"]))
        trace = [prior]
        for f in rows:
            b = _bucket(f, max_turns)
            w = as_int(f["crew_win"])
            cw, cn = coarse[b[:1] + b[3:4]]
            cw, cn = cw - w, cn - 1
            p_coarse = (cw + 2 * prior) / (cn + 2) if cn >= 0 else prior
            fw, fn = fine[b]
            fw, fn = fw - w, fn - 1
            p = (fw + 3 * p_coarse) / (fn + 3) if fn >= 0 else p_coarse
            if as_int(f["crew_alive"]) == 0:
                p = 0.0
            trace.append(p)
        if rows:
            trace[-1] = float(as_int(rows[-1]["crew_win"]))
        out[seed] = trace
    return out


def pacing_stats(cell: Cell, th: dict) -> dict[str, dict]:
    traces = win_traces(cell)
    out = {}
    lvl = th["decided_level"]
    for seed, tr in traces.items():
        swings = sum(1 for a, b in itertools.pairwise(tr[:-1]) if abs(b - a) >= th["swing_size"])
        crosses = sum(1 for a, b in itertools.pairwise(tr[:-1]) if (a - 0.5) * (b - 0.5) < 0)
        won = tr[-1] >= 0.5
        decided = len(tr) - 1
        for i in range(len(tr) - 1, -1, -1):
            settled = tr[i] >= lvl if won else tr[i] <= 1 - lvl
            if not settled:
                break
            decided = i
        out[seed] = {"swings": swings, "lead_changes": crosses, "after_decided": len(tr) - 1 - decided}
    return out
