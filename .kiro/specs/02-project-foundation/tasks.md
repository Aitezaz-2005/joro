# Implementation Plan: 02-project-foundation

## Overview

This plan builds the Joro repository foundation: monorepo layout, runnable FastAPI backend (Python) and React frontend (TypeScript), Supabase migration workspace, test tooling, check scripts, CI, and setup documentation. It adds no Product_Feature code, schema, route, or screen.

Task 1 is a gate. No dependency is installed and no file is created until the user approves the unapproved dependencies and confirms OI-1 to OI-5. The agent never starts a dev server (`npm run dev`, `uvicorn`, `vite preview`) and never runs `npm run test:e2e`, `supabase start`, or `supabase db reset`. Those commands are written into the README for the user and run by CI.

## Tasks

- [x] 1. Obtain approvals and confirm open items (gate before any file or dependency is added)
  - [x] 1.1 Ask the user to approve dependencies and confirm OI-1 to OI-5, then record the answers
    - Use the `user_input` tool. Do not install, scaffold, or create other files until the user answers.
    - Ask for approval of each dependency not in ADR-013: `hypothesis` (backend dev, property tests), `fast-check` (frontend dev, property tests), `uv` (backend lock file tool, tied to OI-5), and `actionlint` (CI workflow lint).
    - Ask for confirmation of OI-1 (Python minor version, recommendation 3.12), OI-2 (Node LTS major; read the release schedule at `nodejs.org` and propose the current LTS major, not local Node 26), OI-3 (health paths `/health/live` and `/health/ready`, outside `/api/v1`), OI-4 (spec name `02-project-foundation`, JWT verification moves to `03-identity-tenancy`), and OI-5 (`pyproject.toml` with `uv.lock`, or another tool).
    - Ask for confirmation of the design decisions flagged in the design: `*` origin rejected in every environment, any `pip-audit` finding fails the audit job unless documented, and the Playwright `webServer` running `vite preview` only in CI and in user-run `test:e2e`.
    - Also confirm the assumed OI-7 (npm), OI-8 (mypy), and OI-9 (Chromium only).
    - Record the answers: update the assumptions table and add a pin table in `design.md`, and create `docs/DEPENDENCIES.md` with the approval record and one-line purposes for the approved dependencies.
    - If the user rejects or changes an item, apply the file-impact list in the design's assumptions table and return to design or requirements if needed.
    - _Requirements: 2.1, 2.2, 2.4, 2.6, 2.7, 6.7, 11.1, 14.6_

- [x] 2. Repository root scaffolding and Supabase workspace
  - [x] 2.1 Create root configuration files and directory placeholders
    - Create `.gitignore` (ignore `.env` and `.env.*` but not `.env.example`, `node_modules/`, Python virtual environments, Python and tool caches, build output, test reports, Playwright artifacts), `.editorconfig` (UTF-8, LF, final newline, indent per file type), `.nvmrc` and `.python-version` with the confirmed pins.
    - Add `.gitkeep` files to `.kiro/hooks/` and `.github/workflows/` only where the directory would otherwise be empty.
    - Do not modify existing files in `docs/`, `design/`, `.kiro/specs/`, or `.kiro/steering/` in this task.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 2.2_

  - [x] 2.2 Create the Supabase workspace and the migration naming check
    - Create `supabase/config.toml`, `supabase/seed.sql` (comment only, no business data), and `supabase/migrations/.gitkeep`. Create no Alembic configuration and no migration.
    - Create `scripts/check-migrations.py` using only the Python standard library. It accepts `supabase/migrations/*.sql` names matching `^\d{14}_[a-z0-9_]+\.sql$`, ignores `.gitkeep`, passes when the directory holds no migration, and exits non-zero with the offending filenames otherwise. Expose the name check as an importable function.
    - _Requirements: 11.6, 11.7, 11.8, 11.9, 1.5_

  - [x]* 2.3 Write property test for the migration filename check
    - Create `scripts/tests/test_check_migrations.py` with Hypothesis.
    - **Property 11: Migration filename check**
    - **Validates: Requirements 11.9**

