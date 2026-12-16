"""Run many campaigns headlessly with a campaign bot and a tactical crew bot, and report.

A run directory holds:
  meta.json        what was run
  campaigns.csv    one row per campaign
  missions.csv     one row per mission played
  encounters.csv   one row per encounter choice
  summary.json     aggregates
  report.md        the Markdown report
"""

from __future__ import annotations

import csv
import json
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean, median
from typing import Any

from ..config import Config, config_from_dict, default_config
from .actions import action_from_dict
from .apply import CampaignError, apply, new_campaign
from .bots import CampaignBot
from .config import CAMPAIGN_DIR, CampaignConfig, load_campaign
from .events import CK
from .missions import play_mission
from .state import CampaignState
from .view import bodies_at, make_view, routes, static_info

MAX_STEPS = 3000

# R7: the three regions the upgrade ladder is meant to open in order, and the strain each
# one is met with (`traits` on an upgrade). Measurement only, not a rule.
ZONES = ("belt", "jupiter", "saturn")
ZONE_TRAIT = {"belt": "debris", "jupiter": "radiation", "saturn": "cold"}


def station_zones(cc: CampaignConfig) -> dict[str, str]:
    """Which region each station is in: moons of Jupiter and Saturn by parent, the belt by distance."""
    pos = {b["id"]: b["pos"] for b in bodies_at(cc, 0)}
    out = {}
    for k, st in cc.stations.items():
        parent = cc.bodies[st.body].parent
        if parent in ("jupiter", "saturn"):
            out[k] = parent
        elif st.body in pos and cc.rules.belt_inner <= (pos[st.body][0] ** 2 + pos[st.body][1] ** 2) ** 0.5 <= cc.rules.belt_outer:
            out[k] = "belt"
    return out


def zone_covered(cc: CampaignConfig, s: CampaignState, zone: str) -> bool:
    """True when a fitted upgrade eases the strain this region is met with."""
    return any(ZONE_TRAIT[zone] in cc.rules.upgrades[u].traits for u in s.ship.upgrades)


