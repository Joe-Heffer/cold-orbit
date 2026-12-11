"""Working context for resolving one turn. Internal to the engine."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from ..config import Config
from .events import EK, Event
from .grid import Pos
from .state import GameState


class Ctx:
    __slots__ = (
        "s",
        "cfg",
        "r",
        "slots",
        "slot_ids",
        "events",
        "turn",
        "beat",
        "phase",
        "retimed",
        "hits",
        "pins",
        "noises",
        "sparks",
        "listening",
        "triggers",
        "sync_orders",
        "bond_buffs",
        "watchers",
        "aimed",
        "beat_start_index",
    )

    def __init__(self, state: GameState, cfg: Config, slots: dict[str, list[Any]]):
        self.s = state
        self.cfg = cfg
        self.r = cfg.rules
        self.slots = slots
        self.slot_ids: tuple[str, ...] = tuple(sorted(slots))
        self.events: list[Event] = []
        self.turn = state.turn
        self.beat = 0
        self.phase = "start"
        self.retimed: dict[tuple[str, int], int] = {}  # (unit, beat) -> COMMAND_FIRED event id
        self.hits: list[tuple[str, tuple[int, ...], Pos]] = []
        self.pins: list[tuple[str, tuple[int, ...], Pos | None]] = []  # K4: covered hits
        self.noises: list[tuple[Pos, str, str | None, int | None]] = []
        self.sparks: list[tuple[frozenset[Pos], int]] = []
        self.listening: set[str] = set()
        self.triggers: list[dict[str, Any]] = []
        self.sync_orders: list[dict[str, Any]] = []  # L5: active leader heist cues this turn
        self.bond_buffs: dict[str, dict[str, Any]] = {}  # L6: this beat's armed bond buffs by payoff unit id
        self.watchers: dict[str, tuple[Pos, int, bool]] = {}  # this beat's overwatch: uid -> (aim, set event, aimed)
        self.aimed: dict[str, tuple[Pos, int]] = {}  # A4: uid -> (square it aimed from, AIMED event)
        self.beat_start_index = 0

    @property
    def abs_beat(self) -> int:
        return self.turn * self.r.beats + self.beat

    # ----- events --------------------------------------------------------
    def reserve(self) -> int:
        i = self.s.next_event_id
        self.s.next_event_id += 1
        return i

    def emit(
        self,
        kind: EK,
        actor: str | None = None,
        target: str | None = None,
        pos: Pos | None = None,
        caused_by: tuple[int | None, ...] | list[int | None] = (),
        event_id: int | None = None,
        **data: Any,
    ) -> int:
        eid = event_id if event_id is not None else self.reserve()
        if not caused_by:
            causes: tuple[int, ...] = ()
        elif len(caused_by) == 1:
            c0 = caused_by[0]
            causes = (c0,) if c0 is not None else ()
        else:
            causes = tuple(sorted({c for c in caused_by if c is not None}))
        self.events.append(
            Event(eid, self.turn, self.beat, self.phase, kind, actor, target, pos, causes, data)
        )
        return eid

    def beat_events(self) -> list[Event]:
        return self.events[self.beat_start_index :]

    def sort_events(self) -> None:
        self.events.sort(key=lambda e: e.id)

    # ----- actions -------------------------------------------------------
    def action_of(self, uid: str) -> Any:
        sl = self.slots.get(uid)
        b = self.beat
        if not sl or b < 1 or b > len(sl):
            return None
        return sl[b - 1]

    def acting(self, *types: type) -> Iterator[tuple[str, Any]]:
        """Living units with an action of one of `types` on this beat, in id order."""
        idx = self.beat - 1
        if idx < 0:
            return
        entities = self.s.entities
        slots = self.slots
        for uid in self.slot_ids:
            sl = slots[uid]
            if idx >= len(sl):
                continue
            act = sl[idx]
            if act is None or not isinstance(act, types):
                continue
            e = entities.get(uid)
            if e is not None and e.alive:
                yield uid, act

    def act_causes(self, uid: str) -> tuple[int, ...]:
        c = self.retimed.get((uid, self.beat))
        return (c,) if c is not None else ()

    def env_cause(self, key: str) -> int | None:
        return self.s.causes.get(key)

    def stun_cause(self, uid: str) -> int | None:
        """F4, F6: the STUNNED event behind a unit's current stun, if it is stunned."""
        e = self.s.entities.get(uid)
        return self.s.causes.get(f"stun:{uid}") if e is not None and e.stunned else None

    # ----- deferred effects ----------------------------------------------
    def noise(self, pos: Pos, kind: str, side: str | None, cause: int | None) -> None:
        self.noises.append((pos, kind, side, cause))

    def hit(self, target: str, causes: tuple[int | None, ...], pos: Pos, **data) -> None:
        e = self.s.entities[target]
        mc = e.motion_cause
        # F6: a stunned unit has no cover or screen, so its stun is a cause of the hit.
        hit_id = self.emit(EK.HIT, target=target, pos=pos, caused_by=tuple(causes) + (mc, self.stun_cause(target)), **data)
        self.hits.append((target, (hit_id,), pos))

    def pin(self, target: str, causes: tuple[int | None, ...], pos: Pos, cover: Pos | None) -> None:
        """K4: a hit that cover turns into a pin. B7: `cover` is None for a prone unit in a blast."""
        hit_id = self.emit(EK.HIT, target=target, pos=pos, caused_by=tuple(causes), cover=cover)
        self.pins.append((target, (hit_id,), cover))
