"""Campaign dice (rule E5). A roll hashes the hidden campaign seed with named keys, so
`apply` stays pure and the same choices from the same state give the same result.
Same approach as `engine/dice.py`: blake2b, because Python's `hash()` is salted."""

from __future__ import annotations

import hashlib
from typing import TypeVar

T = TypeVar("T")


def roll(seed: int, *keys: object) -> float:
    """A number in [0, 1) fixed by the seed and the keys."""
    key = ":".join([str(seed), *(str(k) for k in keys)]).encode()
    h = hashlib.blake2b(key, digest_size=8).digest()
    return int.from_bytes(h, "big") / 2**64


def pick(seed: int, options: list[T], weights: list[float] | None, *keys: object) -> T:
    """One of `options`, weighted, fixed by the seed and the keys."""
    if not options:
        raise ValueError("nothing to pick from")
    w = weights or [1.0] * len(options)
    x = roll(seed, *keys) * sum(w)
    for o, wt in zip(options, w, strict=True):
        if x < wt:
            return o
        x -= wt
    return options[-1]
