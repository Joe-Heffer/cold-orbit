"""Grid geometry: directions, distances and line tracing. Pure functions only."""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

Pos = tuple[int, int]

# y grows downwards. Order matters: it is the deterministic tie-break order.
DIRECTIONS: dict[str, Pos] = {
    "n": (0, -1),
    "ne": (1, -1),
    "e": (1, 0),
    "se": (1, 1),
    "s": (0, 1),
    "sw": (-1, 1),
    "w": (-1, 0),
    "nw": (-1, -1),
}
DIRS8: tuple[Pos, ...] = tuple(DIRECTIONS.values())
DIRS4: tuple[Pos, ...] = ((0, -1), (1, 0), (0, 1), (-1, 0))
DIR_NAMES: dict[Pos, str] = {v: k for k, v in DIRECTIONS.items()}


def add(a: Pos, b: Pos) -> Pos:
    return (a[0] + b[0], a[1] + b[1])


def sub(a: Pos, b: Pos) -> Pos:
    return (a[0] - b[0], a[1] - b[1])


def sign(v: int) -> int:
    return (v > 0) - (v < 0)


def unit_dir(a: Pos, b: Pos) -> Pos:
    """The 8-way direction that points from a towards b."""
    return (sign(b[0] - a[0]), sign(b[1] - a[1]))


def clamp_dir(v: Pos) -> Pos:
    return (sign(v[0]), sign(v[1]))


def cheb(a: Pos, b: Pos) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


@lru_cache(maxsize=1 << 18)
def line(a: Pos, b: Pos) -> tuple[Pos, ...]:
    """Bresenham line from a to b, both ends included."""
    x0, y0 = a
    x1, y1 = b
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    out = [(x0, y0)]
    while (x0, y0) != (x1, y1):
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy
        out.append((x0, y0))
    return tuple(out)


def extend_line(a: Pos, b: Pos, length: int) -> tuple[Pos, ...]:
    """Line from a through b and onwards, `length` squares beyond a (excluding a)."""
    if a == b:
        return ()
    dx, dy = b[0] - a[0], b[1] - a[1]
    scale = max(1, -(-length // max(abs(dx), abs(dy))))
    far = (a[0] + dx * scale, a[1] + dy * scale)
    pts = line(a, far)[1:]
    return pts[:length]


def square_block(p: Pos, size: int) -> tuple[int, int, int, int]:
    """The aligned size×size block containing p, as (x0, y0, x1, y1) inclusive."""
    x0 = (p[0] // size) * size
    y0 = (p[1] // size) * size
    return (x0, y0, x0 + size - 1, y0 + size - 1)


def to_pos(seq: Sequence[int]) -> Pos:
    """An (x, y) pair from a decoded list or tuple."""
    return (seq[0], seq[1])
