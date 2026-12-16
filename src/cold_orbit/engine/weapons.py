"""Weapons (rule E3): what a unit's gun does, read from the unit and never its side."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..config import Config


@dataclass(frozen=True, slots=True)
class Gun:
    """A weapon with every number filled in from `[rules]` where the weapon gives none."""

    id: str
    shot_range: int
    aim_base: float
    aim_short_range: int
    aim_falloff: float
    noise: int


def weapon_id(entity: Any, cfg: Config) -> str | None:
    """The weapon a unit carries: its own, else its role's. None for a non-unit."""
    w = getattr(entity, "weapon", None)
    if w:
        return str(w)
    role = cfg.roles.get(getattr(entity, "role", None) or "")
    return role.weapon if role is not None else None


def gun(cfg: Config, weapon: str | None) -> Gun:
    """E3: `weapon`'s numbers; an unknown or missing weapon shoots with the `[rules]` values."""
    r = cfg.rules
    w = cfg.weapons.get(weapon or "")

    def pick(field: str, default: Any) -> Any:
        v = getattr(w, field) if w is not None else None
        return default if v is None else v

    return Gun(
        weapon or "",
        pick("shot_range", r.shot_range),
        pick("aim_base", r.aim_base),
        pick("aim_short_range", r.aim_short_range),
        pick("aim_falloff", r.aim_falloff),
        pick("noise", r.noise.get("shot", 10)),
    )


def gun_of(entity: Any, cfg: Config) -> Gun:
    return gun(cfg, weapon_id(entity, cfg))


def shot_range(entity: Any, cfg: Config) -> int:
    return gun_of(entity, cfg).shot_range


def weapon_catalogue(cfg: Config) -> dict[str, dict[str, Any]]:
    """Every weapon with its numbers filled in, for loadout screens."""
    out = {}
    for wid, w in cfg.weapons.items():
        g = gun(cfg, wid)
        out[wid] = {
            "name": w.name or wid.replace("_", " ").title(),
            "text": w.text,
            "shot_range": g.shot_range,
            "aim_base": g.aim_base,
            "aim_short_range": g.aim_short_range,
            "aim_falloff": g.aim_falloff,
            "noise": g.noise,
        }
    return out
