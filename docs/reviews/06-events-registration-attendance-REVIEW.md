# Review: `06-events-registration-attendance`

Scope: `.kiro/specs/06-events-registration-attendance/tasks.md` (Requirements 1 to 26). Branch `feature/06-events-registration-attendance`. This review records what was and was not verified on 2026-12-29 against the working tree at commit `a737015`. Anything not listed as run was not run. No result below is inferred.

## Verdict: **PASS, with conditions**

The task 19.1 rule is BLOCKED if a Critical or High finding is open, any test was skipped, any required test is missing, or the U-1 packages were not reviewed. None of these holds:

| Condition | Status |
|---|---|
| No Critical or High finding open | Holds. The open findings are Medium or Low (see Findings). |
| No test skipped | Holds. Backend: 0 skipped of 1067. Frontend vitest: 0 skipped of 415. |
| No required test missing | Holds. Every test task (2.3 to 2.5, 5.6 to 5.10, 8.1 to 8.21, 13.1 to 13.10, 16.1) has its file. The Playwright flow (16.1) is written but was not executed (F-1). |
| U-1 packages reviewed | Holds. `qrcode.react` 4.2.0 (ISC) and `jsqr` 1.4.0 (Apache-2.0) were added with U-1 approval. `npm audit` reports 0 vulnerabilities. |

Conditions on the PASS: the frontend `npm run check` does not pass as a whole, because Prettier fails on the Stage 5 file `src/routes/roles.tsx` (F-2). One backend run and one frontend run each had a single failure that did not repeat (F-3, F-4). The Playwright flow has not run (F-1).

## Results

Backend commands ran from `backend/` with `backend/.venv` and `JORO_TEST_DATABASE_URL` set in the process environment to a local PostgreSQL on `127.0.0.1:5432`, database `joro_test`. Frontend commands ran from `frontend/`.

| Gate | Command | Result |
|---|---|---|
| Test database rebuild | `python scripts/setup_test_db.py --recreate` | Pass. Applied the bootstrap and all five migrations, including `20250101000400_events_registration_attendance.sql`. |
| Backend lint | `ruff check` | Pass (`All checks passed!`) |
| Backend format | `ruff format --check` | Pass (143 files already formatted) |
| Backend types | `mypy app` | Pass (no issues in 63 source files) |
| Migration naming | `python ../scripts/check-migrations.py` | Pass (`Migration filenames OK.`) |
| Backend tests, run 1 | `pytest -q --tb=short -rs` | **1 failed, 1066 passed, 0 skipped** (590 s). The failing test name was not captured (F-3). |
| Backend tests, run 2 | `pytest -q --tb=short -rfEs -p no:cacheprovider` | **1067 passed, 0 failed, 0 skipped** (1340 s). 1 warning: Starlette deprecation of `httpx` with `TestClient`. |
| Backend dependency audit | `.venv/Scripts/pip-audit` | Pass (`No known vulnerabilities found`). Run against the installed virtual environment, not the CI form (`uv run --frozen pip-audit --requirement ...`). `uv` is not on the PATH of this machine. |
| Frontend lint | `npm run lint` (`eslint .`) | Pass (exit 0) |
| Frontend types | `npm run typecheck` (`tsc -b --noEmit`) | Pass (exit 0) |
| Frontend format | `npx prettier --check .` | **Fail** (exit 1). One file: `src/routes/roles.tsx` (Stage 5, F-2). |
| Frontend tests, full | `npx vitest run --maxWorkers=2` | **1 failed, 414 passed, 0 skipped**, 29 files (387 s). The failure is a 5000 ms timeout in `src/components/__tests__/app-shell.test.tsx` (F-4). |
| Frontend tests, rerun of that file | `npx vitest run src/components/__tests__/app-shell.test.tsx` | 12 passed, 0 failed |
| Frontend build | `npm run build` | Not run as a separate step |
| Frontend dependency audit | `npm audit` | Pass (`found 0 vulnerabilities`) |
| Playwright, mocked API | `npm run test:e2e` | **Not run** |
| Playwright, real stack | `npm run test:e2e:integration` | **Not run.** It needs a running Backend, frontend, and test database. |
| Secret scan | gitleaks | **Not run** locally. `gitleaks` is not installed here. CI runs `gitleaks/gitleaks-action`. |
| Applied migrations unchanged | `git diff --stat -- supabase/migrations` | No diff in the working tree. `20250101000300_membership_rbac.sql` was edited in place by commit `e2cd5f8` before this spec (see Decisions). |

