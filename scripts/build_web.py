"""Collect the Python sources and TOML data the browser page needs into web/.

Usage: uv run python scripts/build_web.py

Writes web/py/cold_orbit/** (only what the session wrapper imports), web/data/*.toml,
web/data/campaign/*.toml, web/data/scenes.json and web/manifest.json. The generated folders are
not committed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "cold_orbit"
WEB = ROOT / "web"
HELD_OUT = {"salvage"}  # never offered in the page's map list

# Not needed in the browser: the command line, batch analysis and terminal UIs.
# Keep in step with the browser-bundle contract in pyproject.toml ([tool.importlinter]).
SKIP = {"cli.py", "analysis", "ui/hotseat.py", "ui/replay_viewer.py", "__pycache__"}


def wanted(path: Path) -> bool:
    rel = path.relative_to(SRC).as_posix()
    if "__pycache__" in rel.split("/"):
        return False
    return not any(rel == s or rel.startswith(s + "/") for s in SKIP)


def version_id() -> str:
    """The package version from pyproject.toml, shown alongside the build id."""
    try:
        return str(tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return ""


def build_id() -> str:
    """The commit the page was built from, so feedback can say which build was played."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=False
        ).stdout.strip()
        return sha + ("+dev" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return (os.environ.get("GITHUB_SHA") or "dev")[:7]


def scene_table() -> dict:
    """The scene catalogue as the page needs it (docs/scenes-and-lore.md): each scene's title,
    placeholder and, where painted layers exist in web/scenes/<id>/, their files and depths;
    and the Codex entries from config/campaign/lore.toml, so the title screen can show them
    before Python has loaded."""
    cat = tomllib.loads((ROOT / "art" / "scenes" / "scenes.toml").read_text(encoding="utf-8"))
    w, h = cat["style"]["size"]
    out = {}
    for sid, sc in cat["scenes"].items():
        depth = {layer["name"]: layer["depth"] for layer in sc["layers"]}
        files = sorted((WEB / "scenes" / sid).glob("*.webp"))
        layers = [
            {"src": f"scenes/{sid}/{f.name}", "depth": depth[f.stem.split("-", 1)[1]]}
            for f in files
            if "-" in f.stem and f.stem.split("-", 1)[1] in depth
        ]
        out[sid] = {"title": sc.get("title", ""), "placeholder": sc["placeholder"], "layers": layers}
    lore_file = ROOT / "config" / "campaign" / "lore.toml"
    lore = tomllib.loads(lore_file.read_text(encoding="utf-8")).get("lore", {}) if lore_file.exists() else {}
    return {"size": [w, h], "scenes": out, "lore": lore}


def main() -> None:
    for sub in ("py", "data"):
        shutil.rmtree(WEB / sub, ignore_errors=True)
    py_files = []
    bundle_py: dict[str, str] = {}
    for p in sorted(SRC.rglob("*.py")):
        if not wanted(p):
            continue
        rel = p.relative_to(SRC).as_posix()
        dest = WEB / "py" / "cold_orbit" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest)
        py_files.append(f"py/cold_orbit/{rel}")
        bundle_py[f"cold_orbit/{rel}"] = p.read_text(encoding="utf-8")
    (WEB / "data").mkdir(parents=True, exist_ok=True)
    cfg_src = ROOT / "config" / "default.toml"
    shutil.copy2(cfg_src, WEB / "data" / "default.toml")
    maps = []
    bundle_maps: dict[str, str] = {}
    for p in sorted((ROOT / "maps").glob("*.toml")):
        if p.stem in HELD_OUT:
            continue
        shutil.copy2(p, WEB / "data" / p.name)
        maps.append(p.name)
        bundle_maps[f"data/{p.name}"] = p.read_text(encoding="utf-8")
    (WEB / "data" / "campaign").mkdir(parents=True, exist_ok=True)
    campaign = {}
    bundle_campaign: dict[str, str] = {}
    for p in sorted((ROOT / "config" / "campaign").glob("*.toml")):
        shutil.copy2(p, WEB / "data" / "campaign" / p.name)
        campaign[p.stem] = f"data/campaign/{p.name}"
        bundle_campaign[p.stem] = p.read_text(encoding="utf-8")
    bundle = {
        "python": bundle_py,
        "config": cfg_src.read_text(encoding="utf-8"),
        "maps": bundle_maps,
        "campaign": bundle_campaign,
    }
    (WEB / "data" / "bundle.json").write_text(json.dumps(bundle, separators=(",", ":")), encoding="utf-8")
    scenes = scene_table()
    (WEB / "data" / "scenes.json").write_text(json.dumps(scenes, indent=1) + "\n")
    manifest = {
        "python": py_files,
        "config": "data/default.toml",
        "maps": [f"data/{m}" for m in maps],
        "campaign": campaign,
        "bundle": "data/bundle.json",
        "scenes": "data/scenes.json",
        "version": version_id(),
        "build": build_id(),
    }
    (WEB / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    painted = sum(1 for sc in scenes["scenes"].values() if sc["layers"])
    print(f"web/: {len(py_files)} Python files, {len(maps)} maps, {painted}/{len(scenes['scenes'])} scenes painted")


if __name__ == "__main__":
    main()
