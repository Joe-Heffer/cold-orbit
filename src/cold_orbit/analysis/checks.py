"""Automated checks for symptoms that make a tactics game boring or annoying.

Input: a set of panel cells (one batch run per player and map). Output: findings,
each with a severity from 0 to 1, the evidence and replays that show it. Thresholds
are in `config/checks.toml` and are first guesses.

Severity is how far past its threshold a measure is, scaled so that 1 means far
past. A finding's rank weights severity by the share of cells it shows up in.
"""

from __future__ import annotations

import csv
import json
import tomllib
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import mean
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CHECKS = ROOT / "config" / "checks.toml"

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
}


@dataclass
class Cell:
    name: str
    path: Path
    map: str
    crew: str
    guard: str
    heldout: bool
    games: list[dict]
    usage: list[dict]
    features: list[dict]
    summary: dict

    @property
    def n(self) -> int:
        return len(self.games)

    @property
    def win_rate(self) -> float:
        return mean(int(g["crew_win"]) for g in self.games) if self.games else 0.0

    @property
    def family(self) -> str:
        return self.crew.partition(":")[0]

    @property
    def style(self) -> str:
        return self.crew.partition(":")[2]

    def replay(self, seed) -> str:
        return str(self.path / "replays" / f"game-{int(seed):06d}.json.gz")


@dataclass
class Finding:
    id: str
    check: str
    title: str
    severity: float
    evidence: list[str]
    metrics: dict[str, Any] = field(default_factory=dict)
    cells: list[str] = field(default_factory=list)
    replays: list[str] = field(default_factory=list)
    rank: float = 0.0


def _read(path: Path) -> list[dict]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_cell(path: Path, name: str, heldout: bool = False) -> Cell:
    meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
    return Cell(
        name=name,
        path=path,
        map=meta["map"],
        crew=meta["crew_policy"],
        guard=meta["guard_policy"],
        heldout=heldout,
        games=_read(path / "games.csv"),
        usage=_read(path / "usage.csv"),
        features=_read(path / "features.csv"),
        summary=json.loads((path / "summary.json").read_text(encoding="utf-8")),
    )


def load_thresholds(path: Path | None = None) -> dict:
    with (path or DEFAULT_CHECKS).open("rb") as f:
        return tomllib.load(f)


def _sev(excess: float, scale: float) -> float:
    if excess <= 0:
        return 0.0
    return round(min(1.0, excess / scale), 3)


def _i(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _worst(cell: Cell, key, k: int = 3) -> list[str]:
    rows = sorted(cell.games, key=key, reverse=True)[:k]
    return [cell.replay(g["seed"]) for g in rows]


# ----- win-probability traces ----------------------------------------------------


def _bucket(f: dict, max_turns: int) -> tuple:
    d = _i(f.get("goal_dist"))
    # O7: each game carries its own limit; features from older runs fall back to `max_turns`.
    left = (_i(f.get("turn_limit")) or max_turns) - _i(f["turn"])
    return (
        _i(f["crew_alive"]),
        _i(f["crew_wounded"]),
        min(_i(f["guards_alive"]), 4) // 2,
        _i(f["objective"]),
        0 if d <= 2 else 1 if d <= 6 else 2,
        0 if left <= 2 else 1 if left <= 6 else 2,
    )


def win_traces(cell: Cell, max_turns: int = 20) -> dict[str, list[float]]:
    """Estimated crew win chance after each turn of each game, from how often games
    in a similar position were won in this cell (leave-one-game-out, with fall-back
    to a coarser position and a prior). A rough instrument for pacing, not a model
    of the game."""
    fine: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])
    coarse: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])
    for f in cell.features:
        b = _bucket(f, max_turns)
        w = _i(f["crew_win"])
        fine[b][0] += w
        fine[b][1] += 1
        coarse[b[:1] + b[3:4]][0] += w
        coarse[b[:1] + b[3:4]][1] += 1
    prior = cell.win_rate
    by_seed: dict[str, list[dict]] = defaultdict(list)
    for f in cell.features:
        by_seed[f["seed"]].append(f)
    out = {}
    for seed, rows in by_seed.items():
        rows.sort(key=lambda f: _i(f["turn"]))
        trace = [prior]
        for f in rows:
            b = _bucket(f, max_turns)
            w = _i(f["crew_win"])
            cw, cn = coarse[b[:1] + b[3:4]]
            cw, cn = cw - w, cn - 1
            p_coarse = (cw + 2 * prior) / (cn + 2) if cn >= 0 else prior
            fw, fn = fine[b]
            fw, fn = fw - w, fn - 1
            p = (fw + 3 * p_coarse) / (fn + 3) if fn >= 0 else p_coarse
            if _i(f["crew_alive"]) == 0:
                p = 0.0
            trace.append(p)
        if rows:
            trace[-1] = float(_i(rows[-1]["crew_win"]))
        out[seed] = trace
    return out