### Test counts per layer (backend, from `pytest --collect-only`)

| Layer (`backend/tests/`) | All tests | Of which this spec (`test_events_*`) |
|---|---|---|
| `api/` | 261 | 261 |
| `concurrency/` | 7 | 7 |
| `db/` | 129 | 129 |
| `integration/` | 261 | 0 |
| `property/` | 257 | 21 |
| `unit/` | 152 | 71 |
| **Total** | **1067** | **487** |

Frontend: 415 vitest tests in 29 files. The new frontend files are listed below.

## New tests by file

Backend (collected test count per file):

| File | Tests | Task |
|---|---|---|
| `db/test_events_migration.py` | 9 | 2.3 |
| `db/test_events_constraints.py` | 91 | 2.4 |
| `db/test_events_rls.py` | 29 | 2.5 |
| `property/test_events_states_properties.py` (P1) | 1 | 5.6 |
| `property/test_events_states_monotonic_properties.py` (P2) | 1 | 5.7 |
| `property/test_events_token_format_properties.py` (P9) | 1 | 5.8 |
| `property/test_events_token_hash_properties.py` (P10) | 2 | 5.9 |
| `unit/test_events_cursor_rules_errors.py` | 71 | 5.10 |
| `api/test_events_rbac_matrix.py` | 26 | 8.1 |
| `api/test_events_cross_org.py` | 42 | 8.2 |
| `api/test_events_crud.py` | 93 | 8.3 |
| `api/test_events_registration_rules.py` | 22 | 8.4 |
| `api/test_events_cancel_and_mine.py` | 18 | 8.5 |
| `api/test_events_paid_never_confirmed.py` | 10 | 8.6 |
| `api/test_events_exposure.py` | 12 | 8.7 |
| `api/test_events_token_misuse.py` | 6 | 8.8 |
| `api/test_events_checkin_flow.py` | 22 | 8.9 |
| `concurrency/test_events_concurrency.py` | 7 | 8.10 |
| `api/test_events_audit.py` | 10 | 8.11 |
| `property/test_events_roundtrip_properties.py` (P3) | 1 | 8.12 |
| `property/test_events_invalid_body_properties.py` (P4) | 2 | 8.13 |
| `property/test_events_locked_properties.py` (P5) | 2 | 8.14 |
| `property/test_events_registration_gating_properties.py` (P6) | 1 | 8.15 |
| `property/test_events_no_oversell_properties.py` (P7) | 2 | 8.16 |
| `property/test_events_capacity_state_machine.py` (P8) | 1 | 8.17 |
| `property/test_events_rotation_properties.py` (P11) | 1 | 8.18 |
| `property/test_events_attendance_counts_properties.py` (P12) | 1 | 8.19 |
| `property/test_events_pagination_properties.py` (P13) | 2 | 8.20 |
| `property/test_events_list_exposure_properties.py` (P14) | 1 | 8.21 |

The route-table test was updated in task 7.5 to list every new route with one access kind.

Frontend (count of `it(` or `test(` declarations in the file, read from source, not from a vitest report):

| File | Declarations | Task |
|---|---|---|
| `src/lib/events/helpers.test.ts` | 9 | 13.1 |
| `src/lib/api/events.test.ts` | 13 | 13.2 |
| `src/lib/api/no-product-routes.test.ts` (allow-list updated) | 2 | 11.2, 13.2 |
| `src/routes/event-form.test.tsx` | 10 | 13.3 |
| `src/routes/events.test.tsx` | 24 | 13.4 |
| `src/routes/public-event.test.tsx` | 9 | 13.5 |
| `src/routes/my-tickets.test.tsx` | 5 | 13.6 |
| `src/components/qr-ticket.test.tsx` | 3 | 13.6 |
| `src/routes/event-registrations.test.tsx` | 9 | 13.7 |
| `src/routes/event-attendance.test.tsx` | 8 | 13.8 |
| `src/routes/events-a11y.test.tsx` | 6 | 13.9 |
| `src/lib/events/use-qr-scanner.test.tsx` | 8 | 13.10 |
| `e2e/events-registration-attendance.spec.ts` (Playwright, not run) | 1 | 16.1 |

