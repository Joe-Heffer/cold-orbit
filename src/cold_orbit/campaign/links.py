"""Cross-file checks on the campaign config: every id one file names must exist in
another. CampaignConfig's validator runs them in a fixed order, so the first error
reported for a broken config is stable."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..config import AUGMENTS
from .bases import SERVICE_PANEL, visible_points
from .names import KITS, REGIONS, THROTTLES

if TYPE_CHECKING:
    from .config import CampaignConfig, Outcome, Station


def check_links(cc: CampaignConfig) -> None:
    _check_rule_sets(cc)
    _check_rule_links(cc)
    for sid, s in cc.stations.items():
        _check_station(cc, sid, s)
    _check_gates(cc)
    _check_encounters(cc)
    _check_ships(cc)
    _check_lore(cc)
    _check_arc(cc)
    _check_traffic(cc)
    _check_crew(cc)


def _check_rule_sets(cc: CampaignConfig) -> None:
    """Rule tables keyed by a fixed set of names."""
    r = cc.rules
    if set(r.throttles) != set(THROTTLES):
        raise ValueError(f"throttles must be {THROTTLES}")
    if set(r.danger) != set(REGIONS):
        raise ValueError(f"danger must give {REGIONS}")
    if set(r.augments) - set(AUGMENTS):
        raise ValueError(f"augments must be among {AUGMENTS}")
    if set(r.kits) != set(KITS):
        raise ValueError(f"kits must be {KITS}")
    if r.start_station not in cc.stations:
        raise ValueError("start_station is not a station")


def _check_rule_links(cc: CampaignConfig) -> None:
    r = cc.rules
    traits = {k for u in r.upgrades.values() for k in u.traits}
    for sid, st in r.strains.items():
        if st.near_body is not None and st.near_body not in cc.bodies:
            raise ValueError(f"strain {sid}: unknown body {st.near_body}")
        if st.trait not in traits:
            raise ValueError(f"strain {sid}: no upgrade has trait {st.trait}")
    for uid, u in r.upgrades.items():
        if u.requires is not None and (u.requires not in r.upgrades or u.requires == uid):
            raise ValueError(f"upgrade {uid}: unknown requirement {u.requires}")
    for bid, b in cc.bodies.items():
        if b.parent is not None and b.parent not in cc.bodies:
            raise ValueError(f"body {bid}: unknown parent {b.parent}")
    if r.debt_creditor is not None and r.debt_creditor not in cc.factions:
        raise ValueError(f"debt_creditor: unknown faction {r.debt_creditor}")
    if r.skip_faction is not None and (r.skip_faction not in cc.factions or r.debt_creditor in (None, r.skip_faction)):
        raise ValueError(f"skip_faction: {r.skip_faction} must be a faction other than debt_creditor")


def _check_station(cc: CampaignConfig, sid: str, s: Station) -> None:
    r = cc.rules
    if s.body not in cc.bodies:
        raise ValueError(f"station {sid}: unknown body {s.body}")
    if s.faction is not None and s.faction not in cc.factions:
        raise ValueError(f"station {sid}: unknown faction {s.faction}")
    for kind, ids, known in (
        ("good", s.goods, cc.goods),
        ("upgrade", s.upgrades, r.upgrades),
        ("augment", s.augments, r.augments),
    ):
        for x in ids:
            if x not in known:
                raise ValueError(f"station {sid}: unknown {kind} {x}")
    if s.upgrades and "shipyard" not in s.services:
        raise ValueError(f"station {sid}: upgrades need the shipyard service")
    if s.augments and "clinic" not in s.services:
        raise ValueError(f"station {sid}: augments need the clinic service")
    if s.base is not None:
        _check_station_base(cc, sid, s, s.base)


def _check_station_base(cc: CampaignConfig, sid: str, s: Station, base: str) -> None:
    """The station's base exists and has a panel for each of its services."""
    if base not in cc.bases:
        raise ValueError(f"station {sid}: unknown base {base}")
    panels = {p.panel for p in visible_points(cc.bases[base], s.services).values()}
    for svc in s.services:
        if SERVICE_PANEL[svc] not in panels:
            raise ValueError(f"station {sid}: base {base} has nowhere to use {svc}")


