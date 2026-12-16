"""The turn pipeline: `resolve_turn(state, plans, cfg) -> (new_state, events)`.

Pure: the input state is never modified. The same state and plans always give
the same result. Phase order follows docs/resolution-rules.md.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from ..config import Config
from .abilities import BOND_ABILITIES
from .actions import Plan, costs_ap, unit_ap
from .combat import aim_step, apply_hits, overwatch_set, phase_detonate, phase_shoot
from .context import Ctx
from .environment import phase_environment, phase_interact
from .events import EK, Event
from .grid import Pos
from .mission import check_beat_end, check_turn_end
from .movement import phase_move
from .physics import phase_physics, phase_shove
from .sound import deliver_noises
from .stance import phase_stance
from .state import UNIT, GameState
from .vision import notice_caches, refresh_knowledge, relay_suspicions

PHASES = ("interact", "move", "shoot", "shove", "physics", "detonate", "environment", "senses", "mission")


def _sanitise(state: GameState, plans: dict[str, Plan], cfg: Config) -> dict[str, list[Any]]:
    """Merge both sides' plans; drop slots for unknown or dead units; enforce AP
    by keeping the earliest actions. Validation proper happens before submission."""
    beats = cfg.rules.beats
    slots: dict[str, list[Any]] = {}
    for side, plan in plans.items():
        for uid, raw_slots in plan.items():
            e = state.entities.get(uid)
            if e is None or e.kind != UNIT or e.side != side or not e.alive:
                continue
            padded = list(raw_slots)[:beats] + [None] * max(0, beats - len(raw_slots))
            budget = unit_ap(e, cfg)
            out: list[Any] = []
            for act in padded:
                if costs_ap(act):
                    if budget <= 0:
                        out.append(None)
                    else:
                        budget -= 1
                        out.append(act)
                else:
                    out.append(act)
            slots[uid] = out
    return slots


def iter_turn(state: GameState, plans: dict[str, Plan], cfg: Config) -> Iterator[tuple[int, GameState, list[Event]]]:
    """Resolve a turn beat by beat. Yields (beat, state after the beat, events of the beat).
    The yielded state is the live working copy: clone it if you keep it."""
    if state.outcome:
        return
    s = state.clone()
    ctx = Ctx(s, cfg, _sanitise(state, plans, cfg))
    # Start of turn: markers from the last turn have been read; tags expire;
    # displacement causes only last while something is still moving.
    for k in s.knowledge.values():
        k.markers.clear()
        for t in [t for t, until in k.tags.items() if until < s.turn]:
            del k.tags[t]
    relay_suspicions(s)  # I9: an emptied cache keeps the side that noticed it suspicious
    for e in s.entities.values():
        if e.vel == (0, 0):
            e.motion_cause = None
        # K4: last turn's pin was spent on this turn's AP, but the unit is still
        # pinned down this turn: a covered hit on it wounds.
        e.exposed = e.pinned
        e.pinned = False
    for beat in range(1, cfg.rules.beats + 1):
        ctx.beat = beat
        ctx.beat_start_index = len(ctx.events)
        ctx.listening.clear()
        _resolve_beat(ctx)
        recovered = _spend_stun(s)
        last = beat == cfg.rules.beats
        if recovered and last:
            _refresh_senses(ctx)  # F5: a unit that comes round at the end of a turn sees before planning
        ctx.sort_events()
        end = check_beat_end(s)
        if end is None and last:
            end = check_turn_end(s, cfg)
        if end:
            s.outcome, s.outcome_reason = end
            ctx.phase = "mission"
            ctx.emit(EK.MISSION_END, outcome=end[0], reason=end[1], turn_reached=s.turn)
        if end or last:
            s.turn += 1
        yield beat, s, ctx.events[ctx.beat_start_index :]
        if end:
            return


def resolve_turn(state: GameState, plans: dict[str, Plan], cfg: Config) -> tuple[GameState, list[Event]]:
    final = state.clone() if state.outcome else None
    events: list[Event] = []
    for _beat, s, evs in iter_turn(state, plans, cfg):
        final = s
        events.extend(evs)
    assert final is not None
    return final, events


def _apply_bonds(ctx: Ctx) -> None:
    """L5 to L7: invoke each registered BondAbility for every pair of living units on the same side whose roles match."""
    if not BOND_ABILITIES or not ctx.sync_orders:
        return
    living = sorted((e for e in ctx.s.entities.values() if e.kind == UNIT and e.alive), key=lambda e: e.id)
    for bond in BOND_ABILITIES.values():
        role_a, role_b = bond.roles
        for a in living:
            if a.role != role_a:
                continue
            for b in living:
                if b.id != a.id and b.side == a.side and b.role == role_b:
                    bond.apply(ctx, a.id, b.id)


def _resolve_beat(ctx: Ctx) -> None:
    ctx.phase = "interact"
    ctx.bond_buffs.clear()
    _drop_stunned(ctx)
    phase_interact(ctx)
    phase_stance(ctx)
    aim_step(ctx)
    ctx.watchers = overwatch_set(ctx)
    _apply_bonds(ctx)
    ctx.phase = "move"
    phase_move(ctx)
    ctx.phase = "shoot"
    phase_shoot(ctx)
    ctx.phase = "shove"
    phase_shove(ctx)
    ctx.phase = "physics"
    phase_physics(ctx)
    apply_hits(ctx)
    ctx.phase = "detonate"
    phase_detonate(ctx)
    ctx.phase = "environment"
    phase_environment(ctx)
    _refresh_senses(ctx)
    ctx.phase = "senses"
    deliver_noises(ctx)
    _check_triggers(ctx)
    ctx.phase = "mission"


def _spend_stun(s: GameState) -> bool:
    """F4: one beat of stun spent at the end of every beat. True if a living unit came round."""
    recovered = False
    for e in s.entities.values():
        if e.stunned:
            e.stunned -= 1
            recovered = recovered or (e.stunned == 0 and e.alive)
    return recovered


def _refresh_senses(ctx: Ctx) -> None:
    ctx.phase = "senses"

    def emit(kind: EK, target: str, pos: Pos, side: str) -> None:
        ctx.emit(kind, target=target, pos=pos, side=side)

    refresh_knowledge(ctx.s, ctx.r, emit, ctx.beat)

    def noticed(actor: str, target: str, pos: Pos, side: str, cause: int | None) -> int:
        return ctx.emit(EK.CACHE_NOTICED, actor=actor, target=target, pos=pos, caused_by=(cause,), side=side)

    notice_caches(ctx.s, ctx.r, ctx.beat, noticed)
    ctx.phase = "mission"


def _drop_stunned(ctx: Ctx) -> None:
    """F4: a stunned unit does nothing on this beat. Its planned action is dropped
    (one STUN_DROPPED event for an AP action) and its aim is lost."""
    idx = ctx.beat - 1
    for uid in ctx.slot_ids:
        e = ctx.s.entities.get(uid)
        if e is None or not e.alive or not e.stunned:
            continue
        ctx.aimed.pop(uid, None)
        sl = ctx.slots[uid]
        if idx >= len(sl) or sl[idx] is None:
            continue
        act = sl[idx]
        sl[idx] = None
        if costs_ap(act):
            ctx.emit(
                EK.STUN_DROPPED,
                actor=uid,
                pos=e.pos,
                caused_by=ctx.act_causes(uid),
                action=type(act).__name__,
            )


def _check_triggers(ctx: Ctx) -> None:
    """L1 to L4: the leader's conditional commands."""
    if not ctx.triggers:
        return
    s = ctx.s
    evs = ctx.beat_events()
    keep = []
    for t in ctx.triggers:
        leader = s.entities[t["leader"]]
        if not leader.alive:
            continue  # L4
        last_check = min(t["from"], t["to"]) - 1
        if ctx.beat > last_check:
            continue
        fired_by = _condition_met(ctx, t, evs)
        if fired_by is None:
            keep.append(t)
            continue
        sl = ctx.slots.get(t["ally"])
        if not sl or sl[t["to"] - 1] is not None or sl[t["from"] - 1] is None:
            continue
        sl[t["to"] - 1], sl[t["from"] - 1] = sl[t["from"] - 1], None
        ev = ctx.emit(
            EK.COMMAND_FIRED,
            actor=t["leader"],
            target=t["ally"],
            caused_by=(t["event"], fired_by),
            from_beat=t["from"],
            to_beat=t["to"],
            condition=t["condition"],
        )
        ctx.retimed[(t["ally"], t["to"])] = ev
    ctx.triggers = keep


def _condition_met(ctx: Ctx, t: dict, evs: list[Event]) -> int | None:
    s = ctx.s
    side = t["side"]
    cond = t["condition"]
    for e in evs:
        if cond == "enemy_seen" and e.kind == EK.SPOTTED and e.data.get("side") == side:
            return e.id
        if cond == "noise_in_area" and e.kind == EK.HEARD and e.data.get("side") == side:
            if t["area"] is None:
                return e.id
            x0, y0, x1, y1 = e.data["area"]
            room = s.map.rooms.get(t["area"], frozenset())
            if any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in room):
                return e.id
        if cond == "ally_wounded" and e.kind in (EK.WOUNDED, EK.KILLED):
            u = s.entities.get(e.target or "")
            if u is not None and u.side == side:
                return e.id
    return None
