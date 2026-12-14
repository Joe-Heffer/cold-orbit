"""Actions, plans, serialisation and plan validation.

A plan maps each unit id to a tuple with one slot per beat. A slot holds an
action or None. Beats are numbered from 1 in commands, events and docs.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any

from ..config import CONDITIONS, Config
from .abilities import BOND_ABILITIES, KIT_ABILITIES, ability_for, has_ability
from .grid import DIRS8, Pos, cheb
from .state import CHARGE, CONSOLES, GAITS, STANCES, UNIT, WALL, WIRED_REFLEXES, GameState
from .weapons import shot_range


@dataclass(frozen=True)
class Move:
    path: tuple[Pos, ...]
    gait: str = "run"  # B2: run | sneak | crawl; sets the stance for the move


@dataclass(frozen=True)
class Stance:
    """B3: take a stance on the spot (stand, crouch or prone)."""

    stance: str


@dataclass(frozen=True)
class Shoot:
    aim: Pos


@dataclass(frozen=True)
class Overwatch:
    """W1: cover the line to `aim` for one beat and fire at the first enemy that walks into it."""

    aim: Pos


@dataclass(frozen=True)
class Aim:
    """A4: steady the next shot this turn. Lost if the unit moves, is moved or does anything else first."""


@dataclass(frozen=True)
class Bank:
    bounce: Pos
    aim: Pos


@dataclass(frozen=True)
class Throw:
    aim: Pos
    slow: bool = False
    flash: bool = False  # F1: a flashbang stuns instead of harming


@dataclass(frozen=True)
class Interact:
    feature: str  # door id, "gravity", "power:<circuit>", "drill", "cache<n>", "transmitter"
    value: str  # open | closed | on | off | start | take | plant


@dataclass(frozen=True)
class Shove:
    dir: Pos


@dataclass(frozen=True)
class Listen:
    pass


@dataclass(frozen=True)
class Tag:
    target: str


@dataclass(frozen=True)
class PlantDecoy:
    aim: Pos


@dataclass(frozen=True)
class PlantCharge:
    """X1: stick a fused breach charge on a wall square orthogonally next to you."""

    wall: Pos


@dataclass(frozen=True)
class UseItem:
    aim: Pos | None = None


@dataclass(frozen=True)
class Command:
    ally: str
    from_beat: int
    to_beat: int
    condition: str
    area: str | None = None


@dataclass(frozen=True)
class SyncOrder:
    """L5: leader heist cue that activates a paired BondAbility for the turn."""

    cue: str


@dataclass(frozen=True)
class Wait:
    pass


Action = (
    Move
    | Stance
    | Shoot
    | Aim
    | Overwatch
    | Bank
    | Throw
    | Interact
    | Shove
    | Listen
    | Tag
    | PlantDecoy
    | PlantCharge
    | UseItem
    | Command
    | SyncOrder
    | Wait
)
ACTION_TYPES: dict[str, type] = {
    c.__name__: c
    for c in (
        Move,
        Stance,
        Shoot,
        Aim,
        Overwatch,
        Bank,
        Throw,
        Interact,
        Shove,
        Listen,
        Tag,
        PlantDecoy,
        PlantCharge,
        UseItem,
        Command,
        SyncOrder,
        Wait,
    )
}
Plan = dict[str, tuple[Any, ...]]


def costs_ap(a: Any) -> bool:
    return a is not None and not isinstance(a, Wait)


# ----- serialisation ----------------------------------------------------
def _enc(v: Any) -> Any:
    if isinstance(v, tuple):
        return [_enc(x) for x in v]
    return v


def action_to_dict(a: Any) -> dict[str, Any] | None:
    if a is None:
        return None
    d = {k: _enc(v) for k, v in asdict(a).items()}
    if isinstance(a, Throw) and not a.flash:
        del d["flash"]  # F1: keep plain throws as they were stored before flashbangs
    d["type"] = type(a).__name__
    return d


def _pos(v: Any) -> Pos | None:
    return None if v is None else (int(v[0]), int(v[1]))


def action_from_dict(d: dict[str, Any] | None) -> Any:
    if d is None:
        return None
    d = dict(d)
    cls = ACTION_TYPES[d.pop("type")]
    kw: dict[str, Any] = {}
    for f in fields(cls):
        if f.name not in d:
            continue
        v = d[f.name]
        if f.name == "path":
            v = tuple(_pos(p) for p in v)
        elif f.name in ("aim", "bounce", "dir", "wall"):
            v = _pos(v)
        kw[f.name] = v
    return cls(**kw)


def plan_to_dict(plan: Plan) -> dict[str, list]:
    return {u: [action_to_dict(a) for a in slots] for u, slots in sorted(plan.items())}


def plan_from_dict(d: dict[str, list]) -> Plan:
    return {u: tuple(action_from_dict(a) for a in slots) for u, slots in d.items()}


# ----- validation -------------------------------------------------------
def unit_ap(e: Any, cfg: Config) -> int:
    """T1, K4: wounded units have fewer AP; a pin costs `pinned_ap_loss` more."""
    ap = cfg.rules.wounded_ap if e.status == "wounded" else cfg.rules.ap
    if getattr(e, "pinned", False):
        ap -= cfg.rules.pinned_ap_loss
    return max(0, ap)


def gait_range(gait: str, cfg: Config) -> int:
    """B2: the most squares a move with this gait may cover."""
    r = cfg.rules
    return {"run": r.move_range, "sneak": r.sneak_range, "crawl": r.crawl_range}.get(gait, r.move_range)


def move_reach(e: Any, gait: str, beat: int, cfg: Config) -> int:
    """B2, U4: the most squares this unit's move may cover on `beat`. Wired reflexes
    add `reflex_squares` on beats 1 to `reflex_beats`."""
    r = cfg.rules
    reach = gait_range(gait, cfg) if r.stance else r.move_range
    if WIRED_REFLEXES in getattr(e, "augments", ()) and 1 <= beat <= r.reflex_beats:
        reach += r.reflex_squares
    return reach


def _can_reach_console(state: GameState, at: Pos, console_pos: Pos, cfg: Config) -> bool:
    """D4: adjacent to a console, or in line of sight when remote_control is enabled."""
    if cheb(at, console_pos) <= 1:
        return True
    if not cfg.rules.remote_control:
        return False
    from .vision import can_see

    return can_see(state, at, console_pos, cfg.rules)


def _interact_switch_requirement(state: GameState, e: Any, feature: str, value: str, at: Pos, cfg: Config) -> str | None:
    m = state.map
    if feature == "gravity":
        if value not in ("on", "off"):
            return "gravity takes on or off"
        g = m.consoles.get("gravity")
        if g is None:
            return "no gravity switch on this map"
        if not has_ability(e, "control", cfg):
            return "only the engineer can work the gravity switch"
        if _can_reach_console(state, at, g.pos, cfg):
            return None
        return "must stand next to or see the gravity switch" if cfg.rules.remote_control else "must stand next to the gravity switch"
    if value not in ("on", "off"):
        return "power takes on or off"
    c = m.consoles.get(feature)
    if c is None:
        return f"no console {feature}"
    if not has_ability(e, "control", cfg):
        return "only the engineer can work the power panel"
    if _can_reach_console(state, at, c.pos, cfg):
        return None
    return "must stand next to or see the power panel" if cfg.rules.remote_control else "must stand next to the power panel"


def _interact_mission_console(state: GameState, e: Any, feature: str, value: str, at: Pos) -> str | None:
    m = state.map
    if feature == "drill":
        if value != "start":
            return "drill takes start"
        if state.defend:
            # O8: in a defence mission the console is the helm, and only boarders work it.
            if e.side == "crew":
                return "the crew hold the helm: keep the boarders off it"
            c = m.consoles.get("drill")
            if c is None:
                return "no helm on this map"
            if state.helm_taken:
                return "the helm is already taken"
            return None if cheb(at, c.pos) <= 1 else "must stand next to the helm"
        if e.side != "crew":
            return "only the crew can start the drill"
        c = m.consoles.get("drill")
        if c is None:
            return "no drill on this map"
        return None if cheb(at, c.pos) <= 1 else "must stand next to the drill console"
    c = m.consoles.get(feature)
    if c is not None and c.kind == "cache":
        if value != "take":
            return "a cache takes take"
        if e.side != "crew":
            return "only the crew can take salvage"
        if feature in state.loot:
            return "the cache is empty"
        return None if cheb(at, c.pos) <= 1 else "must stand next to the cache"
    if feature == "transmitter":
        if value != "plant":
            return "the transmitter takes plant"
        if c is None or state.transmitter_job is None:
            return "no transmitter job on this mission"
        if e.id != state.transmitter_job:
            return "only the crew member who took the transmitter job can plant it"
        if state.transmitter is not None:
            return "the transmitter is already planted"
        return None if cheb(at, c.pos) <= 1 else "must stand next to the transmitter point"
    return f"unknown feature {feature!r}"


def interact_requirement(state: GameState, e: Any, feature: str, value: str, at: Pos, cfg: Config) -> str | None:
    """Return an error message if unit `e` standing at `at` cannot set `feature` to `value`."""
    m = state.map
    if feature in m.doors:
        if value not in ("open", "closed"):
            return "doors take open or closed"
        if cheb(at, m.doors[feature]) <= 1:
            return None
        k = m.consoles.get("doors")
        if k and has_ability(e, "control", cfg) and _can_reach_console(state, at, k.pos, cfg):
            return None
        return f"must stand next to {feature} (or, as engineer, reach the door control)"
    if feature == "gravity" or feature.startswith("power:"):
        return _interact_switch_requirement(state, e, feature, value, at, cfg)
    return _interact_mission_console(state, e, feature, value, at)


def _validate_move(
    state: GameState, e: Any, a: Move, at: Pos, beat: int, tag: str, cfg: Config, errs: list[str]
) -> Pos:
    r = cfg.rules
    path, gait = a.path, a.gait
    if not path:
        errs.append(f"{tag}: empty path")
        return at
    if gait not in GAITS:
        errs.append(f"{tag}: gait must be one of {GAITS}")
        return at
    if gait != "run" and not r.stance:
        errs.append(f"{tag}: stances are switched off in this config")
        return at
    reach = move_reach(e, gait, beat, cfg)
    if len(path) > reach:
        errs.append(f"{tag}: a {gait} covers at most {reach} squares")
    prev = at
    ok = True
    walks = e.walks(state.gravity)
    for p in path:
        if cheb(prev, p) != 1:
            errs.append(f"{tag}: path step {prev}→{p} is not adjacent")
            ok = False
            break
        if walks and not state.can_step(prev, p):
            errs.append(f"{tag}: path step into {p} is blocked")
            ok = False
            break
        prev = p
    return path[-1] if ok and walks else at


def _validate_combat_action(
    state: GameState, a: Shoot | Aim | Overwatch | Bank, at: Pos, tag: str, cfg: Config, errs: list[str],
    reach: int | None = None,
) -> None:
    """`reach` is the shooter's weapon range (E3); None takes `rules.shot_range`."""
    r = cfg.rules
    reach = r.shot_range if reach is None else reach
    match a:
        case Shoot(aim=aim):
            if aim == at:
                errs.append(f"{tag}: cannot aim at your own square")
            elif cheb(at, aim) > reach:
                errs.append(f"{tag}: {aim} is beyond shot range {reach}")
        case Aim():
            if not r.accuracy:
                errs.append(f"{tag}: aiming is switched off in this config")
        case Overwatch(aim=aim):
            if not r.overwatch:
                errs.append(f"{tag}: overwatch is switched off in this config")
            elif aim == at:
                errs.append(f"{tag}: cannot cover your own square")
            elif cheb(at, aim) > reach:
                errs.append(f"{tag}: {aim} is beyond shot range {reach}")
        case Bank(bounce=b, aim=aim):
            if not state.blocks_effect(b):
                errs.append(f"{tag}: bounce square {b} is not a wall")
            elif cheb(at, b) + cheb(b, aim) > reach:
                errs.append(f"{tag}: banked shot longer than {reach}")


