"""Rule parameters, loaded from TOML and validated at load time.

Every number in the rules lives here. The engine never hard-codes a rule value.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ITEMS = ("breach_seal", "tether", "smoke", "medical_foam")
# U1 to U4: augments a crew member carries for good (bought in the campaign).
AUGMENTS = ("mag_boots", "air_tank", "optic_link", "wired_reflexes")
ABILITIES = (
    "control",  # engineer: gravity, power and doors at a control point
    "bank_shot",  # gunner
    "slow_grenade",  # gunner
    "grenade",  # anyone with grenades
    "listen",  # scout
    "tag",  # scout
    "decoy",  # scout
    "command",  # leader
    "breach_charge",  # engineer: plant a fused charge that blows a hole in a wall
    "flashbang",  # leader: F1 to F7, stun a room before storming it
    "sealed",  # V6: vacuum-rated frame or bionic chassis; immune to V3 asphyxiation
)
CONDITIONS = ("enemy_seen", "noise_in_area", "ally_wounded")
SYNC_CUES = ("breach_and_clear", "pin_and_flank", "mark_and_bank")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# E1: kit a unit carries into a mission, in the order loadouts list it.
KIT_FIELDS = ("grenades", "slow_grenades", "decoys", "charges", "flashbangs")


class KitSize(Strict):
    """E1: room each piece of kit takes in a unit's kit capacity."""

    grenades: int = Field(1, ge=0)
    slow_grenades: int = Field(1, ge=0)
    decoys: int = Field(1, ge=0)
    charges: int = Field(2, ge=0)
    flashbangs: int = Field(1, ge=0)


