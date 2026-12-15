"""The typed event log. Metrics, replays and the UI read only from events."""

from __future__ import annotations

from collections.abc import Sequence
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


def describe(e: Event) -> str:
    """One-line human-readable description of an event."""
    k = e.kind
    a, t, p, d = e.actor, e.target, e.pos, e.data
    match k:
        case EK.MOVED:
            return f"{a} moves {d.get('from')} → {p}"
        case EK.BLOCKED:
            return f"{a} is blocked at {p} ({d.get('reason')})"
        case EK.ICE_SLID:
            return f"{a} slides on ice to {p}"
        case EK.PUSH_OFF:
            return f"{a} pushes off heading {d.get('dir')}"
        case EK.DRIFTED:
            return f"{a} drifts {d.get('from')} → {p}"
        case EK.COLLIDED:
            return f"{a} collides with {t or d.get('with')} at {p}"
        case EK.SHOVED:
            return f"{a} shoves {t} {d.get('dir')}"
        case EK.VENT_PULLED:
            return f"{a} is pulled towards the breach, {d.get('from')} → {p}"
        case EK.EJECTED:
            return f"{t} is blown out into space at {p}"
        case EK.SHOT:
            if d.get("lean") is not None:
                return f"{a} leans to {d['lean']} and fires at {d.get('aim')}"
            return f"{a} fires at {d.get('aim')}"
        case EK.BANK_SHOT:
            return f"{a} banks a shot off {d.get('bounce')} at {d.get('aim')}"
        case EK.OVERWATCH_SET:
            return f"{a} covers the line to {d.get('aim')}"
        case EK.OVERWATCH_FIRED:
            return f"{a} fires on overwatch at {t} at {p}"
        case EK.AIMED:
            return f"{a} takes aim"
        case EK.SHOT_MISSED:
            return f"the shot misses {t} at {p} ({round(100 * d.get('chance', 0))}% chance)"
        case EK.THROWN:
            if d.get("flash"):
                return f"{a} throws a flashbang at {d.get('aim')}"
            slow = "slow " if d.get("slow") else ""
            return f"{a} throws a {slow}grenade at {d.get('aim')}"
        case EK.LANDED:
            return f"{a} lands at {p}"
        case EK.DETONATED:
            return f"{a} detonates at {p}"
        case EK.FLASHED:
            return f"a flashbang goes off at {p}"
        case EK.STUNNED:
            return f"{t} is stunned until turn {d.get('until_turn')} beat {d.get('until_beat')}"
        case EK.STUN_DROPPED:
            return f"{a} is stunned and cannot {str(d.get('action', 'act')).lower()}"
        case EK.HIT:
            return f"{t} is hit at {p}"
        case EK.WOUNDED:
            return f"{t} is wounded"
        case EK.PINNED:
            if d.get("cover") is None:
                return f"{t} is pinned flat on the deck"
            return f"{t} is pinned behind cover at {d.get('cover')}"
        case EK.SCREENED:
            return f"the low wall at {p} stops a shot ({t} is keeping low)"
        case EK.STANCE_CHANGED:
            verb = {"stand": "stands up", "crouch": "crouches", "prone": "goes prone"}.get(str(d.get("to") or ""), "changes stance")
            return f"{a} {verb}"
        case EK.KILLED:
            return f"{t} is killed"
        case EK.TREATED:
            return f"{a} treats {t}"
        case EK.DOOR_CHANGED:
            return f"door {t} is now {d.get('state')}"
        case EK.DOOR_JAMMED:
            return f"door {t} jams on {d.get('by')}"
        case EK.GRAVITY_CHANGED:
            return f"gravity switched {'on' if d.get('on') else 'off'}"
        case EK.POWER_CHANGED:
            return f"power {t} switched {'on' if d.get('on') else 'off'}"
        case EK.CONTESTED:
            return f"{t} is contested; nothing changes"
        case EK.INTERACT_FAILED:
            return f"{a} cannot use {t} ({d.get('reason')})"
        case EK.WINDOW_BROKEN:
            return f"window {t} breaks"
        case EK.WINDOW_SEALED:
            return f"{a} seals window {t}"
        case EK.CHARGE_PLANTED:
            return f"{a} plants a breach charge on the wall at {p}"
        case EK.WALL_BREACHED:
            return f"the hull at {p} is blown open to space" if d.get("hull") else f"the wall at {p} is blown open"
        case EK.PIPE_BROKEN:
            return f"coolant pipe {t} bursts"
        case EK.DUST_RELEASED:
            return f"ice dust bursts from {t} at {p}"
        case EK.IGNITED:
            return f"ice dust ignites around {p}"
        case EK.SMOKE:
            return f"{a} pops smoke at {p}"
        case EK.SUIT_AIR:
            rem = d.get("remaining", 0)
            if rem > 0:
                unit = "beat" if rem == 1 else "beats"
                return f"{t} draws on suit air ({rem} {unit} left)"
            return f"{t}'s suit air runs dry"
        case EK.VACUUM:
            return f"{t} is exposed to vacuum"
        case EK.TETHERED:
            return f"{a} clips on a tether"
        case EK.NOISE:
            return f"noise ({d.get('noise')}) near {p}"
        case EK.HEARD:
            return f"{d.get('side')} hears {d.get('noise')} in {d.get('area')}"
        case EK.SPOTTED:
            return f"{d.get('side')} spots {t} at {p}"
        case EK.LOST_SIGHT:
            return f"{d.get('side')} loses sight of {t} (last seen {p})"
        case EK.LISTENED:
            return f"{a} listens"
        case EK.TAGGED:
            return f"{a} tags {t}"
        case EK.DECOY_PLACED:
            return f"{a} plants a decoy at {p}"
        case EK.CACHE_NOTICED:
            return f"{a} notices that {t} at {p} has been emptied"
        case EK.COMMAND_SET:
            return f"{a} orders {t}: {d.get('condition')}, beat {d.get('from_beat')} → {d.get('to_beat')}"
        case EK.COMMAND_FIRED:
            return f"command fires: {t}'s action moves to beat {d.get('to_beat')}"
        case EK.SYNC_ORDERED:
            label = str(d.get("label") or d.get("cue", "sync")).replace("_", " ")
            return f"{a} calls {label}"
        case EK.BOND_SYNC:
            label = str(d.get("label") or d.get("bond", "sync")).replace("_", " ")
            return f"{label}: {a} syncs with {t}"
        case EK.OBJECTIVE:
            return f"{a} starts the drill: objective complete"
        case EK.JOB_OFFERED:
            return f"{a} offers the transmitter job: plant it at {p}"
        case EK.LOOT_TAKEN:
            return f"{a} takes the salvage in {t} at {p}"
        case EK.TRANSMITTER_PLANTED:
            return f"{a} plants the transmitter at {p}"
        case EK.HELM_TAKEN:
            return f"{a} takes the helm: the boarders have the ship"
        case EK.MISSION_END:
            return f"mission over: {d.get('outcome')} ({d.get('reason')})"
    return f"{k.value} {a or ''} {t or ''} {p or ''}"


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
