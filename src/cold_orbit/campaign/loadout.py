"""Loadouts in the campaign (rules M6, C10): the ship's locker, buying into it and equipping.

The locker holds kit counts by name (`grenades`, ...), weapons as `weapon:<id>` and escape
items as `item:<id>`. Equipping moves things between a crew member and the locker and is
free; capacity (tactical E1) and the outfitter's per-member limits (`kits.*.max`) apply."""

from __future__ import annotations

from ..config import ITEMS
from .actions import Equip, EquipAll, Outfit
from .config import CampaignConfig, kit_load, member_weapon
from .context import Ctx, member
from .events import CK
from .names import KITS
from .state import CampaignState, CrewMember


def _add(s: CampaignState, key: str, n: int) -> None:
    s.locker[key] = s.locker.get(key, 0) + n
    if s.locker[key] <= 0:
        del s.locker[key]


def target_of(m: CrewMember, a: Equip, cc: CampaignConfig) -> tuple[str, str | None, dict[str, int]]:
    """The loadout `a` asks for: weapon, item and every kit count."""
    weapon = a.weapon or member_weapon(cc, m)
    item = m.item if a.item is None else (a.item or None)
    kit = {k: int((a.kit or {}).get(k, getattr(m, k))) for k in KITS}
    return weapon, item, kit


def _equips(a: EquipAll) -> list[Equip]:
    return [Equip(str(d.get("crew")), d.get("weapon"), d.get("item"), d.get("kit")) for d in a.loadouts]


def check_equip_all(s: CampaignState, a: EquipAll, cc: CampaignConfig) -> list[str]:
    """Each loadout must be possible on its own terms (E1, kit max); together they must fit
    in the locker plus what these crew members carry now."""
    eqs = _equips(a)
    ids = [e.crew for e in eqs]
    if len(set(ids)) != len(ids):
        return ["a crew member appears twice"]
    pool = dict(s.locker)
    for e in eqs:
        m = member(s, e.crew)
        if m is None or m.status == "dead":
            return ["no such crew member"]
        for k in e.kit or {}:
            if k not in KITS:
                return [f"unknown kit {k!r}"]
        _give(pool, m, cc)
    for e in eqs:
        m = s.member(e.crew)
        weapon, item, kit = target_of(m, e, cc)
        if weapon not in cc.weapons:
            return [f"unknown weapon {weapon!r}"]
        if item is not None and item not in ITEMS:
            return [f"unknown escape item {item!r}"]
        for k, n in kit.items():
            if n < 0:
                return [f"{k.replace('_', ' ')} cannot be negative"]
            if n > getattr(m, k) and n > cc.rules.kits[k].max:
                return [f"carries at most {cc.rules.kits[k].max} {k.replace('_', ' ')}"]
        load = kit_load(cc, kit)
        if load > cc.kit_capacity and load > kit_load(cc, {k: getattr(m, k) for k in KITS}):
            return [f"{m.name} has no room: kit capacity is {cc.kit_capacity}"]
        _take(pool, weapon, item, kit)
    short = sorted(k for k, n in pool.items() if n < 0)
    if short:
        return ["not enough in the locker: " + ", ".join(k.replace("weapon:", "").replace("item:", "").replace("_", " ") for k in short)]
    return []


def apply_equip_all(ctx: Ctx, a: EquipAll) -> None:
    s, cc = ctx.s, ctx.cc
    eqs = _equips(a)
    targets = [(s.member(e.crew), *target_of(s.member(e.crew), e, cc)) for e in eqs]
    for m, *_ in targets:
        _give(s.locker, m, cc)
    for m, weapon, item, kit in targets:
        _take(s.locker, weapon, item, kit)
        m.weapon, m.item = weapon, item
        for k, n in kit.items():
            setattr(m, k, n)
    s.locker = {k: n for k, n in s.locker.items() if n > 0}
    for m, *_ in targets:
        _after_equip(ctx, m)


def _give(pool: dict[str, int], m: CrewMember, cc: CampaignConfig) -> None:
    pool[f"weapon:{member_weapon(cc, m)}"] = pool.get(f"weapon:{member_weapon(cc, m)}", 0) + 1
    if m.item:
        pool[f"item:{m.item}"] = pool.get(f"item:{m.item}", 0) + 1
    for k in KITS:
        pool[k] = pool.get(k, 0) + getattr(m, k)


def _take(pool: dict[str, int], weapon: str, item: str | None, kit: dict[str, int]) -> None:
    pool[f"weapon:{weapon}"] = pool.get(f"weapon:{weapon}", 0) - 1
    if item:
        pool[f"item:{item}"] = pool.get(f"item:{item}", 0) - 1
    for k, n in kit.items():
        pool[k] = pool.get(k, 0) - n


def _after_equip(ctx: Ctx, m: CrewMember) -> None:
    s, cc = ctx.s, ctx.cc
    if s.mission is not None:  # a mission is waiting: its crew goes in with the new loadout
        s.mission.crew = [m.start() if c.id == m.id else c for c in s.mission.crew]
    weapon = member_weapon(cc, m)
    ctx.emit(
        CK.EQUIPPED,
        f"{m.name} kits up: {cc.weapons[weapon]['name'].lower()}, {_kit_text(m)}.",
        crew=m.id,
        weapon=weapon,
        item=m.item,
        kit={k: getattr(m, k) for k in KITS},
    )