## Scope delivered against requirements

| Requirements | Delivered |
|---|---|
| 1, 2, 24 | Migration `20250101000400_events_registration_attendance.sql`: four tables, constraints, triggers, FORCE RLS, SELECT-only grants to `app_authenticated`, `app.*` SECURITY DEFINER functions, six `is_enforced` flips, rollback note. Derived states in `app/events/states.py`. |
| 3 to 6 | Event and ticket type create, update, publish, cancel, complete, archive, list, and detail with draft hiding and cursor pagination. |
| 7 to 10 | Registration for free and paid events, capacity and window rules, cancellation by registrant or manager. Paid registrations stay `pending_payment` and are never `confirmed`. |
| 11 to 14 | Opaque QR tokens (`secrets.token_urlsafe(32)`, stored as SHA-256), issue and rotation, atomic single-use QR check-in, manual check-in, reversal. |
| 15, 16 | Participant list, attendance summary, `GET /me/registrations`. |
| 17 | Public event list and detail with a fixed field set. |
| 18 to 20 | Backend authorization per route, cross-organization 404, rate limits including the new `scan` class, audit rows per action. |
| 21 to 23 | Frontend event list, detail, form, participant list, attendance screen with scanner and manual entry, My tickets with QR, public event page. |
| 25 | Tests listed above. Requirement 25.11 (Playwright) is written, not run. |
| 26 | `DATABASE_SCHEMA.md`, `API_PLAN.md`, `RBAC_MATRIX.md`, `TRACEABILITY.md`, `TEST_DATABASE.md` updated (commit `a737015`). This review. |

Requirement-to-test mapping is in `docs/TRACEABILITY.md` section 7.

## Authorization and tenant isolation

All results below come from the backend run 2 (all passed).

- RBAC matrix (`test_events_rbac_matrix.py`, 26 tests): every new endpoint with an allowed persona and the denied personas (non-member 404, pending, suspended, member without the code 403, scan-only on reversal 403, Platform Administrator without membership), 401 without a token, and check order 401, 404, 403, 422.
- Cross-organization (`test_events_cross_org.py`, 42 tests): foreign event, ticket type, registration, check-in, and token give a body identical to the body for a nonexistent ID.
- Database layer (`test_events_rls.py`, 29 tests): RLS enabled and forced on the four tables, no write privilege for `PUBLIC`, `anon`, `authenticated`, or `app_authenticated`, SELECT results per persona, zero rows without claims, EXECUTE on `app.*` limited to `app_authenticated`.
- Token misuse (`test_events_token_misuse.py`): every unusable token returns one identical 404 `ticket_not_found` body. Token and hash do not appear in logs, errors, or audit rows.
- Exposure (`test_events_exposure.py`, P14): public and list responses omit `online_url` (except for managers and registration holders), counts, registrant data, email, and ticket secrets.

## Decisions and deviations

