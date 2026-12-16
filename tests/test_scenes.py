"""Scene catalogue and Codex lore (docs/scenes-and-lore.md). Presentation only: these check
that every screen the page decorates has a scene and an entry, not any rule."""

from __future__ import annotations

import importlib.util
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

from cold_orbit.campaign.config import campaign_from_texts, campaign_texts, load_campaign

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = tomllib.loads((ROOT / "art" / "scenes" / "scenes.toml").read_text(encoding="utf-8"))
SCENES = CATALOGUE["scenes"]
HELD_OUT = {"salvage"}
MAPS = sorted(p.stem for p in (ROOT / "maps").glob("*.toml") if p.stem not in HELD_OUT)
MOTIFS = {"planet", "ring", "crater", "cloud", "cavern", "hull", "corridor", "debris", "flare", "dock", "outpost"}
FIXED = ["battle", "transit", "outcome.win", "outcome.fail", "campaign.win", "campaign.lose"]


def _load_script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_screen_has_a_scene():
    cc = load_campaign()
    wanted = [f"station.{s}" for s in cc.stations] + [f"encounter.{e}" for e in cc.encounters]
    wanted += [f"faction.{f}" for f in cc.factions] + [f"map.{m}" for m in MAPS] + FIXED
    missing = [w for w in wanted if w not in SCENES]
    assert not missing, f"no scene for {missing}"
    assert not any(sid.startswith(f"map.{m}") for sid in SCENES for m in HELD_OUT)


def test_scene_shape():
    assert len(CATALOGUE["style"]["size"]) == 2
    for sid, sc in SCENES.items():
        assert sc["reference"] and sc.get("title"), sid
        ph = sc["placeholder"]
        assert ph["motif"] in MOTIFS, sid
        assert len(ph["palette"]) == 4 and all(c.startswith("#") and len(c) == 7 for c in ph["palette"]), sid
        layers = sc["layers"]
        assert 3 <= len(layers) <= 4, sid
        depths = [ly["depth"] for ly in layers]
        assert depths == sorted(depths) and depths[0] == 0 and all(0 <= d <= 1 for d in depths), sid
        names = [ly["name"] for ly in layers]
        assert len(set(names)) == len(names) and all(ly["prompt"] for ly in layers), sid


def test_lore_covers_the_world():
    cc = load_campaign()
    unlocks = {e.unlock for e in cc.lore.values()}
    for s in cc.stations:
        assert f"visit:{s}" in unlocks, s
    for e in cc.encounters:
        assert f"encounter:{e}" in unlocks, e
    for m in MAPS:
        assert f"map:{m}" in unlocks, m
    assert set(cc.factions) <= set(cc.lore)
    for lid, entry in cc.lore.items():
        assert entry.scene in SCENES, f"lore {lid}: unknown scene {entry.scene}"
        if entry.unlock.startswith("map:"):
            assert entry.unlock[4:] in MAPS, lid


def test_campaign_loads_without_lore():
    texts = campaign_texts()
    texts.pop("lore")
    assert campaign_from_texts(texts).lore == {}


def test_bad_lore_unlock_is_refused():
    texts = campaign_texts()
    texts["lore"] = '[lore.x]\nsection = "world"\ntitle = "X"\ntext = "x"\nunlock = "visit:nowhere"\n'
    with pytest.raises(ValueError, match="unknown station"):
        campaign_from_texts(texts)


def test_painted_layers_match_the_catalogue():
    out = ROOT / "web" / "scenes"
    if not out.exists():
        return
    for d in out.iterdir():
        assert d.name in SCENES, f"web/scenes/{d.name} is not in the catalogue"
        names = {f"{i}-{ly['name']}.webp" for i, ly in enumerate(SCENES[d.name]["layers"])}
        for f in d.iterdir():
            assert f.name in names, f"unexpected layer {d.name}/{f.name}"


def test_scene_table_for_the_page():
    table = _load_script("build_web").scene_table()
    assert set(table["scenes"]) == set(SCENES)
    assert set(table["lore"]) == set(load_campaign().lore)


def test_chroma_key():
    key = _load_script("generate_scenes").key_rgba
    green, red, fringe = bytes([0, 255, 0, 255]), bytes([200, 40, 30, 255]), bytes([60, 140, 60, 255])
    out = key(green + red + fringe)
    assert out[3] == 0  # flat green is cut
    assert out[4:8] == red  # a colour with no green cast is kept as it is
    assert 0 < out[11] < 255 and out[9] == 60  # an edge fades and loses its green spill
