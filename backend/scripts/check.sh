#!/usr/bin/env bash
# Backend quality gates. Stops at the first failure. Starts no server.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if command -v uv >/dev/null 2>&1; then
  UV=(uv)
elif command -v python3 >/dev/null 2>&1; then
  UV=(python3 -m uv)
else
  UV=(python -m uv)
fi

run() {
  echo "==> $*"
  "$@"
}

run "${UV[@]}" sync --frozen
run "${UV[@]}" run ruff check .
run "${UV[@]}" run ruff format --check .
run "${UV[@]}" run mypy app
run "${UV[@]}" run pytest
echo "Backend check passed."