def _check_gates(cc: CampaignConfig) -> None:
    for gid, gate in cc.gates.items():
        if gate.ends[0] == gate.ends[1] or any(e not in cc.stations for e in gate.ends):
            raise ValueError(f"gate {gid}: ends must be two different stations")
        if gate.opens_after > len(cc.arc):
            raise ValueError(f"gate {gid}: opens_after is past the last arc stage")


def _encounter_outcomes(cc: CampaignConfig) -> list[tuple[str, Outcome]]:
    """Every success and failure outcome of every encounter choice, with its encounter id."""
    return [
        (eid, o)
        for eid, e in cc.encounters.items()
        for c in e.choices
        for o in (c.success, c.failure)
        if o is not None
    ]


def _check_encounters(cc: CampaignConfig) -> None:
    for eid, e in cc.encounters.items():
        if set(e.regions) - set(REGIONS):
            raise ValueError(f"encounter {eid}: unknown region")
        for c in e.choices:
            for o in (c.success, c.failure):
                if o is None:
                    continue
                for g in o.cargo:
                    if g not in cc.goods:
                        raise ValueError(f"encounter {eid}: unknown good {g}")
                for f in o.rep:
                    if f != "@faction" and f not in cc.factions:
                        raise ValueError(f"encounter {eid}: unknown faction {f}")


def _check_ships(cc: CampaignConfig) -> None:
    r = cc.rules
    bands = len(r.battle.bands) if r.battle else 0
    for sid, sp in cc.ships.items():
        if r.battle is None:
            raise ValueError("ships need the battle rules")
        if not 1 <= sp.start_range < bands or not 0 <= sp.preferred[0] <= sp.preferred[1] < bands:
            raise ValueError(f"ship {sid}: ranges must be bands 0 to {bands - 1}")
        for o in (sp.win, sp.escape, sp.board, sp.standoff, sp.surrender):
            if o.battle is not None:
                raise ValueError(f"ship {sid}: an engagement outcome cannot start another")
    for eid, o in _encounter_outcomes(cc):
        if o.battle is not None and o.battle not in cc.ships:
            raise ValueError(f"encounter {eid}: unknown ship {o.battle}")


def _check_lore(cc: CampaignConfig) -> None:
    for lid, entry in cc.lore.items():
        kind, _, arg = entry.unlock.partition(":")
        if kind == "visit" and arg not in cc.stations:
            raise ValueError(f"lore {lid}: unknown station {arg}")
        if kind == "encounter" and arg not in cc.encounters:
            raise ValueError(f"lore {lid}: unknown encounter {arg}")


def _check_arc(cc: CampaignConfig) -> None:
    for i, a in enumerate(cc.arc):
        for stn in (a.offer, a.site):
            if stn not in cc.stations:
                raise ValueError(f"arc stage {i}: unknown station {stn}")
        for fac in (a.client, a.target):
            if fac is not None and fac not in cc.factions:
                raise ValueError(f"arc stage {i}: unknown faction {fac}")


def _check_traffic(cc: CampaignConfig) -> None:
    if cc.traffic is None:
        return
    for tid, tc in cc.traffic.classes.items():
        for g in tc.goods:
            if g not in cc.goods:
                raise ValueError(f"traffic class {tid}: unknown good {g}")


def _check_crew(cc: CampaignConfig) -> None:
    r = cc.rules
    for role in r.crew_names:
        if not r.crew_names[role]:
            raise ValueError(f"no names for role {role}")
    for m in cc.start_crew:
        if m.role not in r.crew_names:
            raise ValueError(f"no names for role {m.role}")
    if cc.weapons:
        for w in [*r.weapon_prices, *([r.hire_weapon] if r.hire_weapon else [])]:
            if w not in cc.weapons:
                raise ValueError(f"unknown weapon {w!r}; known: {sorted(cc.weapons)}")
