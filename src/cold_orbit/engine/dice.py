"""Rolls to hit (rule A7). A roll is a hash of the hidden game seed, the moment and
the squares of shooter and target, so `resolve_turn` stays pure: the same state and
plans give the same result. Unit ids and event ids are left out, so swapping which
side owns a body does not change its rolls. A unit acts once a beat, so the shooter's
square and the moment name one shot. Python's `hash()` is salted per process, so
blake2b is used instead."""

from __future__ import annotations

import hashlib

from .grid import Pos


def roll(seed: int, turn: int, beat: int, phase: str, origin: Pos, target: Pos) -> float:
    """A number in [0, 1) fixed by the seed, the moment, the shooter's square and the target's."""
    key = f"{seed}:{turn}:{beat}:{phase}:{origin[0]},{origin[1]}:{target[0]},{target[1]}".encode()
    h = hashlib.blake2b(key, digest_size=8).digest()
    return int.from_bytes(h, "big") / 2**64
