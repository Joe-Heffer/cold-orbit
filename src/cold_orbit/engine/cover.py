"""Cover (rules K1 to K3). Pure geometry over the state; no side ever matters."""

from __future__ import annotations

from .grid import DIRS4, Pos, add
from .state import GameState


def cover_dirs(source: Pos, target: Pos) -> list[Pos]:
    """K2: the orthogonal directions from `target` whose cover faces `source`.
    Cover at target + d faces the source when the source lies in the 90° cone
    around d: v·d > 0 and v·d >= |v × d|, with v = source − target."""
    vx, vy = source[0] - target[0], source[1] - target[1]
    out = []
    for d in DIRS4:
        along = vx * d[0] + vy * d[1]
        across = abs(vx * d[1] - vy * d[0])
        if along > 0 and along >= across:
            out.append(d)
    return out


def covered(state: GameState, source: Pos, target: Pos) -> Pos | None:
    """K1 to K3: the cover square protecting a unit at `target` from a shot whose
    last segment starts at `source`, or None if the shot flanks it. When two
    squares qualify, a door frame (Y4) wins, then the lowest (x, y), so the result is fixed."""
    if source == target:
        return None
    found = [add(target, d) for d in cover_dirs(source, target) if state.gives_cover(add(target, d))]
    return min(found, key=lambda p: (not state.door_frame(p), p)) if found else None
