# Foundation Report: 02-project-foundation

Evidence for task 10.1 and Requirement 17. All commands ran locally in the agent shell on Windows (PowerShell, Python 3.12.16, Node 24 pin). No dev server, `uvicorn`, `vite preview`, `test:e2e`, `supabase start`, or `supabase db reset` was run.

## 1. Commands run and results

| Command | Result |
|---|---|
| `powershell -File scripts/check.ps1` (root check script) | Exit code 0, "All checks passed." |

The root script runs these steps in order. Each passed.

| Step | Result |
|---|---|
| `npm run check` in `frontend/`: `eslint .` | Pass |
| `tsc -b --noEmit` | Pass |
| `prettier --check .` | All files match Prettier style |
| `vitest run` | 8 test files, 19 tests passed |
| `tsc -b && vite build` | Production build produced (155 modules, `dist/` JS 373 kB, 117.6 kB gzip) |
| `backend/scripts/check.ps1`: `uv sync --frozen` | Pass (61 packages) |
| `ruff check .` | All checks passed |
| `ruff format --check .` | 34 files already formatted |
| `mypy app` | No issues in 14 source files |
| `pytest` | 74 passed, 1 warning (Starlette deprecation about `httpx` and `TestClient` in a property test) |
| `ruff check` and `ruff format --check` on `scripts/tests` | Pass |
| `pytest scripts/tests` | 19 passed (migration names, staged `.env` hook) |
| `python scripts/check-migrations.py` | "Migration filenames OK." |

Non-blocking messages seen in the output:

- Vite warns that `vite.config.ts` imports `./src/lib/env` without a file extension, which `configLoader: 'native'` will reject in a future major version. The build works today.
- The root-level `pytest scripts/tests` run warns that `asyncio_default_fixture_loop_scope` is unset (the root has no pytest config).
- Vitest suggests a performance option for jsdom. No action needed.

## 2. Repository scans

| Scan | Result |
|---|---|
| Product feature routes | `backend/app` contains only `api/health.py`. The route-table test allows only `/health/live`, `/health/ready`, and the framework documentation paths. Frontend routes are `/` and `*` only. |
| Product feature tables | `supabase/migrations/` holds only `.gitkeep`. `supabase/seed.sql` is comment-only. `backend/app/db` has no `Base` and no model. |
| Secret patterns (JWT, `sk_live_`, `sk-`, AWS `AKIA`, `ghp_`, private key blocks, URLs with credentials) over tracked and untracked files, excluding `design/` and lock files | No real secret. The only matches are placeholder database URLs in `backend/.env.example`, `.github/workflows/ci.yml`, and `backend/tests`. |
| `.env` files | `git check-ignore` confirms `frontend/.env`, `backend/.env`, and `.env` are ignored by `.gitignore` line 5 (`**/.env`). `git ls-files` lists no `.env` file. `frontend/.env` exists locally and holds only the three `VITE_` variables (values not printed). |
| `.env.example` files | Present in `frontend/` and `backend/` only. |

The `design/` folder was excluded from the pattern scan because it holds exported HTML with embedded base64 images that produce false matches.

## 3. Fixes made

- `docs/TECH_STACK_AUDIT.md` section 0 listed `.env.example` files among root files. It now says they live in `frontend/` and `backend/` only.

## 4. Open-item confirmations

Recorded in `docs/DEPENDENCIES.md` (task 1.1).

| ID | Confirmed decision |
|---|---|
| OI-1 | Python 3.12 (`.python-version`) |
| OI-2 | Node 24 LTS (`.nvmrc`, `engines.node >=24`) |
| OI-3 | Health paths `/health/live` and `/health/ready`, outside `/api/v1` |
| OI-4 | Spec name `02-project-foundation`; JWT verification moves to `03-identity-tenancy` |
| OI-5 | `pyproject.toml` with `uv.lock` |
| OI-7 | npm |
| OI-8 | mypy |
| OI-9 | Playwright with Chromium only |

Design decisions confirmed: `*` origin rejected in every environment; any `pip-audit` finding fails the audit job unless documented; Playwright `webServer` runs `vite preview` only in CI and in user-run `test:e2e`. Approved dependencies: `hypothesis`, `fast-check`, `uv`, `actionlint`.