def run_campaign(cc: CampaignConfig, cfg: Config, seed: int, style: str = "mercenary", crew_policy: str = "advance") -> dict[str, Any]:
    """One campaign from start to finish. Returns rows for the CSVs."""
    t0 = time.perf_counter()
    s, _ = new_campaign(cc, seed)
    bot = CampaignBot(seed + 101, static_info(cc), style)
    missions, encounters = [], []
    zones = station_zones(cc)
    first_dock: dict[str, tuple[int, bool]] = {}
    steps = 0
    stuck = False
    while not s.outcome:
        steps += 1
        if steps > MAX_STEPS:
            stuck = True
            break
        if s.mission is not None:
            m = s.mission
            res, _rec = play_mission(m, cfg, crew_policy)
            missions.append(
                {
                    "seed": seed,
                    "day": s.day,
                    "map": m.map,
                    "guards": m.guards,
                    "boarding": int(m.contract is None),
                    "arc": int(bool(m.contract and m.contract.startswith("arc"))),
                    "crew_sent": len(m.crew),
                    "wounded_sent": sum(1 for c in m.crew if c.status == "wounded"),
                    "win": int(res["outcome"] == "crew_win"),
                    "turns": res["turns"],
                    "dead": sum(1 for c in res["crew"] if c["status"] == "dead"),
                    "caches": len(res.get("loot") or {}),
                    "transmitter": int(res.get("transmitter") is not None),
                }
            )
            s, _ = apply(s, action_from_dict({"type": "Debrief", "result": res}), cc)
            continue
        v = make_view(s, cc)
        a = bot.act(v, routes(s, cc))
        try:
            s2, evs = apply(s, action_from_dict(a), cc)
        except CampaignError:
            # The bot asked for something not allowed: wait a few days instead.
            try:
                s2, evs = apply(s, action_from_dict({"type": "Wait", "days": 5}), cc)
            except CampaignError:
                stuck = True
                break
        if a["type"] == "Choose":
            enc = v["encounter"]
            check = next((e for e in evs if e.kind == CK.CHECK), None)
            encounters.append(
                {
                    "seed": seed,
                    "day": v["day"],
                    "card": enc["id"],
                    "region": enc["region"],
                    "choice": a["choice"],
                    "label": enc["choices"][a["choice"]]["label"],
                    "checked": int(check is not None),
                    "passed": "" if check is None else int(check.data["success"]),
                }
            )
        s = s2
        z = zones.get(s.station) if s.station else None
        if z and z not in first_dock:
            first_dock[z] = (s.day, zone_covered(cc, s, z))
    st = s.stats
    row = {
        "seed": seed,
        "style": style,
        "crew_policy": crew_policy,
        "outcome": s.outcome or ("stuck" if stuck else "unfinished"),
        "reason": s.outcome_reason or "",
        "days": s.day,
        "arc_stage": s.arc_stage,
        "credits": s.credits,
        "legs": st.get("legs", 0),
        "encounters": st.get("encounters", 0),
        "boardings": st.get("boardings", 0),
        "battles": st.get("battles", 0),
        **{f"battle_{k}": st.get(f"battle:{k}", 0) for k in ("win", "escape", "board", "standoff", "surrender", "lost")},
        "battle_rounds": st.get("battle_rounds", 0),
        "battle_hull_lost": st.get("battle_hull_lost", 0),
        "missions": st.get("missions", 0),
        "missions_won": st.get("missions_won", 0),
        "wounds": st.get("wounds", 0),
        "deaths": st.get("deaths", 0),
        "veterans": st.get("veterans", 0),
        "upgrades": len(s.ship.upgrades),
        "spent_upgrade": st.get("spent:upgrade", 0),
        "strain_hull": st.get("strain_hull", 0),
        "strain_fuel": st.get("strain_fuel", 0),
        "reach_au": st.get("reach_au_x10", 0) / 10,
        **{f"dock_{z}": first_dock[z][0] if z in first_dock else "" for z in ZONES},
        **{f"covered_{z}": int(first_dock[z][1]) if z in first_dock else "" for z in ZONES},
        "augments_cash": st.get("spent:augment", 0),
        "augments_financed": st.get("financed:augment", 0),
        "loan_paid": st.get("spent:loan", 0),
        "loan_missed": st.get("loan_missed", 0),
        "repossessed": st.get("repossessed", 0),
        "debt_end": s.debt(),
        "income_contract": st.get("income:contract", 0),
        "income_arc": st.get("income:arc", 0),
        "income_trade": st.get("income:trade", 0),
        "income_side": st.get("income:side", 0),
        "income_charts": st.get("income:charts", 0),
        "income_encounter": sum(
            v for k, v in st.items() if k.startswith("income:") and k[7:] not in ("contract", "arc", "trade", "side", "charts")
        ),
        "orbits": st.get("orbits_entered", 0),
        "bodies_charted": st.get("bodies_charted", 0),
        "delves": st.get("delves_started", 0),
        "explore_drops": st.get("explore_drops", 0),
        "fuel_skimmed": st.get("fuel_skimmed", 0),
        "bionics": st.get("bionics_found", 0),
        "spent_trade": st.get("spent:trade", 0),
        "spent_fuel": st.get("spent:fuel", 0),
        "wages": st.get("wages", 0),
        "seconds": round(time.perf_counter() - t0, 2),
    }
    return {"campaign": row, "missions": missions, "encounters": encounters}


def _one(args: tuple) -> dict[str, Any]:
    cc_dir, cfg_data, seed, style, crew_policy = args
    cfg = config_from_dict(cfg_data)
    cc = load_campaign(cc_dir, cfg)
    return run_campaign(cc, cfg, seed, style, crew_policy)


