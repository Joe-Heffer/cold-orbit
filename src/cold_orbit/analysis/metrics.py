"""Per-game metrics, computed from a GameRecord's events and turn metadata."""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
from statistics import mean
from typing import Any

from ..engine.actions import costs_ap
from ..engine.events import COMBO_KINDS, EK
from ..engine.maploader import parse_map
from ..engine.state import CREW
from ..game import GameRecord
from .chains import contributions, find_chains, is_designed


@lru_cache(maxsize=16)
def _cached_map(source: str):
    return parse_map(source)


def _room_entry_stats(rec: GameRecord, crew_ids: set[str]) -> tuple[int, int]:
    """Count (turn, room) entries by the crew and how many were flashed beforehand."""
    if not rec.map_source:
        return 0, 0
    room_of = _cached_map(rec.map_source).room_of
    stunned_in: dict[int, set[str]] = {}
    for e in rec.events:
        if e.kind == EK.STUNNED and e.pos is not None and e.caused_by:
            rm = room_of.get(e.pos)
            if rm is not None:
                for cid in e.caused_by:
                    stunned_in.setdefault(cid, set()).add(rm)
    flashes: dict[str, list[tuple[int, int]]] = {}
    for e in rec.events:
        if e.kind == EK.FLASHED and actor_side(e, rec, crew_ids) == "crew":
            rooms = set(stunned_in.get(e.id, ()))
            if e.pos is not None and (rm := room_of.get(e.pos)) is not None:
                rooms.add(rm)
            for rm in rooms:
                flashes.setdefault(rm, []).append((e.turn, e.beat))
    entries: set[tuple[int, str]] = set()
    flashed = 0
    for e in rec.events:
        if e.kind != EK.MOVED or e.actor not in crew_ids or e.pos is None:
            continue
        src = e.data.get("from")
        r_from = room_of.get(tuple(src)) if src is not None else None
        r_to = room_of.get(e.pos)
        if r_to is None or r_to == r_from:
            continue
        key = (e.turn, r_to)
        if key in entries:
            continue
        entries.add(key)
        if any((ft == e.turn and fb <= e.beat) or ft == e.turn - 1 for ft, fb in flashes.get(r_to, ())):
            flashed += 1
    return len(entries), flashed


def actor_side(ev, record: GameRecord, crew_ids: set[str]) -> str | None:
    a = ev.actor or ""
    for prefix in ("grenade.", "decoy."):
        if a.startswith(prefix):
            owner = a.split(".")[1]
            return "crew" if owner in crew_ids else "guard"
    return record.unit_sides.get(a)


SHOT_KINDS = (EK.SHOT, EK.BANK_SHOT, EK.OVERWATCH_FIRED)


def doorway_shots(events) -> dict[str, int]:
    """Y4: shots that reached a unit, split by whether the shooter or the first unit
    reached stood in a doorway (next to a door frame), and whether door-frame heavy
    cover applied. A shot counts as a hit when a HIT event it caused names that unit."""
    hits = {(c, e.target) for e in events if e.kind == EK.HIT for c in e.caused_by}
    out = dict.fromkeys(
        ("shots", "shot_hits", "door_shots", "door_hits", "door_from", "door_at", "heavy_shots", "heavy_hits"), 0
    )
    for e in events:
        if e.kind not in SHOT_KINDS or "first" not in e.data:
            continue
        d = e.data
        hit = int((e.id, d["first"]) in hits)
        out["shots"] += 1
        out["shot_hits"] += hit
        if d.get("from_doorway") or d.get("at_doorway"):
            out["door_shots"] += 1
            out["door_hits"] += hit
        out["door_from"] += int(bool(d.get("from_doorway")))
        out["door_at"] += int(bool(d.get("at_doorway")))
        if d.get("heavy"):
            out["heavy_shots"] += 1
            out["heavy_hits"] += hit
    return out


def dodged_shots(events, side_of: dict[str, str]) -> dict[str, int]:
    """S2 and W1 to W5: how often a plain or banked shot was aimed at a square that an
    enemy of the shooter walked off in the same beat (a dodge), split by the shooter's
    side, against how often overwatch fired at a mover and hit. Reads events only: a
    MOVED event's `from` is the mover's square at the start of phase 2."""
    left: dict[tuple[int, int], dict[tuple, set[str]]] = {}
    for e in events:
        if e.kind == EK.MOVED and e.actor and "from" in e.data:
            sq = tuple(e.data["from"])
            left.setdefault((e.turn, e.beat), {}).setdefault(sq, set()).add(e.actor)
    hits = {c for e in events if e.kind == EK.HIT for c in e.caused_by}
    out = dict.fromkeys(("aimed_shots", "dodges", "dodges_crew", "dodges_guard", "ow_fired", "ow_hits"), 0)
    for e in events:
        if e.kind == EK.OVERWATCH_FIRED:
            out["ow_fired"] += 1
            out["ow_hits"] += int(e.id in hits)
            continue
        if e.kind not in (EK.SHOT, EK.BANK_SHOT) or "aim" not in e.data:
            continue
        out["aimed_shots"] += 1
        side = side_of.get(e.actor or "")
        movers = left.get((e.turn, e.beat), {}).get(tuple(e.data["aim"]), set())
        if side and any(side_of.get(m) not in (None, side) for m in movers):
            out["dodges"] += 1
            out[f"dodges_{'crew' if side == CREW else 'guard'}"] += 1
    return out


