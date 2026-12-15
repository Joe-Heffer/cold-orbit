"""Campaign numbers and content, loaded from `config/campaign/*.toml` and validated.

Every number in the campaign rules (docs/campaign-rules.md) lives in these files.
The campaign code never hard-codes a rule value.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..config import AUGMENTS, ITEMS, Config, default_config
from ..engine.weapons import weapon_catalogue
from .bases import SERVICE_PANEL, check_base, visible_points

CAMPAIGN_DIR = Path(__file__).resolve().parents[3] / "config" / "campaign"
FILES = ("rules", "system", "factions", "goods", "encounters", "arc", "exploration", "battle", "bases", "lore", "traffic")
OPTIONAL_FILES = ("bases", "lore", "traffic")  # presentation only: a config without them still loads
LORE_SECTIONS = ("world", "factions", "stations", "encounters", "missions")
SERVICES = ("fuel", "repair", "market", "outfitter", "medbay", "hire", "shipyard", "contracts", "clinic")
REGIONS = ("open", "belt", "faction")
KITS = ("grenades", "slow_grenades", "decoys", "charges", "flashbangs")
THROTTLES = ("cruise", "burn")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Throttle(Strict):
    speed: float = Field(gt=0, description="T3: AU per day")
    fuel_per_au: float = Field(ge=0, description="T4: fuel burned per AU")


class Kit(Strict):
    price: int = Field(ge=0, description="M6: credits each")
    max: int = Field(ge=0, description="M6: most one crew member can carry")


class AugmentSpec(Strict):
    """U5: an augment a clinic fits. What it does in a mission is tactical rule U1 to U4."""

    name: str
    price: int = Field(ge=0, description="U5: credits, before reputation (F4)")
    text: str = ""


class Upgrade(Strict):
    name: str
    cost: int = Field(ge=0)
    text: str = ""
    fuel_max: int = 0
    hull_max: int = 0
    cargo_max: int = 0
    speed_mult: float = Field(1.0, gt=0)
    evade: float = 0.0
    skim_mult: float = Field(0.0, ge=0.0)
    sensor_arc: int = Field(0, ge=0)
    hazard_mult: float = Field(1.0, gt=0.0, le=1.0)
    helm: int = Field(0, ge=0, description="B5: helm rating added in an engagement")
    guns: int = Field(0, ge=0, description="B5: guns rating added in an engagement")
    engines: int = Field(0, ge=0, description="B5: engines rating added in an engagement")
    sensors: int = Field(0, ge=0, description="B5: sensors rating added in an engagement")
    heat_max: int = Field(0, ge=0, description="B8: extra reactor heat capacity in an engagement")
    traits: dict[str, float] = Field(default_factory=dict, description="R3: strain trait -> multiplier (0 cancels)")
    requires: str | None = Field(None, description="R6: upgrade that must be fitted first")

    @model_validator(mode="after")
    def _traits(self) -> Upgrade:
        for k, v in self.traits.items():
            if not 0.0 <= v <= 1.0:
                raise ValueError(f"upgrade trait {k}: multiplier must be between 0 and 1")
        return self


class Strain(Strict):
    """R1: an environmental cost of a day spent outside a dock. Every region test given must hold."""

    name: str
    text: str = ""
    inside_au: float | None = Field(None, gt=0, description="R1: applies below this distance from the Sun")
    outside_au: float | None = Field(None, ge=0, description="R1: applies at or beyond this distance from the Sun")
    near_body: str | None = Field(None, description="R1: applies within radius_au of this body")
    radius_au: float = Field(0.0, ge=0)
    hull_per_day: float = Field(0.0, ge=0, description="R2: hull lost per day")
    fuel_per_day: float = Field(0.0, ge=0, description="R2: fuel drained per day")
    trait: str = Field(description="R3: the upgrade trait that reduces or cancels it")
    colour: str = "#ff8a5c"

    @model_validator(mode="after")
    def _region(self) -> Strain:
        if self.inside_au is None and self.outside_au is None and self.near_body is None:
            raise ValueError("a strain needs inside_au, outside_au or near_body")
        if self.near_body is not None and self.radius_au <= 0:
            raise ValueError("near_body needs a positive radius_au")
        return self


STATIONS = ("helm", "guns", "engines", "sensors")


class Battle(Strict):
    """B1 to B14: numbers for ship engagements. Lists are indexed by range band."""

    bands: tuple[str, ...] = Field(description="B2: range band names, Grapple first")
    hit: tuple[float, ...] = Field(description="B6: base hit chance per band")
    damage: tuple[int, ...] = Field(description="B6: hull lost to a hit per band")
    brace: float = Field(ge=0, le=1, description="B6: share of damage a braced ship takes")
    jam: float = Field(ge=0, le=1, description="B6: hit chance Jam takes off the enemy's shot")
    vent_exposure: float = Field(ge=0, le=1, description="B6: hit chance added against a venting ship")
    guns_per: float = Field(ge=0, description="B5: hit chance per guns rating point")
    sensors_per: float = Field(ge=0, description="B5: Jam per sensors rating point")
    fire_heat: int = Field(ge=0, description="B7")
    lock_heat: int = Field(1, ge=0, description="B7: heat added by Lock")
    lock_hit: float = Field(0.20, ge=0, le=1, description="B6: hit chance bonus for a locked shot")
    lock_damage: int = Field(4, ge=0, description="B6: extra hull damage on a locked hit")
    subsystem_hit_penalty: float = Field(0.10, ge=0, le=1, description="B6: hit penalty when aiming at a subsystem")
    subsystem_damage_mult: float = Field(0.65, ge=0, le=1, description="B6: hull damage share when aiming at a subsystem")
    disrupt_rounds: int = Field(2, ge=1, description="B13: rounds a subsystem hit disrupts enemy helm or guns")
    disrupt_penalty: int = Field(1, ge=1, description="B13: station rating lost while disrupted")
    radiator_heat: int = Field(2, ge=0, description="B13: heat spiked on the target by a radiator hit")
    burn_heat: int = Field(ge=0, description="B7: heat of a Close or Break")
    burn_fuel: int = Field(0, ge=0, description="B7: fuel a Close or Break burns")
    jam_heat: int = Field(ge=0, description="B7")
    vent: int = Field(ge=0, description="B7: heat Vent removes, plus the engines rating")
    passive_cool: int = Field(ge=0, description="B7: heat every ship loses per round")
    heat_max: int = Field(gt=0, description="B8: above this at the end of a round, the ship scrams")
    scram_hull: int = Field(ge=0, description="B8: hull lost to a scram")
    max_rounds: int = Field(gt=0, description="B10: rounds before the enemy breaks off")
    rating_fit: int = Field(ge=0, description="B5: station rating of a fit crew member")
    rating_wounded: int = Field(ge=0, description="B5: with a wounded crew member")
    heat_warm: int = Field(ge=0, description="B9: blurred enemy heat shows warm above this")
    heat_hot: int = Field(ge=0, description="B9: and hot above this")
    stations: dict[str, str] = Field(description="B5: station -> role that mans it")
    augments: dict[str, str] = {}  # B5: augment -> station it adds 1 to

    @model_validator(mode="after")
    def _shape(self) -> Battle:
        n = len(self.bands)
        if n < 2 or len(self.hit) != n or len(self.damage) != n:
            raise ValueError("battle: bands, hit and damage need one entry per band (at least two)")
        if set(self.stations) != set(STATIONS):
            raise ValueError(f"battle: stations must be {STATIONS}")
        if set(self.augments.values()) - set(STATIONS):
            raise ValueError("battle: augments must name a station")
        return self


class CampaignRules(Strict):
    start_day: int = Field(0, ge=0)
    start_station: str
    start_credits: int = Field(ge=0, description="M1")
    start_fuel: int = Field(ge=0)
    ship_name: str = "Ship"
    fuel_max: int = Field(gt=0, description="T4: fuel tank size")
    hull_max: int = Field(gt=0, description="E6: hull points; none left loses the campaign")
    cargo_max: int = Field(gt=0, description="M4: units of goods carried")
    throttles: dict[str, Throttle]
    min_leg_days: int = Field(1, ge=1, description="T3: shortest possible leg")
    intercept_steps: int = Field(8, ge=1, description="T2: fixed-point steps to find the intercept")
    solar_mu: float = Field(0.0002959122082855911, gt=0, description="T7: Sun's gravitational parameter (AU^3 / day^2)")
    gravity_softening: float = Field(0.015, gt=0, description="T7: softening radius for planetary gravity wells (AU)")
    manual_thrust: float = Field(0.006, gt=0, description="T8: cruise manual thrust acceleration (AU / day^2)")
    manual_burn_mult: float = Field(3.0, ge=1.0, description="T8: hard burn thrust multiplier")
    manual_fuel_per_dv: float = Field(1200.0, ge=0, description="T8: fuel units per AU/day of delta-v")
    dock_range: float = Field(0.16, gt=0, description="T9: AU within which the ship may dock at a station")
    dock_max_speed: float = Field(0.05, gt=0, description="T9: max relative speed (AU/day) to dock")
    sun_danger_au: float = Field(0.18, gt=0, description="T10: AU from the Sun at which heat warnings trigger")
    sun_crash_au: float = Field(0.05, gt=0, description="T10: AU from the Sun at which the ship is lost")
    fly_step_max_days: float = Field(5.0, gt=0, description="T6: largest single manual flight step (days)")
    fly_substeps: int = Field(8, ge=1, description="T7: Velocity Verlet substeps per day")
    segment_days: int = Field(gt=0, description="E1: days per encounter roll")
    danger: dict[str, float] = Field(description="E2: chance per segment of an encounter, by region")
    belt_inner: float = Field(gt=0, description="E2: AU from the Sun where the belt starts")
    belt_outer: float = Field(gt=0, description="E2: AU from the Sun where the belt ends")
    kuiper_inner: float = Field(30.0, gt=0, description="AU from the Sun where the Kuiper belt starts (presentation)")
    kuiper_outer: float = Field(50.0, gt=0, description="AU from the Sun where the Kuiper belt ends (presentation)")
    faction_space: float = Field(ge=0, description="E2: AU around a faction's body that counts as its space")
    hostile_rep: int = Field(description="F3: reputation below which a faction's patrols are hostile")
    dock_rep: int = Field(description="F2: reputation below which a faction refuses docking")
    rep_price: float = Field(ge=0, le=1, description="F4: price change per 100 reputation")
    rep_min: int = -100
    rep_max: int = 100
    price_period: int = Field(gt=0, description="M3: days between price changes")
    price_drift: float = Field(ge=0, lt=1, description="M3: largest relative change from the base price")
    sell_spread: float = Field(ge=0, lt=1, description="M3: a station buys at this much below its selling price")
    repair_price: int = Field(ge=0, description="M5: credits per hull point")
    wage_days: int = Field(gt=0, description="M7: days between wages")
    wage: int = Field(ge=0, description="M7: credits per living crew member per payday")
    debt_limit: int = Field(ge=0, description="M8: cash debt beyond which the creditor takes it over (U10)")
    medbay_price: int = Field(ge=0, description="C5: credits to treat one wounded crew member")
    heal_days: int = Field(gt=0, description="C5: days a wound takes to heal on its own")
    hire_price: int = Field(ge=0, description="C6: credits to hire a replacement for a dead crew member")
    recover_chance: float = Field(ge=0, le=1, description="C7: chance a killed crew member is carried out alive, if anyone sent came back")
    veteran_missions: int = Field(2, ge=1, description="C9: missions survived to earn veteran standing")
    veteran_check_bonus: float = Field(0.10, ge=0, le=1, description="C9: extra encounter role-check chance for a fit veteran")
    veteran_station_bonus: int = Field(1, ge=0, description="C9: extra ship-engagement station rating for a fit veteran")
    item_price: int = Field(ge=0, description="M6: credits for an escape item")
    kits: dict[str, Kit]
    weapon_prices: dict[str, int] = Field(default_factory=dict, description="M6: credits for each weapon an outfitter sells")
    hire_weapon: str | None = Field(None, description="C6: the weapon a new hire brings (None: their role's)")
    upgrades: dict[str, Upgrade] = {}
    strains: dict[str, Strain] = {}  # R1 to R5
    augments: dict[str, AugmentSpec] = {}
    battle: Battle | None = None  # B1 to B12; without it no engagement can start
    augment_slots: int = Field(2, ge=0, description="U5: most augments one crew member carries")
    loan_fee: float = Field(0.25, ge=0, description="U6: financing adds this share of the price to the debt")
    loan_rep: int = Field(0, description="U6: reputation with the lender needed to finance")
    loan_cap: int = Field(3000, ge=0, description="U6: most that can be owed to one faction")
    loan_days: int = Field(20, gt=0, description="U7: days between instalments")
    loan_instalment: int = Field(150, gt=0, description="U7: credits collected each instalment")
    loan_missed_fee: float = Field(0.1, ge=0, description="U8: a missed instalment adds this share of the balance")
    loan_missed_cap: int = Field(3000, ge=0, description="U8: a missed-instalment fee never takes a balance above this")
    loan_missed_rep: int = Field(8, ge=0, description="U8: reputation lost with the lender per missed instalment")
    loan_repossess: int = Field(3, ge=1, description="U9: missed instalments in a row before the lender takes chrome back")
    debt_creditor: str | None = Field(None, description="U10: faction that takes over cash debt past debt_limit; None loses the campaign instead")
    debt_fee: float = Field(0.25, ge=0, description="U10: the creditor adds this share of the cash debt it takes over")
    skip_faction: str | None = Field(None, description="U11: faction whose stations shelter a crew skipping out on the creditor; None: no skip")
    skip_rep: int = Field(-100, description="U11: reputation with the creditor after a skip")
    contracts_per_station: int = Field(ge=0, description="J1")
    contract_period: int = Field(gt=0, description="J1: days between new offers at a station")
    contract_days: int = Field(gt=0, description="J2: days to finish a contract, on top of the cruise time")
    contract_pay: int = Field(ge=0, description="J3: base pay")
    contract_pay_per_au: float = Field(ge=0, description="J3: extra pay per AU from offer to site")
    alert_share: float = Field(ge=0, le=1, description="J4: share of contracts guarded by alert guards")
    alert_pay: float = Field(ge=1, description="J4: pay multiplier for alert guards")
    contract_rep_gain: int = Field(ge=0, description="J5: reputation with the client on success")
    cache_pay: int = Field(300, ge=0, description="J7: credits per salvage cache carried out (tactical rule O3)")
    transmitter_pay: int = Field(250, ge=0, description="J7: credits for the transmitter job (tactical rule O4)")
    contract_rep_loss: int = Field(ge=0, description="J5: reputation with the target on success")
    contract_fail_rep: int = Field(ge=0, description="J6: reputation lost with the client on failure or expiry")
    max_jobs: int = Field(gt=0, description="J2: contracts held at once")
    max_days: int = Field(gt=0, description="Q4: days before the campaign is lost")
    sectors: int = Field(6, ge=2, description="S2: longitude sectors around each body")
    watches_per_day: int = Field(4, ge=1, description="S3: 6-hour watches per campaign day")
    drift_watches: int = Field(1, ge=1, description="S4: watches for a high-orbit Drift & Integrate pass")
    skim_scan_watches: int = Field(1, ge=1, description="S5: watches for a low-orbit Skim scan")
    skim_scan_fuel: int = Field(2, ge=0, description="S5: fuel burned by a low-orbit Skim scan")
    refuel_watches: int = Field(2, ge=1, description="S6: watches for a volatile fuel skim")
    excursion_watches: int = Field(2, ge=1, description="S7: watches for a skiff excursion")
    excursion_fuel: int = Field(2, ge=0, description="S7: fuel burned by a skiff excursion")
    engineer_skim_ratio: float = Field(0.5, ge=0.0, le=1.0, description="S6: fuel share harvested by an engineer without a scoop")
    probe_price: int = Field(80, ge=0, description="S5: credits per survey probe at outfitters")
    probe_max: int = Field(4, ge=0, description="S5: maximum survey probes carried aboard ship")
    chart_base_pay: int = Field(140, ge=0, description="S9: base credits per charted world log")
    chart_au_pay: float = Field(25.0, ge=0.0, description="S9: extra credits per AU of body orbit for a chart log")
    chart_rep: int = Field(5, ge=0, description="S9: reputation gained with the buying faction per chart log")
    outer_frame_au: float = Field(15.0, ge=0.0, description="S10: heliocentric AU beyond which frames guard vaults")
    rumour_price: int = Field(120, ge=0, description="S8: credits to buy a lead at a free port")
    crew_names: dict[str, list[str]] = Field(description="C6: names for each role, used in turn")


class Body(Strict):
    name: str
    orbit: float = Field(ge=0, description="T1: semi-major axis in AU from the parent")
    eccentricity: float = Field(0.0, ge=0.0, lt=1.0, description="T1: orbital eccentricity (0 = circle)")
    periapsis: float = Field(0.0, description="T1: longitude of periapsis in degrees")
    period: float = Field(gt=0, description="T1: days per orbit")
    phase: float = Field(0.0, description="T1: mean anomaly in degrees at day 0")
    retrograde: bool = Field(False, description="T1: orbits clockwise when true")
    mass_solar: float = Field(0.0, ge=0.0, description="T7: body mass in solar masses for gravitational wells")
    parent: str | None = None
    kind: Literal["star", "planet", "moon", "dwarf", "comet", "hulk"] = "planet"
    surveyable: bool = True
    world_class: Literal["rock", "ice", "cloud", "asteroid", "comet", "hulk", "star", "giant"] = "rock"
    orbit_hazard: Literal["none", "radiation", "plume", "solar", "shear", "patrol"] = "none"
    hazard_hull: int = Field(0, ge=0)
    hazard_arc: int = Field(0, ge=0)
    skim_fuel: int = Field(0, ge=0)
    site_slots: int = Field(0, ge=0)
    tactical_env: dict[str, Any] = {}
    size: float = Field(4.0, gt=0, description="drawing size (presentation only)")
    colour: str = "#aaaaaa"
    rings: bool = False
    note: str = ""


class Station(Strict):
    name: str
    body: str
    faction: str | None = None
    text: str = ""
    services: tuple[str, ...] = ()
    fuel_price: float = Field(0, ge=0)
    goods: dict[str, float] = {}  # M2: price multiplier per good
    maps: tuple[str, ...] = ()  # J1: tactical maps a mission here uses
    upgrades: tuple[str, ...] = ()
    augments: tuple[str, ...] = ()  # U5: what the clinic fits
    base: str | None = None  # the walkable colony base layout (presentation only)
    traffic: float = Field(1.0, ge=0, description="W1: weight of this station's lanes (presentation only)")

    @model_validator(mode="after")
    def _services(self) -> Station:
        bad = set(self.services) - set(SERVICES)
        if bad:
            raise ValueError(f"unknown services {sorted(bad)}")
        return self


class Gate(Strict):
    """G1 to G4: a jump gate linking two stations, shut until the arc opens it."""

    name: str
    ends: tuple[str, str] = Field(description="G1: the two stations it links, either way")
    opens_after: int = Field(0, ge=0, description="G1: arc stages won before it opens")
    days: int = Field(ge=1, description="G2: days a transit takes")
    fuel: int = Field(0, ge=0, description="G2: fuel a transit burns")
    toll: int = Field(0, ge=0, description="G2: credits a transit costs, moved by reputation")
    text: str = ""
    opened: str = ""  # G1: the news when it opens


BASE_PANELS = ("ship", "market", "jobs", "crew", "chrome", "bar")


class BasePoint(Strict):
    """A place in a colony base the crew can walk to; it opens one of the dock panels."""

    pos: tuple[int, int]
    label: str
    panel: Literal["ship", "market", "jobs", "crew", "chrome", "bar"]
    needs: tuple[str, ...] = ()  # shown only if the station offers any of these services
    colour: str = "#5fd3e6"
    text: str = ""


class BaseNpc(Strict):
    pos: tuple[int, int]
    name: str
    colour: str = "#c9b28a"
    lines: tuple[str, ...] = ()
    wander: Literal["room", "base", "still"] = "room"  # how far they walk from where they stand


class Base(Strict):
    """A walkable colony base (docs/browser-build.md). Presentation only: walking changes
    no rule, and every service still runs through the docked campaign actions."""

    name: str
    text: str = ""
    layout: str
    spawn: tuple[int, int]
    points: dict[str, BasePoint]
    npcs: tuple[BaseNpc, ...] = ()

    @model_validator(mode="after")
    def _shape(self) -> Base:
        check_base(self)
        for pid, pt in self.points.items():
            bad = set(pt.needs) - set(SERVICES)
            if bad:
                raise ValueError(f"base point {pid}: unknown services {sorted(bad)}")
        return self


class LoreEntry(Strict):
    """A Codex entry (docs/scenes-and-lore.md). Presentation only: no rule reads it."""

    section: str
    title: str
    text: str
    scene: str = ""
    unlock: str = "start"
    line: str = ""

    @model_validator(mode="after")
    def _shape(self) -> LoreEntry:
        if self.section not in LORE_SECTIONS:
            raise ValueError(f"lore section must be one of {LORE_SECTIONS}")
        kind, _, arg = self.unlock.partition(":")
        if kind not in ("start", "visit", "encounter", "map") or (kind == "start") == bool(arg):
            raise ValueError(f"lore unlock {self.unlock!r}: use start, visit:<station>, encounter:<id> or map:<name>")
        return self


class TrafficClass(Strict):
    """W1 to W3: a kind of craft in the world traffic (presentation only)."""

    name: str
    kind: Literal["lane", "local"] = "lane"  # W2 flies between stations, W3 circles one
    prefix: str = ""
    speed: float = Field(0.1, gt=0, description="W2: AU a day")
    fleet: int = Field(0, ge=0, description="W2: named craft of this class flying voyage after voyage")
    per_station: int = Field(0, ge=0, description="W3: craft circling each station's body")
    period_s: tuple[float, float] = (12.0, 30.0)  # W3: seconds a lap on the page
    goods: tuple[str, ...] = ()  # W2: what it may carry, chosen by price margin
    cargo: str = ""  # W2: shown instead of goods
    needs: tuple[str, ...] = ()  # W1: both ends offer at least one of these services
    same_faction_only: bool = False
    same_faction: float = Field(1.5, ge=0, description="W1: lane weight factor within one faction")
    glyph: Literal["chevron", "dart", "box", "diamond"] = "chevron"
    size: float = Field(1.0, gt=0)
    colour: str | None = None  # None: the faction's colour
    visits: bool = True  # W4: its crew show up in colony bases
    news_arrive: str = ""  # W6
    news_depart: str = ""


class Traffic(Strict):
    """W1 to W6: the world traffic (docs/campaign-rules.md). Presentation only."""

    warmup_days: int = Field(90, ge=0)
    layover_min: int = Field(1, ge=0)
    layover_max: int = Field(4, ge=0)
    lookahead_days: int = Field(40, ge=0)
    board_days: int = Field(3, ge=0)
    news_days: int = Field(6, ge=0)
    news_max: int = Field(14, ge=0)
    chatter_au: float = Field(0.3, ge=0)
    market_news_min: float = Field(0.12, ge=0)
    distance_scale: float = Field(0.3, gt=0)
    distance_power: float = Field(1.5, ge=0)
    speed_spread: float = Field(0.3, ge=0, lt=1)
    crowd_max: int = Field(4, ge=0)
    independent: str = "Independent"
    independent_colour: str = "#9aa3b2"
    hull_first: tuple[str, ...] = Field(min_length=1)
    hull_second: tuple[str, ...] = Field(min_length=1)
    crew_first: tuple[str, ...] = Field(min_length=1)
    crew_last: tuple[str, ...] = Field(min_length=1)
    crew_roles: tuple[str, ...] = Field(min_length=1)
    arriving_lines: tuple[str, ...] = Field(min_length=1)
    leaving_lines: tuple[str, ...] = Field(min_length=1)
    chatter: tuple[str, ...] = ()
    market_up: str = ""
    market_down: str = ""
    classes: dict[str, TrafficClass]

    @model_validator(mode="after")
    def _classes(self) -> Traffic:
        if self.layover_min > self.layover_max:
            raise ValueError("traffic: layover_min is above layover_max")
        for cid, c in self.classes.items():
            bad = set(c.needs) - set(SERVICES)
            if bad:
                raise ValueError(f"traffic class {cid}: unknown services {sorted(bad)}")
            if not 0 < c.period_s[0] <= c.period_s[1]:
                raise ValueError(f"traffic class {cid}: period_s must be [shortest, longest] seconds")
        return self


class Faction(Strict):
    name: str
    short: str
    text: str = ""
    start_rep: int = 0
    colour: str = "#ffffff"


class Good(Strict):
    name: str
    price: int = Field(gt=0, description="M2: base price")


class Check(Strict):
    chance: float = Field(ge=0, le=1, description="E4: base chance of success")
    role: str | None = None  # E4: a fit crew member of this role adds role_bonus
    role_bonus: float = 0.0
    evade: bool = False  # E4: the ship's evade bonus applies


class Outcome(Strict):
    text: str
    credits: int = 0
    fuel: int = 0
    hull: int = 0
    days: int = 0
    cargo: dict[str, int] = {}
    lose_cargo: float = Field(0.0, ge=0, le=1)
    rep: dict[str, int] = {}  # "@faction" means the faction of the region
    wound: int = 0
    board: str | None = None  # E7: a tactical map to launch
    board_guards: str = "ai"
    board_frames: bool = False  # S10: replace human guard roles with sealed security frames
    board_defend: bool = False  # E7, O8: the enemy boards the player's ship: the crew defend the helm
    reward: Outcome | None = None  # E7: applied if the boarding mission is won
    next_delve: str | None = None  # S7: follow-up delve stage card
    battle: str | None = None  # B1: a ship profile to fight an engagement with
    lead: bool = False  # S8: reveals an undiscovered seeded site in the system
    bionic: str | None = None  # S10: pre-Singularity bionic trait (e.g. "sealed")


class ShipProfile(Strict):
    """B12: an enemy ship. Ratings are on the crew's station scale (B5)."""

    name: str
    text: str = ""
    hull: int = Field(gt=0)
    helm: int = Field(0, ge=0)
    guns: int = Field(0, ge=0)
    engines: int = Field(0, ge=0)
    sensors: int = Field(0, ge=0)
    start_range: int = Field(ge=1, description="B2: starting band")
    preferred: tuple[int, int] = Field(description="B12: lowest and highest band it wants to fight at")
    vent_at: int = Field(ge=0, description="B12: heat at which it vents")
    aggression: float = Field(ge=0, le=1, description="B12: chance it fires when it can")
    flee_below: float = Field(0.0, ge=0, le=1, description="B12: share of hull at which it breaks away")
    wander: float = Field(0.15, ge=0, le=1, description="B12: chance it picks another manoeuvre than its plan")
    lock_bias: float = Field(0.2, ge=0, le=1, description="B12: weight given to Lock when shots miss easily")
    preferred_target: str = Field("hull", description="B12: preferred subsystem target when firing")
    silhouette: str = Field("tugs", description="placeholder silhouette archetype for the battle UI")
    accent: str = Field("", description="accent hex colour for the battle silhouette")
    weapon_style: str = Field("rail", description="projectile visual style (rail, plasma, autocannon, lance)")
    win: Outcome  # B10: its hull reaches 0
    escape: Outcome  # B10: range passes Long
    board: Outcome  # B10: range reaches Grapple
    standoff: Outcome  # B10: max_rounds pass
    surrender: Outcome  # B11: the player yields