def pacing_stats(cell: Cell, th: dict) -> dict[str, dict]:
    traces = win_traces(cell)
    out = {}
    lvl = th["decided_level"]
    for seed, tr in traces.items():
        swings = sum(1 for a, b in zip(tr, tr[1:-1], strict=False) if abs(b - a) >= th["swing_size"])
        crosses = sum(1 for a, b in zip(tr, tr[1:-1], strict=False) if (a - 0.5) * (b - 0.5) < 0)
        won = tr[-1] >= 0.5
        decided = len(tr) - 1
        for i in range(len(tr) - 1, -1, -1):
            settled = tr[i] >= lvl if won else tr[i] <= 1 - lvl
            if not settled:
                break
            decided = i
        out[seed] = {"swings": swings, "lead_changes": crosses, "after_decided": len(tr) - 1 - decided}
    return out


# ----- checks -------------------------------------------------------------------


def check_difficulty(cells: list[Cell], th: dict) -> list[Finding]:
    out = []
    bands = th["difficulty"]
    for c in cells:
        if c.style or c.family not in bands or c.n < th["min_games"]:
            continue
        lo, hi = bands[c.family]
        wr = c.win_rate
        if wr > hi:
            out.append(
                Finding(
                    f"too-easy:{c.name}",
                    "difficulty",
                    f"Too easy for `{c.crew}` on {c.map}",
                    _sev(wr - hi, 0.2),
                    [f"`{c.crew}` wins {wr:.0%} against `{c.guard}`; band is {lo:.0%} to {hi:.0%}."],
                    {"win_rate": wr},
                    [c.name],
                    _worst(c, lambda g: (int(g["crew_win"]), -_i(g.get("crew_wounds")))),
                )
            )
        elif wr < lo:
            out.append(
                Finding(
                    f"too-hard:{c.name}",
                    "difficulty",
                    f"Too hard for `{c.crew}` on {c.map}",
                    _sev(lo - wr, 0.2),
                    [f"`{c.crew}` wins {wr:.0%} against `{c.guard}`; band is {lo:.0%} to {hi:.0%}."],
                    {"win_rate": wr},
                    [c.name],
                    _worst(c, lambda g: (-int(g["crew_win"]), _i(g.get("crew_dead")))),
                )
            )
    return out


def _by_map(cells: list[Cell]) -> dict[tuple[str, str], list[Cell]]:
    out: dict[tuple[str, str], list[Cell]] = defaultdict(list)
    for c in cells:
        out[(c.map, c.guard)].append(c)
    return out


def check_planning(cells: list[Cell], th: dict) -> list[Finding]:
    out = []
    p = th["planning"]
    for (mp, guard), group in _by_map(cells).items():
        floor = [c for c in group if c.crew == "advance"]
        planners = [c for c in group if c.family in ("greedy", "lookahead", "beam") and not c.style]
        if not floor or not planners:
            continue
        best = max(planners, key=lambda c: c.win_rate)
        gap = best.win_rate - floor[0].win_rate
        if gap < p["min_skill_gap"]:
            out.append(
                Finding(
                    f"skill-gap:{mp}:{guard}",
                    "planning",
                    f"Planning adds little on {mp}",
                    _sev(p["min_skill_gap"] - gap, 0.3),
                    [
                        f"Best planner `{best.crew}` wins {best.win_rate:.0%}; walking to the goal (`advance`) wins "
                        f"{floor[0].win_rate:.0%}. Gap {gap:.0%}, want at least {p['min_skill_gap']:.0%}."
                    ],
                    {"gap": gap, "best": best.win_rate, "advance": floor[0].win_rate},
                    [best.name, floor[0].name],
                    _worst(floor[0], lambda g: int(g["crew_win"])),
                )
            )
        # `lookahead` searches fewer plans than `greedy` to stay affordable, so it is a
        # different style rather than a higher rung.
        ladder = sorted((c for c in group if not c.style and c.family in th["difficulty"] and c.family != "lookahead"), key=lambda c: list(th["difficulty"]).index(c.family))
        for a, b in zip(ladder, ladder[1:], strict=False):
            if b.family in ("lookahead", "beam", "greedy") and a.win_rate - b.win_rate > 0.1:
                out.append(
                    Finding(
                        f"ladder:{mp}:{a.crew}>{b.crew}",
                        "planning",
                        f"Less planning wins more on {mp}: `{a.crew}` beats `{b.crew}`",
                        _sev(a.win_rate - b.win_rate - 0.1, 0.2),
                        [f"`{a.crew}` {a.win_rate:.0%} against `{b.crew}` {b.win_rate:.0%}."],
                        {"lower": a.win_rate, "higher": b.win_rate},
                        [a.name, b.name],
                    )
                )
    tried = sum(_i(g.get("timing_tried")) for c in cells for g in c.games)
    mattered = sum(_i(g.get("timing_mattered")) for c in cells for g in c.games)
    if tried >= 50:
        share = mattered / tried
        if share < p["min_timing_mattered"]:
            out.append(
                Finding(
                    "timing",
                    "planning",
                    "Timing rarely matters",
                    _sev(p["min_timing_mattered"] - share, 0.2),
                    [f"Moving an action to another free beat changed the result for {share:.0%} of {tried} probed actions."],
                    {"timing_mattered": share, "probed": tried},
                    [c.name for c in cells],
                )
            )
    return out