def _validate_throw(
    a: Throw, at: Pos, tag: str, cfg: Config, stock: dict[str, int], errs: list[str]
) -> None:
    r = cfg.rules
    if a.flash:
        stock["flashbangs"] -= 1
        if not r.flashbang:
            errs.append(f"{tag}: flashbangs are switched off in this config")
        elif a.slow:
            errs.append(f"{tag}: a flashbang cannot be slow")
        elif stock["flashbangs"] < 0:
            errs.append(f"{tag}: no flashbangs left")
    elif a.slow:
        stock["slow"] -= 1
        if stock["slow"] < 0:
            errs.append(f"{tag}: no slow grenades left")
    else:
        stock["grenades"] -= 1
        if stock["grenades"] < 0:
            errs.append(f"{tag}: no grenades left")
    if cheb(at, a.aim) > r.throw_range:
        errs.append(f"{tag}: {a.aim} is beyond throw range {r.throw_range}")


def _validate_gear_action(
    state: GameState,
    side: str,
    plan: Plan,
    e: Any,
    a: PlantDecoy | PlantCharge | UseItem | Command | SyncOrder,
    at: Pos,
    beat: int,
    tag: str,
    cfg: Config,
    stock: dict[str, int],
    charges: set[Pos],
    errs: list[str],
) -> None:
    r = cfg.rules
    match a:
        case PlantDecoy(aim=aim):
            stock["decoys"] -= 1
            if stock["decoys"] < 0:
                errs.append(f"{tag}: no decoys left")
            if cheb(at, aim) > r.decoy_range:
                errs.append(f"{tag}: {aim} is beyond decoy range {r.decoy_range}")
        case PlantCharge(wall=w):
            charges.add(w)
            if len(charges) > e.charges:
                errs.append(f"{tag}: no breach charges left")
            err = charge_requirement(state, w, at)
            if err:
                errs.append(f"{tag}: {err}")
        case UseItem(aim=aim):
            stock["items"] += 1
            if e.item is None or stock["items"] > 1:
                errs.append(f"{tag}: no escape item left")
                return
            errs.extend(f"{tag}: {m}" for m in _item_errors(state, e, aim, at, cfg))
        case Command():
            errs.extend(f"{tag}: {m}" for m in _command_errors(state, side, plan, a, beat, cfg))
        case SyncOrder():
            errs.extend(f"{tag}: {m}" for m in _sync_order_errors(state, side, a, cfg))


