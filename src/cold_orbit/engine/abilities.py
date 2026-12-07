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
    "Wait": None,
}


def ability_for(action: Any) -> str | None:
    name = type(action).__name__
    if name == "Throw":
        if getattr(action, "flash", False):
            return "flashbang"
        return "slow_grenade" if action.slow else "grenade"
    return REQUIRED.get(name)


def has_ability(entity: Any, ability: str, cfg: Config) -> bool:
    role = cfg.roles.get(entity.role or "")
    return role is not None and ability in role.abilities


@dataclass(frozen=True)
class BondAbility:
    """A paired ability. Not used in v0.1."""

    name: str
    roles: tuple[str, str]
    apply: Callable[[Any, str, str], None]  # (ctx, unit_a, unit_b)


BOND_ABILITIES: dict[str, BondAbility] = {}
