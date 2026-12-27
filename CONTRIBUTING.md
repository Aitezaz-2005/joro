# Contributing to Joro

## Branches and commits

- Branch from `main`. Name branches `<type>/<short-description>`, for example `feat/event-registration` or `fix/readiness-timeout`. Types: `feat`, `fix`, `docs`, `chore`, `test`, `refactor`.
- Open a pull request into `main`. CI must pass before merge.
- Write commit messages as `<type>: <summary in imperative mood>`, for example `feat: add organization membership table`. Keep the summary under 72 characters and explain why in the body when it is not obvious.
- Keep one logical change per commit and per pull request.
- Never commit `.env` files or secrets. Use `.env.example` with placeholders only. A hook in `.kiro/hooks/` blocks commits that stage a `.env` file, and CI runs gitleaks.

## Quality gates

Run these before opening a pull request. `scripts/check.ps1` (Windows) or `scripts/check.sh` (Linux, macOS) runs the first four.

| Gate | Command |
|---|---|
| Frontend lint, typecheck, format check, tests, build | `npm run check` in `frontend/` (needs `frontend/.env` from `.env.example`) |
| Backend lint, format check, types, tests | `backend/scripts/check.ps1` or `backend/scripts/check.sh` |
| Script tests | `uv run --project backend pytest scripts/tests` (use `python -m uv` if `uv` is not on PATH) |
| Migration filename check | `python scripts/check-migrations.py` |
| End-to-end smoke test | `npm run test:e2e` in `frontend/` after `npm run build` (CI runs it) |

CI also runs gitleaks, `npm audit`, `pip-audit`, and actionlint. Tests added with a change must cover the positive and the negative case. Features that touch tenant data need authorization and cross-organization isolation tests.

Development servers (`npm run dev`, `uv run uvicorn app.main:app --reload`) are run by you in a separate terminal. Scripts and agents do not start them.

## Dependencies

Ask before adding a dependency. State its purpose and why an approved one does not cover it, then wait for approval. Record every approved dependency in `docs/DEPENDENCIES.md` with a one-line purpose. Do not deviate from the stack in `.kiro/steering/tech.md` without approval.

## Terminology

Use "organization" (not "society" or "club") in code and schema, "cashbook balance" (never "bank balance"), and "development simulation" for any simulated payment provider. See `.kiro/steering/terminology.md`.

## Security

Follow `docs/SECURITY_BASELINE.md`. Authorization is enforced by the backend on every protected operation. `organization_id` is the tenant boundary and must come from the verified token, URL, and database, never from request input.

## GitHub Actions pins

Third-party actions in `.github/workflows/ci.yml` are pinned to full commit SHAs. To update one, change the SHA and the version comment in the workflow together, then update this table and `docs/ACTION_PINS.md`. Dependabot proposes updates weekly.

| Action | Version | Commit SHA |
|---|---|---|
| `actions/checkout` | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `actions/setup-node` | v7.2.0 | `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` |
| `actions/setup-python` | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |
| `actions/upload-artifact` | v7.0.2 | `cf430e030ddbb5b0abf93d22962f4752f3646cd9` |
| `astral-sh/setup-uv` | v10.4.2 | `36300bab3f61b84e19f32b6bd26b7897f3c7e951` |
| `gitleaks/gitleaks-action` | v3.0.0 | `e0c47f4f8be36e29cdc102c57e68cb5cbf0e8d1e` |
| `rhysd/actionlint` (download script) | v1.7.12 | `914e7df21a07ef503a81201c76d2b11c789d3fca` |
