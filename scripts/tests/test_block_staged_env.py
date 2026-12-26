"""Tests for the staged `.env` commit-blocking hook (Requirement 13.9)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

_SCRIPT = Path(__file__).resolve().parents[1] / "block_staged_env.py"
_spec = importlib.util.spec_from_file_location("block_staged_env", _SCRIPT)
assert _spec is not None
assert _spec.loader is not None
hook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hook)


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        "frontend/.env.production",
        "backend\\.env",
        "a/b/.env.test",
    ],
)
def test_env_files_are_blocked(path: str) -> None:
    assert hook.is_blocked_env_path(path)


@pytest.mark.parametrize(
    "path",
    [
        ".env.example",
        "backend/.env.example",
        "frontend\\.env.example",
        "src/environment.ts",
        "x.env",
    ],
)
def test_allowed_paths_are_not_blocked(path: str) -> None:
    assert not hook.is_blocked_env_path(path)


def test_find_blocked_paths_filters_staged_list() -> None:
    staged = ["README.md", ".env", "backend/.env.example", "frontend/.env.local"]
    assert hook.find_blocked_paths(staged) == [".env", "frontend/.env.local"]


def test_git_commit_detection() -> None:
    assert hook.is_git_commit_command("git commit -m 'x'")
    assert hook.is_git_commit_command("git -C repo commit")
    assert not hook.is_git_commit_command("git status")


_dirs = st.lists(st.from_regex(r"[a-z]{1,8}", fullmatch=True), max_size=3)


@given(dirs=_dirs, suffix=st.from_regex(r"[a-z]{1,8}", fullmatch=True))
def test_any_directory_prefix_env_variant_is_blocked(
    dirs: list[str], suffix: str
) -> None:
    prefix = "".join(f"{d}/" for d in dirs)
    if suffix != "example":
        assert hook.is_blocked_env_path(f"{prefix}.env.{suffix}")
    assert hook.is_blocked_env_path(f"{prefix}.env")
    assert not hook.is_blocked_env_path(f"{prefix}.env.example")