def check_tricks(cells: list[Cell], th: dict) -> list[Finding]:
    out = []
    t = th["tricks"]
    for c in cells:
        if c.n < th["min_games"] or c.family == "hunter":
            continue
        for tr in c.summary.get("tricks", []):
            wo = tr.get("win_rate_without")
            if wo is None:
                continue
            lift = tr["win_rate_when_used"] - wo
            if tr["share_of_wins"] >= t["share_of_wins"] and lift >= t["lift"]:
                out.append(
                    Finding(
                        f"trick:{tr['kind']}:{c.name}",
                        "tricks",
                        f"`{tr['kind']}` decides games for `{c.crew}` on {c.map}",
                        _sev(min(tr["share_of_wins"] - t["share_of_wins"], lift - t["lift"]) + 0.05, 0.3),
                        [
                            f"Helps in {tr['share_of_wins']:.0%} of wins; win rate {tr['win_rate_when_used']:.0%} with it, "
                            f"{wo:.0%} without."
                        ],
                        {"share": tr["share_of_wins"], "lift": lift},
                        [c.name],
                    )
                )
    for (mp, _guard), group in _by_map(cells).items():
        base = next((c for c in group if c.crew == "greedy"), None)
        if base is None:
            continue
        for h in (c for c in group if c.family == "hunter"):
            margin = h.win_rate - base.win_rate
            if margin >= t["hunter_margin"]:
                out.append(
                    Finding(
                        f"hunter:{h.style}:{mp}",
                        "tricks",
                        f"Spamming `{h.style}` beats balanced play on {mp}",
                        _sev(margin - t["hunter_margin"] + 0.05, 0.2),
                        [f"`{h.crew}` wins {h.win_rate:.0%}, plain `greedy` {base.win_rate:.0%}."],
                        {"margin": margin},
                        [h.name, base.name],
                        _worst(h, lambda g: int(g["crew_win"])),
                    )
                )
    return out


def check_choices(cells: list[Cell], th: dict) -> list[Finding]:
    out = []
    ch = th["choices"]
    judged = [c for c in cells if c.n >= th["min_games"] and c.family not in ("random", "advance", "hunter")]
    if not judged:
        return out
    per_cell: dict[str, dict[str, list[float]]] = defaultdict(dict)
    for c in judged:
        uses: dict[str, float] = defaultdict(float)
        contrib: dict[str, float] = defaultdict(float)
        for u in c.usage:
            if u["actor_side"] != "crew":
                continue
            uses[u["kind"]] += _i(u["uses"])
            contrib[u["kind"]] += _i(u["contributed_crew"])
        uses["crew_treated"] = sum(_i(g.get("crew_treated")) for g in c.games)
        for kind in CREW_CHOICES:
            per_cell[kind][c.name] = [uses[kind] / c.n, (contrib[kind] / uses[kind]) if uses[kind] else 0.0]
    for kind, label in CREW_CHOICES.items():
        vals = per_cell[kind]
        top_use = max(v[0] for v in vals.values())
        if top_use < ch["min_uses_per_game"]:
            out.append(
                Finding(
                    f"unused:{kind}",
                    "choices",
                    f"Nobody uses {label}",
                    _sev(ch["min_uses_per_game"] - top_use, ch["min_uses_per_game"]) * 0.8,
                    [f"Highest crew use in any cell: {top_use:.2f} a game (want at least {ch['min_uses_per_game']})."],
                    {"max_uses_per_game": top_use},
                    list(vals),
                )
            )
            continue
        if kind == "crew_treated":
            continue
        used = {k: v for k, v in vals.items() if v[0] >= ch["min_uses_per_game"]}
        best_contrib = max((v[1] for v in used.values()), default=1.0)
        if used and best_contrib < ch["min_contribution"]:
            out.append(
                Finding(
                    f"pointless:{kind}",
                    "choices",
                    f"{label} is used but never pays off",
                    _sev(ch["min_contribution"] - best_contrib, ch["min_contribution"]) * 0.7,
                    [f"On a causal path to a crew outcome in at most {best_contrib:.0%} of uses."],
                    {"contribution": best_contrib},
                    list(used),
                )
            )
    for (mp, _guard), group in _by_map(cells).items():
        styled = [c for c in group if c.family == "greedy" and c.n >= th["min_games"]]
        if len(styled) < 3:
            continue
        styled.sort(key=lambda c: -c.win_rate)
        margin = styled[0].win_rate - styled[1].win_rate
        if margin >= ch["style_margin"]:
            out.append(
                Finding(
                    f"style:{mp}:{styled[0].crew}",
                    "choices",
                    f"One play style dominates on {mp}: `{styled[0].crew}`",
                    _sev(margin - ch["style_margin"] + 0.05, 0.2),
                    [", ".join(f"`{c.crew}` {c.win_rate:.0%}" for c in styled)],
                    {"margin": margin},
                    [c.name for c in styled],
                )
            )
    return out