class Choice(Strict):
    label: str
    needs_credits: int = 0
    needs_cargo: int = 0
    needs_role: str | None = None
    check: Check | None = None
    success: Outcome
    failure: Outcome | None = None


class Encounter(Strict):
    title: str
    text: str
    regions: tuple[str, ...]
    weight: float = Field(1.0, gt=0)
    rep_min: int | None = None  # E3: only when reputation with the region's faction is at least this
    rep_max: int | None = None  # E3: only below this
    choices: tuple[Choice, ...]


class ArcStage(Strict):
    title: str
    offer: str  # station that offers it
    site: str  # station where the mission happens
    map: str
    guards: str = "ai"
    client: str | None = None
    target: str | None = None
    pay: int = 0
    brief: str
    done: str = ""


class StartCrew(Strict):
    """C1: a founding crew member, taken from the tactical config's crew and roles."""

    id: str
    role: str
    item: str | None = None
    grenades: int = 0
    slow_grenades: int = 0
    decoys: int = 0
    charges: int = 0
    flashbangs: int = 0
    weapon: str | None = None  # E3: None takes the role's


class SiteArchetype(Strict):
    title: str
    world_classes: tuple[str, ...]
    signatures: tuple[str, ...]
    mode: Literal["delve", "tactical"]
    delve: str | None = None
    map: str | None = None
    guards: str = "ai"
    frames: bool = False
    min_au: float = 0.0
    max_au: float = 1000.0
    weight: float = Field(1.0, gt=0)
    reward: Outcome | None = None


