"""Pure property tests for the organization modules (no database).

Spec 04-organization-tenancy, tasks 2.4, 2.5, 2.6, 4.2, 4.3.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from itertools import product
from pathlib import Path
from typing import Any, get_args
from uuid import UUID, uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from app.organizations import schemas
from app.organizations.access import Kind, Relation, Status, evaluate_access
from app.organizations.schemas import (
    DecisionRequest,
    OrganizationAdminRow,
    OrganizationCreate,
    OrganizationRow,
    OrganizationUpdate,
)
from app.organizations.slug import RESERVED_SLUGS, normalize_slug, validate_slug
from app.organizations.transitions import (
    REASON_REQUIRED,
    TRANSITIONS,
    Decision,
    apply_decision,
)

REPO = Path(__file__).resolve().parents[3]
SLUG_FIXTURE = REPO / "frontend" / "src" / "test" / "fixtures" / "slug-cases.json"
MIGRATION = REPO / "supabase" / "migrations" / "20250101000200_organizations_tenancy.sql"
ACCESS_DOC = REPO / "docs" / "ORGANIZATION_STATUS_ACCESS.md"

STATUSES: tuple[Status, ...] = get_args(Status)
DECISIONS: tuple[Decision, ...] = get_args(Decision)


# --------------------------------------------------------------------------- Property 1


def reference_slug(raw: str) -> str | None:
    """Independent reference rule: ASCII-lowercase, 3 to 49 chars of [a-z0-9-], not reserved."""
    lowered = "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in raw)
    if not 3 <= len(lowered) <= 49:
        return None
    if lowered[0] not in "abcdefghijklmnopqrstuvwxyz0123456789":
        return None
    if any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in lowered):
        return None
    return None if lowered in RESERVED_SLUGS else lowered


def _validated(raw: str) -> str | None:
    try:
        return validate_slug(raw)
    except ValueError:
        return None


_SLUG_CASES = json.loads(SLUG_FIXTURE.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", _SLUG_CASES, ids=[c["name"] for c in _SLUG_CASES])
def test_shared_slug_fixture(case: dict[str, Any]) -> None:
    assert _validated(case["input"]) == case["expected"]


_slug_alphabet = st.sampled_from(
    [*"abcxyzABCXYZ0189-_. \n\t", "\u212a", "\u0130", "\u0131", "é", "ａ"]
)
_slug_strings = st.one_of(
    st.text(alphabet=_slug_alphabet, max_size=60),
    st.sampled_from(sorted(RESERVED_SLUGS)).map(lambda s: s.upper()),
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=1, max_size=60),
    st.text(max_size=60),
)


@settings(max_examples=300, deadline=None)
@given(raw=_slug_strings)
def test_property_1_slug_validation_matches_reference(raw: str) -> None:
    """Feature: 04-organization-tenancy, Property 1: Slug validation matches the reference rule.

    **Validates: Requirements 1.4, 1.11, 14.1**
    """
    expected = reference_slug(raw)
    assert _validated(raw) == expected
    if expected is not None:
        assert normalize_slug(raw) == expected
    if raw.isascii() is False or raw != raw.strip() or raw.endswith("\n"):
        assert _validated(raw) is None


def test_reserved_slug_list_matches_migration() -> None:
    """The SQL list in app.is_reserved_slug equals RESERVED_SLUGS (Requirement 11.5)."""
    sql = MIGRATION.read_text(encoding="utf-8")
    body = sql.split("CREATE FUNCTION app.is_reserved_slug", 1)[1].split("$$;", 1)[0]
    listed = set(re.findall(r"'([a-z0-9-]+)'", body))
    assert listed == set(RESERVED_SLUGS)


def test_migration_contains_rollback_note() -> None:
    assert "ROLLBACK NOTE" in MIGRATION.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- Property 4 (pure)


@settings(max_examples=200, deadline=None)
@given(
    start=st.sampled_from(STATUSES),
    decisions=st.lists(st.sampled_from(DECISIONS), max_size=12),
)
def test_property_4_pure_decisions_follow_the_table(
    start: Status, decisions: list[Decision]
) -> None:
    """Feature: 04-organization-tenancy, Property 4: Decisions follow the transition table.

    **Validates: Requirements 3.7, 3.9**
    """
    current = start
    for decision in decisions:
        required, resulting = TRANSITIONS[decision]
        result = apply_decision(current, decision)
        if current == required:
            assert result == resulting
            # Repeating an applied decision is always rejected.
            assert apply_decision(result, decision) is None
            current = resulting
        else:
            assert result is None


def test_pure_decision_table_is_exactly_four_pairs() -> None:
    permitted = {
        (status, decision)
        for status, decision in product(STATUSES, DECISIONS)
        if apply_decision(status, decision) is not None
    }
    assert permitted == {
        ("pending", "approve"),
        ("pending", "reject"),
        ("approved", "suspend"),
        ("suspended", "reinstate"),
    }
    assert {"reject", "suspend"} == REASON_REQUIRED


@settings(max_examples=100, deadline=None)
@given(
    decision=st.sampled_from(DECISIONS),
    # Python str.strip() treats \x1c-\x1f as whitespace; Pydantic (Rust trim) does not.
    # Exclude them so the oracle and the schema agree on the whitespace set.
    reason=st.one_of(
        st.none(),
        st.text(
            alphabet=st.characters(
                exclude_characters="\x1c\x1d\x1e\x1f", exclude_categories=["Cs"]
            ),
            max_size=600,
        ),
    ),
)
def test_decision_reason_rules(decision: Decision, reason: str | None) -> None:
    body: dict[str, Any] = {"decision": decision}
    if reason is not None:
        body["reason"] = reason
    stripped = reason.strip() if reason is not None else None
    reason_ok = stripped is not None and 1 <= len(stripped) <= 500 and "\x00" not in stripped
    required = decision in REASON_REQUIRED
    try:
        DecisionRequest.model_validate(body)
        accepted = True
    except ValidationError:
        accepted = False
    if (reason is not None and not reason_ok) or (required and not reason_ok):
        assert accepted is False
    else:
        assert accepted is True


# --------------------------------------------------------------------------- Property 5 (pure)


def _oracle(status: Status, relation: Relation, kind: Kind) -> tuple[int, str | None]:
    """Independent oracle written from the access table in the design document."""
    if kind == "public":
        return (200, None) if status == "approved" else (404, "not_found")
    if relation == "anonymous":
        return 401, "unauthenticated"
    if kind == "platform":
        if relation == "platform_admin_non_member":
            return 200, None
        return 403, "forbidden"
    if relation not in ("owner", "member"):
        return 404, "not_found"
    if kind == "status_readable":
        return 200, None
    if status != "approved":
        return 403, "organization_not_operational"
    if kind == "owner_active_only" and relation == "member":
        return 403, "forbidden"
    return 200, None


@pytest.mark.parametrize(
    ("status", "relation", "kind"),
    list(product(STATUSES, get_args(Relation), get_args(Kind))),
)
def test_property_5_pure_access_matrix(status: Status, relation: Relation, kind: Kind) -> None:
    """Feature: 04-organization-tenancy, Property 5: Status access matrix (pure part).

    The full input product is checked, not a sample.
    **Validates: Requirements 9.1, 9.2, 9.3, 9.7, 6.5**
    """
    result = evaluate_access(status, relation, kind)
    assert (result.status, result.code) == _oracle(status, relation, kind)


_DOC_RELATIONS: dict[str, Relation] = {
    "Owner": "owner",
    "Member": "member",
    "Pending member": "pending_member",
    "Non-member": "non_member",
    "Platform Administrator": "platform_admin_non_member",
    "Anonymous": "anonymous",
}
_DOC_CELLS: dict[str, tuple[int, str | None]] = {
    "allow": (200, None),
    "404": (404, "not_found"),
    "401": (401, "unauthenticated"),
    "403": (403, "forbidden"),
    "403 forbidden": (403, "forbidden"),
    "403 not_operational": (403, "organization_not_operational"),
}


def _doc_tables() -> dict[str, list[list[str]]]:
    tables: dict[str, list[list[str]]] = {}
    section: str | None = None
    for line in ACCESS_DOC.read_text(encoding="utf-8").splitlines():
        heading = re.match(r"###\s+(3\.\d)", line)
        if heading:
            section = heading.group(1)
            tables[section] = []
        elif line.startswith("## "):
            section = None
        elif section and line.startswith("|") and not re.match(r"\|[\s\-|]+\|?$", line):
            tables[section].append([c.strip() for c in line.strip().strip("|").split("|")])
    return tables


def test_property_5_docs_table_parses_to_the_same_function() -> None:
    """Feature: 04-organization-tenancy, Property 5: docs table equals ``evaluate_access``.

    **Validates: Requirements 9.8**
    """
    tables = _doc_tables()
    kinds: dict[str, Kind] = {
        "3.1": "status_readable",
        "3.2": "active_only",
        "3.3": "owner_active_only",
        "3.4": "platform",
        "3.5": "public",
    }
    checked = 0
    for section, kind in kinds.items():
        header, *rows = tables[section]
        for row in rows:
            for column, cell in zip(header[1:], row[1:], strict=True):
                statuses: tuple[Status, ...] = STATUSES if row[0] == "any" else (row[0].strip("`"),)  # type: ignore[assignment]
                if kind == "public":
                    relations: list[Relation] = ["anonymous", "owner", "non_member"]
                elif kind == "platform":
                    mapping = {
                        "Owner (not admin)": "owner",
                        "Member": "member",
                        "Non-member": "non_member",
                        "Platform Administrator": "platform_admin_non_member",
                        "Anonymous": "anonymous",
                    }
                    relations = [mapping[column]]  # type: ignore[list-item]
                else:
                    relations = [_DOC_RELATIONS[column]]
                for status, relation in product(statuses, relations):
                    expected = _DOC_CELLS[cell]
                    got = evaluate_access(status, relation, kind)
                    assert (got.status, got.code) == expected, (section, status, relation)
                    checked += 1
    assert checked >= 4 * 6 * 3  # at least the three organization-scoped tables


# --------------------------------------------------------------------------- Property 2


def _body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Valid Name",
        "slug": "valid-slug",
        "category_id": str(uuid4()),
        "description": "",
        "currency": "PKR",
    }
    body.update(overrides)
    return body


def _accepts(model: Any, body: dict[str, Any]) -> bool:
    try:
        model.model_validate(body)
    except ValidationError:
        return False
    return True


# Control characters are excluded: Python and Rust disagree on whether U+001C..U+001F and U+0085
# are whitespace, and the trimming rule here is the Pydantic (Rust) one.
_text = st.text(alphabet=st.characters(blacklist_categories=("Cc", "Cs")), max_size=130)


@settings(max_examples=300, deadline=None)
@given(
    name=_text,
    description=st.text(alphabet=st.characters(blacklist_categories=("Cc", "Cs")), max_size=1100),
    currency=st.one_of(
        st.text(alphabet="ABCXYZabc1 \n", max_size=5),
        st.sampled_from(["PKR", "USD", "pkr", "PK", "PKRR", "PKR\n", "ＰＫＲ"]),
    ),
)
def test_property_2_application_field_validation(
    name: str, description: str, currency: str
) -> None:
    """Feature: 04-organization-tenancy, Property 2: Application field validation.

    **Validates: Requirements 1.3, 7.8, 14.1**
    """
    expected = (
        3 <= len(name.strip()) <= 100
        and len(description.strip()) <= 1000
        and re.fullmatch(r"[A-Z]{3}", currency) is not None
    )
    body = _body(name=name, description=description, currency=currency)
    assert _accepts(OrganizationCreate, body) is expected
    if expected:
        parsed = OrganizationCreate.model_validate(
            _body(name=name, description=description, currency=currency)
        )
        assert parsed.name == name.strip()
        assert parsed.description == description.strip()


@settings(max_examples=200, deadline=None)
@given(
    name=st.one_of(st.none(), _text),
    description=st.one_of(
        st.none(), st.text(alphabet=st.characters(blacklist_categories=("Cc", "Cs")), max_size=1100)
    ),
)
def test_property_2_settings_update_uses_the_same_rule(
    name: str | None, description: str | None
) -> None:
    body = {k: v for k, v in {"name": name, "description": description}.items() if v is not None}
    valid = bool(body)
    if name is not None:
        valid = valid and 3 <= len(name.strip()) <= 100
    if description is not None:
        valid = valid and len(description.strip()) <= 1000
    assert _accepts(OrganizationUpdate, body) is valid


@pytest.mark.parametrize(
    "bad",
    [
        {"name": 123},
        {"name": None},
        {"description": 5},
        {"currency": "PKR", "name": ["x"]},
    ],
)
def test_property_2_wrong_types_are_rejected(bad: dict[str, Any]) -> None:
    body = _body()
    body.update(bad)
    assert _accepts(OrganizationCreate, body) is False


@pytest.mark.parametrize("field", ["name", "description"])
def test_property_2_nul_characters_are_rejected(field: str) -> None:
    assert _accepts(OrganizationCreate, _body(**{field: "ab\x00cd"})) is False
    assert _accepts(OrganizationUpdate, {field: "ab\x00cd"}) is False
    assert _accepts(DecisionRequest, {"decision": "reject", "reason": "a\x00b"}) is False


def test_property_2_category_must_be_a_uuid() -> None:
    assert _accepts(OrganizationCreate, _body(category_id="not-a-uuid")) is False
    assert _accepts(OrganizationCreate, _body(category_id=str(uuid4()))) is True
    assert _accepts(OrganizationUpdate, {}) is False


# --------------------------------------------------------------------------- Property 15

_NOW = datetime(2025, 1, 1, tzinfo=UTC)
_NOTE = st.one_of(st.none(), st.text(min_size=1, max_size=40))


@st.composite
def _org_rows(draw: st.DrawFn) -> OrganizationRow:
    return OrganizationRow(
        id=uuid4(),
        slug=draw(st.just("some-slug")),
        name=draw(st.text(min_size=3, max_size=30)),
        description=draw(st.text(max_size=30)),
        category_code="community",
        category_label="Community",
        logo_path=draw(_NOTE),
        currency="PKR",
        status=draw(st.sampled_from(STATUSES)),
        status_reason=draw(_NOTE),
        is_owner=draw(st.booleans()),
        created_at=_NOW,
        updated_at=_NOW,
    )


@settings(max_examples=100, deadline=None)
@given(row=_org_rows())
def test_property_15_models_expose_fields_by_caller_kind(row: OrganizationRow) -> None:
    """Feature: 04-organization-tenancy, Property 15: Models expose fields by caller kind.

    **Validates: Requirements 7.4**
    """
    member = schemas.organization_model(row).model_dump()
    owner = schemas.owner_model(row).model_dump()
    chosen = schemas.organization_for_caller(row).model_dump()
    assert "status_reason" not in member
    assert owner["status_reason"] == row.status_reason
    for model in (member, owner):
        assert "decided_by" not in model
        assert "created_by" not in model
    assert set(owner) == set(member) | {"status_reason"}
    assert chosen == (owner if row.is_owner else member)
    # Only declared columns: nothing outside the row's own fields.
    assert set(owner) <= set(OrganizationRow.__dataclass_fields__)


@settings(max_examples=50, deadline=None)
@given(status=st.sampled_from(STATUSES), reason=_NOTE)
def test_property_15_admin_model_has_review_fields(status: Status, reason: str | None) -> None:
    row = OrganizationAdminRow(
        id=uuid4(),
        slug="some-slug",
        name="Some name",
        description="",
        category_code="community",
        category_label="Community",
        logo_path=None,
        currency="PKR",
        status=status,
        status_reason=reason,
        created_by=UUID(int=1),
        decided_by=None,
        decided_at=None,
        created_at=_NOW,
        updated_at=_NOW,
    )
    dumped = schemas.admin_model(row).model_dump()
    assert {"status_reason", "created_by", "decided_by"} <= set(dumped)
    assert "is_owner" not in dumped
    assert set(dumped) <= set(OrganizationAdminRow.__dataclass_fields__)