def game_metrics(rec: GameRecord, crew_ids: set[str]) -> dict[str, Any]:
    events = rec.events
    chains = find_chains(events, crew_ids)
    contrib = contributions(events, crew_ids)
    kinds = Counter(e.kind for e in events)
    killed = [e for e in events if e.kind == EK.KILLED]
    crew_dead = sum(1 for e in killed if e.target in crew_ids)
    guards_dead = sum(1 for e in killed if e.target not in crew_ids)
    turns = rec.turns
    b = [t.meta.get("branching_log10") for t in turns if "branching_log10" in t.meta]
    p_true = [p for t in turns for p in t.meta.get("pred_p_true", [])]
    base = [p for t in turns for p in t.meta.get("pred_baseline", [])]
    top5 = [x for t in turns for x in t.meta.get("pred_top5", [])]
    plan_s = [t.meta.get("plan_seconds", {}).get(CREW, 0.0) for t in turns]
    # Actions the crew planned (for diversity).
    action_mix = Counter()
    for t in turns:
        for slots in t.plans.get(CREW, {}).values():
            for a in slots:
                if costs_ap(a):
                    action_mix[type(a).__name__] += 1
    # The kinds that helped the crew's good outcomes: "how they played".
    approach = sorted(
        {e.kind.value for e in events if e.kind in COMBO_KINDS and "crew" in contrib.get(e.id, set())}
    )
    # O3 to O5: side jobs, and whether whoever did them got out alive.
    lost = {e.target for e in events if e.kind in (EK.KILLED, EK.EJECTED) and e.target in crew_ids}
    loot = [e for e in events if e.kind == EK.LOOT_TAKEN]
    planted = [e for e in events if e.kind == EK.TRANSMITTER_PLANTED]
    room_entries, room_entries_flashed = _room_entry_stats(rec, crew_ids)
    row = {
        "seed": rec.seed,
        "config_hash": rec.cfg.hash(),
        "crew_policy": rec.policies.get("crew"),
        "guard_policy": rec.policies.get("guard"),
        "outcome": rec.outcome,
        "reason": rec.outcome_reason,
        "crew_win": int(rec.outcome == "crew_win"),
        "turns": len(turns),
        "objective_done": int(kinds[EK.OBJECTIVE] > 0),
        "crew_dead": crew_dead,
        "guards_dead": guards_dead,
        "crew_wounds": sum(1 for e in events if e.kind == EK.WOUNDED and e.target in crew_ids),
        "crew_pins": sum(1 for e in events if e.kind == EK.PINNED and e.target in crew_ids),
        "guard_wounds": sum(1 for e in events if e.kind == EK.WOUNDED and e.target not in crew_ids),
        "guard_pins": sum(1 for e in events if e.kind == EK.PINNED and e.target not in crew_ids),
        "room_entries": room_entries,
        "room_entries_flashed": room_entries_flashed,
        "chains": len(chains),
        "chains_crew": sum(1 for c in chains if c.favours == "crew"),
        "branching_log10_mean": round(mean(b), 3) if b else None,
        "branching_log10_max": round(max(b), 3) if b else None,
        "pred_p_true_mean": round(mean(p_true), 5) if p_true else None,
        "pred_baseline_mean": round(mean(base), 5) if base else None,
        "pred_top5_rate": round(sum(top5) / len(top5), 4) if top5 else None,
        "crew_plan_seconds_mean": round(mean(plan_s), 3) if plan_s else None,
        "invalid_plans": sum(1 for t in turns if t.meta.get("invalid")),
        "caches_taken": len(loot),
        "caches_out": sum(1 for e in loot if e.actor not in lost),
        "caches_noticed": sum(1 for e in events if e.kind == EK.CACHE_NOTICED),  # I9
        "transmitter": len(planted),
        "transmitter_out": sum(1 for e in planted if e.actor not in lost),
        **doorway_shots(events),
        **dodged_shots(events, rec.unit_sides),
        "approach": "|".join(approach),
        "action_mix": "|".join(f"{k}:{v}" for k, v in sorted(action_mix.items())),
    }
    return row


def usage_rows(rec: GameRecord, crew_ids: set[str]) -> list[dict[str, Any]]:
    """How often each environment change and ability happened, and how often it
    lay on a causal path to an outcome."""
    events = rec.events
    contrib = contributions(events, crew_ids)
    counts: dict[tuple[str, str], list[int]] = {}
    for e in events:
        if e.kind not in COMBO_KINDS:
            continue
        side = actor_side(e, rec, crew_ids) or "none"
        c = counts.setdefault((e.kind.value, side), [0, 0, 0])
        c[0] += 1
        sides = contrib.get(e.id, set())
        if sides:
            c[1] += 1
        if "crew" in sides:
            c[2] += 1
    return [
        {"seed": rec.seed, "kind": k, "actor_side": side, "uses": c[0], "contributed": c[1], "contributed_crew": c[2]}
        for (k, side), c in sorted(counts.items())
    ]


def chain_rows(rec: GameRecord, crew_ids: set[str], designed) -> list[dict[str, Any]]:
    return [
        {
            "seed": rec.seed,
            "turn": c.turn,
            "outcome": c.outcome,
            "target": c.target,
            "favours": c.favours,
            "signature": c.text,
            "length": len(c.signature),
            "designed": int(is_designed(c.signature, designed)),
        }
        for c in find_chains(rec.events, crew_ids)
    ]


def turn_rows(rec: GameRecord) -> list[dict[str, Any]]:
    out = []
    for t in rec.turns:
        p = t.meta.get("pred_p_true", [])
        b = t.meta.get("pred_baseline", [])
        out.append(
            {
                "seed": rec.seed,
                "turn": t.turn,
                "branching_log10": t.meta.get("branching_log10"),
                "hidden_guards": t.meta.get("hidden_guards"),
                "pred_p_true_mean": round(mean(p), 5) if p else None,
                "pred_lift": round(mean(p) / mean(b), 3) if p and b and mean(b) > 0 else None,
                "crew_plan_seconds": t.meta.get("plan_seconds", {}).get(CREW),
            }
        )
    return out