def check_pacing(cells: list[Cell], th: dict) -> list[Finding]:
    out = []
    p = th["pacing"]
    for c in cells:
        if c.n < th["min_games"] or c.family in ("random", "hunter"):
            continue
        dead = mean(float(g.get("dead_share") or 0) for g in c.games)
        if dead > p["max_dead_share"]:
            out.append(
                Finding(
                    f"dead-time:{c.name}",
                    "pacing",
                    f"Dead time for `{c.crew}` on {c.map}",
                    _sev(dead - p["max_dead_share"], 0.3),
                    [f"{dead:.0%} of turns have no harm, no sighting, no station change and no objective."],
                    {"dead_share": dead},
                    [c.name],
                    _worst(c, lambda g: _i(g.get("longest_dead_run"))),
                )
            )
        timeouts = mean(1.0 if "out of time" in (g.get("reason") or "") else 0.0 for g in c.games)
        if timeouts > p["max_timeouts"] and c.family != "advance":
            out.append(
                Finding(
                    f"timeouts:{c.name}",
                    "pacing",
                    f"Missions run out the clock for `{c.crew}` on {c.map}",
                    _sev(timeouts - p["max_timeouts"], 0.2),
                    [f"{timeouts:.0%} of games lost on the turn limit."],
                    {"timeouts": timeouts},
                    [c.name],
                    _worst(c, lambda g: ("out of time" in (g.get("reason") or ""), _i(g["turns"]))),
                )
            )
        if c.family == "advance" or not c.features:
            continue
        stats = pacing_stats(c, p)
        if not stats:
            continue
        after = mean(s["after_decided"] for s in stats.values())
        swings = mean(s["swings"] for s in stats.values())
        if after > p["max_after_decided"]:
            out.append(
                Finding(
                    f"dragging:{c.name}",
                    "pacing",
                    f"Endings drag for `{c.crew}` on {c.map}",
                    _sev(after - p["max_after_decided"], 4),
                    [f"On average {after:.1f} turns are played after the estimated result passes {p['decided_level']:.0%}."],
                    {"after_decided": after},
                    [c.name],
                    [c.replay(s) for s, _ in sorted(stats.items(), key=lambda kv: -kv[1]["after_decided"])[:3]],
                )
            )
        if swings < p["min_swings"]:
            out.append(
                Finding(
                    f"flat:{c.name}",
                    "pacing",
                    f"Few swings in tension for `{c.crew}` on {c.map}",
                    _sev(p["min_swings"] - swings, 1.0),
                    [f"{swings:.2f} swings of {p['swing_size']:.0%} or more in estimated win chance per game."],
                    {"swings": swings},
                    [c.name],
                )
            )
    return out