- [x] 3. Backend foundation (Python, FastAPI, Pydantic v2, SQLAlchemy 2 async)
  - [x] 3.1 Set up the backend project and test tooling
    - Create `backend/pyproject.toml` with the confirmed `requires-python`, runtime and dev dependency groups, Ruff (rules `E, F, I, B, UP, S, ASYNC, SIM, RUF`, line length 100), mypy strict for `app`, and Pytest (`asyncio_mode = "auto"`, `testpaths = ["tests"]`). Generate `backend/uv.lock` with the approved tool.
    - Runtime: `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `sqlalchemy[asyncio]`, `asyncpg`, `structlog`. Dev: `pytest`, `pytest-asyncio`, `httpx`, `ruff`, `mypy`, `hypothesis` (if approved), `pip-audit`. Add no other dependency without approval.
    - Create `backend/.env.example` (`ENVIRONMENT`, `DATABASE_URL`, `ALLOWED_ORIGINS=http://localhost:5173`, `LOG_LEVEL`, one-line comments, placeholders only) and the package skeleton `backend/app/__init__.py`, `core/`, `db/`, `api/`, plus `backend/tests/{unit,property,integration}/` with `conftest.py` providing a valid test settings fixture and fake session factories.
    - _Requirements: 2.3, 2.4, 2.5, 8.6, 12.1, 12.2, 12.6, 13.1, 13.2, 13.3, 13.4_

  - [x] 3.2 Implement settings validation in `app/core/settings.py`
    - Implement `Environment`, `LogLevel`, frozen `Settings` (`extra="forbid"`, `DATABASE_URL` as `SecretStr`, `ALLOWED_ORIGINS` as `NoDecode` tuple), `SettingsError`, `parse_origins`, `validate_origin`, `load_settings`, `masked_dump`, and `parse_masked`.
    - Enforce the asyncpg URL prefix, origin shape (scheme, host, optional port, no path, no trailing slash), rejection of `*` in every environment, and the production `http` rule. Build `SettingsError` from field names and fixed reasons only, never from input values.
    - Do not add `SUPABASE_SERVICE_ROLE_KEY`.
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 13.6_

  - [x]* 3.3 Write property test for settings validation
    - Create `backend/tests/property/test_settings_properties.py`.
    - **Property 1: Settings accept valid input and reject invalid input by name**
    - **Validates: Requirements 7.2, 7.3, 7.4, 7.5, 7.6, 7.8, 7.9**

  - [x]* 3.4 Write property test for secret-free settings errors
    - Create `backend/tests/property/test_settings_secret_properties.py`.
    - **Property 2: Settings errors never contain secret values**
    - **Validates: Requirements 7.7**

  - [x]* 3.5 Write property test for the masked settings round trip
    - Create `backend/tests/property/test_settings_roundtrip_properties.py`.
    - **Property 3: Masked settings round trip**
    - **Validates: Requirements 7.11**

  - [x]* 3.6 Write unit tests for configuration cases
    - Create `backend/tests/unit/test_settings.py` with one test per case: missing `DATABASE_URL`, invalid `ENVIRONMENT`, invalid `LOG_LEVEL`, wildcard `ALLOWED_ORIGINS` in production, non-asyncpg `DATABASE_URL`, and a test that the failure message names the variable and omits the supplied `DATABASE_URL`.
    - Add the `extra="forbid"` test (unknown field raises) and the check that every `Settings` field appears in `backend/.env.example` and every variable in the file is a `Settings` field.
    - Add the subprocess test that importing `app.main` with a missing `DATABASE_URL` exits non-zero before serving (written after task 3.14 exists; keep it in `backend/tests/integration/test_startup_exit.py`).
    - _Requirements: 7.6, 7.7, 7.10, 12.4, 13.7_

  - [x] 3.7 Implement the Request ID middleware in `app/core/request_id.py`
    - Implement `REQUEST_ID_HEADER`, `request_id_var`, `resolve_request_id`, and a pure ASGI `RequestIdMiddleware` that sets `scope["state"]["request_id"]`, the context variable, and the structlog contextvars binding, and adds `X-Request-ID` to `http.response.start`. Pass lifespan scopes through.
    - _Requirements: 6.10, 9.6_

  - [x]* 3.8 Write property test for request ID resolution
    - Create `backend/tests/property/test_request_id_properties.py`.
    - **Property 4: Request ID resolution**
    - **Validates: Requirements 6.10**

  - [x] 3.9 Implement the error envelope and handlers in `app/core/errors.py`
    - Implement `ErrorDetail`, `ErrorBody`, `ErrorEnvelope` (all `extra="forbid"`), `AppError`, `STATUS_CODE_MAP`, `code_for_status`, `build_envelope`, and `register_error_handlers`.
    - Register handlers for `AppError`, `RequestValidationError` (keep only `loc` and `msg`, drop `input`, `ctx`, `url`), Starlette `HTTPException` (fixed message per status, keep exception headers such as `Allow`), and `Exception` (500, generic message, log with request ID, read the ID from `scope["state"]`, set the `X-Request-ID` header on the response).
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7, 9.8_

  - [x] 3.10 Implement structured logging in `app/core/logging.py`
    - Implement `REDACTED_KEYS`, `REDACTED`, recursive `redact` (exact case-insensitive key match over dicts, lists, tuples), `redact_processor`, `configure_logging` (structlog with contextvars merge, UTC `timestamp`, `level`, redaction before rendering, JSON renderer, console renderer allowed only when `ENVIRONMENT` is `local`), and a pure ASGI `AccessLogMiddleware` that logs one `request_completed` entry with `method`, route path template (or `unmatched`), `status`, and `duration_ms`.
    - Never read bodies, the query string, or the `Authorization` header.
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6_

  - [x]* 3.11 Write property test for redaction
    - Create `backend/tests/property/test_redaction_properties.py` with recursive generators.
    - **Property 9: Redaction removes secrets at any depth**
    - **Validates: Requirements 10.5, 10.7**

  - [x] 3.12 Implement CORS in `app/core/cors.py`
    - Implement `add_cors(app, settings)` with the exact origins from settings, `allow_credentials=False`, methods `GET, POST, PATCH, PUT, DELETE, OPTIONS`, headers `Authorization, Content-Type, X-Request-ID`, and `expose_headers=["X-Request-ID"]`.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.7_

  - [x] 3.13 Implement the async database layer in `app/db/`
    - Implement `build_engine` (`pool_pre_ping=True`, `statement_cache_size=0`, `prepared_statement_cache_size=0`), `build_session_factory`, and the `get_session` dependency (one transaction per request, commit on success, rollback on exception) in `app/db/engine.py` and `app/db/session.py`.
    - Add no `Base` and no model for a Product_Feature table. Engine creation must not connect.
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5_

  - [x] 3.14 Implement health routes, app factory, and entry point
    - Implement `app/api/health.py` (`GET /health/live` returns `{"status": "ok"}` with no database call; `GET /health/ready` opens its own session inside a `try`, runs `SELECT 1` under `asyncio.timeout(2)`, maps any failure to `AppError(503, "service_unavailable", ...)`, logs only the exception class name). Use single-field response models.
    - Implement `app/factory.py` `create_app(settings, *, session_factory=None)`: lifespan builds and disposes the engine (skipped when a factory is injected), docs and OpenAPI routes disabled in `production`, error handlers registered, health router mounted at the root (no `/api/v1` router), middleware added so CORS is outermost, then RequestId, then AccessLog.
    - Implement `app/main.py` exposing `app = create_app(load_settings())`, catching `SettingsError`, writing one stderr line per invalid variable, and exiting with code 1.
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 7.6, 11.2_

  - [x]* 3.15 Write property test for CORS origin echo
    - Create `backend/tests/property/test_cors_properties.py` using `httpx.AsyncClient` with `ASGITransport`.
    - **Property 5: CORS origin echo**
    - **Validates: Requirements 8.1, 8.3, 8.4, 8.7**

  - [x]* 3.16 Write property test for the error envelope
    - Create `backend/tests/property/test_error_envelope_properties.py`.
    - **Property 6: Every error response is a valid envelope with the request ID**
    - **Validates: Requirements 9.1, 9.3, 9.6, 9.8**

  - [x]* 3.17 Write property test for error response leakage
    - Create `backend/tests/property/test_error_leak_properties.py` using marker-prefixed strings of at least 8 characters.
    - **Property 7: Error responses leak nothing**
    - **Validates: Requirements 9.2, 9.4, 9.5, 6.6**

  - [x]* 3.18 Write property test for readiness failures
    - Create `backend/tests/property/test_readiness_properties.py` with fake sessions that raise generated exception types or sleep past 2 seconds.
    - **Property 8: Readiness maps any database failure to 503**
    - **Validates: Requirements 6.3, 6.4**

  - [x]* 3.19 Write property test for access log content
    - Create `backend/tests/property/test_access_log_properties.py` capturing log output.
    - **Property 10: Access logs exclude request content**
    - **Validates: Requirements 10.4, 10.6**

  - [x]* 3.20 Write backend unit and integration tests
    - Create tests in `backend/tests/unit/` and `backend/tests/integration/` for: liveness response without a database call, readiness 200 with a fake session, readiness 503 when the fake session raises, 404 and 405 and 422 and 500 envelopes, documentation routes returning the 404 envelope in `production`, the route-table test (only the two health paths plus `/openapi.json`, `/docs`, `/docs/oauth2-redirect`, `/redoc`), the ASGI lifespan startup and shutdown test, CORS methods, headers, and preflight, `get_session` commit and rollback with a fake factory, engine `connect_args` including `statement_cache_size=0`, and log line fields (`timestamp` in UTC, `level`, `event`, `request_id`).
    - All tests need no network and no database.
    - _Requirements: 6.2, 6.3, 6.4, 6.8, 6.9, 8.2, 8.5, 9.1, 9.2, 9.4, 10.3, 11.3, 11.4, 12.3, 12.5, 12.6, 12.7_

