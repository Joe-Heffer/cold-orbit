"""Replays, the hot-seat UI, chain extraction and the batch pipeline."""

from __future__ import annotations

import json

from helpers import run, scenario

from cold_orbit import replay
from cold_orbit.ai.policy import make_policy
from cold_orbit.analysis.batch import run_batch
from cold_orbit.analysis.chains import find_chains, is_designed
from cold_orbit.analysis.report import compare
from cold_orbit.cli import DEFAULT_MAP, main
from cold_orbit.config import default_config, load_config
from cold_orbit.engine.actions import Shoot, plan_from_dict, plan_to_dict
from cold_orbit.engine.maploader import load_map
from cold_orbit.game import play_game
from cold_orbit.ui.hotseat import HotSeat


def test_plan_round_trip():
    from cold_orbit.engine.actions import Bank, Command, Interact, Move, Throw, UseItem

    plan = {
        "a": (Move(((1, 2), (2, 2))), Bank((0, 0), (3, 3)), None),
        "b": (Throw((4, 4), slow=True), Interact("D1", "closed"), UseItem(None)),
        "c": (Command("a", 3, 2, "enemy_seen", "dock"), None, None),
    }
    assert plan_from_dict(json.loads(json.dumps(plan_to_dict(plan)))) == plan


def test_game_replay_verifies_and_detects_tampering(tmp_path):
    cfg = default_config()
    smap = load_map(DEFAULT_MAP)
    _s, rec = play_game(smap, cfg, make_policy("advance", "crew", 1, cfg), make_policy("ai", "guard", 1, cfg), seed=1)
    path = replay.save(rec, tmp_path / "g.json.gz")
    data = replay.load(path)
    ok, msg = replay.verify(data)
    assert ok, msg
    data["turns"][0]["plans"]["crew"] = {}
    ok, _ = replay.verify(data)
    assert not ok


def test_hotseat_scripted_game_saves_replay(tmp_path):
    cfg = default_config()
    smap = load_map(DEFAULT_MAP)
    lines = iter(["help", "eng 1 move 3,8", "gun 2 shoot 5,5", "plan", "done"] + ["auto", "done"] * 40)
    out: list[str] = []
    hs = HotSeat(
        smap,
        cfg,
        crew="human",
        guard="ai",
        seed=2,
        replay_dir=str(tmp_path),
        colour=False,
        input_fn=lambda _p: next(lines),
        output_fn=out.append,
        clear=False,
        pause=False,
    )
    _state, rec, path = hs.run()
    assert path and replay.verify(replay.load(path))[0]
    assert rec.turns[0].plans["crew"]["eng"][0].path[-1] == (3, 8)
    text = "\n".join(out)
    assert "planning, turn 1" in text and "beat 1 of 3" in text


def test_chain_found_for_vent_ejection():
    s, cfg = scenario("""
        ###W#####
        #.......#
        #.1.....#
        #.....G.#
        #########
    """)
    _s2, ev = run(s, cfg, crew={"g": (Shoot((3, 0)), None, None)})
    chains = find_chains(ev, {"g"})
    sigs = {c.text for c in chains}
    assert any("window_broken" in x and "ejected" in x for x in sigs)
    assert is_designed(("window_broken", "vent_pulled", "ejected"), cfg.designed_combos)
    assert not is_designed(("thrown", "ignited"), cfg.designed_combos)


def test_batch_report_and_compare(tmp_path):
    cfg = default_config()
    text = DEFAULT_MAP.read_text()
    a = run_batch(cfg, text, tmp_path / "a", crew="advance", games=3, jobs=1, save_replays=False)
    variant = tmp_path / "v.toml"
    base = (DEFAULT_MAP.parents[1] / "config" / "default.toml").as_posix()
    variant.write_text(f'extends = "{base}"\n[rules]\nshot_range = 6\n')
    b = run_batch(load_config(variant), text, tmp_path / "b", crew="advance", games=3, jobs=2, save_replays=True)
    for d in (a, b):
        for f in ("games.csv", "usage.csv", "chains.csv", "turns.csv", "summary.json", "report.md", "meta.json"):
            assert (d / f).exists(), f
    assert len(list((b / "replays").glob("*.json.gz"))) == 3
    report = (a / "report.md").read_text()
    for heading in ("No single trick", "combinations we did not plan", "diversity", "two minutes", "explained"):
        assert heading in report
    cmp = compare(a, b)
    assert "rules.shot_range" in cmp and "Crew win rate" in cmp


def test_batch_is_deterministic(tmp_path):
    cfg = default_config()
    text = DEFAULT_MAP.read_text()
    a = run_batch(cfg, text, tmp_path / "a", crew="greedy", games=2, jobs=1, save_replays=False)
    b = run_batch(cfg, text, tmp_path / "b", crew="greedy", games=2, jobs=2, save_replays=False)
    import csv

    def rows(d):
        with (d / "games.csv").open() as f:
            return [{k: v for k, v in r.items() if "seconds" not in k} for r in csv.DictReader(f)]

    assert rows(a) == rows(b)
    assert (a / "chains.csv").read_text() == (b / "chains.csv").read_text()


def test_cli_check_map(capsys):
    assert main(["check-map", "--no-colour"]) == 0
    assert "rooms: dock" in capsys.readouterr().out
