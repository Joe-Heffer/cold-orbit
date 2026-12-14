"""Ability registry.

Each role in the config lists ability names. Actions that need an ability are
mapped here. Bond abilities (paired crew abilities) are out of scope for v0.1;
`BOND_ABILITIES` is the extension point: register a `BondAbility` and the
resolver calls its `apply` in phase 1 for every pair of living units whose
roles match.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..config import Config

# Action class name -> ability required (None: anyone may use it)
REQUIRED: dict[str, str | None] = {
    "Move": None,
    "Stance": None,
    "Shoot": None,
    "Bank": "bank_shot",
    "Throw": None,  # checked against grenade stock and the slow_grenade or flashbang ability below
    "Interact": None,  # gravity and power need `control`; checked in interact_requirement
    "Shove": None,
    "Listen": "listen",
    "Tag": "tag",
    "PlantDecoy": "decoy",
    "PlantCharge": "breach_charge",
    "UseItem": None,
    "Command": "command",
    "SyncOrder": "command",
    "Wait": None,
}


def ability_for(action: Any) -> str | None:
    name = type(action).__name__
    if name == "Throw":
        if getattr(action, "flash", False):
            return "flashbang"
        return "slow_grenade" if action.slow else "grenade"
    return REQUIRED.get(name)


# E2: kit abilities follow what a unit carries, not its role. Anyone holding the kit
# may use it; the role lists only its signature abilities.
KIT_ABILITIES: dict[str, str] = {
    "grenade": "grenades",
    "slow_grenade": "slow_grenades",
    "decoy": "decoys",
    "breach_charge": "charges",
    "flashbang": "flashbangs",
}


def has_ability(entity: Any, ability: str, cfg: Config) -> bool:
    stock = KIT_ABILITIES.get(ability)
    if stock is not None:
        return int(getattr(entity, stock, 0) or 0) > 0
    role = cfg.roles.get(entity.role or "")
    return role is not None and ability in role.abilities


def abilities_of(entity: Any, cfg: Config) -> list[str]:
    """The role's signature abilities plus the kit abilities this unit carries now."""
    role = cfg.roles.get(entity.role or "")
    out = [a for a in (role.abilities if role else ()) if a not in KIT_ABILITIES]
    out += [a for a, k in KIT_ABILITIES.items() if int(getattr(entity, k, 0) or 0) > 0]
    return out


@dataclass(frozen=True)
class BondAbility:
    """L5 to L7: a paired heist cue triggered by a leader's SyncOrder."""

    name: str
    roles: tuple[str, str]
    apply: Callable[[Any, str, str], None]  # (ctx, unit_a, unit_b)
    label: str = ""
    summary: str = ""


def _active_sync_order(ctx: Any, side: str, cue: str) -> int | None:
    """L7: return the SYNC_ORDERED event id if `side` has an active cue and its leader is alive."""
    if not ctx.r.bond_sync:
        return None
    for order in ctx.sync_orders:
        if order["side"] == side and order["cue"] == cue:
            leader = ctx.s.entities.get(order["leader"])
            if leader is not None and leader.alive:
                return order["event"]
    return None


def _arm_bond(
    ctx: Any,
    bond_name: str,
    label: str,
    partner: str,
    beneficiary: str,
    causes: tuple[int | None, ...],
    *,
    tagged_only: bool = False,
) -> None:
    if beneficiary in ctx.bond_buffs:
        return
    ctx.bond_buffs[beneficiary] = {
        "bond": bond_name,
        "label": label,
        "partner": partner,
        "causes": tuple(c for c in causes if c is not None),
        "tagged_only": tagged_only,
    }


def _apply_breach_and_clear(ctx: Any, eng_id: str, gun_id: str) -> None:
    from .events import EK

    eng = ctx.s.entities[eng_id]
    order_ev = _active_sync_order(ctx, eng.side, "breach_and_clear")
    if order_ev is None:
        return
    setup_ev = None
    for ev in reversed(ctx.events):
        if ev.kind == EK.WALL_BREACHED and ev.actor == eng_id:
            setup_ev = ev.id
            break
        if ev.kind == EK.DOOR_CHANGED and ev.actor == eng_id and ev.data.get("state") == "open":
            setup_ev = ev.id
            break
    if setup_ev is not None:
        _arm_bond(ctx, "breach_and_clear", "Breach & Clear", eng_id, gun_id, (order_ev, setup_ev))


def _apply_pin_and_flank(ctx: Any, gun_id: str, sco_id: str) -> None:
    from .events import EK

    gun = ctx.s.entities[gun_id]
    order_ev = _active_sync_order(ctx, gun.side, "pin_and_flank")
    if order_ev is None:
        return
    setup_ev = None
    for ev in reversed(ctx.events):
        if ev.actor == gun_id and ev.kind in (EK.SHOT, EK.BANK_SHOT, EK.OVERWATCH_FIRED, EK.THROWN):
            setup_ev = ev.id
            break
        if ev.kind == EK.DETONATED and ev.actor and ev.actor.startswith(f"grenade.{gun_id}."):
            setup_ev = ev.id
            break
    if setup_ev is None and not gun.stunned:
        act = ctx.action_of(gun_id)
        if act is not None and type(act).__name__ in ("Shoot", "Bank", "Overwatch"):
            setup_ev = order_ev
    if setup_ev is not None:
        causes = (order_ev,) if setup_ev == order_ev else (order_ev, setup_ev)
        _arm_bond(ctx, "pin_and_flank", "Pin & Flank", gun_id, sco_id, causes)


def _apply_mark_and_bank(ctx: Any, sco_id: str, gun_id: str) -> None:
    from .events import EK

    sco = ctx.s.entities[sco_id]
    order_ev = _active_sync_order(ctx, sco.side, "mark_and_bank")
    if order_ev is None:
        return
    setup_ev = None
    for ev in reversed(ctx.events):
        if ev.kind == EK.TAGGED and ev.actor == sco_id:
            setup_ev = ev.id
            break
    has_tags = bool(ctx.s.knowledge.get(sco.side) and ctx.s.knowledge[sco.side].tags)
    if setup_ev is not None or has_tags:
        causes = (order_ev, setup_ev) if setup_ev is not None else (order_ev,)
        _arm_bond(ctx, "mark_and_bank", "Mark & Bank", sco_id, gun_id, causes, tagged_only=True)


BOND_ABILITIES: dict[str, BondAbility] = {
    "breach_and_clear": BondAbility(
        name="breach_and_clear",
        roles=("engineer", "gunner"),
        apply=_apply_breach_and_clear,
        label="Breach & Clear",
        summary="Engineer breaches a wall or opens a door → Gunner's follow-up shot gains +20% accuracy and pierces cover",
    ),
    "pin_and_flank": BondAbility(
        name="pin_and_flank",
        roles=("gunner", "scout"),
        apply=_apply_pin_and_flank,
        label="Pin & Flank",
        summary="Gunner fires, overwatches or throws a grenade → Scout's follow-up shot gains +20% accuracy and pierces cover",
    ),
    "mark_and_bank": BondAbility(
        name="mark_and_bank",
        roles=("scout", "gunner"),
        apply=_apply_mark_and_bank,
        label="Mark & Bank",
        summary="Scout tags a guard → Gunner's shot or bank shot at a tagged guard gains +20% accuracy and pierces cover",
    ),
}
