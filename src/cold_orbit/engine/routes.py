"""The turn allowance for a mission (rule O7): how long the crew have, given the route they must walk."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable
from typing import Any

from ..config import Config
from .grid import DIRS8, Pos, add
from .state import CREW, GameState


def _distances(state: GameState, starts: Iterable[Pos]) -> dict[Pos, int]:
    """Walking steps (8-way, ignoring units) from the nearest start square to every reachable square."""
    dist = dict.fromkeys(starts, 0)
    q = deque(dist)
    while q:
        c = q.popleft()
        for d in DIRS8:
            n = add(c, d)
            if n not in dist and state.can_step(c, n):
                dist[n] = dist[c] + 1
                q.append(n)
    return dist


def route_length(state: GameState, extraction: bool = True) -> int | None:
    """Squares from the nearest crew member to a square next to the drill console, then (with
    `extraction`) on to the dock.

    None when the map has no drill or one of the legs cannot be walked."""
    drill = state.map.consoles.get("drill")
    crew = [e.pos for e in state.units(CREW)]
    if drill is None or not crew:
        return None
    beside = [n for n in (add(drill.pos, d) for d in DIRS8) if state.char(n) == "."]
    dock = state.map.rooms[state.map.extraction_room]
    first = _distances(state, crew)
    legs_in = [first[p] for p in beside if p in first]
    if not legs_in:
        return None
    if not extraction:
        return min(legs_in)
    second = _distances(state, beside)
    legs_out = [second[p] for p in dock if p in second]
    if not legs_out:
        return None
    return min(legs_in) + min(legs_out)


def turn_limit(state: GameState, cfg: Config, env: dict[str, Any] | None = None) -> int:
    """O7: the turns a mission allows (0: no limit, when `max_turns` is 0), never more than `max_turns` and (unless the
    environment sets its own clock) never fewer than `min_turns`.

    The allowance is the walk to the drill (and on to the dock, with `extraction`) at `turn_pace` squares a turn, plus
    `turn_slack` turns for fighting, waiting and detours. `env["turn_limit"]` replaces that figure
    (still capped by `max_turns`), so a contract or a world can set its own clock."""
    r = cfg.rules
    if state.defend:
        # O8: a defence mission always has a clock: the turns the crew must hold the helm.
        wanted = (env or {}).get("turn_limit")
        return max(1, int(wanted)) if wanted is not None else r.defend_turns
    if r.max_turns == 0:
        return 0  # no limit: missions end only by extraction or the loss of the crew
    wanted = (env or {}).get("turn_limit")
    if wanted is not None:
        return max(1, min(r.max_turns, int(wanted)))  # a set clock is only capped, not floored
    route = route_length(state, r.extraction)
    if route is None:
        return r.max_turns
    wanted = math.ceil(route / r.turn_pace) + r.turn_slack
    return min(r.max_turns, max(r.min_turns, int(wanted)))