def _validate_unit_slots(
    state: GameState,
    side: str,
    plan: Plan,
    uid: str,
    e: Any,
    slots: tuple[Any, ...],
    know: Any,
    cfg: Config,
    errs: list[str],
) -> None:
    r = cfg.rules
    at = e.pos
    stock: dict[str, int] = {
        "grenades": e.grenades,
        "slow": e.slow_grenades,
        "flashbangs": int(getattr(e, "flashbangs", 0)),
        "decoys": e.decoys,
        "items": 0,
    }
    charges: set[Pos] = set()
    for i, a in enumerate(slots):
        beat = i + 1
        if a is None or isinstance(a, Wait):
            continue
        tag = f"{uid} beat {beat}"
        need = ability_for(a)
        if need and need not in KIT_ABILITIES and not has_ability(e, need, cfg):  # E2: kit is checked by stock
            errs.append(f"{tag}: {type(a).__name__} needs the {need} ability")
            continue
        match a:
            case Move():
                at = _validate_move(state, e, a, at, beat, tag, cfg, errs)
            case Stance(stance=st):
                if not r.stance:
                    errs.append(f"{tag}: stances are switched off in this config")
                elif st not in STANCES:
                    errs.append(f"{tag}: stance must be one of {STANCES}")
            case Shoot() | Aim() | Overwatch() | Bank():
                _validate_combat_action(state, a, at, tag, cfg, errs, shot_range(e, cfg))
            case Throw():
                _validate_throw(a, at, tag, cfg, stock, errs)
            case Interact(feature=f, value=v):
                err = interact_requirement(state, e, f, v, at, cfg)
                if err:
                    errs.append(f"{tag}: {err}")
            case Shove(dir=d):
                if d not in DIRS8:
                    errs.append(f"{tag}: shove needs one of the eight directions")
            case Listen():
                pass
            case Tag(target=t):
                if know is None or t not in know.visible:
                    errs.append(f"{tag}: {t} is not in sight")
            case PlantDecoy() | PlantCharge() | UseItem() | Command() | SyncOrder():
                _validate_gear_action(state, side, plan, e, a, at, beat, tag, cfg, stock, charges, errs)
            case _:
                errs.append(f"{tag}: unknown action {a!r}")


