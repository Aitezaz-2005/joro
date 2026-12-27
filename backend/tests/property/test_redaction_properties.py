"""Property 9: Redaction removes secrets at any depth."""

from __future__ import annotations

import json
import string
from typing import Any

import structlog
from hypothesis import given, settings
from hypothesis import strategies as st

from app.core.logging import REDACTED, REDACTED_KEYS, redact_processor

# Disjoint alphabets (digits vs letters) rule out accidental collisions between
# secret and plain values.
secret_values = st.text(alphabet=string.digits, min_size=16, max_size=32)
plain_values = st.text(alphabet=string.ascii_letters, min_size=16, max_size=32)

redacted_keys = st.sampled_from(sorted(REDACTED_KEYS)).flatmap(
    lambda key: st.builds(
        lambda flips: "".join(c.upper() if f else c for c, f in zip(key, flips, strict=True)),
        st.lists(st.booleans(), min_size=len(key), max_size=len(key)),
    )
)
plain_keys = st.text(alphabet=string.ascii_lowercase + "_", min_size=1, max_size=12).filter(
    lambda k: k.lower() not in REDACTED_KEYS and k != "event"
)


def _containers(children: st.SearchStrategy[Any]) -> st.SearchStrategy[Any]:
    entry = st.one_of(
        st.tuples(redacted_keys, secret_values),
        st.tuples(plain_keys, children),
    )
    return st.one_of(
        st.lists(entry, max_size=4).map(dict),
        st.lists(children, max_size=4),
        st.lists(children, max_size=4).map(tuple),
    )


payloads = st.recursive(plain_values, _containers, max_leaves=15)


def _secrets_and_plain(value: Any, secrets: list[str], plain: list[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower() in REDACTED_KEYS:
                secrets.append(item)
            else:
                _secrets_and_plain(item, secrets, plain)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _secrets_and_plain(item, secrets, plain)
    else:
        plain.append(value)


def _count_redacted(value: Any) -> int:
    if isinstance(value, dict):
        return sum(
            1 if v == REDACTED and k.lower() in REDACTED_KEYS else _count_redacted(v)
            for k, v in value.items()
        )
    if isinstance(value, (list, tuple)):
        return sum(_count_redacted(item) for item in value)
    return 0


@settings(max_examples=100)
@given(payload=payloads, top_secret=secret_values, top_key=redacted_keys)
def test_redaction_removes_secrets_at_any_depth(
    payload: Any, top_secret: str, top_key: str
) -> None:
    """**Validates: Requirements 10.5, 10.7**"""
    secrets: list[str] = [top_secret]
    plain: list[str] = []
    _secrets_and_plain(payload, secrets, plain)

    event = {"event": "test_event", top_key: top_secret, "payload": payload}
    redacted = redact_processor(None, "info", event)
    rendered = str(structlog.processors.JSONRenderer()(None, "info", redacted))

    for secret in secrets:
        assert secret not in rendered
    assert rendered.count(REDACTED) == len(secrets)
    assert _count_redacted(redacted) == len(secrets)

    # Non-redacted keys keep their values.
    for value in plain:
        assert value in rendered
    parsed = json.loads(rendered)
    assert parsed["event"] == "test_event"
