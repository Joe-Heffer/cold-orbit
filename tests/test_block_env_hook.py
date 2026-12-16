"""Tests for the Antigravity PreToolUse hook that blocks .env access."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".agents" / "hooks" / "block_env.py"


def run_hook(name: str, args: dict) -> dict:
    payload = {"toolCall": {"id": "test", "name": name, "args": args}}
    proc = subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
    )
    out: dict = json.loads(proc.stdout)
    return out


@pytest.mark.parametrize(
    "tool,path",
    [
        ("read_file", ".env"),
        ("read_file", ".env.local"),
        ("read_file", "sub/.env"),
        ("read_file", r"C:\repo\.env"),
        ("read_file", r"C:\repo\.ENV.production"),
        ("write_file", ".env"),
        ("edit_file", "nested/.env.secret"),
    ],
)
def test_blocks_env_file_tools(tool: str, path: str):
    assert run_hook(tool, {"Path": path})["decision"] == "deny"


@pytest.mark.parametrize(
    "tool,path",
    [
        ("read_file", ".env.example"),
        ("read_file", "sub/.env.example"),
        ("read_file", ".gitignore"),
        ("read_file", ".venv/pyvenv.cfg"),
        ("edit_file", ".agents/hooks/block_env.py"),
    ],
)
def test_allows_non_env_file_tools(tool: str, path: str):
    assert run_hook(tool, {"Path": path})["decision"] == "allow"


@pytest.mark.parametrize(
    "cmd",
    [
        "cat .env",
        r"Get-Content .\.env",
        "type .env.local",
        "python -c \"print(open('.env').read())\"",
        r"Get-Content C:\repo\.env.production",
    ],
)
def test_blocks_env_shell_commands(cmd: str):
    assert run_hook("run_command", {"CommandLine": cmd})["decision"] == "deny"


@pytest.mark.parametrize(
    "cmd",
    [
        "uv run pytest",
        "git status",
        "Get-Content .env.example",
        r".venv\Scripts\python.exe -V",
        "git add .gitignore .claude/settings.json",
    ],
)
def test_allows_non_env_shell_commands(cmd: str):
    assert run_hook("run_command", {"CommandLine": cmd})["decision"] == "allow"
