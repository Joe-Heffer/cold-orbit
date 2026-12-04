"""Noise: sound carries through air, never through vacuum or sealed doors."""

from __future__ import annotations

from collections import deque

from .context import Ctx
from .events import EK
from .grid import DIRS8, Pos, add, square_block
from .state import SIDES, NoiseMarker


def sound_distances(ctx: Ctx, origin: Pos, limit: int) -> dict[Pos, int]:
    s = ctx.s
    if not s.has_air(origin):
        return {}
    dist = {origin: 0}
    q = deque([origin])
    while q:
        c = q.popleft()
        if dist[c] >= limit:
            continue
        for d in DIRS8:
            n = add(c, d)
            if n in dist or not s.air_tile(n) or not s.has_air(n):
                continue
            dist[n] = dist[c] + 1
            q.append(n)
    return dist


def deliver_noises(ctx: Ctx) -> None:
    s, r = ctx.s, ctx.r
    for pos, kind, src_side, cause in ctx.noises:
        radius = r.noise.get(kind, 5)
        nid = ctx.emit(EK.NOISE, pos=pos, caused_by=(cause,), noise=kind, side=src_side)
        far = int(radius * r.listen_multiplier)
        dist = sound_distances(ctx, pos, far)
        if not dist:
            continue
        for side in SIDES:
            if side == src_side:
                continue
            heard = False
            fine = False
            for u in s.units(side):
                d = dist.get(u.pos)
                if d is None:
                    continue
                if d <= radius:
                    heard = True
                if u.id in ctx.listening and d <= far:
                    heard = True
                    fine = True
            if not heard:
                continue
            size = r.listen_noise_cell if fine else r.noise_cell
            area = square_block(pos, size)
            shown = "run" if kind == "decoy" else kind  # I5: decoys sound like running
            s.knowledge[side].markers.append(NoiseMarker(area, shown, ctx.turn, ctx.beat))
            ctx.emit(EK.HEARD, pos=pos, caused_by=(nid,), side=side, noise=shown, area=list(area))
    ctx.noises.clear()