def check_equip(s: CampaignState, a: Equip, cc: CampaignConfig) -> list[str]:
    m = member(s, a.crew)
    if m is None or m.status == "dead":
        return ["no such crew member"]
    for k in a.kit or {}:
        if k not in KITS:
            return [f"unknown kit {k!r}"]
    weapon, item, kit = target_of(m, a, cc)
    if weapon not in cc.weapons:
        return [f"unknown weapon {weapon!r}"]
    if item is not None and item not in ITEMS:
        return [f"unknown escape item {item!r}"]
    if weapon != member_weapon(cc, m) and s.locker.get(f"weapon:{weapon}", 0) < 1:
        return [f"no {cc.weapons[weapon]['name'].lower()} in the locker"]
    if item is not None and item != m.item and s.locker.get(f"item:{item}", 0) < 1:
        return [f"no {item.replace('_', ' ')} in the locker"]
    for k, n in kit.items():
        if n < 0:
            return [f"{k.replace('_', ' ')} cannot be negative"]
        more = n - getattr(m, k)
        if more > s.locker.get(k, 0):
            return [f"not enough {k.replace('_', ' ')} in the locker"]
        if more > 0 and n > cc.rules.kits[k].max:
            return [f"carries at most {cc.rules.kits[k].max} {k.replace('_', ' ')}"]
    load = kit_load(cc, kit)
    if load > cc.kit_capacity and load > kit_load(cc, {k: getattr(m, k) for k in KITS}):
        return [f"{m.name} has no room: kit capacity is {cc.kit_capacity}"]
    return []


def apply_equip(ctx: Ctx, a: Equip) -> None:
    s, cc = ctx.s, ctx.cc
    m = s.member(a.crew)
    weapon, item, kit = target_of(m, a, cc)
    old = member_weapon(cc, m)
    if weapon != old:
        _add(s, f"weapon:{old}", 1)
        _add(s, f"weapon:{weapon}", -1)
    m.weapon = weapon
    if item != m.item:
        if m.item:
            _add(s, f"item:{m.item}", 1)
        if item:
            _add(s, f"item:{item}", -1)
        m.item = item
    for k, n in kit.items():
        _add(s, k, getattr(m, k) - n)
        setattr(m, k, n)
    _after_equip(ctx, m)


def _kit_text(m: CrewMember) -> str:
    parts = [f"{getattr(m, k)} {k.replace('_', ' ')}" for k in KITS if getattr(m, k)]
    parts.append(m.item.replace("_", " ") if m.item else "no escape item")
    return ", ".join(parts)


def check_outfit(s: CampaignState, a: Outfit, cc: CampaignConfig) -> list[str]:
    """M6: what an outfitter will not sell (the price and the service are checked by the caller)."""
    m = member(s, a.crew) if a.crew else None
    if a.crew and (m is None or m.status == "dead"):
        return ["no such crew member"]
    if a.qty <= 0:
        return ["buy at least one"]
    if a.kit.startswith("item:"):
        if a.kit[5:] not in ITEMS:
            return [f"unknown escape item {a.kit[5:]!r}"]
        if m is not None and (m.item is not None or a.qty != 1):
            return [f"{m.name} already carries an escape item"]
    elif a.kit.startswith("weapon:"):
        w = a.kit[7:]
        if w not in cc.rules.weapon_prices:
            return [f"no outfitter sells {w!r}"]
        if m is not None and a.qty != 1:
            return ["a crew member carries one weapon"]
    elif a.kit in KITS:
        if m is not None:
            kit = cc.rules.kits[a.kit]
            if getattr(m, a.kit) + a.qty > kit.max:
                return [f"carries at most {kit.max}"]
            load = kit_load(cc, {k: getattr(m, k) + (a.qty if k == a.kit else 0) for k in KITS})
            if load > cc.kit_capacity:
                return [f"{m.name} has no room: kit capacity is {cc.kit_capacity}"]
    else:
        return [f"unknown kit {a.kit!r}"]
    return []


def take_outfit(s: CampaignState, a: Outfit, cc: CampaignConfig) -> str:
    """Put what `a` bought on the crew member or in the locker; returns what, in words."""
    m = s.member(a.crew) if a.crew else None
    if a.kit.startswith("weapon:"):
        w = a.kit[7:]
        what = cc.weapons[w]["name"].lower()
        if m is None:
            _add(s, a.kit, a.qty)
            return f"{a.qty} {what}" if a.qty > 1 else f"a {what}"
        _add(s, f"weapon:{member_weapon(cc, m)}", 1)
        m.weapon = w
        return f"a {what}"
    if a.kit.startswith("item:"):
        what = a.kit[5:].replace("_", " ")
        if m is None:
            _add(s, a.kit, a.qty)
        else:
            m.item = a.kit[5:]
        return f"{a.qty} {what}" if a.qty > 1 else what
    if m is None:
        _add(s, a.kit, a.qty)
    else:
        setattr(m, a.kit, getattr(m, a.kit) + a.qty)
    return f"{a.qty} {a.kit.replace('_', ' ')}"
