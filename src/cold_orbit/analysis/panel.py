"""A playtest round: run a panel of players on several maps, check for problems,
write a short report, and optionally judge the round against a previous one.

Layout of a round directory:
  panel.json          what was run
  cells/<name>/       one ordinary batch run per (player, map)
  findings.json       ranked findings
  round.md            the short report
  verdict.md          only with --compare: this round against the previous one
"""

from __future__ import annotations

import json
import random
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any

from ..config import Config
from .batch import run_batch
from .checks import (
    ROOT,
    Cell,
    Finding,
    findings_json,
    load_cell,
    load_thresholds,
    run_checks,
)
from .choices import CREW_CHOICES
from .traces import pacing_stats


@dataclass
class CellSpec:
    crew: str
    guard: str
    map_path: str
    games: int
    probe: bool
    heldout: bool

    @property
    def name(self) -> str:
        m = Path(self.map_path).stem
        g = "" if self.guard == "ai" else "-" + self.guard.replace(":", "_")
        return f"{m}-{self.crew.replace(':', '_')}{g}"


def load_panel(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def cell_specs(panel: dict, heldout: bool = True, quick: float = 1.0) -> list[CellSpec]:
    out = []
    maps = [(m, False) for m in panel["tuning_maps"]] + ([(m, True) for m in panel.get("heldout_maps", [])] if heldout else [])
    for p in panel["players"]:
        allowed = p.get("maps")
        for m, held in maps:
            if allowed and m not in allowed and not held:
                continue
            if allowed and held and p["crew"].startswith("beam"):
                continue
            out.append(CellSpec(p["crew"], p.get("guard", "ai"), m, max(4, int(p["games"] * quick)), bool(p.get("probe")), held))
    return out


def run_panel(
    cfg: Config,
    out: Path,
    panel_path: Path,
    jobs: int,
    heldout: bool = True,
    quick: float = 1.0,
    progress: Callable[[str], None] | None = None,
    replays: bool = True,
) -> list[Cell]:
    panel = load_panel(panel_path)
    specs = cell_specs(panel, heldout, quick)
    out.mkdir(parents=True, exist_ok=True)
    (out / "panel.json").write_text(
        json.dumps(
            {"panel": str(panel_path), "config": cfg.name, "config_hash": cfg.hash(), "cells": [s.__dict__ for s in specs]}, indent=2
        ),
        encoding="utf-8",
    )
    cells = []
    t0 = time.perf_counter()
    for i, sp in enumerate(specs):
        cdir = out / "cells" / sp.name
        map_text = (ROOT / sp.map_path).read_text(encoding="utf-8")
        if progress:
            progress(f"[{i + 1}/{len(specs)}] {sp.name} ({sp.games} games, {time.perf_counter() - t0:.0f} s so far)")
        run_batch(
            cfg,
            map_text,
            cdir,
            crew=sp.crew,
            guard=sp.guard,
            games=sp.games,
            seed=panel.get("first_seed", 1000),
            jobs=jobs,
            save_replays=replays,
            measure=False,
            probe_every=panel.get("probe_every", 0) if sp.probe else 0,
            map_path=sp.map_path,
        )
        cells.append(load_cell(cdir, sp.name, sp.heldout))
    return cells


def load_round(out: Path) -> list[Cell]:
    spec = json.loads((out / "panel.json").read_text(encoding="utf-8"))
    cells = []
    for c in spec["cells"]:
        sp = CellSpec(**c)
        cdir = out / "cells" / sp.name
        if (cdir / "meta.json").exists():
            cells.append(load_cell(cdir, sp.name, sp.heldout))
    return cells


# ----- per-cell headline numbers, for comparisons -------------------------------------


def cell_numbers(c: Cell, th: dict) -> dict[str, float]:
    g = c.games
    harm = sum(int(x.get("crew_harm") or 0) for x in g)
    nums = {
        "win_rate": c.win_rate,
        "turns": mean(int(x["turns"]) for x in g),
        "dead_share": mean(float(x.get("dead_share") or 0) for x in g),
        "blindsided": sum(int(x.get("harm_blindsided") or 0) for x in g) / harm if harm else 0.0,
        "self_harm": sum(int(x.get("harm_self") or 0) for x in g) / harm if harm else 0.0,
        "timeouts": mean(1.0 if "out of time" in (x.get("reason") or "") else 0.0 for x in g),
        "confusion": mean(int(x.get("confusion_total") or 0) for x in g),
        "crew_dead": mean(int(x["crew_dead"]) for x in g),
    }
    if g and "oscillations" in g[0]:
        nums["oscillations"] = mean(int(x.get("oscillations") or 0) for x in g)
    if c.features:
        st = pacing_stats(c, th["pacing"])
        if st:
            nums["swings"] = mean(s["swings"] for s in st.values())
            nums["after_decided"] = mean(s["after_decided"] for s in st.values())
    return nums


def paired_win_delta(a: Cell, b: Cell, iters: int = 2000) -> tuple[float, float, float]:
    """Difference in win rate (b − a) over shared seeds, with a 95% bootstrap interval."""
    wa = {x["seed"]: int(x["crew_win"]) for x in a.games}
    wb = {x["seed"]: int(x["crew_win"]) for x in b.games}
    seeds = sorted(set(wa) & set(wb))
    if not seeds:
        return (0.0, 0.0, 0.0)
    d = [wb[s] - wa[s] for s in seeds]
    rng = random.Random(0)
    boots = sorted(mean(rng.choices(d, k=len(d))) for _ in range(iters))
    return (mean(d), boots[int(0.025 * iters)], boots[int(0.975 * iters)])


# ----- reports -------------------------------------------------------------------


def _mapname(c: Cell) -> str:
    return c.map + ("*" if c.heldout else "")


def _ladder_table(cells: list[Cell]) -> list[str]:
    maps = sorted({_mapname(c) for c in cells})
    players = []
    for c in cells:
        key = c.crew + ("" if c.guard == "ai" else f" vs {c.guard}")
        if key not in players:
            players.append(key)
    L = ["| Player | " + " | ".join(maps) + " |", "|---|" + "---|" * len(maps)]
    for p in players:
        row = []
        for m in maps:
            hit = next((c for c in cells if _mapname(c) == m and (c.crew + ("" if c.guard == "ai" else f" vs {c.guard}")) == p), None)
            row.append("" if hit is None else f"{hit.win_rate:.0%} ({hit.n})")
        L.append(f"| `{p}` | " + " | ".join(row) + " |")
    return L


def panel_measures(cells: list[Cell]) -> list[str]:
    """Pooled numbers over the planning players on the tuning maps."""
    pool = [c for c in cells if not c.heldout and c.family in ("novice", "greedy", "lookahead", "beam")]
    games = [g for c in pool for g in c.games]
    if not games:
        return []

    def tot(k: str) -> int:
        return sum(int(float(g.get(k) or 0)) for g in games)

    L = ["## Panel-wide measures", "", f"Pooled over {len(games)} games by planning players on the tuning maps.", ""]
    tried, mattered = tot("timing_tried"), tot("timing_mattered")
    if tried:
        L.append(
            f"* Timing: moving an action to another free beat changed the result for {mattered / tried:.0%} of {tried} probed actions."
        )
    harm = tot("crew_harm")
    if harm:
        L.append(
            f"* Crew harm ({harm} wounds and deaths): foreseen {tot('harm_foreseen') / harm:.0%}, blindsided "
            f"{tot('harm_blindsided') / harm:.0%}, self-inflicted {tot('harm_self') / harm:.0%}, other {tot('harm_other') / harm:.0%}."
        )
    hit = [g for g in games if int(g.get("early_setback") or 0)]
    if hit:
        wr_hit = mean(int(g["crew_win"]) for g in hit)
        wr_all = mean(int(g["crew_win"]) for g in games)
        L.append(
            f"* Early setbacks in {len(hit)} games ({len(hit) / len(games):.0%}); win rate after one {wr_hit:.0%} against {wr_all:.0%} overall."
        )
    shots, door = tot("shots"), tot("door_shots")
    if shots:
        hits, door_hits = tot("shot_hits"), tot("door_hits")
        rest = shots - door
        rest_rate = f"{(hits - door_hits) / rest:.0%}" if rest else "n/a"
        door_rate = f"{door_hits / door:.0%}" if door else "n/a"
        heavy = tot("heavy_shots")
        heavy_rate = f", hit rate {tot('heavy_hits') / heavy:.0%}" if heavy else ""
        L.append(
            f"* Doorways (Y4): {door / shots:.0%} of {shots} shots at a unit were taken from or at a unit in a doorway "
            f"(from {tot('door_from') / shots:.0%}, at {tot('door_at') / shots:.0%}); hit rate {door_rate} there against "
            f"{rest_rate} elsewhere. Door-frame heavy cover applied to {heavy / shots:.0%}{heavy_rate}."
        )
    aimed = tot("aimed_shots")
    if aimed:
        ow = tot("ow_fired")
        ow_rate = f", hit rate {tot('ow_hits') / ow:.0%}" if ow else ""
        L.append(
            f"* Dodges (S2): {tot('dodges') / aimed:.0%} of {aimed} shots and banked shots were aimed at a square an enemy "
            f"walked off that beat (crew shooters {tot('dodges_crew')}, guard shooters {tot('dodges_guard')}). "
            f"Overwatch fired {ow} times{ow_rate}."
        )
    conf = {
        k.removeprefix("confusion_").replace("_", " "): tot(k) / len(games)
        for k in games[0]
        if k.startswith("confusion_") and k != "confusion_total"
    }
    L.append(
        "* Confusing no-op outcomes a game: " + ", ".join(f"{k} {v:.2f}" for k, v in sorted(conf.items(), key=lambda kv: -kv[1])) + "."
    )
    uses: dict[str, float] = {}
    contrib: dict[str, float] = {}
    for c in pool:
        for u in c.usage:
            if u["actor_side"] == "crew":
                uses[u["kind"]] = uses.get(u["kind"], 0) + int(u["uses"])
                contrib[u["kind"]] = contrib.get(u["kind"], 0) + int(u["contributed_crew"])
    uses["crew_treated"] = tot("crew_treated")
    L.append("")
    L.append("| Crew choice | Uses a game | Share of uses that helped a crew outcome |")
    L.append("|---|---|---|")
    for k, label in CREW_CHOICES.items():
        n_uses = uses.get(k, 0)
        share = f"{contrib.get(k, 0) / n_uses:.0%}" if n_uses and k in contrib else ""
        L.append(f"| {label} | {n_uses / len(games):.2f} | {share} |")
    L.append("")
    return L


def write_round(out: Path, cells: list[Cell], findings: list[Finding], title: str = "") -> Path:
    th = load_thresholds()
    L = [f"# Playtest round: {title or out.name}", ""]
    L.append("Crew win rate by player and map (games in brackets). Held-out maps are marked *.")
    L.append("")
    L += _ladder_table(cells)
    L.append("")
    L.append("## Problems found, worst first")
    L.append("")
    if not findings:
        L.append("No check crossed its threshold.")
    seen_checks: dict[str, int] = {}
    for f in findings[:12]:
        seen_checks[f.check] = seen_checks.get(f.check, 0) + 1
        L.append(f"### {f.title} (rank {f.rank:.2f}, severity {f.severity:.2f})")
        L.append("")
        for e in f.evidence:
            L.append(f"* {e}")
        if f.replays:
            L.append(
                "* Replays to watch: "
                + ", ".join(
                    f"`{Path(r).relative_to(ROOT) if Path(r).is_absolute() and str(r).startswith(str(ROOT)) else r}`" for r in f.replays[:3]
                )
            )
        L.append("")
    if len(findings) > 12:
        L.append(f"{len(findings) - 12} smaller findings are in `findings.json`.")
        L.append("")
    L += panel_measures(cells)
    L.append("## Headline numbers per cell")
    L.append("")
    keys = ["win_rate", "turns", "crew_dead", "dead_share", "swings", "after_decided", "blindsided", "self_harm", "timeouts", "confusion"]
    L.append("| Cell | " + " | ".join(keys) + " |")
    L.append("|---|" + "---|" * len(keys))
    for c in cells:
        n = cell_numbers(c, th)
        L.append(f"| {c.name}{'*' if c.heldout else ''} | " + " | ".join("" if k not in n else f"{n[k]:.2f}" for k in keys) + " |")
    L.append("")
    path = out / "round.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    (out / "findings.json").write_text(json.dumps(findings_json(findings), indent=2), encoding="utf-8")
    write_next(out, findings)
    return path


def _target_rank(findings: dict[str, dict], target: str) -> float:
    """Total rank of findings whose id is the target or starts with `target:`."""
    return float(sum(f["rank"] for k, f in findings.items() if k == target or k.startswith(target + ":")))


def decide(
    prev_cells: list[Cell],
    cur_cells: list[Cell],
    pf: dict[str, dict],
    cf: dict[str, dict],
    target: str | None,
    th: dict,
) -> tuple[str, list[tuple[bool, str]]]:
    """KEEP, REVERT or INCONCLUSIVE for one change, from the gates in `[verdict]`.

    Regressions (new findings, win-rate losses, a worse held-out map, worse headline
    measures) give REVERT. With no regression, the change is kept only if the target
    finding moved; otherwise there is not enough evidence either way."""
    v = th["verdict"]
    hard: list[tuple[bool, str]] = []
    prev_by = {c.name: c for c in prev_cells}
    aims_to_lower_wins = target is not None and target.split(":")[0] == "too-easy"

    new = [(k, f["rank"]) for k, f in cf.items() if k not in pf and f["rank"] > v["max_new_rank"]]
    hard.append(
        (
            not new,
            "no new finding above rank " + f"{v['max_new_rank']:.2f}" + (": " + ", ".join(f"`{k}` {r:.2f}" for k, r in new) if new else ""),
        )
    )

    # `advance` only walks to the goal: it is the floor a skill gap is measured from,
    # so its losses are reported but never block KEEP.
    drops: list[Any] = []
    floor_drops: list[Any] = []
    for c in cur_cells:
        p = prev_by.get(c.name)
        if p is None or c.heldout:
            continue
        d, _lo, hi = paired_win_delta(p, c)
        if d <= -v["max_win_drop"] and hi < 0:
            (floor_drops if c.family == "advance" else drops).append(f"{c.name} {d:+.0%}")
    if aims_to_lower_wins:
        hard.append((True, "tuning-cell win-rate losses are the aim of a `too-easy` target (not gated)"))
    else:
        hard.append(
            (
                not drops,
                f"no tuning cell loses {v['max_win_drop']:.0%} or more with its interval below zero"
                + (": " + ", ".join(drops) if drops else ""),
            )
        )
    if floor_drops:
        hard.append((True, "walking-floor (`advance`) losses are not gated: " + ", ".join(floor_drops)))

    held_prev = [prev_by[c.name].win_rate for c in cur_cells if c.heldout and c.name in prev_by]
    held_cur = [c.win_rate for c in cur_cells if c.heldout and c.name in prev_by]
    if held_prev:
        change = mean(held_cur) - mean(held_prev)
        hard.append(
            (
                change > -v["max_heldout_drop"],
                f"held-out map win rate {mean(held_prev):.0%} → {mean(held_cur):.0%} (limit −{v['max_heldout_drop']:.0%})",
            )
        )
    else:
        hard.append((True, "held-out map not run (not gated)"))

    pn = [cell_numbers(c, th) for c in prev_cells if not c.heldout]
    cn = [cell_numbers(c, th) for c in cur_cells if not c.heldout]
    for k, rel in (("dead_share", False), ("blindsided", False), ("self_harm", False), ("timeouts", False), ("confusion", True)):
        a = [x[k] for x in pn if k in x]
        b = [x[k] for x in cn if k in x]
        if not a or not b:
            continue
        ma, mb = mean(a), mean(b)
        limit = ma * (1 + 2 * v["measure_tolerance"]) + 1e-9 if rel else ma + v["measure_tolerance"]
        hard.append((mb <= limit, f"{k} {ma:.3f} → {mb:.3f} (limit {limit:.3f})"))

    regressed = any(not ok for ok, _ in hard)
    gates = list(hard)
    if target:
        before, after = _target_rank(pf, target), _target_rank(cf, target)
        improved = before > 0 and before - after >= v["min_target_drop"]
        gates.insert(0, (improved, f"target `{target}` rank {before:.2f} → {after:.2f} (needs a fall of {v['min_target_drop']:.2f})"))
    else:
        before, after = sum(f["rank"] for f in pf.values()), sum(f["rank"] for f in cf.values())
        improved = before - after >= v["min_target_drop"]
        gates.insert(
            0, (improved, f"total finding rank {before:.2f} → {after:.2f} (no target given; needs a fall of {v['min_target_drop']:.2f})")
        )
    if regressed:
        return "REVERT", gates
    return ("KEEP" if improved else "INCONCLUSIVE"), gates


# ----- the next thing to fix -----------------------------------------------------------

# Where to look to move each kind of finding. A hint for the one change a round makes,
# not a prescription; rule numbers are in docs/resolution-rules.md.
LEVERS = {
    "difficulty": "`[rules]` numbers in `config/default.toml` (damage, hit chances, guard count and sight) or the map's guards and cover.",
    "planning": "Rules that give timing and coordination a payoff (overwatch, doors, gravity), or map choke points that walking cannot pass.",
    "tricks": "The trick's own numbers in `config/default.toml`, or the map feature it leans on.",
    "choices": "The ability's cost, noise or effect, or a map feature that makes it useful; check the bots offer it before blaming the rule.",
    "pacing": "Turn limits (O7), guard patrol and alert numbers, or where objectives and guards sit on the map.",
    "harm": "Guard sight and noise, telegraphing (`SideView`), or cover near guard routes.",
    "setbacks": "Medical foam, wound effects, or the spawn and first-contact layout.",
    "confusion": "Rules text, refusal messages and the plan screen before any number.",
    "stuck": "Movement and door rules (ice, door frames), or the bot candidates for the units in the replays; check for a bot deadlock first.",
    "ambush": "Guard patrol routes and sight versus the crew's `listen` and `tag` range; a clue the crew can act on.",
    "snowball": "Wound effects (a wounded unit's penalties), medical foam, or comeback tools such as flashbangs.",
    "exploits": "The action's cost or noise, or a competing action that is currently never worth choosing.",
    "roles": "That member's ability set (`config/default.toml`) or the map's need for it; check the bots use it first.",
}


def write_next(out: Path, findings: list[Finding]) -> Path:
    """The single finding to work on next, with what is needed to act on it."""
    L = ["# Next change", ""]
    if not findings:
        L.append("No check crossed its threshold. Nothing to fix this round.")
    else:
        f = findings[0]
        L.append(f"Worst finding: `{f.id}`: {f.title} (rank {f.rank:.2f}, severity {f.severity:.2f}, confidence {f.confidence:.2f}).")
        L.append("")
        for e in f.evidence:
            L.append(f"* {e}")
        if f.replays:
            L.append("* Replays to watch: " + ", ".join(f"`{r}`" for r in f.replays[:3]))
        L.append("")
        L.append(f"Levers: {LEVERS.get(f.check, 'see the check in `analysis/checks.py`')}")
        L.append("")
        same = [g.id for g in findings[1:] if g.check == f.check][:5]
        if same:
            L.append("Other findings of the same kind: " + ", ".join(f"`{g}`" for g in same) + ".")
            L.append("")
        L.append("Rules for the change:")
        L.append("")
        L.append("* One change this round. Update `docs/resolution-rules.md` or `docs/campaign-rules.md` and add a scenario test.")
        L.append(f"* Re-run with `--compare {out} --target {f.id}`; `verdict.md` ends in KEEP, REVERT or INCONCLUSIVE.")
        L.append("* Never read the held-out map (`salvage`) to choose the change.")
        L.append("* Log the result, kept or reverted, in `docs/tuning-log.md`.")
    path = out / "next.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path


def write_verdict(prev: Path, cur: Path, prev_cells: list[Cell], cur_cells: list[Cell], target: str | None = None) -> Path:
    th = load_thresholds()
    pf = {f["id"]: f for f in json.loads((prev / "findings.json").read_text(encoding="utf-8"))}
    cf = {f["id"]: f for f in json.loads((cur / "findings.json").read_text(encoding="utf-8"))}
    L = [f"# Verdict: {cur.name} against {prev.name}", ""]
    if target:
        L.append(f"Target problem: `{target}`")
        L.append("")
    L.append("## Win rate, paired by seed (after − before, 95% interval)")
    L.append("")
    L.append("| Cell | Before | After | Change | Interval |")
    L.append("|---|---|---|---|---|")
    by = {c.name: c for c in prev_cells}
    for c in cur_cells:
        p = by.get(c.name)
        if p is None:
            continue
        d, lo, hi = paired_win_delta(p, c)
        flag = " **" if lo > 0 or hi < 0 else ""
        L.append(f"| {c.name}{'*' if c.heldout else ''} | {p.win_rate:.0%} | {c.win_rate:.0%} | {d:+.0%}{flag} | {lo:+.0%} to {hi:+.0%} |")
    L.append("")
    L.append("`**` marks a change whose interval excludes zero.")
    L.append("")
    L.append("## Other numbers (mean over cells; held-out shown separately)")
    L.append("")
    for held in (False, True):
        pc = [c for c in prev_cells if c.heldout == held]
        cc = [c for c in cur_cells if c.heldout == held]
        if not pc or not cc:
            continue
        pn = [cell_numbers(c, th) for c in pc]
        cn = [cell_numbers(c, th) for c in cc]
        L.append(f"**{'Held-out map' if held else 'Tuning maps'}**")
        L.append("")
        L.append("| Measure | Before | After |")
        L.append("|---|---|---|")
        for k in pn[0]:
            a = [x[k] for x in pn if k in x]
            b = [x[k] for x in cn if k in x]
            if a and b:
                L.append(f"| {k} | {mean(a):.3f} | {mean(b):.3f} |")
        L.append("")
    gone = sorted(set(pf) - set(cf))
    new = sorted(set(cf) - set(pf))
    L.append("## Findings")
    L.append("")
    L.append(f"* Before: {len(pf)} findings, total rank {sum(f['rank'] for f in pf.values()):.2f}")
    L.append(f"* After: {len(cf)} findings, total rank {sum(f['rank'] for f in cf.values()):.2f}")
    if gone:
        L.append("* Gone: " + ", ".join(f"`{g}`" for g in gone))
    if new:
        L.append("* New: " + ", ".join(f"`{g}` ({cf[g]['rank']:.2f})" for g in new))
    worse = [(k, pf[k]["rank"], cf[k]["rank"]) for k in set(pf) & set(cf) if cf[k]["rank"] > pf[k]["rank"] + 0.1]
    better = [(k, pf[k]["rank"], cf[k]["rank"]) for k in set(pf) & set(cf) if cf[k]["rank"] < pf[k]["rank"] - 0.1]
    for label, rows in (("Worse", worse), ("Better", better)):
        if rows:
            L.append(f"* {label}: " + ", ".join(f"`{k}` {a:.2f} → {b:.2f}" for k, a, b in sorted(rows)))
    L.append("")
    decision, gates = decide(prev_cells, cur_cells, pf, cf, target, th)
    L.append(f"## Decision: {decision}")
    L.append("")
    for ok, text in gates:
        L.append(f"* {'pass' if ok else 'FAIL'}: {text}")
    L.append("")
    path = cur / "verdict.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path


def judge(prev: Path, cur: Path, target: str | None = None) -> Path:
    return write_verdict(prev, cur, load_round(prev), load_round(cur), target)


def check_round(out: Path, title: str = "") -> tuple[list[Finding], Path]:
    cells = load_round(out)
    findings = run_checks(cells)
    return findings, write_round(out, cells, findings, title)