- [x] 4. Checkpoint - Backend complete
  - Run `ruff check`, `ruff format --check`, `mypy app`, and `pytest` in `backend/`. Ensure all tests pass, ask the user if questions arise.

- [x] 5. Frontend foundation (React, Vite, TypeScript)
  - [x] 5.1 Scaffold the frontend project and test tooling
    - Create `frontend/` with Vite, React, strict TypeScript (`strict`, `noUncheckedIndexedAccess`, `noUnusedLocals`), React Router, TanStack Query, React Hook Form, Zod, `@hookform/resolvers`, Tailwind CSS, ESLint (TypeScript and React) with Prettier and no rule conflicts, Vitest with jsdom and React Testing Library, Playwright, and `fast-check` (if approved). Commit `package-lock.json`. Add no other dependency without approval.
    - Set `engines.node` to the confirmed pin. Add scripts `lint`, `typecheck`, `format`, `format:check`, `test` (`vitest run`), `test:e2e`, `build`, and `check` (lint, typecheck, format:check, test, build in order).
    - Create `frontend/.env.example` with `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` (placeholders, comments) and `src/test/setup.ts`.
    - Document each added dependency in `docs/DEPENDENCIES.md`.
    - _Requirements: 2.2, 2.3, 2.5, 3.1, 3.5, 3.7, 4.1, 4.6, 4.7, 13.1, 13.2, 13.3, 13.5, 15.1, 15.2_

  - [x] 5.2 Implement environment validation in `src/lib/env.ts`
    - Implement the strict Zod schema for the three `VITE_` variables, `EnvError` with a `variables` list, `parseEnv` (picks only the three keys, message names variables and never values), and `export const env`. Add a Vite plugin hook in `vite.config.ts` that validates the loaded env at build and server start.
    - _Requirements: 3.7, 3.8, 3.10_

  - [x]* 5.3 Write property test for environment validation
    - Create `frontend/src/lib/env.property.test.ts` with fast-check.
    - **Property 12: Frontend environment validation names invalid variables**
    - **Validates: Requirements 3.8**

  - [x] 5.4 Implement the API client in `src/lib/api/`
    - Implement `errors.ts` (`ErrorEnvelope` Zod schema, `ApiError`, `parseErrorEnvelope`, `apiErrorFromEnvelope`, `envelopeFromApiError`), `client.ts` (`createApiClient` with `credentials: "omit"`, JSON content type only with a body, bearer token only when supplied, 10 second timeout through `AbortController`, `network_error` with status 0, `unexpected_response` for non-envelope non-2xx and non-JSON 2xx), and `health.ts` (`healthLiveSchema`, `checkLiveness` calling `/health/live`).
    - Add no function that targets a Product_Feature route. Note in `frontend/README` content (created in task 9.1 docs) that OpenAPI type generation is deferred.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.9, 5.10_

  - [x]* 5.5 Write property test for API client request shape
    - Create `frontend/src/lib/api/client.request.property.test.ts` with a fake `fetch`.
    - **Property 13: API client request shape**
    - **Validates: Requirements 5.1, 5.2, 5.3**

  - [x]* 5.6 Write property test for API client error mapping
    - Create `frontend/src/lib/api/client.errors.property.test.ts`.
    - **Property 14: API client error mapping**
    - **Validates: Requirements 5.4, 5.5**

  - [x]* 5.7 Write property test for the error envelope round trip
    - Create `frontend/src/lib/api/errors.property.test.ts`. Use a shared JSON fixture that the backend envelope test can also read.
    - **Property 15: Error envelope round trip**
    - **Validates: Requirements 5.8**

  - [x] 5.8 Implement the application shell
    - Create `main.tsx` (QueryClientProvider and RouterProvider), `router.tsx` (`/` and `*`), `lib/query-client.ts`, `lib/utils.ts`, `routes/home.tsx` (heading "Joro" and one placeholder sentence), `routes/not-found.tsx` (link home with a shadcn/ui `Button`), and `lib/example-schema.ts` (`name`, `message`, imported by tests only).
    - Initialize shadcn/ui on Radix with `components.json` and add only the components these routes use. Apply the Tailwind setup. Include loading-free, product-free placeholder content only.
    - _Requirements: 3.2, 3.3, 3.4, 3.5, 3.6, 3.9, 3.10_

  - [x] 5.9 Configure Playwright
    - Create `frontend/playwright.config.ts` with the Chromium project only, `webServer` running `vite preview` on the built app, and HTML report output. Create `frontend/e2e/smoke.spec.ts` that loads the home route and asserts the "Joro" heading.
    - Do not run `test:e2e` from the agent shell.
    - _Requirements: 4.4, 4.5, 4.6_

  - [x]* 5.10 Write frontend unit and component tests
    - Create tests beside sources: app renders "Joro" and the placeholder sentence at `/`, unknown path renders the not-found route, example Zod schema accepts valid input and rejects invalid input with field-level errors, API client `network_error` for failure and timeout, `checkLiveness` calls `/health/live` and parses the body, and a static test that nothing under `lib/api` references a Product_Feature route.
    - _Requirements: 3.4, 4.2, 4.3, 5.6, 5.7, 5.9_

  - [x]* 5.11 Write the Playwright smoke test assertions
    - Confirm `e2e/smoke.spec.ts` asserts the placeholder home content and that the CI job uploads the report on failure. Written only; run by CI and by the user.
    - _Requirements: 4.4, 16.8_

