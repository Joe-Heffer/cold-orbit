"""The prologue narration: the page's script, the brief and the encoder stay in step."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "web" / "audio" / "narration" / "script.json"


def lines() -> list[dict]:
    out: list[dict] = json.loads(SCRIPT.read_text())["lines"]
    return out


def test_clips_are_numbered_in_order():
    assert [line["clip"] for line in lines()] == [f"intro_{i:02d}" for i in range(1, len(lines()) + 1)]
    assert all(line["text"].strip() for line in lines())


def test_brief_has_every_line():
    brief = (ROOT / "docs" / "intro-narration.md").read_text()
    for line in lines():
        assert f"`{line['clip']}` {line['text']}" in brief, line["clip"]


def test_intro_music_is_encoded_and_played():
    assert '"intro"' in (ROOT / "scripts" / "encode_music.py").read_text()
    assert "intro: [" in (ROOT / "web" / "js" / "music.js").read_text()


def test_generator_lists_without_a_key():
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "generate_narration.py"), "--list"],
        capture_output=True,
        text=True,
        check=True,
        env={"PATH": ""},
    ).stdout
    assert "intro_01" in out and "intro_10" in out