def validate_plan(state: GameState, side: str, plan: Plan, cfg: Config) -> list[str]:
    """Check a plan against what `side` can see. `state` should be that side's
    view (see `view.make_view`); hidden enemies are never consulted."""
    r = cfg.rules
    errs: list[str] = []
    know = state.knowledge.get(side)
    for uid, slots in plan.items():
        e = state.entities.get(uid)
        if e is None or e.kind != UNIT or e.side != side:
            errs.append(f"{uid}: not one of your units")
            continue
        if not e.alive:
            if any(costs_ap(a) for a in slots):
                errs.append(f"{uid}: is dead")
            continue
        if len(slots) != r.beats:
            errs.append(f"{uid}: plan needs exactly {r.beats} beat slots")
            continue
        used = sum(1 for a in slots if costs_ap(a))
        if used > unit_ap(e, cfg):
            errs.append(f"{uid}: {used} actions but only {unit_ap(e, cfg)} AP")
        _validate_unit_slots(state, side, plan, uid, e, slots, know, cfg, errs)
    return errs


def charge_requirement(state: GameState, wall: Pos, at: Pos) -> str | None:
    """X1: why a breach charge cannot go on `wall` from `at`, or None."""
    if abs(wall[0] - at[0]) + abs(wall[1] - at[1]) != 1:
        return "a breach charge goes on a wall square straight next to you (not diagonal)"
    if not state.map.in_bounds(wall) or state.map.char(wall) != WALL:
        return "a breach charge only goes on a plain wall"
    if wall in state.holes:
        return "that wall is already blown open"
    if any(x.kind == CHARGE and x.present and x.pos == wall for x in state.entities.values()):
        return "that wall already has a charge on it"
    return None


