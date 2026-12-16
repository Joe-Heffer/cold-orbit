"""Aggregate batch results into summary.json and a Markdown report, and compare runs."""

from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path
from statistics import mean, median
from typing import Any

from ..config import Config

DOMINANT_SHARE = 0.75  # share of wins using a trick
DOMINANT_WIN_RATE = 0.8  # win rate when the trick is used


def _f(v: Any) -> float | None:
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def entropy(counts: Counter) -> float:
    n = sum(counts.values())
    if n == 0:
        return 0.0
    return -sum((c / n) * math.log2(c / n) for c in counts.values() if c)


def summarise(games: list[dict], usage: list[dict], chains: list[dict], turns: list[dict], cfg: Config | None = None) -> dict[str, Any]:
    n = len(games)
    wins = [g for g in games if int(g["crew_win"]) == 1]
    k = len(wins)
    lo, hi = wilson(k, n)
    turns_all = [int(g["turns"]) for g in games]
    s: dict[str, Any] = {
        "games": n,
        "crew_win_rate": round(k / n, 4) if n else 0,
        "crew_win_ci95": [round(lo, 4), round(hi, 4)],
        "turns_mean": round(mean(turns_all), 2) if turns_all else 0,
        "turns_median": median(turns_all) if turns_all else 0,
        "turns_mean_wins": round(mean(int(g["turns"]) for g in wins), 2) if wins else None,
        "objective_rate": round(sum(int(g["objective_done"]) for g in games) / n, 4) if n else 0,
        "crew_dead_mean": round(mean(int(g["crew_dead"]) for g in games), 3) if n else 0,
        "guards_dead_mean": round(mean(int(g["guards_dead"]) for g in games), 3) if n else 0,
        "room_entries": (re := sum(int(g.get("room_entries") or 0) for g in games)),
        "room_entries_flashed": (ref := sum(int(g.get("room_entries_flashed") or 0) for g in games)),
        "room_entry_flash_rate": round(ref / re, 4) if re else 0.0,
        "outcome_reasons": dict(Counter(f"{g['outcome']}: {g['reason']}" for g in games)),
        "near_misses": {
            "losses_after_objective": sum(1 for g in games if not int(g["crew_win"]) and int(g["objective_done"])),
            "wins_with_losses": sum(1 for g in wins if int(g["crew_dead"]) > 0),
        },
        # O3 to O5: side jobs per game, and how many got out with whoever did them.
        "side_jobs": {
            k: round(mean(int(g.get(k) or 0) for g in games), 3) if n else 0
            for k in ("caches_taken", "caches_out", "caches_noticed", "transmitter", "transmitter_out")
        },
    }

    # ----- usage and dominance ---------------------------------------------------
    by_kind: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {"uses": 0, "contributed": 0, "contributed_crew": 0, "games": set()}
    )
    for u in usage:
        d = by_kind[(u["kind"], u["actor_side"])]
        d["uses"] += int(u["uses"])
        d["contributed"] += int(u["contributed"])
        d["contributed_crew"] += int(u["contributed_crew"])
        d["games"].add(u["seed"])
    s["usage"] = sorted(
        (
            {
                "kind": kd,
                "actor_side": side,
                "uses": int(d["uses"]),
                "uses_per_game": round(d["uses"] / n, 3) if n else 0,
                "games_used": len(d["games"]),
                "contribution_rate": round(d["contributed"] / d["uses"], 3) if d["uses"] else 0,
                "crew_contribution_rate": round(d["contributed_crew"] / d["uses"], 3) if d["uses"] else 0,
            }
            for (kd, side), d in by_kind.items()
        ),
        key=lambda r: (-r["uses"], r["kind"]),
    )
    approaches = [set(filter(None, str(g.get("approach", "")).split("|"))) for g in games]
    kinds = sorted(set().union(*approaches)) if approaches else []
    dom: list[dict[str, Any]] = []
    for kd in kinds:
        used = [i for i, a in enumerate(approaches) if kd in a]
        not_used = [i for i in range(n) if i not in set(used)]
        w_used = sum(int(games[i]["crew_win"]) for i in used)
        w_not = sum(int(games[i]["crew_win"]) for i in not_used)
        share = w_used / k if k else 0
        wr_used = w_used / len(used) if used else 0
        wr_not = w_not / len(not_used) if not_used else None
        dom.append(
            {
                "kind": kd,
                "games_helped_crew": len(used),
                "share_of_wins": round(share, 3),
                "win_rate_when_used": round(wr_used, 3),
                "win_rate_without": None if wr_not is None else round(wr_not, 3),
                "dominant": share >= DOMINANT_SHARE and wr_used >= DOMINANT_WIN_RATE and len(used) >= 5,
            }
        )
    dom.sort(key=lambda r: (-r["share_of_wins"], r["kind"]))
    s["tricks"] = dom
    s["dominant_tricks"] = [d["kind"] for d in dom if d["dominant"]]

    # ----- chains -------------------------------------------------------------
    sig = Counter(c["signature"] for c in chains)
    sig_crew = Counter(c["signature"] for c in chains if c["favours"] == "crew")
    designed = {c["signature"]: int(c["designed"]) for c in chains}
    s["chains"] = {
        "total": len(chains),
        "per_game": round(len(chains) / n, 3) if n else 0,
        "games_with_chain": len({c["seed"] for c in chains}),
        "distinct": len(sig),
        "distinct_crew": len(sig_crew),
        "distinct_unplanned": sum(1 for x in sig if not designed[x]),
        "top": [{"signature": x, "count": c, "designed": bool(designed[x])} for x, c in sig.most_common(15)],
        "unplanned": [{"signature": x, "count": c, "favours_crew": sig_crew.get(x, 0)} for x, c in sig.most_common() if not designed[x]][
            :20
        ],
    }

    # ----- diversity among wins ------------------------------------------------
    win_approaches = Counter(str(g.get("approach", "")) or "(no environment or ability)" for g in wins)
    mix: Counter[str] = Counter()
    for g in wins:
        for part in filter(None, str(g.get("action_mix", "")).split("|")):
            a, c = part.split(":")
            mix[a] += int(c)
    h = entropy(win_approaches)
    s["diversity"] = {
        "winning_games": k,
        "distinct_approaches": len(win_approaches),
        "approach_entropy_bits": round(h, 3),
        "approach_entropy_normalised": round(h / math.log2(len(win_approaches)), 3) if len(win_approaches) > 1 else 0.0,
        "top_approaches": [{"approach": a, "wins": c} for a, c in win_approaches.most_common(8)],
        "action_mix_wins": dict(mix.most_common()),
        "action_mix_entropy_bits": round(entropy(mix), 3),
    }

    # ----- branching, predictability, explanation ---------------------------------
    b = [x for x in (_f(t.get("branching_log10")) for t in turns) if x is not None]
    s["branching_log10"] = {
        "mean": round(mean(b), 2) if b else None,
        "median": round(median(b), 2) if b else None,
        "max": round(max(b), 2) if b else None,
    }
    p = [x for x in (_f(g.get("pred_p_true_mean")) for g in games) if x is not None]
    base = [x for x in (_f(g.get("pred_baseline_mean")) for g in games) if x is not None]
    top5 = [x for x in (_f(g.get("pred_top5_rate")) for g in games) if x is not None]
    s["predictability"] = {
        "p_true_mean": round(mean(p), 5) if p else None,
        "uniform_baseline": round(mean(base), 5) if base else None,
        "lift": round(mean(p) / mean(base), 2) if p and base and mean(base) > 0 else None,
        "top5_rate": round(mean(top5), 3) if top5 else None,
    }
    sec = [x for x in (_f(g.get("crew_plan_seconds_mean")) for g in games) if x is not None]
    s["crew_plan_seconds_mean"] = round(mean(sec), 3) if sec else None
    s["outcomes_via_chain"] = {
        "crew_favoured": sum(1 for c in chains if c["favours"] == "crew"),
        "guard_favoured": sum(1 for c in chains if c["favours"] == "guard"),
    }
    s["invalid_plan_turns"] = sum(int(g.get("invalid_plans", 0)) for g in games)
    return s


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def write_report(out: Path, meta: dict, s: dict) -> Path:
    L: list[str] = []
    L.append(f"# Batch report: {out.name}")
    L.append("")
    L.append(
        f"{s['games']} games of **{meta.get('map')}** with config `{meta.get('config_name')}` "
        f"(hash `{meta.get('config_hash')}`), crew policy `{meta.get('crew_policy')}` against guard policy "
        f"`{meta.get('guard_policy')}`, seeds {meta.get('first_seed')} to {meta.get('first_seed', 0) + s['games'] - 1}. "
        f"Run took {meta.get('seconds')} s on {meta.get('jobs')} worker(s)."
    )
    L.append("")
    L.append("## Overview")
    L.append("")
    lo, hi = s["crew_win_ci95"]
    L.append("| Metric | Value |")
    L.append("|---|---|")
    L.append(f"| Crew win rate | {_pct(s['crew_win_rate'])} (95% CI {_pct(lo)} to {_pct(hi)}) |")
    L.append(f"| Mission length (turns) | mean {s['turns_mean']}, median {s['turns_median']}, wins {s['turns_mean_wins']} |")
    L.append(f"| Objective reached | {_pct(s['objective_rate'])} |")
    L.append(f"| Crew killed per game | {s['crew_dead_mean']} |")
    L.append(f"| Guards killed per game | {s['guards_dead_mean']} |")
    L.append(
        f"| Near misses | {s['near_misses']['losses_after_objective']} losses after the objective, {s['near_misses']['wins_with_losses']} wins with casualties |"
    )
    sj = s.get("side_jobs") or {}
    if any(sj.values()):
        L.append(
            f"| Side jobs per game | caches {sj['caches_taken']} taken, {sj['caches_out']} out, "
            f"{sj.get('caches_noticed', 0)} noticed; "
            f"transmitter {sj['transmitter']} planted, {sj['transmitter_out']} out |"
        )
    if s.get("invalid_plan_turns"):
        L.append(f"| Turns with invalid bot plans | {s['invalid_plan_turns']} |")
    L.append("")
    L.append("Outcomes: " + "; ".join(f"{k} × {v}" for k, v in sorted(s["outcome_reasons"].items())))
    L.append("")

    L.append("## No single trick wins every time")
    L.append("")
    if s["dominant_tricks"]:
        L.append(
            f"**Warning: dominant trick(s): {', '.join(s['dominant_tricks'])}.** Each appears in at least "
            f"{int(DOMINANT_SHARE * 100)}% of wins with a win rate of at least {int(DOMINANT_WIN_RATE * 100)}% when used."
        )
    else:
        L.append(
            "No trick meets the dominance threshold "
            f"(in at least {int(DOMINANT_SHARE * 100)}% of wins and winning at least {int(DOMINANT_WIN_RATE * 100)}% of the games it is used in)."
        )
    L.append("")
    L.append(
        "A trick counts as used in a game when it lay on a causal path to a wound, kill, ejection or the objective in the crew’s favour."
    )
    L.append("")
    L.append("| Trick | Games it helped | Share of wins | Win rate when used | Win rate without |")
    L.append("|---|---|---|---|---|")
    for d in s["tricks"][:20]:
        L.append(
            f"| {d['kind']}{' ⚠' if d['dominant'] else ''} | {d['games_helped_crew']} | {_pct(d['share_of_wins'])} | {_pct(d['win_rate_when_used'])} | {_pct(d['win_rate_without'])} |"
        )
    L.append("")
    L.append("### Environment and ability use")
    L.append("")
    L.append("| Kind | Actor | Uses | Per game | Games | Contributed to an outcome | Helped the crew |")
    L.append("|---|---|---|---|---|---|---|")
    for u in s["usage"][:30]:
        L.append(
            f"| {u['kind']} | {u['actor_side']} | {u['uses']} | {u['uses_per_game']} | {u['games_used']} | {_pct(u['contribution_rate'])} | {_pct(u['crew_contribution_rate'])} |"
        )
    L.append("")

    c = s["chains"]
    L.append("## Players invent combinations we did not plan")
    L.append("")
    L.append(
        f"{c['total']} combination chains ({c['per_game']} a game, in {c['games_with_chain']} games); "
        f"{c['distinct']} distinct signatures, {c['distinct_crew']} favouring the crew, "
        f"**{c['distinct_unplanned']} not in the designed list**."
    )
    L.append("")
    L.append("| Chain | Count | Designed |")
    L.append("|---|---|---|")
    for t in c["top"]:
        L.append(f"| {t['signature']} | {t['count']} | {'yes' if t['designed'] else 'no'} |")
    L.append("")
    if c["unplanned"]:
        L.append("Candidate unplanned combinations (check the replays, then add real ones to `designed_combos`):")
        L.append("")
        for t in c["unplanned"][:10]:
            L.append(f"* {t['signature']} ({t['count']}, {t['favours_crew']} in the crew’s favour)")
        L.append("")

    d = s["diversity"]
    L.append("## A success feels earned: diversity of winning plans")
    L.append("")
    L.append(
        f"{d['winning_games']} wins used {d['distinct_approaches']} distinct approaches "
        f"(entropy {d['approach_entropy_bits']} bits, normalised {d['approach_entropy_normalised']}). "
        "An approach is the set of environment changes and abilities that helped the crew in a game."
    )
    L.append("")
    for a in d["top_approaches"]:
        L.append(f"* {a['approach'] or '(plain shooting and moving)'}: {a['wins']} wins")
    L.append("")
    L.append(
        f"Action mix in winning games (entropy {d['action_mix_entropy_bits']} bits): "
        + ", ".join(f"{k} {v}" for k, v in d["action_mix_wins"].items())
    )
    L.append("")
    o = s["outcomes_via_chain"]
    L.append(
        f"Outcomes reached through a combination chain: {o['crew_favoured']} in the crew’s favour, {o['guard_favoured']} in the guards’."
    )
    L.append("")

    L.append("## Planning a turn takes under two minutes")
    L.append("")
    bf = s["branching_log10"]
    L.append(
        f"Branching factor per crew turn (log10 of legal plans, moves counted by destination): mean {bf['mean']}, median {bf['median']}, max {bf['max']}."
    )
    if s.get("crew_plan_seconds_mean") is not None:
        L.append(f"Mean crew planning time per turn: {s['crew_plan_seconds_mean']} s (bot time unless these are human replays).")
    L.append("")

    p = s["predictability"]
    L.append("## A failure can be explained: how readable are the clues?")
    L.append("")
    L.append(
        f"Belief model probability on hidden guards’ true squares: {p['p_true_mean']} against a uniform guess of "
        f"{p['uniform_baseline']} (lift {p['lift']}×). True square in the top five: {_pct(p['top5_rate'])}."
    )
    L.append("High lift means clues (noise markers, last known positions) point at guards; lift near 1 means hidden guards are unreadable.")
    L.append("")
    L.append("## Players want another go")
    L.append("")
    L.append("Bots cannot answer this; use `docs/playtest-template.md`. Proxies above: mission length, near misses and win rate.")
    L.append("")
    path = out / "report.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path


