"""Property 5 (backend half) and Property 12: Display_Name rules."""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from app.profiles.schemas import ProfileUpdate
from app.profiles.service import ProfileService

FIXTURE = Path(__file__).resolve().parents[3] / "test-fixtures" / "display-name-cases.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))


# Pydantic (Rust) trims Unicode White_Space, which excludes the C0 separators
# U+001C..U+001F that Python str.strip removes. JS String.trim matches Pydantic.
_NOT_TRIMMED = "\x1c\x1d\x1e\x1f"


def _trim(s: str) -> str:
    start, end = 0, len(s)
    while start < end and s[start].isspace() and s[start] not in _NOT_TRIMMED:
        start += 1
    while end > start and s[end - 1].isspace() and s[end - 1] not in _NOT_TRIMMED:
        end -= 1
    return s[start:end]


def _oracle(s: str) -> bool:
    t = _trim(s)
    return 1 <= len(t) <= 80 and all(unicodedata.category(c) != "Cc" for c in t)


def _accepts(value: Any) -> str | None:
    try:
        return ProfileUpdate.model_validate({"display_name": value}).display_name
    except ValidationError:
        return None


# Feature: 03-authentication-profiles, Property 5: Display_Name validation is one rule
# **Validates: Requirements 7.3, 7.4, 7.8**
@pytest.mark.parametrize("case", CASES["stringCases"], ids=lambda c: c["name"])
def test_shared_string_cases(case: dict[str, Any]) -> None:
    result = _accepts(case["input"])
    if case["valid"]:
        assert result == case["expected"]
    else:
        assert result is None


# **Validates: Requirements 7.3, 7.4, 7.8**
@pytest.mark.parametrize("case", CASES["nonStringCases"], ids=lambda c: c["name"])
def test_shared_non_string_cases_rejected(case: dict[str, Any]) -> None:
    assert _accepts(case["input"]) is None


_name_text = st.text(
    alphabet=st.one_of(
        st.characters(blacklist_categories=["Cs"]),  # lone surrogates are not storable text
        st.sampled_from([" ", "\n", "\t", "\x00", "\x7f", "\x85", "\x1b"]),
    ),
    max_size=100,
)


# **Validates: Requirements 7.3, 7.4, 7.8**
@given(s=_name_text)
def test_accepts_iff_trimmed_length_and_no_control(s: str) -> None:
    result = _accepts(s)
    if _oracle(s):
        assert result == _trim(s)
    else:
        assert result is None


# **Validates: Requirements 7.3, 7.4**
@given(
    core=st.text(alphabet=st.characters(categories=["L", "N"]), min_size=1, max_size=80),
    left=st.text(alphabet=" ", max_size=5),
    right=st.text(alphabet=" ", max_size=5),
)
def test_padded_valid_names_are_trimmed(core: str, left: str, right: str) -> None:
    assert _accepts(left + core + right) == core


# **Validates: Requirements 7.3**
@given(
    value=st.one_of(
        st.integers(), st.floats(), st.booleans(), st.none(), st.lists(st.text(), max_size=3)
    )
)
def test_non_strings_rejected(value: Any) -> None:
    assert _accepts(value) is None


# Feature: 03-authentication-profiles, Property 12: Default display name is always valid
# **Validates: Requirements 5.4**
@given(email=st.text(alphabet=st.one_of(st.characters(), st.just("@")), max_size=300))
def test_default_display_name_is_always_valid(email: str) -> None:
    name = ProfileService.default_display_name(email)
    assert _oracle(name)
    assert _accepts(name) == name
