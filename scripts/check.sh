#!/usr/bin/env bash
# Repository quality gates: frontend, backend, migration naming. Stops at the first failure.
# Starts no server. Placeholder VITE_ values are set only when unset so the build works from a clean checkout.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

export VITE_API_BASE_URL="${VITE_API_BASE_URL:-http://localhost:8000}"
export VITE_SUPABASE_URL="${VITE_SUPABASE_URL:-http://localhost:54321}"
export VITE_SUPABASE_ANON_KEY="${VITE_SUPABASE_ANON_KEY:-placeholder-anon-key}"

if command -v python3 >/dev/null 2>&1; then PY=python3; else PY=python; fi

echo "==> frontend: npm run check"
(cd "$ROOT/frontend" && npm run check)

echo "==> backend: check"
bash "$ROOT/backend/scripts/check.sh"

echo "==> scripts: ruff and pytest (backend environment)"
(cd "$ROOT" && uv run --project backend ruff check scripts/tests \
  && uv run --project backend ruff format --check scripts/tests \
  && uv run --project backend pytest scripts/tests)

echo "==> supabase: migration names"
(cd "$ROOT" && "$PY" scripts/check-migrations.py)

echo "All checks passed."
