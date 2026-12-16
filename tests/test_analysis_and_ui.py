"""Coverage for playtest panel checks, beam crew planning, replay viewer and CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from helpers import scenario

from cold_orbit import cli, replay
from cold_orbit.ai.crew_beam import BeamCrew
from cold_orbit.ai.policy import make_policy
from cold_orbit.analysis.batch import run_batch
from cold_orbit.analysis.checks import ROOT, Cell, load_thresholds
from cold_orbit.analysis.panel import CellSpec, check_round, decide, judge, write_round
from cold_orbit.config import default_config
from cold_orbit.engine.actions import validate_plan
from cold_orbit.engine.state import CREW
from cold_orbit.engine.view import make_view
from cold_orbit.game import play_game
from cold_orbit.ui.replay_viewer import view_replay


# ----- analysis/panel.py ------------------------------------------------------
def _write_synthetic_round(out_dir: Path, cfg) -> list[CellSpec]:
    map_rel = "maps/hollow-vault.toml"
    map_text = (ROOT / map_rel).read_text(encoding="utf-8")
    specs = [
        CellSpec("advance", "ai", map_rel, 2, False, False),
        CellSpec("random", "ai", map_rel, 2, False, True),
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "panel.json").write_text(
        json.dumps(
            {
                "panel": "synthetic",
                "config": cfg.name,
                "config_hash": cfg.hash(),
                "cells": [sp.__dict__ for sp in specs],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    for sp in specs:
        run_batch(
            cfg,
            map_text,
            out_dir / "cells" / sp.name,
            crew=sp.crew,
            guard=sp.guard,
            games=sp.games,
            seed=0,
            jobs=1,
            save_replays=False,
            measure=False,
            map_path=sp.map_path,
        )
    return specs


def test_panel_check_round_write_round_and_judge(tmp_path):
    cfg = default_config()
    prev_dir = tmp_path / "round_prev"
    cur_dir = tmp_path / "round_cur"
    _write_synthetic_round(prev_dir, cfg)
    _write_synthetic_round(cur_dir, cfg)

    findings, round_md = check_round(prev_dir, title="Baseline")
    assert round_md.is_file()
    assert (prev_dir / "findings.json").is_file()
    assert (prev_dir / "next.md").is_file()
    assert "# Playtest round: Baseline" in round_md.read_text(encoding="utf-8")

    # Exercise write_round directly with an empty findings list as well.
    empty_md = write_round(prev_dir, [], [], title="Clean")
    assert "No check crossed its threshold." in empty_md.read_text(encoding="utf-8")

    # Re-populate findings on prev_dir and cur_dir so judge() compares valid JSONs.
    check_round(prev_dir, title="Baseline")
    check_round(cur_dir, title="Candidate")
    verdict_md = judge(prev_dir, cur_dir)
    text = verdict_md.read_text(encoding="utf-8")
    assert verdict_md.is_file()
    assert "## Decision:" in text
    assert findings is not None


def _synthetic_cell(name: str, crew: str, heldout: bool, wins: list[int], tmp_path: Path) -> Cell:
    games = [
        {
            "seed": i,
            "crew_win": w,
            "turns": 3,
            "crew_dead": 0,
            "dead_share": 0.0,
            "crew_harm": 0,
            "harm_blindsided": 0,
            "harm_self": 0,
            "harm_foreseen": 0,
            "harm_other": 0,
            "reason": "objective",
            "confusion_total": 0,
        }
        for i, w in enumerate(wins)
    ]
    return Cell(
        name=name,
        path=tmp_path,
        map="test",
        crew=crew,
        guard="ai",
        heldout=heldout,
        games=games,
        usage=[],
        features=[],
        summary={},
    )


def test_panel_decide_keep_revert_and_inconclusive(tmp_path):
    th = load_thresholds()
    prev_cells = [
        _synthetic_cell("test-greedy", "greedy", False, [1, 0, 1, 0, 1, 0], tmp_path),
        _synthetic_cell("test-greedy-held", "greedy", True, [1, 1, 1, 1, 1, 1], tmp_path),
    ]
    cur_cells = list(prev_cells)
    pf = {"difficulty:hard": {"id": "difficulty:hard", "rank": 0.50}}

    # Target rank falls without regressions -> KEEP.
    cf_keep = {"difficulty:hard": {"id": "difficulty:hard", "rank": 0.20}}
    verdict, _ = decide(prev_cells, cur_cells, pf, cf_keep, "difficulty:hard", th)
    assert verdict == "KEEP"

    # Target rank unchanged and no regressions -> INCONCLUSIVE.
    verdict_inc, _ = decide(prev_cells, cur_cells, pf, pf, "difficulty:hard", th)
    assert verdict_inc == "INCONCLUSIVE"

    # Held-out map regression or high new finding -> REVERT.
    cf_new = {**pf, "harm:ambush": {"id": "harm:ambush", "rank": 0.80}}
    verdict_rev_new, _ = decide(prev_cells, cur_cells, pf, cf_new, "difficulty:hard", th)
    assert verdict_rev_new == "REVERT"

    bad_held = [
        cur_cells[0],
        _synthetic_cell("test-greedy-held", "greedy", True, [0, 0, 0, 0, 0, 0], tmp_path),
    ]
    verdict_rev_held, _ = decide(prev_cells, bad_held, pf, cf_keep, "difficulty:hard", th)
    assert verdict_rev_held == "REVERT"


# ----- ai/crew_beam.py --------------------------------------------------------
def test_beam_crew_produces_legal_deterministic_plan():
    s, cfg = scenario(
        """
        #######
        #EC..1#
        #G....#
        #######
        """
    )
    v = make_view(s, CREW, cfg)
    b1 = BeamCrew(seed=7, cfg=cfg, width=2, candidates=6, worlds=1)
    b2 = BeamCrew(seed=7, cfg=cfg, width=2, candidates=6, worlds=1)
    p1 = b1.plan(v)
    p2 = b2.plan(v)
    assert p1 == p2
    assert validate_plan(v.state, CREW, p1, cfg) == []


# ----- ui/replay_viewer.py & cli.py -------------------------------------------
def _make_sample_replay(tmp_path: Path) -> Path:
    cfg = default_config()
    s, cfg = scenario(
        """
        ######
        #EC.1#
        #....#
        ######
        """,
        cfg=cfg,
    )
    crew = make_policy("advance", CREW, 0, cfg)
    guard = make_policy("random", "guard", 0, cfg)
    _, rec = play_game(s.map, cfg, crew, guard, seed=0, measure=False)
    rpath = tmp_path / "sample.json.gz"
    replay.save(rec, rpath)
    return rpath


def test_replay_viewer_all_and_crew_step_quit(tmp_path):
    rpath = _make_sample_replay(tmp_path)
    data = replay.load(rpath)

    all_lines: list[str] = []
    view_replay(data, side=None, colour=False, step=False, output_fn=all_lines.append)
    assert any("Replay:" in line for line in all_lines)
    assert any("=== Turn 1, beat 1 (view: all) ===" in line for line in all_lines)

    crew_lines: list[str] = []
    answers = iter(["", "q"])
    view_replay(
        data,
        side=CREW,
        colour=True,
        step=True,
        input_fn=lambda _prompt: next(answers, "q"),
        output_fn=crew_lines.append,
        start_turn=1,
    )
    assert any("(view: crew)" in line for line in crew_lines)


def test_cli_subcommands_check_map_replay_report_compare_and_bad_crew(tmp_path, capsys, monkeypatch):
    # check-map on Hollow Vault (never touches salvage).
    assert cli.main(["check-map", str(ROOT / "maps" / "hollow-vault.toml"), "--no-colour"]) == 0
    out = capsys.readouterr().out
    assert "rooms:" in out and "crew spawns" in out

    # replay info / verify / view.
    rpath = _make_sample_replay(tmp_path)
    assert cli.main(["replay", "info", str(rpath)]) == 0
    assert "map test" in capsys.readouterr().out

    assert cli.main(["replay", "verify", str(rpath)]) == 0
    assert "ok:" in capsys.readouterr().out

    assert cli.main(["replay", "view", str(rpath), "--no-step", "--no-colour", "--side", "crew"]) == 0
    assert "(view: crew)" in capsys.readouterr().out

    # report from a replay file, then rebuild from a batch directory, then compare two batch runs.
    rep_out = tmp_path / "from_replay"
    assert cli.main(["report", str(rpath), "--out", str(rep_out)]) == 0
    assert (rep_out / "report.md").is_file()

    cfg = default_config()
    map_text = (ROOT / "maps" / "hollow-vault.toml").read_text(encoding="utf-8")
    batch_a = run_batch(
        cfg, map_text, tmp_path / "batch_a", crew="advance", guard="random", games=2, seed=0, jobs=1, save_replays=False, measure=False
    )
    batch_b = run_batch(
        cfg, map_text, tmp_path / "batch_b", crew="random", guard="random", games=2, seed=0, jobs=1, save_replays=False, measure=False
    )
    assert cli.main(["report", str(batch_a)]) == 0
    assert (batch_a / "report.md").is_file()

    diff_md = tmp_path / "diff.md"
    assert cli.main(["compare", str(batch_a), str(batch_b), "--out", str(diff_md)]) == 0
    assert diff_md.is_file()

    # report with empty directory returns exit code 1.
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert cli.main(["report", str(empty_dir)]) == 1

    # Invalid --crew policy on play rejects with exit status 2.
    monkeypatch.setattr("sys.argv", ["cold-orbit"])
    bad_cfg: Any = "play"
    with pytest.raises(SystemExit) as exc:
        cli.main([bad_cfg, "--crew", "nonexistent_policy"])
    assert exc.value.code == 2