- [x] 6. Checkpoint - Frontend complete
  - Run `npm ci`, `npm run lint`, `npm run typecheck`, `npm run format:check`, `npm test`, and `npm run build` in `frontend/`. Ensure all tests pass, ask the user if questions arise.

- [x] 7. Check scripts and commit hook
  - [x] 7.1 Create the check scripts
    - Create `backend/scripts/check.ps1` and `check.sh` (`uv sync --frozen`, `ruff check .`, `ruff format --check .`, `mypy app`, `pytest`, stop on first failure).
    - Create `scripts/check.ps1` and `check.sh` that run `npm run check` in `frontend/`, the backend check, and `python scripts/check-migrations.py`, and exit non-zero on the first failure. Use commands that exist on Windows PowerShell and on the Linux runner. Start no server.
    - _Requirements: 15.2, 15.3, 15.4, 15.5, 15.6, 17.1_

  - [x] 7.2 Create the staged `.env` hook
    - Create `.kiro/hooks/block-staged-env.json` (v1 hook, `PreToolUse` on the shell tool) plus a small script that, for a `git commit` command, reads `git diff --cached --name-only` and exits with code 2 when a name matches `(^|/)\.env($|\.(?!example$))`. Allow `.env.example`.
    - Place the matching function where a backend or script test can import it.
    - _Requirements: 13.9, 14.7_

  - [x]* 7.3 Write the hook pattern test
    - Create `scripts/tests/test_block_staged_env.py`: `.env`, `.env.local`, and `frontend/.env.production` are blocked, `.env.example` and `backend/.env.example` are allowed.
    - _Requirements: 13.9_