class DelveCard(Strict):
    title: str
    text: str
    choices: tuple[Choice, ...]


class CampaignConfig(Strict):
    rules: CampaignRules
    roles: dict[str, tuple[str, ...]] = {}  # role -> abilities, from the tactical config
    kit_capacity: int = 4  # E1, from the tactical config
    kit_size: dict[str, int] = {}  # E1: room each kit takes, from the tactical config
    weapons: dict[str, dict] = {}  # E3: every weapon with its numbers, from the tactical config
    role_weapon: dict[str, str] = {}  # E3: each role's weapon, from the tactical config
    start_crew: tuple[StartCrew, ...] = ()  # from the tactical config
    bodies: dict[str, Body]
    stations: dict[str, Station]
    gates: dict[str, Gate] = {}  # G1 to G4
    factions: dict[str, Faction]
    goods: dict[str, Good]
    encounters: dict[str, Encounter]
    arc: tuple[ArcStage, ...]
    arc_title: str = ""
    arc_intro: str = ""
    arc_win: str = ""
    archetypes: dict[str, SiteArchetype] = {}
    delves: dict[str, DelveCard] = {}
    ships: dict[str, ShipProfile] = {}  # B12
    site_names: dict[str, tuple[str, ...]] = {}
    bases: dict[str, Base] = {}
    lore: dict[str, LoreEntry] = {}
    traffic: Traffic | None = None  # W1 to W6; presentation only

    @model_validator(mode="after")
    def _links(self) -> CampaignConfig:
        """Cross-file references: every id one file names must exist in another.
        Checks run in a fixed order, so the first error reported is stable."""
        self._check_rule_links()
        for sid, s in self.stations.items():
            self._check_station(sid, s)
        self._check_gates()
        self._check_encounters()
        self._check_ships()
        self._check_lore()
        self._check_arc()
        self._check_traffic()
        self._check_crew()
        return self

    def _check_rule_links(self) -> None:
        r = self.rules
        if set(r.throttles) != set(THROTTLES):
            raise ValueError(f"throttles must be {THROTTLES}")
        if set(r.danger) != set(REGIONS):
            raise ValueError(f"danger must give {REGIONS}")
        if set(r.augments) - set(AUGMENTS):
            raise ValueError(f"augments must be among {AUGMENTS}")
        if set(r.kits) != set(KITS):
            raise ValueError(f"kits must be {KITS}")
        if r.start_station not in self.stations:
            raise ValueError("start_station is not a station")
        traits = {k for u in r.upgrades.values() for k in u.traits}
        for sid, st in r.strains.items():
            if st.near_body is not None and st.near_body not in self.bodies:
                raise ValueError(f"strain {sid}: unknown body {st.near_body}")
            if st.trait not in traits:
                raise ValueError(f"strain {sid}: no upgrade has trait {st.trait}")
        for uid, u in r.upgrades.items():
            if u.requires is not None and (u.requires not in r.upgrades or u.requires == uid):
                raise ValueError(f"upgrade {uid}: unknown requirement {u.requires}")
        for bid, b in self.bodies.items():
            if b.parent is not None and b.parent not in self.bodies:
                raise ValueError(f"body {bid}: unknown parent {b.parent}")
        if r.debt_creditor is not None and r.debt_creditor not in self.factions:
            raise ValueError(f"debt_creditor: unknown faction {r.debt_creditor}")
        if r.skip_faction is not None and (r.skip_faction not in self.factions or r.debt_creditor in (None, r.skip_faction)):
            raise ValueError(f"skip_faction: {r.skip_faction} must be a faction other than debt_creditor")

    def _check_station(self, sid: str, s: Station) -> None:
        r = self.rules
        if s.body not in self.bodies:
            raise ValueError(f"station {sid}: unknown body {s.body}")
        if s.faction is not None and s.faction not in self.factions:
            raise ValueError(f"station {sid}: unknown faction {s.faction}")
        for kind, ids, known in (
            ("good", s.goods, self.goods),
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
            if s.base not in self.bases:
                raise ValueError(f"station {sid}: unknown base {s.base}")
            panels = {p.panel for p in visible_points(self.bases[s.base], s.services).values()}
            for svc in s.services:
                if SERVICE_PANEL[svc] not in panels:
                    raise ValueError(f"station {sid}: base {s.base} has nowhere to use {svc}")

    def _check_gates(self) -> None:
        for gid, gate in self.gates.items():
            if gate.ends[0] == gate.ends[1] or any(e not in self.stations for e in gate.ends):
                raise ValueError(f"gate {gid}: ends must be two different stations")
            if gate.opens_after > len(self.arc):
                raise ValueError(f"gate {gid}: opens_after is past the last arc stage")

    def _encounter_outcomes(self) -> list[tuple[str, Outcome]]:
        """Every success and failure outcome of every encounter choice, with its encounter id."""
        return [
            (eid, o)
            for eid, e in self.encounters.items()
            for c in e.choices
            for o in (c.success, c.failure)
            if o is not None
        ]

    def _check_encounters(self) -> None:
        for eid, e in self.encounters.items():
            if set(e.regions) - set(REGIONS):
                raise ValueError(f"encounter {eid}: unknown region")
            for c in e.choices:
                for o in (c.success, c.failure):
                    if o is None:
                        continue
                    for g in o.cargo:
                        if g not in self.goods:
                            raise ValueError(f"encounter {eid}: unknown good {g}")
                    for f in o.rep:
                        if f != "@faction" and f not in self.factions:
                            raise ValueError(f"encounter {eid}: unknown faction {f}")

    def _check_ships(self) -> None:
        r = self.rules
        bands = len(r.battle.bands) if r.battle else 0
        for sid, sp in self.ships.items():
            if r.battle is None:
                raise ValueError("ships need the battle rules")
            if not 1 <= sp.start_range < bands or not 0 <= sp.preferred[0] <= sp.preferred[1] < bands:
                raise ValueError(f"ship {sid}: ranges must be bands 0 to {bands - 1}")
            for o in (sp.win, sp.escape, sp.board, sp.standoff, sp.surrender):
                if o.battle is not None:
                    raise ValueError(f"ship {sid}: an engagement outcome cannot start another")
        for eid, o in self._encounter_outcomes():
            if o.battle is not None and o.battle not in self.ships:
                raise ValueError(f"encounter {eid}: unknown ship {o.battle}")

    def _check_lore(self) -> None:
        for lid, entry in self.lore.items():
            kind, _, arg = entry.unlock.partition(":")
            if kind == "visit" and arg not in self.stations:
                raise ValueError(f"lore {lid}: unknown station {arg}")
            if kind == "encounter" and arg not in self.encounters:
                raise ValueError(f"lore {lid}: unknown encounter {arg}")

    def _check_arc(self) -> None:
        for i, a in enumerate(self.arc):
            for stn in (a.offer, a.site):
                if stn not in self.stations:
                    raise ValueError(f"arc stage {i}: unknown station {stn}")
            for fac in (a.client, a.target):
                if fac is not None and fac not in self.factions:
                    raise ValueError(f"arc stage {i}: unknown faction {fac}")

    def _check_traffic(self) -> None:
        if self.traffic is None:
            return
        for tid, tc in self.traffic.classes.items():
            for g in tc.goods:
                if g not in self.goods:
                    raise ValueError(f"traffic class {tid}: unknown good {g}")

    def _check_crew(self) -> None:
        r = self.rules
        for role in r.crew_names:
            if not r.crew_names[role]:
                raise ValueError(f"no names for role {role}")
        for m in self.start_crew:
            if m.role not in r.crew_names:
                raise ValueError(f"no names for role {m.role}")
        if self.weapons:
            for w in [*r.weapon_prices, *([r.hire_weapon] if r.hire_weapon else [])]:
                if w not in self.weapons:
                    raise ValueError(f"unknown weapon {w!r}; known: {sorted(self.weapons)}")


def member_weapon(cc: CampaignConfig, m) -> str:
    """E3: the weapon a roster member carries (an old save may name none: the role's)."""
    return m.weapon or cc.role_weapon.get(m.role, "carbine")


def kit_load(cc: CampaignConfig, kit: dict[str, int]) -> int:
    """E1 (tactical): room the kit counts in `kit` take in a crew member's kit capacity."""
    return sum(cc.kit_size.get(k, 1) * int(kit.get(k) or 0) for k in KITS)


def campaign_from_texts(texts: dict[str, str], cfg: Config | None = None) -> CampaignConfig:
    """Build the config from the text of each file in FILES (the browser passes texts).
    Roles and the founding crew come from the tactical config, so they are defined once."""
    cfg = cfg or default_config()
    data: dict = {
        "roles": {k: tuple(r.abilities) for k, r in cfg.roles.items()},
        "kit_capacity": cfg.rules.kit_capacity,
        "kit_size": cfg.rules.kit_size.model_dump(),
        "weapons": weapon_catalogue(cfg),
        "role_weapon": {k: r.weapon for k, r in cfg.roles.items()},
        "start_crew": [
            {"id": m.id, "role": m.role, "item": m.item, "weapon": m.weapon or cfg.roles[m.role].weapon, **cfg.crew_kit(m)}
            for m in cfg.crew
        ],
    }
    for name in FILES:
        if name in OPTIONAL_FILES and name not in texts:
            continue
        part = tomllib.loads(texts[name])
        if name == "rules":
            data["rules"] = part
        elif name == "arc":
            data["arc"] = part.get("stage", [])
            for k in ("arc_title", "arc_intro", "arc_win"):
                if k in part:
                    data[k] = part[k]
        else:
            data.update(part)
    return CampaignConfig.model_validate(data)


def campaign_texts(directory: str | Path = CAMPAIGN_DIR) -> dict[str, str]:
    d = Path(directory)
    return {
        name: (d / f"{name}.toml").read_text(encoding="utf-8")
        for name in FILES
        if name not in OPTIONAL_FILES or (d / f"{name}.toml").exists()
    }


def load_campaign(directory: str | Path = CAMPAIGN_DIR, cfg: Config | None = None) -> CampaignConfig:
    return campaign_from_texts(campaign_texts(directory), cfg)


ITEM_NAMES = ITEMS
Outcome.model_rebuild()