def check_harm(cells: list[Cell], th: dict) -> list[Finding]:
    out = []
    h = th["harm"]
    for c in cells:
        if c.n < th["min_games"] or c.family in ("random",):
            continue
        harm = sum(_i(g.get("crew_harm")) for g in c.games)
        if harm < 20:
            continue
        blind = sum(_i(g.get("harm_blindsided")) for g in c.games) / harm
        own = sum(_i(g.get("harm_self")) for g in c.games) / harm
        if blind > h["max_blindsided"]:
            out.append(
                Finding(
                    f"blindsided:{c.name}",
                    "harm",
                    f"Harm without warning for `{c.crew}` on {c.map}",
                    _sev(blind - h["max_blindsided"], 0.3),
                    [
                        f"{blind:.0%} of {harm} crew wounds and deaths came from guards the crew had not seen, tagged, "
                        f"heard or last seen within {h['foresee_radius']} squares when planning."
                    ],
                    {"blindsided": blind},
                    [c.name],
                    _worst(c, lambda g: _i(g.get("harm_blindsided"))),
                )
            )
        if own > h["max_self"] and c.family != "hunter":
            out.append(
                Finding(
                    f"self-harm:{c.name}",
                    "harm",
                    f"Crew hurt themselves often (`{c.crew}` on {c.map})",
                    _sev(own - h["max_self"], 0.3),
                    [f"{own:.0%} of {harm} crew wounds and deaths trace back only to crew actions (friendly fire, own vents)."],
                    {"self": own},
                    [c.name],
                    _worst(c, lambda g: _i(g.get("harm_self"))),
                )
            )
    return out


def check_setbacks(cells: list[Cell], th: dict) -> list[Finding]:
    out = []
    s = th["setbacks"]
    for c in cells:
        if c.n < th["min_games"] or c.family in ("random", "advance", "hunter"):
            continue
        hit = [g for g in c.games if _i(g.get("early_setback"))]
        if len(hit) < s["min_setbacks"] or c.win_rate <= 0:
            continue
        wr = mean(int(g["crew_win"]) for g in hit)
        rel = wr / c.win_rate
        if rel < s["min_relative_win"]:
            out.append(
                Finding(
                    f"hopeless:{c.name}",
                    "setbacks",
                    f"Early setbacks are hopeless for `{c.crew}` on {c.map}",
                    _sev(s["min_relative_win"] - rel, 0.3),
                    [
                        f"After a death or two wounds by turn {s['setback_turn']} ({len(hit)} games), the crew win "
                        f"{wr:.0%} against {c.win_rate:.0%} overall."
                    ],
                    {"relative_win": rel, "setback_games": len(hit)},
                    [c.name],
                    [c.replay(g["seed"]) for g in hit[:3]],
                )
            )
    return out


def check_confusion(cells: list[Cell], th: dict) -> list[Finding]:
    out = []
    lim = th["confusion"]["max_per_game"]
    for c in cells:
        if c.n < th["min_games"] or c.family in ("random",):
            continue
        per = mean(_i(g.get("confusion_total")) for g in c.games)
        if per > lim:
            parts = {k: mean(_i(g.get(k)) for g in c.games) for k in c.games[0] if k.startswith("confusion_") and k != "confusion_total"}
            top = ", ".join(f"{k.removeprefix('confusion_').replace('_', ' ')} {v:.1f}" for k, v in sorted(parts.items(), key=lambda kv: -kv[1]) if v)
            out.append(
                Finding(
                    f"confusing:{c.name}",
                    "confusion",
                    f"Surprising no-op outcomes for `{c.crew}` on {c.map}",
                    _sev(per - lim, 4),
                    [f"{per:.1f} a game: {top}."],
                    {"per_game": per, **parts},
                    [c.name],
                    _worst(c, lambda g: _i(g.get("confusion_total"))),
                )
            )
    return out


CHECKS = (check_difficulty, check_planning, check_tricks, check_choices, check_pacing, check_harm, check_setbacks, check_confusion)


def run_checks(cells: list[Cell], th: dict | None = None) -> list[Finding]:
    th = th or load_thresholds()
    tuning = [c for c in cells if not c.heldout]
    findings: list[Finding] = []
    for check in CHECKS:
        findings.extend(check(tuning, th))
    # Merge per-cell findings of the same kind into one problem with breadth.
    n_cells = max(1, len(tuning))
    groups: dict[str, list[Finding]] = defaultdict(list)
    for f in findings:
        groups[f.id.split(":")[0] + ":" + (f.id.split(":")[1] if f.check in ("tricks", "choices") else "")].append(f)
    for fs in groups.values():
        breadth = len({c for f in fs for c in f.cells}) / n_cells
        for f in fs:
            f.rank = round(f.severity * (0.5 + 0.5 * min(1.0, breadth)), 3)
    findings.sort(key=lambda f: (-f.rank, f.id))
    return findings


def findings_json(findings: list[Finding]) -> list[dict]:
    return [asdict(f) for f in findings]