## 5. Requirement 17 evidence

| Criterion | Evidence |
|---|---|
| 17.1 Root check script exits 0 | `scripts/check.ps1` exit code 0 (section 1). `scripts/check.sh` is the Linux equivalent and runs in CI through the same underlying commands. It was not run locally. |
| 17.2 Frontend build is the `npm run build` step | `npm run check` ends with `npm run build` (passed). CI job `frontend` runs `npm run check`; the `e2e` job also runs `npm run build`. A failure fails the job. |
| 17.3 Backend start test is the lifespan test | `backend/tests/integration/test_app_http.py::test_lifespan_startup_and_shutdown` drives the ASGI lifespan with the real engine and no connection. `tests/integration/test_startup_exit.py` checks that importing `app.main` with a missing `DATABASE_URL` exits non-zero. Both passed. |
| 17.4 Health endpoint tests | `test_app_http.py` (`test_liveness_makes_no_database_call`, route and 404 tests, route-table tests, docs 404 in production), `tests/property/test_readiness_properties.py` (200 with accepting session, 503 for any failure or timeout), plus envelope, leak, CORS, request ID, and access log property tests. All passed. |
| 17.5 Invalid configuration tests | `backend/tests/unit/test_settings.py`: missing `DATABASE_URL`, invalid `ENVIRONMENT`, invalid `LOG_LEVEL`, wildcard origin in production, non-asyncpg URL, message names the variable and omits the URL value, unknown field rejected, `.env.example` matches `Settings` fields. Property tests in `tests/property/test_settings_*`. All passed. |
| 17.6 CI definition linted | `.github/workflows/ci.yml` job `workflows` runs actionlint v1.7.12 (pinned download script). Not run locally. |
| 17.7 Report written, then stop | This file. |
| 17.8 Stage 0 quality gates | Frontend lint, TypeScript check, tests, backend lint, tests, and migration validation passed locally. Secret scanning and dependency review run in CI only (section 6). A manual pattern scan is in section 2. |

## 6. Items run only by CI (never executed locally)

| CI job | What it runs |
|---|---|
| `e2e` | Install Chromium, `npm run build`, `npm run test:e2e` (Playwright smoke test against `vite preview`), upload report on failure |
| `secrets` | gitleaks scan with full history |
| `audit` | `npm audit --audit-level=high`, `uv export` then `pip-audit` |
| `workflows` | actionlint |
| `scripts/check.sh` and `backend/scripts/check.sh` | Bash variants of the check scripts (CI backend job uses `backend/scripts/check.sh`) |

The local `npm audit` and `pip-audit` results are therefore unknown. The first CI run may report findings.

## 7. Frontend dependencies still needing approval

From `docs/DEPENDENCIES.md`, "Needs approval". They are installed and the lock file is committed. Confirm or reject each.

- `@hookform/resolvers`
- `class-variance-authority`, `clsx`, `tailwind-merge`, `@radix-ui/react-slot` (support packages for the shadcn/ui Button)
- `@testing-library/dom` (peer of `@testing-library/react`)
- `@vitejs/plugin-react`, `@tailwindcss/vite`
- `jsdom`
- `eslint`, `@eslint/js`, `typescript-eslint`, `eslint-plugin-react`, `eslint-plugin-react-hooks`, `globals`, `eslint-config-prettier`
- `prettier`
- `@types/react`, `@types/react-dom`, `@types/node`

CI tool still marked pending in the architecture documents: gitleaks (`gitleaks/gitleaks-action`).

## 8. Skipped or not verified

- Playwright smoke test, gitleaks, `npm audit`, `pip-audit`, actionlint, and the Bash check scripts: CI only.
- Dev servers, `supabase start`, `supabase db reset`: forbidden in the agent shell. Commands for the user are in `README.md`.
- Real database connectivity: readiness is tested with fake sessions only.
- A clean-checkout run (fresh clone, `npm ci`, `uv sync`) was not done. The check ran in the existing working tree with installed dependencies.
- Nothing is committed to git. All foundation files are untracked or modified in the working tree.
