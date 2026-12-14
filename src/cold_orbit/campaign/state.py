"""Campaign state as plain data. `apply` only ever modifies a clone."""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
from typing import Any

from ..engine.state import CrewStart

Vec = tuple[float, float]


@dataclass
class CrewMember:
    """C1: one member of the roster. One slot per role; the id is the tactical unit id."""

    id: str
    role: str
    name: str
    status: str = "ok"  # ok | wounded | dead
    heal_day: int | None = None  # C5: day a wound heals on its own
    item: str | None = None
    grenades: int = 0
    slow_grenades: int = 0
    decoys: int = 0
    charges: int = 0
    missions: int = 0
    flashbangs: int = 0  # F1
    sealed: bool = False  # S10: pre-Singularity Vacuum-Rated Chassis bionic
    look: dict[str, int] = field(default_factory=dict)  # portrait parameters: presentation only
    bio: str = ""  # background line: presentation only
    augments: list[str] = field(default_factory=list)  # U5: fitted for good; lost with the wearer
    weapon: str | None = None  # E3: None (an old save) takes the role's

    def start(self) -> CrewStart:
        return CrewStart(
            self.id,
            self.role,
            self.item,
            self.status,
            self.grenades,
            self.slow_grenades,
            self.decoys,
            self.charges,
            augments=tuple(self.augments),
            sealed=self.sealed,
            flashbangs=self.flashbangs,
            name=self.name,
            weapon=self.weapon,
        )

    @property
    def fit(self) -> bool:
        return self.status == "ok"


@dataclass
class Ship:
    name: str
    hull: int
    fuel: int
    upgrades: list[str] = field(default_factory=list)


@dataclass
class Financed:
    """U9: one augment bought on credit, so the lender knows what to take back."""

    crew: str
    augment: str
    price: int


@dataclass
class Loan:
    """U6 to U9: what the crew owe one faction."""

    balance: int
    due_day: int
    missed: int = 0  # U9: instalments missed in a row
    financed: list[Financed] = field(default_factory=list)


@dataclass
class Transit:
    """T2: a leg in flight, a straight line from `origin` to `target` over whole days."""

    dest: str
    throttle: str
    origin: Vec
    target: Vec
    depart_day: int
    days: int
    leg: int
    progress: int = 0  # days flown
    origin_station: str | None = None
    dest_body: str | None = None  # S1: when set, arrival enters LocalOrbit around dest_body

    def position(self, k: float | None = None) -> Vec:
        f = (self.progress / self.days if k is None else k) if self.days else 1.0
        return (self.origin[0] + (self.target[0] - self.origin[0]) * f, self.origin[1] + (self.target[1] - self.origin[1]) * f)


@dataclass
class FreeFlight:
    """T6 to T10: manual orbital flight with autopilot disengaged."""

    pos: Vec
    vel: Vec
    heading: float = 0.0  # radians in heliocentric frame
    day_frac: float = 0.0  # fractional day in [0, 1)
    fuel_frac: float = 0.0  # fractional fuel burned not yet deducted from ship.fuel
    days_flown: int = 0  # whole days flown since undocking (for E1 encounter cadence)
    leg: int = 0  # unique leg id for deterministic encounter rolls


@dataclass
class Contract:
    """J1: a job. The mission happens at `site`, on `map`."""

    id: str
    title: str
    offer: str
    site: str
    map: str
    guards: str
    pay: int
    deadline: int
    client: str | None = None
    target: str | None = None
    brief: str = ""
    arc_stage: int | None = None


@dataclass
class LocalOrbit:
    """S1 to S7: local orbit around a surveyable body, advancing in 6-hour watches (0..3)."""

    body: str
    watch: int = 0  # 0..watches_per_day-1 (0.25 day each)
    sector: int = 0  # current high-orbit centre sector (0..sectors-1)
    total_watches: int = 0  # monotonic counter for deterministic rolls
    clean_skim: dict[str, bool] = field(default_factory=dict)  # str(slot) -> flank entry unlocked


@dataclass
class PendingEncounter:
    card: str
    region: str
    faction: str | None
    leg: int
    segment: int
    delve: bool = False  # S7: True when card lives in cc.delves instead of cc.encounters
    body: str | None = None
    slot: int | None = None
    stage: int = 0


@dataclass
class BattleState:
    """B1 to B12: an engagement in progress. `leg` and `segment` key its rolls."""

    ship: str  # ship profile id
    faction: str | None  # the region's faction, for "@faction" in outcomes
    leg: int
    segment: int
    range: int
    enemy_hull: int
    round: int = 0  # rounds resolved so far
    heat: int = 0
    enemy_heat: int = 0
    scram: bool = False  # B8: next round forced to Hold and Vent
    enemy_scram: bool = False
    vented: bool = False  # B6: vented last round (shown, and what the enemy reads)
    locked: bool = False  # B6: player holds a target lock for the next Fire
    enemy_locked: bool = False  # B6: enemy holds a target lock for the next Fire
    disrupt: dict[str, int] = field(default_factory=dict)  # station -> rounds remaining
    enemy_disrupt: dict[str, int] = field(default_factory=dict)  # station -> rounds remaining
    last: dict[str, str] = field(default_factory=dict)  # B9: last round's orders, both sides
    log: list[str] = field(default_factory=list)  # what happened, round by round
    hull_lost: int = 0  # for analysis


