"""The shared envelope fixture used by the frontend round-trip test must match ErrorEnvelope."""

import json
from pathlib import Path

import pytest

from app.core.errors import ErrorEnvelope

FIXTURE = (
    Path(__file__).resolve().parents[3]
    / "frontend"
    / "src"
    / "test"
    / "fixtures"
    / "error-envelopes.json"
)


def _load() -> list[dict[str, object]]:
    data: list[dict[str, object]] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


@pytest.mark.parametrize("raw", _load())
def test_fixture_envelope_round_trips_through_error_envelope(raw: dict[str, object]) -> None:
    envelope = ErrorEnvelope.model_validate(raw)
    dumped = envelope.model_dump(mode="json", exclude_unset=True)
    assert dumped == raw
