"""Property test for scripts/check-migrations.py (Property 11).

Feature: 02-project-foundation, Property 11: Migration filename check.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

from hypothesis import given, settings
from hypothesis import strategies as st

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "check-migrations.py"


def _load_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_migrations", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_migrations = _load_module()

# Independent oracle: 14 ASCII digits, underscore, lowercase ASCII name, ``.sql``.
_ORACLE = re.compile(r"[0-9]{14}_[a-z0-9_]+\.sql", re.ASCII)

_valid_names = st.builds(
    lambda ts, name: f"{ts}_{name}.sql",
    st.text(alphabet="0123456789", min_size=14, max_size=14),
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_", min_size=1, max_size=30),
)

# Near-miss and arbitrary names, biased toward the migration alphabet.
_near_miss_names = st.text(
    alphabet="0123456789abcdefghijklmnopqrstuvwxyzABC_-. \n.sql", max_size=40
)
_any_names = st.one_of(st.text(max_size=40), _near_miss_names, _valid_names)


@settings(max_examples=200)
@given(name=_any_names)
def test_accepts_iff_name_matches_pattern(name: str) -> None:
    """**Validates: Requirements 11.9**"""
    expected = _ORACLE.fullmatch(name) is not None
    assert check_migrations.is_valid_migration_name(name) is expected


@settings(max_examples=100)
@given(name=_valid_names)
def test_generated_valid_names_are_accepted(name: str) -> None:
    """**Validates: Requirements 11.9**"""
    assert check_migrations.is_valid_migration_name(name)
    assert check_migrations.find_invalid_names([name]) == []


@settings(max_examples=100)
@given(name=_valid_names, suffix=st.sampled_from(["\n", "-x", "A", ".bak"]))
def test_mutated_valid_names_are_rejected(name: str, suffix: str) -> None:
    """**Validates: Requirements 11.9**"""
    assert not check_migrations.is_valid_migration_name(name + suffix)


def test_empty_directory_passes(tmp_path: Path) -> None:
    """**Validates: Requirements 11.9**"""
    assert check_migrations.main([str(tmp_path)]) == 0


def test_gitkeep_only_directory_passes(tmp_path: Path) -> None:
    """**Validates: Requirements 11.9**"""
    (tmp_path / ".gitkeep").write_text("")
    assert check_migrations.main([str(tmp_path)]) == 0


def test_directory_with_invalid_name_fails(tmp_path: Path) -> None:
    """**Validates: Requirements 11.9**"""
    (tmp_path / "20240101000000_init.sql").write_text("")
    (tmp_path / "bad.sql").write_text("")
    assert check_migrations.main([str(tmp_path)]) == 1
