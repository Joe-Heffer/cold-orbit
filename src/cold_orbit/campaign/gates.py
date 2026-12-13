"""Jump gates (rules G1 to G4): fast links to the outer system that the arc opens."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from . import economy as eco
from .config import CampaignConfig
from .context import Ctx
from .contracts import refresh_offers
from .events import CK
from .state import CampaignState


def is_open(s: CampaignState, cc: CampaignConfig, gid: str) -> bool:
    """G1: a gate is open once `opens_after` arc stages have been won."""
    return s.arc_stage >= cc.gates[gid].opens_after


def far_end(cc: CampaignConfig, gid: str, here: str) -> str:
    a, b = cc.gates[gid].ends
    return b if here == a else a


def toll(s: CampaignState, cc: CampaignConfig, gid: str, here: str) -> int:
    """G2: the toll, moved by reputation with the station the ship leaves from (F4)."""
    return eco.scaled(s, cc, here, cc.gates[gid].toll)


def jump_blocked(s: CampaignState, cc: CampaignConfig, gid: str) -> str | None:
    """G2: why the ship cannot take gate `gid` from where it is docked, or None."""
    here = s.station
    g = cc.gates[gid]
    if here is None or here not in g.ends:
        return f"{g.name} does not open from here"
    if not is_open(s, cc, gid):
        return f"{g.name} is shut"
    if eco.docking_refused(s, cc, here):
        return f"{cc.stations[here].name} refuses to deal with you"
    dest = far_end(cc, gid, here)
    if eco.docking_refused(s, cc, dest):
        return f"{cc.stations[dest].name} would refuse to let you dock"
    if s.ship.fuel < g.fuel:
        return f"needs {g.fuel} fuel, the tanks hold {s.ship.fuel}"
    price = toll(s, cc, gid, here)
    if s.credits < price:
        return f"the toll is {price} cr"
    return None


def jump(ctx: Ctx, gid: str, tick: Callable[..., None]) -> None:
    """G2: pay the toll and fuel, spend the transit days in the gate and dock at the far end.
    The ship is inside the gate for those days, so no strain or encounter reaches it."""
    s, cc = ctx.s, ctx.cc
    g = cc.gates[gid]
    here = s.station
    assert here is not None  # validated: docked at one end (G2)
    dest = far_end(cc, gid, here)
    price = toll(s, cc, gid, here)
    s.credits -= price
    s.ship.fuel -= g.fuel
    s.legs += 1
    ctx.stat("jumps")
    ctx.stat("fuel_burned", g.fuel)
    ctx.stat("tolls", price)
    ev = ctx.emit(
        CK.JUMPED,
        f"Entered {g.name} for {cc.stations[dest].name}: {g.days} days, {g.fuel} fuel, {price} cr toll.",
        gate=gid,
        origin=here,
        dest=dest,
        days=g.days,
        fuel=g.fuel,
        toll=price,
    )
    for _ in range(g.days):
        tick(ctx, ev)
        if s.outcome:
            return
    s.station = dest
    ev = ctx.emit(CK.ARRIVED, f"Docked at {cc.stations[dest].name}.", caused_by=ev, station=dest, gate=gid)
    if eco.docking_refused(s, cc, dest):
        ctx.emit(CK.DOCK_REFUSED, f"{cc.stations[dest].name} will not trade with you.", caused_by=ev, station=dest)
    refresh_offers(ctx, dest)


def gate_info(cc: CampaignConfig) -> dict[str, Any]:
    """G4: the fixed facts about every gate, for the page and the bots."""
    return {
        gid: {
            "name": g.name,
            "ends": list(g.ends),
            "opens_after": g.opens_after,
            "opens_with": cc.arc[g.opens_after - 1].title if g.opens_after else None,
            "days": g.days,
            "fuel": g.fuel,
            "toll": g.toll,
            "text": g.text,
        }
        for gid, g in cc.gates.items()
    }


def dock_gates(s: CampaignState, cc: CampaignConfig) -> list[dict[str, Any]]:
    """G2, G4: the gates at this station, open or shut, with what a transit costs today."""
    here = s.station
    out = []
    for gid, g in cc.gates.items():
        if here not in g.ends:
            continue
        dest = far_end(cc, gid, here)
        out.append(
            {
                "id": gid,
                "name": g.name,
                "dest": dest,
                "dest_name": cc.stations[dest].name,
                "open": is_open(s, cc, gid),
                "opens_with": cc.arc[g.opens_after - 1].title if g.opens_after else None,
                "days": g.days,
                "fuel": g.fuel,
                "toll": toll(s, cc, gid, here),
                "blocked": jump_blocked(s, cc, gid),
            }
        )
    return out
