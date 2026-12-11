"""Per-game measures of how a mission played out for the crew, read from events and
turn records only: dead time, foreseeable harm, setbacks, confusing outcomes, timing.

None of these measure fun. They flag symptoms that playtesters commonly report as
boring or annoying, so a person can look at the replays and decide.
"""

from __future__ import annotations

from typing import Any

from ..engine.actions import costs_ap
from ..engine.events import COMBO_KINDS, EK, Event
from ..engine.state import CREW
from ..game import GameRecord
from .chains import ancestors, contributions

HARM_KINDS = (EK.WOUNDED, EK.KILLED, EK.EJECTED)
ROOT_KINDS = (
    EK.SHOT,
    EK.BANK_SHOT,
    EK.THROWN,
    EK.SHOVED,
    EK.DOOR_CHANGED,
    EK.GRAVITY_CHANGED,
    EK.POWER_CHANGED,
    EK.MOVED,
    EK.PUSH_OFF,
)
# A turn with none of these is dead time: nobody was hurt, nothing in the station
# changed and the objective did not move. Sightings and blind shots alone do not
# count: they happen nearly every turn (first guess revised after the first quick
# round, where they made every turn look live).
LIVE_KINDS = frozenset(set(COMBO_KINDS) - {EK.LISTENED, EK.TETHERED, EK.TAGGED}) | {
    EK.WOUNDED,
    EK.KILLED,
    EK.OBJECTIVE,
}


def owner_of(actor: str | None) -> str | None:
    if not actor:
        return None
    if actor.startswith(("grenade.", "decoy.")):
        return actor.split(".")[1]
    return actor


def harm_sources(ev: Event, by_id: dict[int, Event]) -> set[str]:
    """Units whose deliberate actions led to this harm (any turn)."""
    out = set()
    for a in ancestors(ev, by_id, same_turn=False):
        if a.kind in ROOT_KINDS and a.kind != EK.MOVED:
            o = owner_of(a.actor)
            if o:
                out.add(o)
    if not out:
        # Collisions and ice slides: the mover itself.
        for a in ancestors(ev, by_id, same_turn=False):
            o = owner_of(a.actor)
            if o:
                out.add(o)
    return out


def _foreseeable(guard: str, meta: dict, radius: int) -> bool:
    if guard in meta.get("known_visible", ()) or guard in meta.get("known_tags", ()):
        return True
    pos = meta.get("guard_pos", {}).get(guard)
    if pos is None:
        return True  # unknown record: do not accuse the game
    x, y = pos
    turn = meta.get("_turn", 0)
    for lx, ly, t in meta.get("known_lkp", ()):
        if turn - t <= 3 and max(abs(lx - x), abs(ly - y)) <= radius:
            return True
    for x0, y0, x1, y1 in meta.get("known_markers", ()):
        if x0 - radius <= x <= x1 + radius and y0 - radius <= y <= y1 + radius:
            return True
    return False


def stall_measures(rec: GameRecord, crew_ids: set[str]) -> dict[str, int]:
    """Turns where a living crew unit planned nothing that costs action points, and
    turns where one stepped back to the square it held two turns earlier (the ice
    bounce and dock-door deadlock seen in human games and bot replays)."""
    gone: set[str] = set()
    pos_at: dict[str, dict[int, Any]] = {u: {} for u in crew_ids}
    for t in rec.turns:
        for e in t.events:
            if e.kind == EK.MOVED and e.actor in pos_at and e.pos is not None:
                pos_at[e.actor][t.turn] = tuple(e.pos)
    idle = 0
    bounces = 0
    for t in rec.turns:
        plan = t.plans.get(CREW, {}) if t.plans else {}
        if plan:
            for u in crew_ids - gone:
                if not any(costs_ap(a) for a in plan.get(u, ())):
                    idle += 1
        for e in t.events:
            if e.kind in (EK.KILLED, EK.EJECTED) and e.target in crew_ids:
                gone.add(e.target)
    for at in pos_at.values():
        last = None
        trail: list[Any] = []
        for t in rec.turns:
            last = at.get(t.turn, last)
            trail.append(last)
        for i in range(2, len(trail)):
            a, b, c = trail[i - 2], trail[i - 1], trail[i]
            if a is not None and c == a and b != a and b is not None:
                bounces += 1
    return {"idle_unit_turns": idle, "oscillations": bounces}


