"""The crew's choices: which events show an ability or item was used, which combo
kinds are consequences rather than choices, and which actions are not decisions at
all. `analysis/checks.py` reads these to judge whether players use the toolkit."""

from __future__ import annotations

from ..engine.events import COMBO_KINDS

# Crew abilities and items, by the event that shows they were used.
CREW_CHOICES = {
    "gravity_changed": "engineer: gravity switch",
    "power_changed": "engineer: power panel",
    "door_changed": "doors",
    "bank_shot": "gunner: banked shot",
    "thrown": "gunner: grenades",
    "flashed": "leader: flashbang",
    "listened": "scout: listen",
    "tagged": "scout: tag",
    "decoy_placed": "scout: decoy",
    "command_fired": "leader: command",
    "shoved": "shove",
    "window_sealed": "item: breach seal",
    "charge_planted": "engineer: breach charge",
    "wall_breached": "engineer: wall blown open",
    "tethered": "item: tether",
    "smoke": "item: smoke",
    "crew_treated": "item: medical foam",
    "window_broken": "environment: break a window",
    "pipe_broken": "environment: burst a pipe",
    "overwatch_fired": "overwatch",
}

# Combo kinds that are consequences or guard-side events rather than something the
# crew chooses, so "nobody uses it" is not a design problem. A test requires every
# `COMBO_KINDS` entry to be in one of these two tables, so a new ability is judged
# (or consciously exempted) instead of silently skipped.
KIT_EXEMPT = frozenset(
    {
        "ice_slid",
        "push_off",
        "drifted",
        "collided",
        "vent_pulled",
        "ejected",
        "detonated",
        "stunned",
        "door_jammed",
        "dust_released",
        "ignited",
        "vacuum",
        "bond_sync",
    }
)


def unclassified_kinds() -> list[str]:
    return sorted(k.value for k in COMBO_KINDS if k.value not in CREW_CHOICES and k.value not in KIT_EXEMPT)


# Actions that are not a decision about what to do (walking, waiting, posture).
PLAIN_ACTIONS = frozenset({"Move", "Wait", "Stance"})