- [x] 8. Continuous integration
  - [x] 8.1 Create the CI workflow and Dependabot configuration
    - Create `.github/workflows/ci.yml` with triggers `pull_request` and `push` to `main`, `permissions: contents: read`, concurrency cancel, `timeout-minutes` per job, and jobs `frontend`, `e2e` (install Chromium, build, `npm run test:e2e`, upload `playwright-report/` on failure), `backend`, `supabase`, `secrets` (gitleaks, `fetch-depth: 0`), `audit` (`npm audit --audit-level=high`, `uv export` then `pip-audit`), and `workflows` (actionlint).
    - The frontend, backend, and supabase jobs call the same scripts as the check scripts. Use the version pins from `.nvmrc` and `.python-version`. Provide placeholder values only for `ENVIRONMENT`, `DATABASE_URL`, `ALLOWED_ORIGINS`, and the `VITE_` variables. Reference no `secrets.*`. Pin each third-party action to a full commit SHA and note the version for each in `CONTRIBUTING.md`. No deploy step and no hosted Supabase migration.
    - Create `.github/dependabot.yml` for `npm` (`/frontend`), `pip` (`/backend`), and `github-actions` (`/`), weekly.
    - _Requirements: 2.1, 2.2, 13.8, 15.7, 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.9, 17.2, 17.6_