def experience(rec: GameRecord, crew_ids: set[str], foresee_radius: int = 3, setback_turn: int = 3) -> dict[str, Any]:
    events = rec.events
    by_id = {e.id: e for e in events}
    meta_by_turn = {}
    for t in rec.turns:
        m = dict(t.meta)
        m["_turn"] = t.turn
        meta_by_turn[t.turn] = m
    harm = {"crew_harm": 0, "harm_blindsided": 0, "harm_self": 0, "harm_foreseen": 0, "harm_other": 0}
    deaths = {"crew_deaths": 0, "deaths_oneshot": 0, "deaths_blindsided": 0}
    blind_turns: list[int] = []
    wounded_before: set[str] = set()
    first_blood = "none"
    for e in events:
        if e.kind in HARM_KINDS and first_blood == "none" and e.target:
            first_blood = "crew" if e.target in crew_ids else "guard"
        if e.kind not in HARM_KINDS or e.target not in crew_ids:
            continue
        if e.kind == EK.KILLED and any(by_id.get(c) and by_id[c].kind == EK.WOUNDED for c in e.caused_by):
            continue
        harm["crew_harm"] += 1
        is_death = e.kind in (EK.KILLED, EK.EJECTED)
        if is_death:
            deaths["crew_deaths"] += 1
            if e.target not in wounded_before:
                deaths["deaths_oneshot"] += 1
        if e.kind == EK.WOUNDED:
            wounded_before.add(e.target)
        src = harm_sources(e, by_id)
        guards = {s for s in src if s not in crew_ids}
        crew_src = src & crew_ids
        if crew_src and not guards:
            harm["harm_self"] += 1
            continue
        if not guards:
            harm["harm_other"] += 1
            continue
        roots = [a for a in ancestors(e, by_id, same_turn=False) if owner_of(a.actor) in guards and a.kind in ROOT_KINDS]
        root_turn = min((a.turn for a in roots), default=e.turn)
        meta = meta_by_turn.get(root_turn, {})
        if all(not _foreseeable(g, meta, foresee_radius) for g in guards):
            harm["harm_blindsided"] += 1
            blind_turns.append(e.turn)
            if is_death:
                deaths["deaths_blindsided"] += 1
        else:
            harm["harm_foreseen"] += 1

    # Dead time: turns where nothing that matters happened.
    live_turns = set()
    for e in events:
        if e.kind in LIVE_KINDS and e.turn > 0:
            live_turns.add(e.turn)
    n_turns = len(rec.turns)
    dead = [t.turn for t in rec.turns if t.turn not in live_turns]
    longest = run = 0
    for t in rec.turns:
        run = run + 1 if t.turn not in live_turns else 0
        longest = max(longest, run)

    # Early setbacks.
    early_dead = sum(1 for e in events if e.kind in (EK.KILLED, EK.EJECTED) and e.target in crew_ids and e.turn <= setback_turn)
    early_wounds = sum(1 for e in events if e.kind == EK.WOUNDED and e.target in crew_ids and e.turn <= setback_turn)

    # Outcomes a player is likely to find confusing or irritating.
    crew_events = [e for e in events if owner_of(e.actor) in crew_ids]
    ally_bumps = sum(1 for e in crew_events if e.kind == EK.BLOCKED and e.target in crew_ids)
    failed = sum(1 for e in crew_events if e.kind == EK.INTERACT_FAILED)
    jams = sum(1 for e in events if e.kind == EK.DOOR_JAMMED and e.data.get("by") in crew_ids)
    contested = sum(1 for e in events if e.kind == EK.CONTESTED)
    commands = [e for e in crew_events if e.kind == EK.COMMAND_SET]
    fired = sum(1 for e in events if e.kind == EK.COMMAND_FIRED)
    invalid = sum(1 for t in rec.turns if "crew" in t.meta.get("invalid", {}))

    # Who did the work: events by each crew member, and those on a path to a crew outcome.
    contrib = contributions(events, crew_ids)
    roles: dict[str, int] = {}
    for u in sorted(crew_ids):
        mine = [e for e in events if owner_of(e.actor) == u and e.turn > 0]
        roles[f"crew_acts_{u}"] = len(mine)
        roles[f"crew_contrib_{u}"] = sum(1 for e in mine if "crew" in contrib.get(e.id, ()))

    tried = sum(int(t.meta.get("timing_tried", 0)) for t in rec.turns)
    mattered = sum(int(t.meta.get("timing_mattered", 0)) for t in rec.turns)
    return {
        **harm,
        **deaths,
        "first_blood": first_blood,
        **stall_measures(rec, crew_ids),
        **roles,
        "blind_turns": "|".join(map(str, blind_turns)),
        "dead_turns": len(dead),
        "dead_share": round(len(dead) / n_turns, 3) if n_turns else 0,
        "longest_dead_run": longest,
        "early_setback": int(early_dead > 0 or early_wounds >= 2),
        "early_crew_dead": early_dead,
        "confusion_ally_bumps": ally_bumps,
        "confusion_failed_interacts": failed,
        "confusion_jams": jams,
        "confusion_contested": contested,
        "confusion_commands_unfired": max(0, len(commands) - fired),
        "confusion_invalid": invalid,
        "confusion_total": ally_bumps + failed + jams + contested + invalid,
        "crew_treated": sum(1 for e in crew_events if e.kind == EK.TREATED),
        "timing_tried": tried,
        "timing_mattered": mattered,
    }


def feature_rows(rec: GameRecord) -> list[dict[str, Any]]:
    """Position after each turn, for the win-probability traces in checks."""
    out = []
    for t in rec.turns:
        m = t.meta
        if "crew_alive" not in m:
            continue
        out.append(
            {
                "seed": rec.seed,
                "turn": t.turn,
                "crew_alive": m["crew_alive"],
                "crew_wounded": m["crew_wounded"],
                "guards_alive": m["guards_alive"],
                "objective": m["objective"],
                "goal_dist": m["goal_dist"],
                "crew_win": int(rec.outcome == "crew_win"),
            }
        )
    return out
