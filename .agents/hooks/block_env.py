"""PreToolUse hook for Antigravity: block reading, editing or printing .env files."""

from __future__ import annotations

import json
import re
import sys
from pathlib import PurePath

ENV_NAME_RE = re.compile(r"^\.env(?:\..+)?$", re.IGNORECASE)
ENV_CMD_RE = re.compile(
    r"(?:^|[\s\"'=/\\;`(<|&])\.env(?:\.(?!example\b)[\w.-]+)?(?=$|[\s\"'`)|;&>,:])",
    re.IGNORECASE,
)


def is_blocked_path(path_str: str) -> bool:
    if not path_str:
        return False
    normalized = path_str.replace("\\", "/")
    for part in PurePath(normalized).parts:
        if part.lower() == ".env.example":
            continue
        if ENV_NAME_RE.match(part):
            return True
    return False


def is_blocked_command(command: str) -> bool:
    return bool(command and ENV_CMD_RE.search(command))


def evaluate(payload: dict) -> dict[str, str]:
    call = payload.get("toolCall") or {}
    name = call.get("name") or ""
    args = call.get("args") or {}

    if name in {"read_file", "write_file", "edit_file"}:
        if is_blocked_path(str(args.get("Path") or "")):
            return {"decision": "deny", "reason": "Access to .env files is blocked."}
    elif name == "run_command":
        if is_blocked_command(str(args.get("CommandLine") or "")):
            return {"decision": "deny", "reason": "Shell commands referencing .env files are blocked."}

    return {"decision": "allow"}


def main() -> int:
    raw = sys.stdin.read().strip()
    payload = json.loads(raw) if raw else {}
    print(json.dumps(evaluate(payload)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
