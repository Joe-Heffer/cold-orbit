"""Campaign events. Every effect of `apply` is one, with `caused_by` links."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class CK(StrEnum):
    STARTED = "campaign_started"
    DEPARTED = "departed"
    UNDOCKED = "undocked"
    JUMPED = "gate_jumped"
    GATE_OPENED = "gate_opened"
    ARRIVED = "arrived"
    DOCK_REFUSED = "dock_refused"
    ENCOUNTER = "encounter"
    CHOICE = "choice_made"
    CHECK = "check_rolled"
    CREDITS = "credits_changed"
    FUEL = "fuel_changed"
    HULL = "hull_changed"
    CARGO = "cargo_changed"
    REP = "rep_changed"
    WOUNDED = "crew_wounded"
    KILLED = "crew_killed"
    HEALED = "crew_healed"
    HIRED = "crew_hired"
    OUTFITTED = "crew_outfitted"
    EQUIPPED = "crew_equipped"  # C10
    UPGRADED = "ship_upgraded"
    AUGMENTED = "crew_augmented"
    VETERAN = "crew_veteran"
    LOAN_PAID = "loan_instalment_paid"
    LOAN_MISSED = "loan_instalment_missed"
    REPAID = "loan_repaid"
    REPOSSESSED = "augment_repossessed"
    DEBT_TAKEN_OVER = "debt_taken_over"
    SKIPPED = "debt_skipped"
    TRADED = "traded"
    REFUELLED = "refuelled"
    REPAIRED = "repaired"
    WAGES = "wages_paid"
    DELAYED = "delayed"
    OFFERS = "contracts_offered"
    TAKEN = "contract_taken"
    EXPIRED = "contract_expired"
    LAUNCHED = "mission_launched"
    MISSION_ENDED = "mission_ended"
    PAID = "contract_paid"
    SIDE_PAID = "side_job_paid"
    FAILED = "contract_failed"
    ARC = "arc_advanced"
    WAITED = "waited"
    ORBITED = "orbited"
    SURVEYED = "surveyed"
    SITE_FOUND = "site_found"
    HAZARD = "orbital_hazard"
    STRAIN = "strain"
    SKIMMED = "fuel_skimmed"
    CHARTS_SOLD = "charts_sold"
    LEAD_FOUND = "lead_found"
    BIONIC = "bionic_installed"
    BATTLE = "battle_started"
    ROUND = "battle_round"
    SHOT = "battle_shot"
    LOCK = "battle_lock"
    SYSTEM_HIT = "battle_system_hit"
    SCRAM = "battle_scram"
    BATTLE_END = "battle_ended"
    OVER = "campaign_over"


@dataclass
class CampaignEvent:
    id: int
    day: int
    kind: CK
    text: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    caused_by: tuple[int, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "day": self.day,
            "kind": self.kind.value,
            "text": self.text,
            "data": self.data,
            "caused_by": list(self.caused_by),
        }