def load_run(run: str | Path) -> tuple[dict, dict]:
    run = Path(run)
    meta = json.loads((run / "meta.json").read_text(encoding="utf-8"))
    summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    return meta, summary


def read_csv(path: Path) -> list[dict]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def rebuild(run: str | Path) -> Path:
    """Recompute summary.json and report.md from a run directory's CSVs."""
    run = Path(run)
    meta = json.loads((run / "meta.json").read_text(encoding="utf-8"))
    s = summarise(read_csv(run / "games.csv"), read_csv(run / "usage.csv"), read_csv(run / "chains.csv"), read_csv(run / "turns.csv"))
    (run / "summary.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    return write_report(run, meta, s)


KEYS = [
    ("crew_win_rate", "Crew win rate"),
    ("turns_mean", "Mean turns"),
    ("objective_rate", "Objective reached"),
    ("crew_dead_mean", "Crew killed per game"),
    ("guards_dead_mean", "Guards killed per game"),
    ("room_entry_flash_rate", "Room entries flashed"),
    (("chains", "per_game"), "Chains per game"),
    (("chains", "distinct"), "Distinct chains"),
    (("chains", "distinct_unplanned"), "Distinct unplanned chains"),
    (("diversity", "distinct_approaches"), "Distinct winning approaches"),
    (("diversity", "approach_entropy_bits"), "Approach entropy (bits)"),
    (("branching_log10", "mean"), "Branching (log10)"),
    (("predictability", "lift"), "Predictability lift"),
]


def _get(s: dict, key: str | Sequence[str]) -> Any:
    if isinstance(key, tuple):
        v: Any = s
        for k in key:
            v = v.get(k) if isinstance(v, dict) else None
        return v
    return s.get(key)


def compare(a: str | Path, b: str | Path) -> str:
    ma, sa = load_run(a)
    mb, sb = load_run(b)
    L = [f"# Comparison: {Path(a).name} → {Path(b).name}", ""]
    L.append(f"* A: config `{ma['config_name']}` ({ma['config_hash']}), crew `{ma['crew_policy']}`, {sa['games']} games")
    L.append(f"* B: config `{mb['config_name']}` ({mb['config_hash']}), crew `{mb['crew_policy']}`, {sb['games']} games")
    diffs = _config_diff(ma.get("config", {}), mb.get("config", {}))
    if diffs:
        L.append("* Config changes: " + "; ".join(diffs))
    L.append("")
    L.append("| Metric | A | B | Change |")
    L.append("|---|---|---|---|")
    for key, label in KEYS:
        va, vb = _get(sa, key), _get(sb, key)
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            ch = vb - va
            L.append(f"| {label} | {va} | {vb} | {ch:+.3g} |")
        else:
            L.append(f"| {label} | {va} | {vb} | |")
    L.append("")
    ta = {d["kind"]: d for d in sa.get("tricks", [])}
    tb = {d["kind"]: d for d in sb.get("tricks", [])}
    L.append("| Trick | Share of wins A | Share of wins B | Change |")
    L.append("|---|---|---|---|")
    for kd in sorted(set(ta) | set(tb)):
        x = ta.get(kd, {}).get("share_of_wins", 0.0)
        y = tb.get(kd, {}).get("share_of_wins", 0.0)
        if x or y:
            L.append(f"| {kd} | {_pct(x)} | {_pct(y)} | {100 * (y - x):+.1f} pts |")
    for label, s in (("A", sa), ("B", sb)):
        if s.get("dominant_tricks"):
            L.append(f"\n**Dominant in {label}:** {', '.join(s['dominant_tricks'])}")
    return "\n".join(L) + "\n"


def _config_diff(a: dict, b: dict, prefix: str = "") -> list[str]:
    out = []
    for k in sorted(set(a) | set(b)):
        va, vb = a.get(k), b.get(k)
        if isinstance(va, dict) and isinstance(vb, dict):
            out.extend(_config_diff(va, vb, f"{prefix}{k}."))
        elif va != vb and k != "name":
            out.append(f"`{prefix}{k}` {va} → {vb}")
    return out