class Rules(Strict):
    beats: int = Field(3, ge=1, le=6)
    ap: int = Field(2, ge=1)
    wounded_ap: int = Field(1, ge=0)
    move_range: int = Field(3, ge=1, description="B2: squares a run (standing) move may cover")
    stance: bool = Field(True, description="B1 to B7: units can crouch (sneak) and go prone (crawl)")
    sneak_range: int = Field(2, ge=1, description="B2: squares a sneak (crouching) move may cover")
    crawl_range: int = Field(1, ge=1, description="B2: squares a crawl (prone) move may cover")
    prone_sight_range: int = Field(3, ge=0, description="B6: a prone unit is seen only this close")
    run_threshold: int = Field(3, ge=1, description="Squares moved in one action that count as running")
    shot_range: int = Field(10, ge=1)
    overwatch: bool = Field(True, description="W1 to W5: the Overwatch action exists")
    cover: bool = Field(
        True,
        description="K1 to K5: a shot at a unit in cover facing the shooter pins instead of wounding, unless the unit is already pinned down",
    )
    pinned_ap_loss: int = Field(1, ge=0, description="K4: AP a pinned unit loses next turn")
    accuracy: bool = Field(True, description="A1 to A8: a shot that reaches a unit rolls to hit, and the Aim action exists")
    aim_base: float = Field(0.85, ge=0, le=1, description="A2: hit chance at or inside aim_short_range")
    aim_short_range: int = Field(3, ge=0, description="A2: squares a shot can travel before its hit chance falls")
    aim_falloff: float = Field(0.06, ge=0, le=1, description="A2: hit chance lost per square beyond aim_short_range")
    aim_bonus: float = Field(0.25, ge=0, le=1, description="A4: hit chance added by aiming on an earlier beat")
    cover_penalty: float = Field(0.25, ge=0, le=1, description="A5: hit chance lost when shooting a unit in cover")
    flank_bonus: float = Field(0.15, ge=0, le=1, description="A5: hit chance added when flanking an uncovered unit")
    overwatch_penalty: float = Field(0.15, ge=0, le=1, description="A2: hit chance lost by an overwatch shot")
    aim_min: float = Field(0.1, ge=0, le=1, description="A2: lowest hit chance")
    aim_max: float = Field(0.95, ge=0, le=1, description="A2: highest hit chance")
    ally_pass: bool = Field(True, description="M3, M9: units of the same side swap squares and walk through each other")
    lean: bool = Field(True, description="Y1 to Y3: a unit beside a wall can lean out to shoot past a corner")
    doorway_cover: bool = Field(True, description="Y4: a door frame is heavy cover, which lowers hit chance further")
    heavy_cover_penalty: float = Field(0.15, ge=0, le=1, description="Y4: extra hit chance lost when the cover is a door frame")
    throw_range: int = Field(5, ge=1)
    sight_range: int = Field(8, ge=1)
    dark_sight_range: int = Field(2, ge=0)
    blast_radius: int = Field(1, ge=0)
    drift_speed: int = Field(2, ge=1, description="Squares per beat for drifting entities")
    impact_threshold: int = Field(2, ge=1, description="Drift speed at or above which a collision harms")
    vent_pull: int = Field(2, ge=0, description="Squares per beat that venting pulls loose entities")
    vent_reach: int = Field(5, ge=0, description="Venting pulls only entities within this path distance of a breach")
    vent_rate: float = Field(12.0, gt=0, description="Squares of air lost per beat per breach; pressure falls by vent_rate / zone size")
    vacuum_harm: bool = True
    suit_air: int = Field(2, ge=0, description="V3: beats of suit air a unit has in vacuum before taking harm")
    remote_control: bool = Field(True, description="D4: engineer can trigger gravity, power and door consoles within line of sight")
    fog_radius: int = Field(2, ge=0)
    fog_beats: int = Field(6, ge=1)
    ice_radius: int = Field(2, ge=0)
    dust_radius: int = Field(2, ge=0)
    dust_beats: int = Field(9, ge=1)
    smoke_radius: int = Field(1, ge=0)
    smoke_beats: int = Field(3, ge=1)
    tether_beats: int = Field(6, ge=1)
    noise_cell: int = Field(3, ge=1, description="Side of the coarse block a noise marker covers")
    listen_noise_cell: int = Field(1, ge=1)
    listen_multiplier: float = Field(2.0, ge=1)
    decoy_beats: int = Field(4, ge=1)
    decoy_range: int = Field(5, ge=1)
    tag_turns: int = Field(2, ge=1)
    cache_alert: bool = Field(True, description="I9: a side that sees a salvage cache emptied by the other side grows suspicious")
    cache_alert_cell: int = Field(3, ge=1, description="I9: side of the block the suspicion marker of an emptied cache covers")
    cache_alert_turns: int = Field(2, ge=1, description="I9: turns of planning the suspicion of an emptied cache lasts")
    air_tank_beats: int = Field(2, ge=0, description="U2: extra beats of air in vacuum for a unit with an air tank")
    reflex_squares: int = Field(1, ge=0, description="U4: extra squares a move with wired reflexes may cover on the early beats")
    reflex_beats: int = Field(1, ge=0, description="U4: beats (from beat 1) on which wired reflexes add reflex_squares")
    charge_fuse: int = Field(1, ge=0, description="X3: beats from planting a breach charge to its blast (0: same beat)")
    flashbang: bool = Field(True, description="F1 to F7: flashbangs stun units in sight of where they go off")
    flash_radius: int = Field(2, ge=0, description="F2: squares from a flashbang that it stuns, with line of effect")
    flash_beats: int = Field(2, ge=1, description="F4: beats a stunned unit loses after the flash")
    bond_sync: bool = Field(True, description="L5 to L7: leader heist cues that pair two roles via BOND_ABILITIES")
    bond_aim_bonus: float = Field(0.20, ge=0, le=1, description="L6: hit chance added to a synced payoff shot")
    bond_pierce_cover: bool = Field(True, description="L6: a synced payoff hit wounds through cover instead of pinning")
    telegraph: bool = Field(True, description="I8: visible enemies telegraph key commitments before planning")
    extraction: bool = Field(False, description="O2: the crew must also get every survivor into the dock after the objective to win")
    max_turns: int = Field(0, ge=0, description="O2, O7: the most turns any mission allows (0: no limit)")
    min_turns: int = Field(18, ge=1, description="O7: the fewest turns a mission allows")
    turn_pace: float = Field(3.0, gt=0, description="O7: squares of route the crew cover in a turn")
    turn_slack: int = Field(10, ge=0, description="O7: turns on top of the walk, for fighting and detours")
    defend_turns: int = Field(12, ge=1, description="O8: turns the crew must hold the helm in a defence mission")
    noise: dict[str, int] = Field(
        default_factory=lambda: {
            "run": 5,
            "shot": 10,
            "door": 5,
            "drill": 8,
            "cache": 6,
            "bump": 3,
            "blast": 12,
            "decoy": 6,
            "ignition": 12,
            "window": 10,
            "jam": 5,
            "flash": 10,
        },
        description="Hearing radius (path squares through air) per noise kind",
    )

    kit_capacity: int = Field(4, ge=0, description="E1: room for kit each crew member has in a loadout")
    kit_size: KitSize = Field(default_factory=KitSize, description="E1: room each piece of kit takes")

    def kit_load(self, kit: Mapping[str, int | None]) -> int:
        """E1: room the kit in `kit` (counts by KIT_FIELDS name; None counts as 0) takes."""
        return sum(getattr(self.kit_size, k) * int(kit.get(k) or 0) for k in KIT_FIELDS)

    @model_validator(mode="after")
    def _gaits(self) -> Rules:
        if not (self.crawl_range <= self.sneak_range <= self.move_range):
            raise ValueError("need crawl_range <= sneak_range <= move_range")
        return self


