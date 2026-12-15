"""The typed event log. Metrics, replays and the UI read only from events."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .grid import Pos


class EK(StrEnum):
    """Event kinds."""

    # movement and physics
    MOVED = "moved"
    BLOCKED = "blocked"
    ICE_SLID = "ice_slid"
    PUSH_OFF = "push_off"
    DRIFTED = "drifted"
    COLLIDED = "collided"
    SHOVED = "shoved"
    VENT_PULLED = "vent_pulled"
    EJECTED = "ejected"
    STANCE_CHANGED = "stance_changed"
    # combat and harm
    SHOT = "shot"
    BANK_SHOT = "bank_shot"
    OVERWATCH_SET = "overwatch_set"
    OVERWATCH_FIRED = "overwatch_fired"
    AIMED = "aimed"
    SHOT_MISSED = "shot_missed"
    THROWN = "thrown"
    LANDED = "landed"
    DETONATED = "detonated"
    FLASHED = "flashed"  # F2: a flashbang goes off
    STUNNED = "stunned"  # F2, F4: a unit is stunned
    STUN_DROPPED = "stun_dropped"  # F4: a stunned unit's planned action is lost
    HIT = "hit"
    WOUNDED = "wounded"
    PINNED = "pinned"
    SCREENED = "screened"
    KILLED = "killed"
    TREATED = "treated"
    # environment
    DOOR_CHANGED = "door_changed"
    DOOR_JAMMED = "door_jammed"
    GRAVITY_CHANGED = "gravity_changed"
    POWER_CHANGED = "power_changed"
    CONTESTED = "contested"
    INTERACT_FAILED = "interact_failed"
    WINDOW_BROKEN = "window_broken"
    WINDOW_SEALED = "window_sealed"
    CHARGE_PLANTED = "charge_planted"
    WALL_BREACHED = "wall_breached"
    PIPE_BROKEN = "pipe_broken"
    DUST_RELEASED = "dust_released"
    IGNITED = "ignited"
    SMOKE = "smoke"
    SUIT_AIR = "suit_air"
    VACUUM = "vacuum"
    TETHERED = "tethered"
    # information
    NOISE = "noise"
    HEARD = "heard"
    SPOTTED = "spotted"
    LOST_SIGHT = "lost_sight"
    LISTENED = "listened"
    TAGGED = "tagged"
    DECOY_PLACED = "decoy_placed"
    CACHE_NOTICED = "cache_noticed"  # I9: a side sees a salvage cache the other side emptied
    # leader
    COMMAND_SET = "command_set"
    COMMAND_FIRED = "command_fired"
    SYNC_ORDERED = "sync_ordered"
    BOND_SYNC = "bond_sync"
    # mission
    OBJECTIVE = "objective"
    JOB_OFFERED = "job_offered"
    LOOT_TAKEN = "loot_taken"  # O3: a salvage cache is taken
    TRANSMITTER_PLANTED = "transmitter_planted"  # O4: the transmitter job is done
    HELM_TAKEN = "helm_taken"  # O8: a boarder works the helm in a defence mission
    MISSION_END = "mission_end"


# Event kinds that count as environment changes or abilities for usage and chain metrics.
COMBO_KINDS: frozenset[EK] = frozenset(
    {
        EK.ICE_SLID,
        EK.PUSH_OFF,
        EK.DRIFTED,
        EK.COLLIDED,
        EK.SHOVED,
        EK.VENT_PULLED,
        EK.EJECTED,
        EK.BANK_SHOT,
        EK.OVERWATCH_FIRED,
        EK.THROWN,
        EK.DETONATED,
        EK.FLASHED,
        EK.STUNNED,
        EK.DOOR_CHANGED,
        EK.DOOR_JAMMED,
        EK.GRAVITY_CHANGED,
        EK.POWER_CHANGED,
        EK.WINDOW_BROKEN,
        EK.WINDOW_SEALED,
        EK.CHARGE_PLANTED,
        EK.WALL_BREACHED,
        EK.PIPE_BROKEN,
        EK.DUST_RELEASED,
        EK.IGNITED,
        EK.SMOKE,
        EK.VACUUM,
        EK.TETHERED,
        EK.LISTENED,
        EK.TAGGED,
        EK.DECOY_PLACED,
        EK.COMMAND_FIRED,
        EK.BOND_SYNC,
    }
)

# Events that count as an outcome: something that changes who wins.
OUTCOME_KINDS: frozenset[EK] = frozenset({EK.WOUNDED, EK.KILLED, EK.EJECTED, EK.OBJECTIVE, EK.HELM_TAKEN})


@dataclass(frozen=True, slots=True)
class Event:
    id: int
    turn: int
    beat: int
    phase: str
    kind: EK
    actor: str | None = None
    target: str | None = None
    pos: Pos | None = None
    caused_by: tuple[int, ...] = ()
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.id,
            "turn": self.turn,
            "beat": self.beat,
            "phase": self.phase,
            "kind": self.kind.value,
        }
        if self.actor is not None:
            d["actor"] = self.actor
        if self.target is not None:
            d["target"] = self.target
        if self.pos is not None:
            d["pos"] = list(self.pos)
        if self.caused_by:
            d["caused_by"] = list(self.caused_by)
        if self.data:
            d["data"] = _jsonable(self.data)
        return d

    @staticmethod
    def from_dict(d: dict[str, Any]) -> Event:
        return Event(
            id=d["id"],
            turn=d["turn"],
            beat=d["beat"],
            phase=d["phase"],
            kind=EK(d["kind"]),
            actor=d.get("actor"),
            target=d.get("target"),
            pos=tuple(d["pos"]) if "pos" in d else None,
            caused_by=tuple(d.get("caused_by", ())),
            data=d.get("data", {}),
        )


def _jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        items = [_jsonable(x) for x in v]
        return sorted(items, key=repr) if isinstance(v, (set, frozenset)) else items
    return v


def _shot(a: str | None, t: str | None, p: Pos | None, d: dict[str, Any]) -> str:
    if d.get("lean") is not None:
        return f"{a} leans to {d['lean']} and fires at {d.get('aim')}"
    return f"{a} fires at {d.get('aim')}"


def _thrown(a: str | None, t: str | None, p: Pos | None, d: dict[str, Any]) -> str:
    if d.get("flash"):
        return f"{a} throws a flashbang at {d.get('aim')}"
    slow = "slow " if d.get("slow") else ""
    return f"{a} throws a {slow}grenade at {d.get('aim')}"


def _pinned(a: str | None, t: str | None, p: Pos | None, d: dict[str, Any]) -> str:
    if d.get("cover") is None:
        return f"{t} is pinned flat on the deck"
    return f"{t} is pinned behind cover at {d.get('cover')}"


def _stance_changed(a: str | None, t: str | None, p: Pos | None, d: dict[str, Any]) -> str:
    verb = {"stand": "stands up", "crouch": "crouches", "prone": "goes prone"}.get(str(d.get("to") or ""), "changes stance")
    return f"{a} {verb}"


def _suit_air(a: str | None, t: str | None, p: Pos | None, d: dict[str, Any]) -> str:
    rem = d.get("remaining", 0)
    if rem > 0:
        unit = "beat" if rem == 1 else "beats"
        return f"{t} draws on suit air ({rem} {unit} left)"
    return f"{t}'s suit air runs dry"


def _sync_ordered(a: str | None, t: str | None, p: Pos | None, d: dict[str, Any]) -> str:
    label = str(d.get("label") or d.get("cue", "sync")).replace("_", " ")
    return f"{a} calls {label}"


def _bond_sync(a: str | None, t: str | None, p: Pos | None, d: dict[str, Any]) -> str:
    label = str(d.get("label") or d.get("bond", "sync")).replace("_", " ")
    return f"{label}: {a} syncs with {t}"


_Describer = Callable[[str | None, str | None, Pos | None, dict[str, Any]], str]

# One formatter per event kind, given (actor, target, pos, data).
_DESCRIBE: dict[EK, _Describer] = {
    EK.MOVED: lambda a, t, p, d: f"{a} moves {d.get('from')} → {p}",
    EK.BLOCKED: lambda a, t, p, d: f"{a} is blocked at {p} ({d.get('reason')})",
    EK.ICE_SLID: lambda a, t, p, d: f"{a} slides on ice to {p}",
    EK.PUSH_OFF: lambda a, t, p, d: f"{a} pushes off heading {d.get('dir')}",
    EK.DRIFTED: lambda a, t, p, d: f"{a} drifts {d.get('from')} → {p}",
    EK.COLLIDED: lambda a, t, p, d: f"{a} collides with {t or d.get('with')} at {p}",
    EK.SHOVED: lambda a, t, p, d: f"{a} shoves {t} {d.get('dir')}",
    EK.VENT_PULLED: lambda a, t, p, d: f"{a} is pulled towards the breach, {d.get('from')} → {p}",
    EK.EJECTED: lambda a, t, p, d: f"{t} is blown out into space at {p}",
    EK.SHOT: _shot,
    EK.BANK_SHOT: lambda a, t, p, d: f"{a} banks a shot off {d.get('bounce')} at {d.get('aim')}",
    EK.OVERWATCH_SET: lambda a, t, p, d: f"{a} covers the line to {d.get('aim')}",
    EK.OVERWATCH_FIRED: lambda a, t, p, d: f"{a} fires on overwatch at {t} at {p}",
    EK.AIMED: lambda a, t, p, d: f"{a} takes aim",
    EK.SHOT_MISSED: lambda a, t, p, d: f"the shot misses {t} at {p} ({round(100 * d.get('chance', 0))}% chance)",
    EK.THROWN: _thrown,
    EK.LANDED: lambda a, t, p, d: f"{a} lands at {p}",
    EK.DETONATED: lambda a, t, p, d: f"{a} detonates at {p}",
    EK.FLASHED: lambda a, t, p, d: f"a flashbang goes off at {p}",
    EK.STUNNED: lambda a, t, p, d: f"{t} is stunned until turn {d.get('until_turn')} beat {d.get('until_beat')}",
    EK.STUN_DROPPED: lambda a, t, p, d: f"{a} is stunned and cannot {str(d.get('action', 'act')).lower()}",
    EK.HIT: lambda a, t, p, d: f"{t} is hit at {p}",
    EK.WOUNDED: lambda a, t, p, d: f"{t} is wounded",
    EK.PINNED: _pinned,
    EK.SCREENED: lambda a, t, p, d: f"the low wall at {p} stops a shot ({t} is keeping low)",
    EK.STANCE_CHANGED: _stance_changed,
    EK.KILLED: lambda a, t, p, d: f"{t} is killed",
    EK.TREATED: lambda a, t, p, d: f"{a} treats {t}",
    EK.DOOR_CHANGED: lambda a, t, p, d: f"door {t} is now {d.get('state')}",
    EK.DOOR_JAMMED: lambda a, t, p, d: f"door {t} jams on {d.get('by')}",
    EK.GRAVITY_CHANGED: lambda a, t, p, d: f"gravity switched {'on' if d.get('on') else 'off'}",
    EK.POWER_CHANGED: lambda a, t, p, d: f"power {t} switched {'on' if d.get('on') else 'off'}",
    EK.CONTESTED: lambda a, t, p, d: f"{t} is contested; nothing changes",
    EK.INTERACT_FAILED: lambda a, t, p, d: f"{a} cannot use {t} ({d.get('reason')})",
    EK.WINDOW_BROKEN: lambda a, t, p, d: f"window {t} breaks",
    EK.WINDOW_SEALED: lambda a, t, p, d: f"{a} seals window {t}",
    EK.CHARGE_PLANTED: lambda a, t, p, d: f"{a} plants a breach charge on the wall at {p}",
    EK.WALL_BREACHED: lambda a, t, p, d: f"the hull at {p} is blown open to space" if d.get("hull") else f"the wall at {p} is blown open",
    EK.PIPE_BROKEN: lambda a, t, p, d: f"coolant pipe {t} bursts",
    EK.DUST_RELEASED: lambda a, t, p, d: f"ice dust bursts from {t} at {p}",
    EK.IGNITED: lambda a, t, p, d: f"ice dust ignites around {p}",
    EK.SMOKE: lambda a, t, p, d: f"{a} pops smoke at {p}",
    EK.SUIT_AIR: _suit_air,
    EK.VACUUM: lambda a, t, p, d: f"{t} is exposed to vacuum",
    EK.TETHERED: lambda a, t, p, d: f"{a} clips on a tether",
    EK.NOISE: lambda a, t, p, d: f"noise ({d.get('noise')}) near {p}",
    EK.HEARD: lambda a, t, p, d: f"{d.get('side')} hears {d.get('noise')} in {d.get('area')}",
    EK.SPOTTED: lambda a, t, p, d: f"{d.get('side')} spots {t} at {p}",
    EK.LOST_SIGHT: lambda a, t, p, d: f"{d.get('side')} loses sight of {t} (last seen {p})",
    EK.LISTENED: lambda a, t, p, d: f"{a} listens",
    EK.TAGGED: lambda a, t, p, d: f"{a} tags {t}",
    EK.DECOY_PLACED: lambda a, t, p, d: f"{a} plants a decoy at {p}",
    EK.CACHE_NOTICED: lambda a, t, p, d: f"{a} notices that {t} at {p} has been emptied",
    EK.COMMAND_SET: lambda a, t, p, d: f"{a} orders {t}: {d.get('condition')}, beat {d.get('from_beat')} → {d.get('to_beat')}",
    EK.COMMAND_FIRED: lambda a, t, p, d: f"command fires: {t}'s action moves to beat {d.get('to_beat')}",
    EK.SYNC_ORDERED: _sync_ordered,
    EK.BOND_SYNC: _bond_sync,
    EK.OBJECTIVE: lambda a, t, p, d: f"{a} starts the drill: objective complete",
    EK.JOB_OFFERED: lambda a, t, p, d: f"{a} offers the transmitter job: plant it at {p}",
    EK.LOOT_TAKEN: lambda a, t, p, d: f"{a} takes the salvage in {t} at {p}",
    EK.TRANSMITTER_PLANTED: lambda a, t, p, d: f"{a} plants the transmitter at {p}",
    EK.HELM_TAKEN: lambda a, t, p, d: f"{a} takes the helm: the boarders have the ship",
    EK.MISSION_END: lambda a, t, p, d: f"mission over: {d.get('outcome')} ({d.get('reason')})",
}


def describe(e: Event) -> str:
    """One-line human-readable description of an event."""
    fmt = _DESCRIBE.get(e.kind)
    if fmt is None:
        return f"{e.kind.value} {e.actor or ''} {e.target or ''} {e.pos or ''}"
    return fmt(e.actor, e.target, e.pos, e.data)


def dodged_shot_ids(events: Sequence[Event], side_of: dict[str, str]) -> dict[int, str]:
    """S2: plain and banked shots aimed at a square that an enemy of the shooter walked
    off in the same beat (a dodge), as {shot event id: shooter's side}. Reads events
    only: a MOVED event's `from` is the mover's square at the start of phase 2."""
    left: dict[tuple[int, int], dict[tuple, set[str]]] = {}
    for e in events:
        if e.kind == EK.MOVED and e.actor and "from" in e.data:
            sq = tuple(e.data["from"])
            left.setdefault((e.turn, e.beat), {}).setdefault(sq, set()).add(e.actor)
    out: dict[int, str] = {}
    for e in events:
        if e.kind not in (EK.SHOT, EK.BANK_SHOT) or "aim" not in e.data:
            continue
        side = side_of.get(e.actor or "")
        movers = left.get((e.turn, e.beat), {}).get(tuple(e.data["aim"]), set())
        if side and any(side_of.get(m) not in (None, side) for m in movers):
            out[e.id] = side
    return out
