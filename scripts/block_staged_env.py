"""Kiro PreToolUse hook: block `git commit` when a `.env` file is staged.

Reads the hook JSON from stdin. For a shell command containing `git commit`, it
runs `git diff --cached --name-only` and exits with code 2 when a staged path
matches the blocked pattern. `.env.example` is allowed.
Uses only the Python standard library.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Iterable

BLOCKED_ENV_PATTERN = re.compile(r"(^|/)\.env($|\.(?!example$))")
GIT_COMMIT_PATTERN = re.compile(r"\bgit\b(\s+-\S+(\s+\S+)?)*\s+commit\b")


def is_blocked_env_path(path: str) -> bool:
    """Return True when ``path`` is a `.env` file other than `.env.example`."""
    normalized = path.strip().replace("\\", "/")
    return BLOCKED_ENV_PATTERN.search(normalized) is not None


def find_blocked_paths(paths: Iterable[str]) -> list[str]:
    """Return the staged paths that must not be committed."""
    return [p for p in paths if is_blocked_env_path(p)]


def is_git_commit_command(command: str) -> bool:
    """Return True when the shell command runs `git commit`."""
    return GIT_COMMIT_PATTERN.search(command) is not None


def _extract_command(payload: object) -> str:
    if not isinstance(payload, dict):
        return ""
    tool_input = payload.get("tool_input") or payload.get("toolInput") or {}
    if isinstance(tool_input, dict):
        command = tool_input.get("command")
        if isinstance(command, str):
            return command
    return ""


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0
    if not is_git_commit_command(_extract_command(payload)):
        return 0
    try:
        result = subprocess.run(
            ["git", "diff", "--cached", "--name-only"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return 0
    blocked = find_blocked_paths(result.stdout.splitlines())
    if blocked:
        print("Commit blocked: staged .env files must not be committed:", file=sys.stderr)
        for path in blocked:
            print(f"  {path}", file=sys.stderr)
        print("Unstage them with `git restore --staged <file>`. `.env.example` is allowed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