def run_batch(
    out: str | Path,
    campaigns: int = 20,
    style: str = "mercenary",
    crew_policy: str = "advance",
    seed0: int = 0,
    jobs: int = 1,
    cc_dir: str | Path | None = None,
    cfg: Config | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    cfg = cfg or default_config()
    cc_dir = str(cc_dir or CAMPAIGN_DIR)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    args = [(cc_dir, cfg.model_dump(mode="json"), seed0 + i, style, crew_policy) for i in range(campaigns)]
    results = []
    if jobs > 1:
        with ProcessPoolExecutor(jobs) as ex:
            for i, r in enumerate(ex.map(_one, args)):
                results.append(r)
                if progress:
                    progress(i + 1, campaigns)
    else:
        for i, a in enumerate(args):
            results.append(_one(a))
            if progress:
                progress(i + 1, campaigns)
    rows = [r["campaign"] for r in results]
    mrows = [m for r in results for m in r["missions"]]
    erows = [e for r in results for e in r["encounters"]]
    for name, data in (("campaigns", rows), ("missions", mrows), ("encounters", erows)):
        _csv(out / f"{name}.csv", data)
    summary = summarise(rows, mrows, erows)
    meta = {
        "campaigns": campaigns,
        "style": style,
        "crew_policy": crew_policy,
        "seed0": seed0,
        "campaign_dir": cc_dir,
        "config_hash": cfg.hash(),
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    (out / "report.md").write_text(report(summary, meta))
    return summary


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="") as f:
        if not rows:
            return
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _zones(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """R7: per region, how many campaigns docked there, when first, with the strain covered,
    and how many docked in the order belt, Jupiter, Saturn."""
    n = len(rows) or 1
    out: dict[str, Any] = {}
    for z in ZONES:
        days = [r[f"dock_{z}"] for r in rows if r.get(f"dock_{z}", "") != ""]
        cov = [r[f"covered_{z}"] for r in rows if r.get(f"covered_{z}", "") != ""]
        out[z] = {
            "reached": round(len(days) / n, 3),
            "day_median": median(days) if days else None,
            "covered": round(sum(cov) / len(cov), 3) if cov else None,
        }
    docked = [[r[f"dock_{z}"] for z in ZONES if r.get(f"dock_{z}", "") != ""] for r in rows]
    docked = [d for d in docked if len(d) >= 2]
    ordered = [d for d in docked if d == sorted(d)]
    out["in_order"] = round(len(ordered) / len(docked), 3) if docked else None
    return out


def summarise(rows: list[dict[str, Any]], mrows: list[dict[str, Any]], erows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows) or 1
    outcomes = Counter(r["outcome"] for r in rows)
    reasons = Counter(r["reason"] for r in rows if r["outcome"] == "campaign_loss")
    wins = [r for r in rows if r["outcome"] == "campaign_win"]
    income = {k: sum(r[f"income_{k}"] for r in rows) for k in ("contract", "arc", "trade", "side", "encounter")}
    total_income = sum(income.values()) or 1
    by_map: dict[str, list] = {}
    for m in mrows:
        by_map.setdefault(f"{m['map']} ({m['guards']})", []).append(m)
    by_card: dict[str, list] = {}
    for e in erows:
        by_card.setdefault(e["card"], []).append(e)
    return {
        "campaigns": len(rows),
        "win_rate": round(outcomes.get("campaign_win", 0) / n, 3),
        "outcomes": dict(outcomes),
        "loss_reasons": dict(reasons),
        "arc_stage_mean": round(mean(r["arc_stage"] for r in rows), 2) if rows else 0,
        "days_median": median(r["days"] for r in rows) if rows else 0,
        "days_to_win_median": median(r["days"] for r in wins) if wins else None,
        "deaths_mean": round(mean(r["deaths"] for r in rows), 2) if rows else 0,
        "wounds_mean": round(mean(r["wounds"] for r in rows), 2) if rows else 0,
        "veterans_mean": round(mean(r.get("veterans", 0) for r in rows), 2) if rows else 0,
        "missions_mean": round(mean(r["missions"] for r in rows), 2) if rows else 0,
        "mission_win_rate": round(mean(m["win"] for m in mrows), 3) if mrows else None,
        "encounters_mean": round(mean(r["encounters"] for r in rows), 2) if rows else 0,
        "encounters_per_leg": round(sum(r["encounters"] for r in rows) / max(1, sum(r["legs"] for r in rows)), 3),
        "boardings_mean": round(mean(r["boardings"] for r in rows), 2) if rows else 0,
        "battles": _battles(rows),
        "final_credits_median": median(r["credits"] for r in rows) if rows else 0,
        "income_share": {k: round(v / total_income, 3) for k, v in income.items()},
        "wages_mean": round(mean(r["wages"] for r in rows), 1) if rows else 0,
        "reach": {  # R1 to R7
            "reach_au_median": median(r["reach_au"] for r in rows) if rows else 0,
            "upgrades_mean": round(mean(r["upgrades"] for r in rows), 2) if rows else 0,
            "strain_hull_mean": round(mean(r["strain_hull"] for r in rows), 1) if rows else 0,
            "strain_fuel_mean": round(mean(r["strain_fuel"] for r in rows), 1) if rows else 0,
        },
        "zones": _zones(rows),
        "chrome": {
            k: round(mean(r.get(k, 0) for r in rows), 2) if rows else 0
            for k in ("augments_cash", "augments_financed", "loan_paid", "loan_missed", "repossessed", "debt_end")
        },
        "missions_by_map": {
            k: {
                "played": len(v),
                "win_rate": round(mean(x["win"] for x in v), 3),
                "dead_per_mission": round(mean(x["dead"] for x in v), 2),
                "caches_taken": round(mean(x.get("caches", 0) for x in v), 2),
                "transmitter_rate": round(mean(x.get("transmitter", 0) for x in v), 2),
            }
            for k, v in sorted(by_map.items())
        },
        "encounters_by_card": {
            k: {
                "seen": len(v),
                "choices": dict(Counter(x["label"] for x in v)),
                "check_pass_rate": round(mean(x["passed"] for x in v if x["checked"]), 3) if any(x["checked"] for x in v) else None,
            }
            for k, v in sorted(by_card.items())
        },
        "seconds_mean": round(mean(r["seconds"] for r in rows), 1) if rows else 0,
    }


def _battles(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """B1 to B12: how engagements ended, how long they ran and what they cost."""
    n = sum(r.get("battles", 0) for r in rows)
    ends = {k: sum(r.get(f"battle_{k}", 0) for r in rows) for k in ("win", "escape", "board", "standoff", "surrender", "lost")}
    return {
        "fought": n,
        "per_campaign": round(n / max(1, len(rows)), 2),
        "ends": {k: round(v / n, 3) if n else 0 for k, v in ends.items()},
        "rounds_mean": round(sum(r.get("battle_rounds", 0) for r in rows) / n, 2) if n else 0,
        "hull_lost_mean": round(sum(r.get("battle_hull_lost", 0) for r in rows) / n, 1) if n else 0,
    }


def report(s: dict[str, Any], meta: dict[str, Any]) -> str:
    lines = [
        f"# Campaign batch: {meta['campaigns']} campaigns, bot `{meta['style']}`, missions by `{meta['crew_policy']}`",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Campaign win rate | {s['win_rate']:.0%} |",
        f"| Outcomes | {', '.join(f'{k}: {v}' for k, v in s['outcomes'].items())} |",
        f"| Loss reasons | {', '.join(f'{k}: {v}' for k, v in s['loss_reasons'].items()) or 'none'} |",
        f"| Mean arc stage reached | {s['arc_stage_mean']} |",
        f"| Median days (all / wins) | {s['days_median']} / {s['days_to_win_median']} |",
        f"| Missions per campaign | {s['missions_mean']} (win rate {s['mission_win_rate']}) |",
        f"| Deaths / wounds per campaign | {s['deaths_mean']} / {s['wounds_mean']} |",
        f"| Veterans promoted per campaign (C9) | {s.get('veterans_mean', 0)} |",
        f"| Encounters per campaign (per leg) | {s['encounters_mean']} ({s['encounters_per_leg']}) |",
        f"| Boardings per campaign | {s['boardings_mean']} |",
        f"| Engagements per campaign (B) | {s['battles']['per_campaign']}: "
        f"{s['battles']['rounds_mean']} rounds, {s['battles']['hull_lost_mean']} hull lost on average; ends "
        + ", ".join(f"{k} {v:.0%}" for k, v in s["battles"]["ends"].items())
        + " |",
        "| First dock (R7), reached / median day / strain covered | "
        + "; ".join(
            f"{z} {s['zones'][z]['reached']:.0%} / {s['zones'][z]['day_median']} / "
            + ("n/a" if s["zones"][z]["covered"] is None else f"{s['zones'][z]['covered']:.0%}")
            for z in ZONES
        )
        + f"; in order {s['zones']['in_order']} |",
        f"| Median final credits | {s['final_credits_median']} |",
        f"| Wages per campaign | {s['wages_mean']} |",
        f"| Income share | {', '.join(f'{k} {v:.0%}' for k, v in s['income_share'].items())} |",
        "| Chrome per campaign (U5 to U9) | " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in s.get("chrome", {}).items()) + " |",
        "",
        "## Missions by map",
        "",
        "| Map | Played | Win rate | Dead per mission | Caches taken | Transmitter planted |",
        "|---|---|---|---|---|---|",
    ]
    for k, v in s["missions_by_map"].items():
        lines.append(
            f"| {k} | {v['played']} | {v['win_rate']:.0%} | {v['dead_per_mission']} | {v['caches_taken']} | {v['transmitter_rate']:.0%} |"
        )
    lines += ["", "## Encounters", "", "| Card | Seen | Choices | Checks passed |", "|---|---|---|---|"]
    for k, v in s["encounters_by_card"].items():
        ch = ", ".join(f"{a}: {b}" for a, b in v["choices"].items())
        cp = "" if v["check_pass_rate"] is None else f"{v['check_pass_rate']:.0%}"
        lines.append(f"| {k} | {v['seen']} | {ch} | {cp} |")
    return "\n".join(lines) + "\n"
