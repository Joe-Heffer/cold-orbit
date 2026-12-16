"""What the player can do on the campaign map. Every action is plain data."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Travel:
    dest: str
    throttle: str = "cruise"


@dataclass(frozen=True)
class Jump:
    """G2: take an open jump gate from this station to the station at its other end."""

    gate: str


@dataclass(frozen=True)
class Choose:
    choice: int


@dataclass(frozen=True)
class BattleOrder:
    """B3: one round of an engagement: a manoeuvre and an order."""

    manoeuvre: str  # close | hold | break
    order: str  # fire | lock | jam | brace | vent
    target: str = "hull"  # hull | drives | weapons | radiators


@dataclass(frozen=True)
class Yield:
    """B11: give up the engagement and take the enemy's terms."""


@dataclass(frozen=True)
class Buy:
    good: str
    qty: int


@dataclass(frozen=True)
class Sell:
    good: str
    qty: int


@dataclass(frozen=True)
class Refuel:
    amount: int | None = None  # None: fill up as far as credits allow


@dataclass(frozen=True)
class Repair:
    amount: int | None = None


@dataclass(frozen=True)
class Heal:
    crew: str


@dataclass(frozen=True)
class Hire:
    crew: str


@dataclass(frozen=True)
class Outfit:
    """M6: buy kit, an escape item or a weapon. `crew` None (or "") puts it in the locker (C10);
    a weapon bought for a crew member sends the one they carried to the locker."""

    crew: str | None
    kit: str  # grenades | slow_grenades | decoys | charges | flashbangs | item:<escape item> | weapon:<weapon>
    qty: int = 1


@dataclass(frozen=True)
class Equip:
    """C10: set one crew member's whole loadout from what they carry and the ship's locker.
    `kit` gives every kit count; leaving a count out keeps it as it is."""

    crew: str
    weapon: str | None = None  # None keeps the weapon carried
    item: str | None = None  # an escape item id, or "" for none; None keeps the item carried
    kit: dict[str, int] | None = None


@dataclass(frozen=True)
class EquipAll:
    """C10: several `Equip`s at once, drawing on the locker and on what each of these crew
    members gives up, so two of them can swap weapons. Each entry: {crew, weapon, item, kit}."""

    loadouts: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class Upgrade:
    upgrade: str


@dataclass(frozen=True)
class Augment:
    """U5, U6: fit an augment at a clinic, for cash or on credit from the station's faction."""

    crew: str
    augment: str
    finance: bool = False


@dataclass(frozen=True)
class Repay:
    """U7: pay a faction back early. None pays as much as credits allow."""

    faction: str
    amount: int | None = None


@dataclass(frozen=True)
class Skip:
    """U11: at a Free Port, skip out on everything owed to the creditor, for good."""


@dataclass(frozen=True)
class Take:
    contract: str


@dataclass(frozen=True)
class Launch:
    contract: str
    crew: tuple[str, ...] | None = None  # C3: who goes; None sends every living crew member

    def __post_init__(self) -> None:
        if self.crew is not None and not isinstance(self.crew, tuple):
            object.__setattr__(self, "crew", tuple(self.crew))


@dataclass(frozen=True)
class Debrief:
    result: dict[str, Any] = field(default_factory=dict)  # MissionResult.to_dict()


@dataclass(frozen=True)
class Wait:
    days: int = 1


@dataclass(frozen=True)
class Undock:
    """T6: disengage autopilot and leave the current station into manual orbital flight."""


@dataclass(frozen=True)
class FlyStep:
    """T6 to T8: advance manual orbital flight by `dt` days with thrust acceleration (AU/day^2)."""

    dt: float
    thrust_x: float = 0.0
    thrust_y: float = 0.0
    heading: float | None = None
    burn: bool = False


@dataclass(frozen=True)
class Dock:
    """T9: dock at a nearby station from manual orbital flight."""

    station: str


@dataclass(frozen=True)
class Orbit:
    """S1: fly to and enter local orbit around any surveyable celestial body."""

    body: str
    throttle: str = "cruise"


@dataclass(frozen=True)
class Survey:
    """S4, S5: run an orbital pass (drift, skim, or probe) in local orbit."""

    mode: str = "drift"  # drift | skim | probe
    sector: int | None = None


@dataclass(frozen=True)
class SkimFuel:
    """S6: harvest volatile fuel from an icy moon, ring, or comet in low orbit."""

    sector: int | None = None


@dataclass(frozen=True)
class ExploreSite:
    """S7: drop the skiff onto a pinpointed site (delve or tactical drop)."""

    slot: int
    entry: str = "main"  # main | flank
    crew: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if self.crew is not None and not isinstance(self.crew, tuple):
            object.__setattr__(self, "crew", tuple(self.crew))


@dataclass(frozen=True)
class BuyProbe:
    """S5: buy expendable survey probes at an outfitter."""

    qty: int = 1


@dataclass(frozen=True)
class SellCharts:
    """S9: sell uncollected orbital survey charts to the current station's faction."""


@dataclass(frozen=True)
class BuyLead:
    """S8: purchase an exploration lead at a station with contracts or a market."""


ACTIONS = {
    c.__name__: c
    for c in (
        Travel,
        Jump,
        Choose,
        BattleOrder,
        Yield,
        Buy,
        Sell,
        Refuel,
        Repair,
        Heal,
        Hire,
        Outfit,
        Equip,
        EquipAll,
        Upgrade,
        Augment,
        Repay,
        Skip,
        Take,
        Launch,
        Debrief,
        Wait,
        Undock,
        FlyStep,
        Dock,
        Orbit,
        Survey,
        SkimFuel,
        ExploreSite,
        BuyProbe,
        SellCharts,
        BuyLead,
    )
}
Action = (
    Travel
    | Jump
    | Choose
    | BattleOrder
    | Yield
    | Buy
    | Sell
    | Refuel
    | Repair
    | Heal
    | Hire
    | Outfit
    | Equip
    | EquipAll
    | Upgrade
    | Augment
    | Repay
    | Skip
    | Take
    | Launch
    | Debrief
    | Wait
    | Undock
    | FlyStep
    | Dock
    | Orbit
    | Survey
    | SkimFuel
    | ExploreSite
    | BuyProbe
    | SellCharts
    | BuyLead
)


def action_to_dict(a: Action) -> dict[str, Any]:
    return {"type": type(a).__name__, **asdict(a)}


def action_from_dict(d: dict[str, Any]) -> Action:
    d = dict(d)
    kind = d.pop("type")
    if kind not in ACTIONS:
        raise ValueError(f"unknown campaign action {kind!r}")
    return ACTIONS[kind](**d)