class Weapon(Strict):
    """E3: a gun. A field left out takes the `[rules]` value, so a variant config that
    changes `shot_range` or the accuracy curve changes every weapon that does not set it."""

    name: str = ""
    shot_range: int | None = Field(None, ge=1, description="E3: squares a shot may travel (rules: shot_range)")
    aim_base: float | None = Field(None, ge=0, le=1, description="E3: hit chance up to aim_short_range (rules: aim_base)")
    aim_short_range: int | None = Field(None, ge=0, description="E3: squares before the hit chance falls (rules: aim_short_range)")
    aim_falloff: float | None = Field(None, ge=0, le=1, description="E3: hit chance lost per square beyond (rules: aim_falloff)")
    noise: int | None = Field(None, ge=0, description="E3: hearing radius of a shot (rules: noise.shot)")
    text: str = ""


class Role(Strict):
    abilities: tuple[str, ...] = ()
    weapon: str = Field("carbine", description="E3: the weapon this role carries by default")
    hp: int = Field(2, ge=1, description="H1: hits a unit of this role can take before dying")
    aim_offset: float = Field(0.0, ge=-1.0, le=1.0, description="A2: accuracy modifier for shots fired by this role")
    grenades: int = 0
    slow_grenades: int = 0
    decoys: int = 0
    charges: int = Field(0, ge=0, description="X1: breach charges carried")
    flashbangs: int = Field(0, ge=0, description="F1: flashbangs carried")

    @model_validator(mode="after")
    def _known(self) -> Role:
        for a in self.abilities:
            if a not in ABILITIES:
                raise ValueError(f"unknown ability {a!r}; known: {ABILITIES}")
        return self


class CrewMember(Strict):
    id: str
    role: str
    item: Literal["breach_seal", "tether", "smoke", "medical_foam"] | None = None
    augments: tuple[Literal["mag_boots", "air_tank", "optic_link", "wired_reflexes"], ...] = ()
    weapon: str | None = None  # E3: None takes the role's weapon
    # E1: a loadout; None takes the role's count.
    grenades: int | None = Field(None, ge=0)
    slow_grenades: int | None = Field(None, ge=0)
    decoys: int | None = Field(None, ge=0)
    charges: int | None = Field(None, ge=0)
    flashbangs: int | None = Field(None, ge=0)


class Config(Strict):
    name: str = "default"
    rules: Rules = Field(default_factory=Rules)
    roles: dict[str, Role]
    weapons: dict[str, Weapon] = Field(default_factory=lambda: {"carbine": Weapon(name="Carbine")})
    crew: tuple[CrewMember, ...]
    guard_role: str = "guard"
    transmitter_job: str | None = Field(
        None, description="O4: crew id that offers the optional transmitter job, the only one who can plant it"
    )
    designed_combos: tuple[tuple[str, ...], ...] = ()

    @model_validator(mode="after")
    def _roles_exist(self) -> Config:
        for m in self.crew:
            if m.role not in self.roles:
                raise ValueError(f"crew {m.id!r} has unknown role {m.role!r}")
        if self.guard_role not in self.roles:
            raise ValueError(f"guard role {self.guard_role!r} not defined")
        ids = [m.id for m in self.crew]
        if len(set(ids)) != len(ids):
            raise ValueError("crew ids must be unique")
        if self.transmitter_job is not None and self.transmitter_job not in ids:
            raise ValueError("transmitter_job must name a crew id")
        for name, r in self.roles.items():
            if r.weapon not in self.weapons:
                raise ValueError(f"role {name!r} has unknown weapon {r.weapon!r}")
        for m in self.crew:
            if m.weapon is not None and m.weapon not in self.weapons:
                raise ValueError(f"crew {m.id!r} has unknown weapon {m.weapon!r}")
        for m in self.crew:
            load = self.rules.kit_load(self.crew_kit(m))
            if load > self.rules.kit_capacity:
                raise ValueError(f"crew {m.id!r} carries kit of size {load}, over kit_capacity {self.rules.kit_capacity}")
        return self

    def crew_kit(self, m: CrewMember) -> dict[str, int]:
        """E1: the kit `m` starts with: its own counts, or its role's where it gives none."""
        role = self.roles[m.role]
        return {k: getattr(role, k) if getattr(m, k) is None else getattr(m, k) for k in KIT_FIELDS}

    def hash(self) -> str:
        return config_hash(self)


def config_hash(cfg: Config) -> str:
    blob = json.dumps(cfg.model_dump(mode="json"), sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | Path) -> Config:
    """Load a config file. A file may name a base with `extends = "default.toml"`
    and override only the values that differ."""
    path = Path(path)
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    base_name = data.pop("extends", None)
    if base_name is not None:
        base_path = (path.parent / base_name).resolve()
        base = tomllib.loads(base_path.read_text(encoding="utf-8"))
        base.pop("extends", None)
        data = _deep_merge(base, data)
    data.setdefault("name", path.stem)
    return Config.model_validate(data)


def config_from_dict(data: dict) -> Config:
    return Config.model_validate(data)


DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "default.toml"


def default_config() -> Config:
    return load_config(DEFAULT_CONFIG_PATH)
