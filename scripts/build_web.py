"""Collect the Python sources and TOML data the browser page needs into web/.

Usage: uv run python scripts/build_web.py

Writes web/py/cold_orbit/** (only what the session wrapper imports), web/data/*.toml,
web/data/campaign/*.toml and web/manifest.json. The generated folders are not committed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "cold_orbit"
WEB = ROOT / "web"
HELD_OUT = {"salvage"}  # never offered in the page's map list

# Not needed in the browser: the command line, batch analysis and terminal UIs.
SKIP = {"cli.py", "analysis", "ui/hotseat.py", "ui/replay_viewer.py", "__pycache__"}


def wanted(path: Path) -> bool:
    rel = path.relative_to(SRC).as_posix()
    if "__pycache__" in rel.split("/"):
        return False
    return not any(rel == s or rel.startswith(s + "/") for s in SKIP)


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


def main() -> None:
    for sub in ("py", "data"):
        shutil.rmtree(WEB / sub, ignore_errors=True)
    py_files = []
    for p in sorted(SRC.rglob("*.py")):
        if not wanted(p):
            continue
        rel = p.relative_to(SRC).as_posix()
        dest = WEB / "py" / "cold_orbit" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest)
        py_files.append(f"py/cold_orbit/{rel}")
    (WEB / "data").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "config" / "default.toml", WEB / "data" / "default.toml")
    maps = []
    for p in sorted((ROOT / "maps").glob("*.toml")):
        if p.stem in HELD_OUT:
            continue
        shutil.copy2(p, WEB / "data" / p.name)
        maps.append(p.name)
    (WEB / "data" / "campaign").mkdir(parents=True, exist_ok=True)
    campaign = {}
    for p in sorted((ROOT / "config" / "campaign").glob("*.toml")):
        shutil.copy2(p, WEB / "data" / "campaign" / p.name)
        campaign[p.stem] = f"data/campaign/{p.name}"
    manifest = {
        "python": py_files,
        "config": "data/default.toml",
        "maps": [f"data/{m}" for m in maps],
        "campaign": campaign,
        "build": build_id(),
    }
    (WEB / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"web/: {len(py_files)} Python files, {len(maps)} maps")


if __name__ == "__main__":
    main()
