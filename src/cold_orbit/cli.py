"""Command-line entry points: play, simulate, search, report, replay, compare, check-map."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from .ai.policy import CREW_POLICIES, GUARD_POLICIES
from .config import DEFAULT_CONFIG_PATH, load_config

ROOT = DEFAULT_CONFIG_PATH.parents[1]
DEFAULT_MAP = ROOT / "maps" / "repossession.toml"


def _progress(done: int, total: int) -> None:
    if sys.stderr.isatty() or done == total or done % max(1, total // 20) == 0:
        sys.stderr.write(f"\r  {done}/{total} games")
        if done == total:
            sys.stderr.write("\n")
        sys.stderr.flush()


def cmd_play(a: argparse.Namespace) -> int:
    from .engine.maploader import load_map
    from .ui.hotseat import HotSeat

    cfg = load_config(a.config)
    smap = load_map(a.map)
    hs = HotSeat(
        smap,
        cfg,
        crew=a.crew,
        guard=a.guards,
        seed=a.seed,
        replay_dir=a.replay_dir,
        colour=not a.no_colour,
        reveal=a.reveal,
        clear=not a.no_clear,
    )
    hs.run()
    return 0


def _run_dir(a: argparse.Namespace, prefix: str) -> str:
    if a.out:
        return str(a.out)
    cfg_name = Path(a.config).stem
    return str(ROOT / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}-{prefix}-{cfg_name}-{a.crew}")


def cmd_simulate(a: argparse.Namespace, prefix: str = "sim") -> int:
    from .analysis.batch import run_batch
    from .analysis.report import compare

    cfg = load_config(a.config)
    map_text = Path(a.map).read_text(encoding="utf-8")
    out = _run_dir(a, prefix)
    print(f"Running {a.games} games: crew {a.crew} vs guards {a.guards}, config {cfg.name} ({cfg.hash()}), {a.jobs} jobs")
    run = run_batch(
        cfg,
        map_text,
        out,
        crew=a.crew,
        guard=a.guards,
        games=a.games,
        seed=a.seed,
        jobs=a.jobs,
        save_replays=not a.no_replays,
        measure=not a.no_measure,
        parquet=a.parquet,
        config_path=str(a.config),
        map_path=str(a.map),
        progress=_progress,
    )
    print(f"Results in {run}")
    print((run / "report.md").read_text(encoding="utf-8").split("## No single trick")[0])
    if a.compare:
        text = compare(a.compare, run)
        (run / "comparison.md").write_text(text, encoding="utf-8")
        print(text)
    return 0


def cmd_report(a: argparse.Namespace) -> int:
    from .analysis.report import rebuild, summarise, write_report

    paths = [Path(p) for p in a.paths]
    if len(paths) == 1 and paths[0].is_dir() and (paths[0] / "meta.json").exists():
        out = rebuild(paths[0])
        print(out.read_text(encoding="utf-8"))
        return 0
    # Build a report from replay files (for example, human playtests).
    import json

    from . import replay
    from .analysis.metrics import chain_rows, game_metrics, turn_rows, usage_rows

    files: list[Path] = []
    for p in paths:
        files.extend(sorted(p.glob("*.json*")) if p.is_dir() else [p])
    games, usage, chains, turns = [], [], [], []
    cfg = None
    for f in files:
        data = replay.load(f)
        rec = replay.record_from_dict(data)
        cfg = rec.cfg
        crew_ids = {m.id for m in rec.cfg.crew}
        games.append(game_metrics(rec, crew_ids))
        usage.extend(usage_rows(rec, crew_ids))
        chains.extend(chain_rows(rec, crew_ids, rec.cfg.designed_combos))
        turns.extend(turn_rows(rec))
    if not games:
        print("No replays found.")
        return 1
    out = Path(a.out or (ROOT / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}-replays"))
    out.mkdir(parents=True, exist_ok=True)
    s = summarise(games, usage, chains, turns)
    meta = {
        "config_name": cfg.name if cfg else "?",
        "config_hash": cfg.hash() if cfg else "?",
        "config": cfg.model_dump(mode="json") if cfg else {},
        "map": rec.map_name,
        "crew_policy": "/".join(sorted({g["crew_policy"] for g in games})),
        "guard_policy": "/".join(sorted({g["guard_policy"] for g in games})),
        "games": len(games),
        "first_seed": min(g["seed"] for g in games),
        "jobs": 1,
        "seconds": 0,
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    from .analysis.batch import _write_csv

    _write_csv(out / "games.csv", games)
    _write_csv(out / "usage.csv", usage)
    _write_csv(out / "chains.csv", chains)
    _write_csv(out / "turns.csv", turns)
    path = write_report(out, meta, s)
    print(path.read_text(encoding="utf-8"))
    return 0


def cmd_replay(a: argparse.Namespace) -> int:
    from . import replay

    data = replay.load(a.file)
    if a.action == "verify":
        ok, msg = replay.verify(data)
        print(msg)
        return 0 if ok else 1
    if a.action == "info":
        print(f"map {data['map_name']}, policies {data['policies']}, seed {data['seed']}")
        print(f"config {data['config']['name']} ({data['config_hash']}), engine {data['engine_version']}")
        print(f"{len(data['turns'])} turns, outcome {data['outcome']} ({data['outcome_reason']})")
        return 0
    from .ui.replay_viewer import view_replay

    side = None if a.side == "all" else a.side
    view_replay(data, side=side, colour=not a.no_colour, step=not a.no_step, start_turn=a.turn)
    return 0


def cmd_compare(a: argparse.Namespace) -> int:
    from .analysis.report import compare

    text = compare(a.a, a.b)
    print(text)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    return 0


def cmd_check_map(a: argparse.Namespace) -> int:
    from .engine.maploader import load_map
    from .engine.mission import new_game
    from .ui.render import render

    cfg = load_config(a.config)
    smap = load_map(a.map)
    state, _ = new_game(smap, cfg)
    print(render(state, colour=not a.no_colour))
    print(f"rooms: {', '.join(f'{k} ({len(v)})' for k, v in smap.rooms.items())}")
    print(f"doors {sorted(smap.doors)}, windows {sorted(smap.windows)}, pipes {sorted(smap.pipes)}, consoles {sorted(smap.consoles)}")
    print(f"crew spawns {len(smap.crew_spawns)}, guards {len(smap.guard_spawns)}, objects {len(smap.objects)}")
    return 0


def cmd_playtest(a: argparse.Namespace) -> int:
    from .analysis.panel import check_round, judge, run_panel

    out = Path(a.out) if a.out else ROOT / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}-round-{Path(a.config).stem}"
    if not a.check_only:
        cfg = load_config(a.config)
        run_panel(
            cfg,
            out,
            Path(a.panel),
            jobs=a.jobs,
            heldout=not a.no_heldout,
            quick=a.quick,
            progress=lambda msg: print(msg, file=sys.stderr, flush=True),
            replays=not a.no_replays,
        )
    _findings, path = check_round(out, a.title or "")
    print(path.read_text(encoding="utf-8"))
    if a.compare:
        v = judge(Path(a.compare), out, a.target)
        print(v.read_text(encoding="utf-8"))
    return 0


def cmd_campaign(a: argparse.Namespace) -> int:
    from .campaign.config import load_campaign
    from .ui.campaign_cli import CampaignCLI

    cfg = load_config(a.config)
    cc = load_campaign(a.campaign, cfg)
    CampaignCLI(cc, cfg, a.seed, crew=a.crew, replay_dir=a.replay_dir, colour=not a.no_colour, load=a.load).run()
    return 0


def cmd_campaign_sim(a: argparse.Namespace) -> int:
    from .campaign.sim import run_batch

    cfg = load_config(a.config)
    out = a.out or str(ROOT / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}-campaign-{a.bot}-{a.crew}")
    s = run_batch(out, a.campaigns, a.bot, a.crew, a.seed, a.jobs, a.campaign, cfg, progress=_progress)
    print(f"{s['campaigns']} campaigns: win rate {s['win_rate']:.0%}, outcomes {s['outcomes']}")
    print(f"Report: {out}/report.md")
    return 0


def cmd_feedback(a: argparse.Namespace) -> int:
    from .analysis import feedback as fa

    if a.action == "pull":
        try:
            counts = fa.pull(a.repo, Path(a.inbox), refresh=a.refresh)
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"Could not read issues from {a.repo} with `gh api`: {e}")
            return 1
        print(f"{a.repo}: " + (", ".join(f"{v} {k}" for k, v in counts.items()) or "no feedback issues"))
        if not a.report:
            return 0
    paths = [Path(p) for p in (a.paths or [str(ROOT / "playtests")])]
    bundles = fa.load_bundles(paths)
    if a.since:
        bundles = [b for b in bundles if (b.get("created") or "") >= a.since]
    if a.build:
        bundles = [b for b in bundles if (b.get("build") or "").startswith(a.build)]
    out = Path(a.out or (ROOT / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}-feedback"))
    path = fa.write_report(bundles, out)
    print(path.read_text(encoding="utf-8"))
    print(f"Report: {path}")
    return 0 if bundles else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cold-orbit", description="Cold Orbit mechanics sandbox")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp: argparse.ArgumentParser, crew_default: str) -> None:
        sp.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="rules config (TOML)")
        sp.add_argument("--map", default=str(DEFAULT_MAP), help="mission map (TOML)")
        sp.add_argument("--seed", type=int, default=0)
        sp.add_argument("--crew", default=crew_default)
        sp.add_argument("--guards", default="ai", choices=(*GUARD_POLICIES, "human"))

    sp = sub.add_parser("play", help="play a mission in the terminal (hot-seat)")
    common(sp, "human")
    sp.add_argument("--replay-dir", default=str(ROOT / "replays"))
    sp.add_argument("--no-colour", action="store_true")
    sp.add_argument("--no-clear", action="store_true", help="do not clear the screen between views")
    sp.add_argument("--reveal", action="store_true", help="show the omniscient view during playback")
    sp.set_defaults(func=cmd_play)

    for name, crew_default, games, prefix, helptext in (
        ("simulate", "greedy", 1000, "sim", "run many bot-versus-AI games and report"),
        ("search", "beam", 100, "search", "run the strongest crew bot to hunt for broken strategies"),
    ):
        sp = sub.add_parser(name, help=helptext)
        common(sp, crew_default)
        sp.add_argument("--games", type=int, default=games)
        sp.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
        sp.add_argument("--out", help="run directory (default runs/<time>-<kind>-<config>-<crew>)")
        sp.add_argument("--no-replays", action="store_true")
        sp.add_argument("--no-measure", action="store_true", help="skip branching and predictability (faster)")
        sp.add_argument("--parquet", action="store_true", help="also write Parquet (needs the parquet extra)")
        sp.add_argument("--compare", help="a previous run directory to compare against")
        sp.set_defaults(func=lambda a, prefix=prefix: cmd_simulate(a, prefix))

    sp = sub.add_parser("playtest", help="run the bot panel on several maps, check for problems, compare with a previous round")
    sp.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="rules config (TOML)")
    sp.add_argument("--panel", default=str(ROOT / "config" / "panel.toml"))
    sp.add_argument("--out", help="round directory (default runs/<time>-round-<config>)")
    sp.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    sp.add_argument("--quick", type=float, default=1.0, help="scale every cell's game count (0.25 for a fast look)")
    sp.add_argument("--no-heldout", action="store_true", help="skip the held-out maps")
    sp.add_argument("--no-replays", action="store_true")
    sp.add_argument("--check-only", action="store_true", help="re-run the checks on an existing round directory (--out)")
    sp.add_argument("--compare", help="a previous round directory to judge this one against")
    sp.add_argument("--target", help="the finding this round's change is meant to fix")
    sp.add_argument("--title")
    sp.set_defaults(func=cmd_playtest)

    from .campaign.bots import STYLES
    from .campaign.config import CAMPAIGN_DIR

    sp = sub.add_parser("campaign", help="fly the Solar System between missions (terminal)")
    sp.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="rules config (TOML)")
    sp.add_argument("--campaign", default=str(CAMPAIGN_DIR), help="campaign config folder")
    sp.add_argument("--seed", type=int, default=0)
    sp.add_argument("--crew", default="human", help="who plays the missions: human or a crew bot")
    sp.add_argument("--load", help="a saved campaign (from `save FILE`)")
    sp.add_argument("--replay-dir", default=str(ROOT / "replays"))
    sp.add_argument("--no-colour", action="store_true")
    sp.set_defaults(func=cmd_campaign)

    sp = sub.add_parser("campaign-sim", help="run many bot campaigns and report")
    sp.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="rules config (TOML)")
    sp.add_argument("--campaign", default=str(CAMPAIGN_DIR), help="campaign config folder")
    sp.add_argument("--campaigns", type=int, default=40)
    sp.add_argument("--bot", default="mercenary", choices=STYLES, help="campaign bot style")
    sp.add_argument("--crew", default="greedy", help="crew bot that plays the missions")
    sp.add_argument("--seed", type=int, default=0, help="first seed")
    sp.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    sp.add_argument("--out", help="run directory (default runs/<time>-campaign-<bot>-<crew>)")
    sp.set_defaults(func=cmd_campaign_sim)

    sp = sub.add_parser("report", help="rebuild a run's report, or report on replay files")
    sp.add_argument("paths", nargs="+", help="a run directory, or replay files or folders")
    sp.add_argument("--out", help="where to write a report built from replays")
    sp.set_defaults(func=cmd_report)

    sp = sub.add_parser("replay", help="view, verify or describe a replay file")
    sp.add_argument("action", choices=("view", "verify", "info"))
    sp.add_argument("file")
    sp.add_argument("--side", default="all", choices=("all", "crew", "guard"))
    sp.add_argument("--turn", type=int, default=1, help="start at this turn")
    sp.add_argument("--no-colour", action="store_true")
    sp.add_argument("--no-step", action="store_true", help="print every beat without waiting")
    sp.set_defaults(func=cmd_replay)

    sp = sub.add_parser("feedback", help="pull player feedback from GitHub issues, or report on it")
    sp.add_argument("action", choices=("pull", "report"))
    sp.add_argument("paths", nargs="*", help="feedback files or folders to report on (default playtests/)")
    sp.add_argument("--repo", default="Joe-Heffer/cold-orbit", help="GitHub repository the page sends issues to")
    sp.add_argument("--inbox", default=str(ROOT / "playtests" / "inbox"), help="where pulled feedback is saved")
    sp.add_argument("--refresh", action="store_true", help="pull every issue again, changed or not")
    sp.add_argument("--report", action="store_true", help="after pulling, write the report too")
    sp.add_argument("--since", help="only feedback created on or after this date (YYYY-MM-DD)")
    sp.add_argument("--build", help="only feedback from builds starting with this commit")
    sp.add_argument("--out", help="report directory (default runs/<time>-feedback)")
    sp.set_defaults(func=cmd_feedback)

    sp = sub.add_parser("compare", help="compare two run directories")
    sp.add_argument("a")
    sp.add_argument("b")
    sp.add_argument("--out")
    sp.set_defaults(func=cmd_compare)

    sp = sub.add_parser("check-map", help="validate and draw a map")
    sp.add_argument("map", nargs="?", default=str(DEFAULT_MAP))
    sp.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    sp.add_argument("--no-colour", action="store_true")
    sp.set_defaults(func=cmd_check_map)

    a = p.parse_args(argv)
    bot_crew = getattr(a, "crew", None) not in (None, "human") and a.command in ("play", "simulate", "search")
    if bot_crew and a.crew.partition(":")[0] not in CREW_POLICIES:
        p.error(f"--crew must be one of {(*CREW_POLICIES, 'human')}")
    return int(a.func(a))


if __name__ == "__main__":
    sys.exit(main())