@dataclass
class Mission:
    """C1, E7, S7: a tactical mission waiting to be played. The page or a bot plays it,
    then sends the result back with `Debrief`."""

    map: str
    guards: str
    seed: int
    site: str | None
    contract: str | None = None  # contract id, or None for a boarding or exploration drop
    reward: dict[str, Any] | None = None  # E7, S7: reward outcome on a win
    title: str = ""
    crew: list[CrewStart] = field(default_factory=list)
    env: dict[str, Any] = field(default_factory=dict)  # S10: world physics & recon overrides
    explore_body: str | None = None
    explore_slot: int | None = None


@dataclass
class CampaignState:
    seed: int
    day: int
    station: str | None
    ship: Ship
    crew: list[CrewMember]
    credits: int
    rep: dict[str, int]
    cargo: dict[str, int]
    transit: Transit | None = None
    free_flight: FreeFlight | None = None
    orbit: LocalOrbit | None = None  # S1: orbiting a body for survey / drops
    probes: int = 0  # S5: expendable orbital survey probes
    charts: list[str] = field(default_factory=list)  # S9: charted body ids ready to sell
    charts_sold: list[str] = field(default_factory=list)  # S9: body ids already sold
    sites_state: dict[str, dict[str, str]] = field(default_factory=dict)  # body -> {str(slot): state}
    leads: list[dict[str, Any]] = field(default_factory=list)  # S8: discovered leads {body, slot, sector, title}
    offers: dict[str, list[Contract]] = field(default_factory=dict)  # J1: by station
    offers_period: dict[str, int] = field(default_factory=dict)
    jobs: list[Contract] = field(default_factory=list)
    encounter: PendingEncounter | None = None
    battle: BattleState | None = None  # B1
    mission: Mission | None = None
    arc_stage: int = 0
    legs: int = 0
    next_wage_day: int = 0
    names_used: list[str] = field(default_factory=list)
    outcome: str | None = None  # campaign_win | campaign_loss
    outcome_reason: str | None = None
    next_event_id: int = 0
    stats: dict[str, int] = field(default_factory=dict)  # counters for analysis
    loans: dict[str, Loan] = field(default_factory=dict)  # U6: by lending faction
    skipped: bool = False  # U11: the crew skipped out on the creditor; it covers no more debt
    locker: dict[str, int] = field(default_factory=dict)  # C10: kit, "weapon:<id>" and "item:<id>" on the ship

    # Narrowing accessors: each asserts the phase invariant the caller relies on,
    # so type checkers see a non-optional value (and a broken invariant fails loudly).
    @property
    def here(self) -> str:
        """The docked station's id."""
        assert self.station is not None, "not docked"
        return self.station

    @property
    def flight(self) -> FreeFlight:
        assert self.free_flight is not None, "not in free flight"
        return self.free_flight

    @property
    def transit_now(self) -> Transit:
        assert self.transit is not None, "not in transit"
        return self.transit

    @property
    def encounter_now(self) -> PendingEncounter:
        assert self.encounter is not None, "no encounter pending"
        return self.encounter

    @property
    def mission_now(self) -> Mission:
        assert self.mission is not None, "no mission in progress"
        return self.mission

    @property
    def orbit_now(self) -> LocalOrbit:
        assert self.orbit is not None, "not in local orbit"
        return self.orbit

    @property
    def battle_now(self) -> BattleState:
        assert self.battle is not None, "no battle in progress"
        return self.battle

    def debt(self) -> int:
        """U6: everything owed to factions (not the cash debt of M8)."""
        return sum(loan.balance for loan in self.loans.values())

    def clone(self) -> CampaignState:
        return copy.deepcopy(self)

    def member(self, cid: str) -> CrewMember:
        for m in self.crew:
            if m.id == cid:
                return m
        raise KeyError(cid)

    def living(self) -> list[CrewMember]:
        return [m for m in self.crew if m.status != "dead"]

    def has_fit(self, role: str) -> bool:
        return any(m.role == role and m.fit for m in self.crew)

    def has_fit_veteran(self, role: str, threshold: int) -> bool:
        return any(m.role == role and m.fit and m.missions >= threshold for m in self.crew)

    def cargo_used(self) -> int:
        return sum(self.cargo.values())

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.mission is not None:
            d["mission"]["crew"] = [c.to_dict() for c in self.mission.crew]
        return d

    @staticmethod
    def from_dict(d: dict[str, Any]) -> CampaignState:
        d = copy.deepcopy(d)
        t = d.get("transit")
        ff = d.get("free_flight")
        orb = d.get("orbit")
        m = d.get("mission")
        return CampaignState(
            **{
                **d,
                "ship": Ship(**d["ship"]),
                "crew": [CrewMember(**c) for c in d["crew"]],
                "transit": None if t is None else Transit(**{**t, "origin": tuple(t["origin"]), "target": tuple(t["target"])}),
                "free_flight": None if ff is None else FreeFlight(**{**ff, "pos": tuple(ff["pos"]), "vel": tuple(ff["vel"])}),
                "orbit": None if orb is None else LocalOrbit(**orb),
                "offers": {k: [Contract(**c) for c in v] for k, v in d.get("offers", {}).items()},
                "jobs": [Contract(**c) for c in d.get("jobs", [])],
                "encounter": None if d.get("encounter") is None else PendingEncounter(**d["encounter"]),
                "battle": None if d.get("battle") is None else BattleState(**d["battle"]),
                "loans": {
                    f: Loan(**{**ln, "financed": [Financed(**x) for x in ln.get("financed", [])]})
                    for f, ln in d.get("loans", {}).items()
                },
                "mission": None
                if m is None
                else Mission(**{**m, "crew": [CrewStart.from_dict(c) for c in m.get("crew", [])]}),
            }
        )