def _item_errors(state: GameState, e: Any, aim: Pos | None, at: Pos, cfg: Config) -> list[str]:
    item = e.item
    if item == "breach_seal":
        if aim is None or aim not in state.map.window_at or cheb(at, aim) > 1:
            return ["breach seal needs an adjacent window as its target"]
    elif item == "smoke":
        if aim is None or cheb(at, aim) > cfg.rules.throw_range:
            return ["smoke needs a target square within throw range"]
    elif item == "medical_foam":
        if aim is not None and cheb(at, aim) > 1:
            return ["medical foam reaches only yourself or an adjacent ally"]
    return []


def _command_errors(state: GameState, side: str, plan: Plan, a: Command, beat: int, cfg: Config) -> list[str]:
    errs = []
    beats = cfg.rules.beats
    ally = state.entities.get(a.ally)
    if ally is None or ally.side != side or ally.kind != UNIT:
        return [f"{a.ally} is not an ally"]
    if a.condition not in CONDITIONS:
        errs.append(f"condition must be one of {CONDITIONS}")
    if a.condition == "noise_in_area" and a.area is not None and a.area not in state.map.rooms:
        errs.append(f"unknown room {a.area!r}")
    if not (1 <= a.from_beat <= beats and 1 <= a.to_beat <= beats):
        errs.append("beats out of range")
        return errs
    if a.from_beat == a.to_beat:
        errs.append("from and to beats must differ")
    if a.from_beat <= beat or a.to_beat <= beat:
        errs.append("a command can only move actions on later beats")
    slots = plan.get(a.ally)
    if not slots or not costs_ap(slots[a.from_beat - 1]):
        errs.append(f"{a.ally} has no action on beat {a.from_beat}")
    elif slots[a.to_beat - 1] is not None:
        errs.append(f"{a.ally} already has an action on beat {a.to_beat}")
    return errs


def _sync_order_errors(state: GameState, side: str, a: SyncOrder, cfg: Config) -> list[str]:
    if not cfg.rules.bond_sync:
        return ["heist cues are switched off in this config"]
    bond = BOND_ABILITIES.get(a.cue)
    if bond is None:
        return [f"unknown heist cue {a.cue!r}; known: {tuple(BOND_ABILITIES)}"]
    living_roles = {u.role for u in state.units(side)}
    missing = [r for r in bond.roles if r not in living_roles]
    if missing:
        return [f"{bond.label or a.cue} needs a living {' and '.join(missing)}"]
    return []


def empty_plan(state: GameState, side: str, cfg: Config) -> Plan:
    return {u.id: (None,) * cfg.rules.beats for u in state.units(side)}


def console_kinds() -> dict[str, str]:
    return dict(CONSOLES)
