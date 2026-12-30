"""Smoke test for a running backend. Standard library only.

Usage::

    python scripts/smoke_test.py https://<your-service>.onrender.com

Checks /health/live, /health/ready, the public events list, and that a protected endpoint
(/api/v1/me) answers 401 without a token. Exit code 0 means all passed. A free Render service
sleeps when idle, so the first request can take about a minute; the timeout allows for that.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

TIMEOUT_SECONDS = 90


def get(url: str) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def run(base: str) -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str) -> None:
        results.append((name, ok, detail))

    status, _ = get(f"{base}/health/live")
    check("GET /health/live is 200", status == 200, f"status {status}")

    status, _ = get(f"{base}/health/ready")
    check("GET /health/ready is 200", status == 200, f"status {status}")

    status, body = get(f"{base}/api/v1/public/events?limit=5")
    detail = f"status {status}"
    ok = status == 200
    if ok:
        try:
            ok = isinstance(json.loads(body), dict)
        except ValueError:
            ok = False
            detail += ", body is not JSON"
    check("GET /api/v1/public/events is 200 JSON", ok, detail)

    status, _ = get(f"{base}/api/v1/me")
    check("GET /api/v1/me without a token is 401", status == 401, f"status {status}")
    return results


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].startswith(("https://", "http://")):
        print("usage: python scripts/smoke_test.py <backend base URL>", file=sys.stderr)
        return 2
    base = sys.argv[1].rstrip("/")
    try:
        results = run(base)
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"FAIL cannot reach {base}: {type(exc).__name__}", file=sys.stderr)
        return 1
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name} ({detail})")
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
