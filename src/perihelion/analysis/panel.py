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
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from ..config import Config
from .batch import run_batch
from .checks import (
    ROOT,
    Cell,
    Finding,
    findings_json,
    load_cell,
    load_thresholds,
    pacing_stats,
    run_checks,
)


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
            out.append(
                CellSpec(p["crew"], p.get("guard", "ai"), m, max(4, int(p["games"] * quick)), bool(p.get("probe")), held)
            )
    return out


def run_panel(
    cfg: Config,
    out: Path,
    panel_path: Path,
    jobs: int,
    heldout: bool = True,
    quick: float = 1.0,
    progress=None,
    replays: bool = True,
) -> list[Cell]:
    panel = load_panel(panel_path)
    specs = cell_specs(panel, heldout, quick)
    out.mkdir(parents=True, exist_ok=True)
    (out / "panel.json").write_text(
        json.dumps({"panel": str(panel_path), "config": cfg.name, "config_hash": cfg.hash(), "cells": [s.__dict__ for s in specs]}, indent=2),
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
            c = next((c for c in cells if _mapname(c) == m and (c.crew + ("" if c.guard == "ai" else f" vs {c.guard}")) == p), None)
            row.append("" if c is None else f"{c.win_rate:.0%} ({c.n})")
        L.append(f"| `{p}` | " + " | ".join(row) + " |")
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
            L.append("* Replays to watch: " + ", ".join(f"`{Path(r).relative_to(ROOT) if Path(r).is_absolute() and str(r).startswith(str(ROOT)) else r}`" for r in f.replays[:3]))
        L.append("")
    if len(findings) > 12:
        L.append(f"{len(findings) - 12} smaller findings are in `findings.json`.")
        L.append("")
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
    path = cur / "verdict.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path


def judge(prev: Path, cur: Path, target: str | None = None) -> Path:
    return write_verdict(prev, cur, load_round(prev), load_round(cur), target)


def check_round(out: Path, title: str = "") -> tuple[list[Finding], Path]:
    cells = load_round(out)
    findings = run_checks(cells)
    return findings, write_round(out, cells, findings, title)
