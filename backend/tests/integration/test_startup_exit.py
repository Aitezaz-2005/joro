"""Importing app.main with invalid configuration exits non-zero (Requirements 7.7, 12.4)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
SETTING_NAMES = ("ENVIRONMENT", "DATABASE_URL", "ALLOWED_ORIGINS", "LOG_LEVEL")


def test_import_with_missing_database_url_exits_nonzero(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k not in SETTING_NAMES}
    env["ENVIRONMENT"] = "local"
    env["ALLOWED_ORIGINS"] = "http://localhost:5173"
    env["PYTHONPATH"] = str(BACKEND_DIR)
    # cwd has no .env file, so nothing can supply DATABASE_URL.
    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode != 0
    assert "DATABASE_URL" in result.stderr
    assert "Traceback" not in result.stderr
