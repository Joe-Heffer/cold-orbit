"""Noise: sound carries through air, never through vacuum or sealed doors."""

from __future__ import annotations

from collections import deque
from functools import lru_cache

from .context import Ctx
from .events import EK
from .grid import Pos, square_block
from .state import SIDES, NoiseMarker, StaticMap, _air_graph_cached


@lru_cache(maxsize=8192)
def _sound_bfs_cached(
    smap: StaticMap,
    doors_key: tuple[bool, ...],
    holes_key: frozenset[Pos],
    origin: Pos,
    limit: int,
) -> dict[Pos, int]:
    graph = _air_graph_cached(smap, doors_key, holes_key)
    if origin not in graph:
        return {}
    dist: dict[Pos, int] = {origin: 0}
    q = deque([origin])
    while q:
        c = q.popleft()
        dc = dist[c]
        if dc >= limit:
            continue
        nd = dc + 1
        for n in graph[c]:
            if n not in dist:
                dist[n] = nd
                q.append(n)
    return dist


def sound_distances(ctx: Ctx, origin: Pos, limit: int, *, all_pressurised: bool | None = None) -> dict[Pos, int]:
    s = ctx.s
    pressure = s.pressure
    if pressure.get(origin, 0.0) <= 0.0:
        return {}
    if all_pressurised is None:
        all_pressurised = (
            all(v > 0.0 for v in pressure.values())
            and (not s.map.low_walls or s.map.low_walls <= pressure.keys())
        )
    if all_pressurised:
        return _sound_bfs_cached(s.map, s.doors_key(), s.holes_key(), origin, limit)
    graph = s.air_graph()
    if origin not in graph:
        return {}
    dist: dict[Pos, int] = {origin: 0}
    q = deque([origin])
    while q:
        c = q.popleft()
        dc = dist[c]
        if dc >= limit:
            continue
        nd = dc + 1
        for n in graph[c]:
            if n not in dist and pressure.get(n, 0.0) > 0.0:
                dist[n] = nd
                q.append(n)
    return dist


def deliver_noises(ctx: Ctx) -> None:
    if not ctx.noises:
        return
    s, r = ctx.s, ctx.r
    pressure = s.pressure
    all_pressurised = (
        all(v > 0.0 for v in pressure.values())
        and (not s.map.low_walls or s.map.low_walls <= pressure.keys())
    )
    units_by_side = {side: [u for u in s.units(side) if not u.stunned] for side in SIDES}  # F5: stunned units are deaf
    listening = ctx.listening
    has_listener = {
        side: bool(listening) and any(u.id in listening for u in units_by_side[side])
        for side in SIDES
    }
    for pos, kind, src_side, cause, loud in ctx.noises:
        radius = r.noise.get(kind, 5) if loud is None else loud
        nid = ctx.emit(EK.NOISE, pos=pos, caused_by=(cause,), noise=kind, side=src_side)
        any_listener = any(has_listener[side] for side in SIDES if side != src_side)
        far = int(radius * r.listen_multiplier) if any_listener else radius
        dist = sound_distances(ctx, pos, far, all_pressurised=all_pressurised)
        if not dist:
            continue
        for side in SIDES:
            if side == src_side:
                continue
            heard = False
            fine = False
            for u in units_by_side[side]:
                d = dist.get(u.pos)
                if d is None:
                    continue
                if d <= radius:
                    heard = True
                if listening and u.id in listening and d <= far:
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