- [x] 9. Documentation and steering updates
  - [x] 9.1 Write `README.md` and `CONTRIBUTING.md`
    - Replace the one-line `README.md` with: project description, repository layout, prerequisites with pins, first-time setup for frontend, backend, and Supabase workspace, check commands, env files, a note that `/health/*` lives outside `/api/v1` and `VITE_API_BASE_URL` is the server root, a note that OpenAPI type generation is deferred, a statement that the service-role key is backend-only and added by a later spec, and the dev server, `supabase start`, and `supabase db reset` commands as user-run commands in a separate terminal.
    - Use "organization", "cashbook balance", and "development simulation" consistently.
    - Create `CONTRIBUTING.md` with branch and commit conventions, quality gates, the ask-before-adding-a-dependency rule, and the table of pinned action versions.
    - _Requirements: 5.10, 11.10, 13.6, 14.1, 14.2, 14.3, 14.4, 16.5_

  - [x] 9.2 Update planning documents and steering
    - Update `.kiro/steering/tech.md` to mark P-1, P-2, P-8 items and the confirmed Python and Node pins resolved. Keep all four steering files.
    - Update `docs/ARCHITECTURE.md` and `docs/API_PLAN.md` to `/health/live` and `/health/ready`. Update `docs/IMPLEMENTATION_HANDOFF.md` to list `02-project-foundation` in place of `02-foundation-ci` and move the JWT skeleton to `03-identity-tenancy`. Update `docs/TECH_STACK_AUDIT.md` with the new repository state.
    - Make only these edits; keep other content unchanged.
    - _Requirements: 1.4, 14.5, 14.6_

  - [x] 9.3 Finalize `docs/DEPENDENCIES.md`
    - List every dependency actually installed in `frontend/` and `backend/`, plus `uv` and `actionlint` and gitleaks, each with a one-line purpose and the approval source (ADR-013 or the task 1.1 record). Confirm nothing outside the approved set was added.
    - _Requirements: 2.6, 2.7_

- [x] 10. Final verification and report
  - [x] 10.1 Run the quality gates and write `docs/FOUNDATION_REPORT.md`
    - Run the root check script (frontend check, backend check, migration check) from the agent shell. Do not run `npm run dev`, `uvicorn`, `vite preview`, `npm run test:e2e`, `supabase start`, or `supabase db reset`. Report the e2e, gitleaks, audit, and actionlint jobs as CI-run.
    - Write `docs/FOUNDATION_REPORT.md` with each command run and its result, the open-item confirmations, and anything skipped. Then stop for review.
    - _Requirements: 17.1, 17.2, 17.3, 17.4, 17.5, 17.7, 17.8_

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP.
- Task 1.1 blocks everything else. Do not add a dependency that the user has not approved.
- Each task references specific requirements for traceability.
- Property tests validate the 15 correctness properties in `design.md`. Unit tests cover examples and edge cases.
- No task starts a long-running server. Commands for the user appear only in `README.md`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["2.1", "2.2"] },
    { "id": 2, "tasks": ["2.3", "3.1", "5.1"] },
    { "id": 3, "tasks": ["3.2", "3.7", "5.2", "5.4"] },
    { "id": 4, "tasks": ["3.3", "3.4", "3.5", "3.6", "3.8", "3.9", "3.10", "3.12", "3.13", "5.3", "5.5", "5.6", "5.7", "5.8"] },
    { "id": 5, "tasks": ["3.11", "3.14", "5.9", "5.10"] },
    { "id": 6, "tasks": ["3.15", "3.16", "3.17", "3.18", "3.19", "3.20", "5.11"] },
    { "id": 7, "tasks": ["7.1", "7.2"] },
    { "id": 8, "tasks": ["7.3", "8.1"] },
    { "id": 9, "tasks": ["9.1", "9.2", "9.3"] },
    { "id": 10, "tasks": ["10.1"] }
  ]
}
```