| ID | Decision or deviation |
|---|---|
| D-A | Check-in reversal (`POST .../check-ins/{id}/reversal`) returns **204**, not 200. |
| D-B | Registration cancel may return **204**. This happens when a manager with `events.manage` but without `registrations.view` cancels another user's registration. The cancel is committed and nothing readable is returned. |
| D-C | Event create and update routes accept bodies up to **64 KiB** (`EVENT_BODY_MAX_BYTES`). The default 4 KiB limit would reject a 5000-character description once JSON-escaped. |
| D-D | The public event list returns **404** for an organization that is not `approved`. |
| D-E | A failed audit write returns **503** and leaves no change. |
| D-F | The `registration.cancelled` audit metadata includes `from` (the previous status). |
| D-G | `RegistrationCounts` has `pending_payment` and `confirmed` only. It has no `cancelled` field. |
| D-H | The maximum page `limit` is **50** (`MAX_PAGE_LIMIT`). The design text says 100. The database function caps at 101 so the service can request `limit + 1`. |
| D-I | The `scan` rate-limit class defaults to **120 per minute** (`RATE_LIMIT_SCAN_PER_MINUTE`). |
| D-J | QR packages `qrcode.react` 4.2.0 (ISC) and `jsqr` 1.4.0 (Apache-2.0) were added with U-1 approval (option A). They add about 57 kB gzip to the main chunk. |
| D-K | Stage 5 fixes in commit `e2cd5f8`: multi-segment permission codes (`^[a-z_]+(\.[a-z_]+)+$`), with an **in-place edit of the unreleased RBAC migration** `20250101000300_membership_rbac.sql`. The edit was made because that migration had never applied successfully anywhere. The same commit stabilized several Stage 4 and 5 database tests. |

## Findings

| ID | Severity | Finding | Action |
|---|---|---|---|
| F-1 | Medium, open | The Playwright flow `e2e/events-registration-attendance.spec.ts` is written but was not executed in either mode. The new screens have not run in a real browser against a real Backend. | Start the stack and run `npm run test:e2e:integration -- events-registration-attendance`. |
| F-2 | Low, open | `npx prettier --check .` fails on `src/routes/roles.tsx`, a Stage 5 file this spec did not change. `npm run check` therefore stops at the format step. | Run `npx prettier --write src/routes/roles.tsx` in a separate Stage 5 fix commit. |
| F-3 | Medium, open | Backend run 1 had 1 failure in 1067 tests. Run 2 passed all 1067. The failing test name was not captured, because the pytest cache from run 1 was overwritten by an interrupted rerun. The cause is unknown. It may be a timing-sensitive test, for example in the concurrency or rate-limit suites. | Run the full suite again with `-rf` to a log file, and fix the test if it repeats. |
| F-4 | Low, open | The full vitest run had 1 timeout (5000 ms) in `app-shell.test.tsx`, which passed 12 of 12 on rerun. jsdom setup took 41% of the 387 s run. The failure is worker load, not a logic failure. | Consider a higher `testTimeout` for heavy files or `pool: 'vmThreads'`. |
| F-5 | Low, open | `@testing-library/jest-dom` is not installed. Component tests use plain DOM assertions. | Optional. Adding it needs an approved dependency. |
| F-6 | Info | Design text says page limit 100. Code uses 50 (D-H). | Align the design text. |
| F-7 | Info | The CI secret scan and the CI form of `pip-audit` were not run locally. The local `pip-audit` on the virtual environment and `npm audit` found nothing. | CI runs both on the pull request. |
| F-8 | Info | Backend tests emit a Starlette deprecation warning about `httpx` with `TestClient`. | No action for this spec. |

## Test environment

- PostgreSQL on `127.0.0.1:5432`, database `joro_test`, rebuilt with `setup_test_db.py --recreate` before the run. The connection string was set only in the process environment and is not stored in any file. The guard in `tests/db_guard.py` is unchanged.
- The hosted Supabase project, the real Supabase `auth` schema, and `supabase db reset` were not used.
- Windows, Python 3.12 (`backend/.venv`). A dev server started by the user was running during the frontend tests, which adds load.

## Conditions

1. **Playwright not run** (F-1). The end-to-end flow is unverified.
2. **`npm run check` fails at the format step** because of the Stage 5 file `src/routes/roles.tsx` (F-2).
3. **One unexplained backend failure** in run 1 that did not repeat in run 2 (F-3).
4. **Not run:** gitleaks, the CI form of `pip-audit`, and a separate `npm run build`.

## Follow-ups

- Run the Playwright integration flow and record the result here (F-1).
- Fix the Prettier formatting of `src/routes/roles.tsx` (F-2).
- Rerun the backend suite to find the run 1 failure (F-3).
- Align the design text with the page limit of 50 (F-6).
- Payment verification for paid registrations is out of this spec. Paid registrations stay `pending_payment` until a later spec adds administrator verification.
