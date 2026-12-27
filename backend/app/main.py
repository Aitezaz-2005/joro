"""ASGI entry point. Invalid configuration prints variable names only and exits with code 1."""

from __future__ import annotations

import sys

from app.core.settings import SettingsError, load_settings
from app.factory import create_app

try:
    app = create_app(load_settings())
except SettingsError as _exc:
    for _name, _reason in zip(_exc.fields, _exc.reasons, strict=True):
        sys.stderr.write(f"Invalid configuration: {_name} {_reason}\n")
    raise SystemExit(1) from None
