# Test Database

Status: delivered with the stage tests for `04-organization-tenancy`.

Related: `SECURITY_BASELINE.md`, `DATABASE_SCHEMA.md`, `reviews/04-organization-tenancy-REVIEW.md`.

## 1. What needs it

26 backend tests (`test_profiles_rls_db.py`, `test_me_http_db.py`) and the whole organization tenancy database suite (migration, RLS, isolation, lifecycle, stateful) skip unless the environment variable `JORO_TEST_DATABASE_URL` is set. They need a real PostgreSQL with the Joro migrations applied.

The tests insert users, organizations, and **append-only audit rows that no test can delete**. They only ever run against a **separate local or test database**. They must never run against the hosted Supabase project that `backend/.env` and `frontend/.env` point to.

## 2. Safety guard

`backend/tests/db_guard.py` checks the URL when pytest collects the tests (and in `backend/scripts/setup_test_db.py`, `seed_e2e_users.py`, and `playwright.integration.config.ts`). The run stops with an error, instead of skipping, when:

- the host ends in `.supabase.co`, `.supabase.com`, or `.supabase.net`, with no override;
- the host is not local (`localhost`, `127.0.0.1`, `::1`) and `JORO_TEST_DATABASE_ALLOW_REMOTE=1` is not set;
- the host is not local and equals the host of the application `DATABASE_URL` (environment or `backend/.env`).

`backend/tests/unit/test_db_guard.py` tests these rules. The guard is a safety net, not a substitute for choosing the URL carefully.

## 3. Set it up

Pick one option. The URL is a plain PostgreSQL URL (`postgresql://`, no `+asyncpg`). The role must be a superuser or the Supabase `postgres` role: the tests insert into `auth.users`, run `SET ROLE app_authenticated`, and rely on the migration owner bypassing RLS in the `SECURITY DEFINER` helpers.

### Option A. Local Supabase stack (needs Docker)

This is a separate database inside Docker. It is not the hosted project, as long as you do not run `supabase link` or `supabase db push` in this workflow.

```powershell
supabase start                      # starts the local stack, DB on 127.0.0.1:54322
supabase db reset                   # applies supabase/migrations to the LOCAL stack
$env:JORO_TEST_DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
```

### Option B. Plain local PostgreSQL 15 or newer (no Docker)

Install PostgreSQL locally (an installer, a package manager, or the portable binaries), start it, and choose a database name that is clearly a test one.

```powershell
cd backend
$env:JORO_TEST_DATABASE_URL = "postgresql://postgres:<your-local-password>@127.0.0.1:5432/joro_test"
.venv\Scripts\python scripts/setup_test_db.py             # create database, bootstrap, apply migrations
.venv\Scripts\python scripts/setup_test_db.py --recreate  # drop and rebuild (the way to clean up)
```

`setup_test_db.py` creates the database when missing, runs `backend/tests/sql/plain_postgres_bootstrap.sql` (the roles `anon` and `authenticated`, a minimal `auth.users`, and the `extensions` schema that Supabase normally provides), then applies every file in `supabase/migrations` in order. It refuses unsafe URLs. Do not use the bootstrap file against a Supabase stack.

## 4. Run the tests

```powershell
cd backend
$env:JORO_TEST_DATABASE_URL = "postgresql://postgres:<password>@127.0.0.1:5432/joro_test"
.venv\Scripts\python -m pytest -rs        # -rs lists any test that is still skipped
```

With the variable unset the database tests skip with the reason `JORO_TEST_DATABASE_URL is not set`. With it set, no database test may skip. The review document records the exact counts.

Unset the variable afterwards if you do not want it in later shells: `Remove-Item Env:JORO_TEST_DATABASE_URL`.

## 5. Playwright integration flow (real Backend, test database)

Use a **freshly created database** for this run, not the one the pytest suite has filled. The review screen shows the oldest 50 organizations (the list route returns at most 50 per page and the screen has no paging), so in a database with many organizations the new application would not be on screen.

```powershell
cd backend
$env:JORO_TEST_DATABASE_URL = "postgresql://postgres:<password>@127.0.0.1:5432/joro_e2e"
.venv\Scripts\python scripts/setup_test_db.py --recreate

cd ..\frontend
$env:JORO_E2E_PYTHON = "..\backend\.venv\Scripts\python.exe"
$env:JORO_E2E_BACKEND_COMMAND = "..\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010"
npm run test:e2e:integration
```

Playwright starts the Backend (port 8010, so it does not collide with a development Backend on port 8000) and a preview of a separate frontend build (`dist-e2e`, built with explicit local `VITE_` values), and stops both at the end. Supabase Auth is mocked in the browser. Tokens are HS256 tokens signed with a test-only secret. The Backend gets its settings from the environment that the config sets, so `backend/.env` values are not used. Without `JORO_E2E_BACKEND_COMMAND`, the command is `uv run uvicorn ...` from `backend/`. Set `JORO_E2E_API_PORT` to use another port, and keep the port in the command in step with it.

The default `npm run test:e2e` needs no database. It runs the same flow against a mocked API boundary.

## 6. Cleaning up

Audit rows cannot be deleted, and organizations referenced by them cannot be deleted either, so test data accumulates in the test database. Rebuild it with `setup_test_db.py --recreate` (Option B) or `supabase db reset` (Option A). Never run those commands against anything but the test database.

## 7. Spec `05-membership-rbac` (migration `20250101000300_membership_rbac.sql`)

`setup_test_db.py` and `supabase db reset` apply the new migration after the two earlier ones, in file order. A test database built before this migration must be rebuilt (`setup_test_db.py --recreate`) before any database test of this spec runs. The migration adds tables, forced RLS, and `SECURITY DEFINER` helper functions, so the same role requirements as section 3 apply (superuser or the Supabase `postgres` role).

Test status (honest record):

- No database test file for this spec exists yet. The optional tasks 1.4 (migration structure tests), 1.5 (database function and RLS behavior tests), 3.10 (SQL versus oracle properties), and 5.2 to 5.8 (matrix, isolation, escalation, last-owner and concurrency, invitations, flow and audit, state machine) are not written. Their test counts are therefore not listed here.
- The shared helper `backend/tests/support_org.py` was extended for this spec (task 5.1): it defines the 14 personas of the RBAC matrix and imports `PERMISSION_CODES` from `app.rbac.catalog`. It contains no tests.
- Task 5.9 confirmed the existing suites still pass with the new migration. The counts in `docs/reviews/04-organization-tenancy-REVIEW.md` are the last recorded database counts. This spec has not produced a new count.
- When the database tests of this spec are written, they follow the same rules as section 4: with `JORO_TEST_DATABASE_URL` set, none may skip. Record the counts in `docs/reviews/05-membership-rbac-REVIEW.md` (task 11.1).

Test data from the future matrix and concurrency tests will add memberships, invitations, and audit rows. Audit rows cannot be deleted, so rebuild the test database as described in section 6.

## 8. Spec `06-events-registration-attendance` (migration `20250101000400_events_registration_attendance.sql`)

`setup_test_db.py` and `supabase db reset` apply the new migration after the three earlier ones, in file order. A test database built before this migration must be rebuilt (`setup_test_db.py --recreate`) before any test of this spec runs. The migration adds four tables (`events`, `event_ticket_types`, `event_registrations`, `event_checkins`) with forced RLS, triggers, and `SECURITY DEFINER` functions in the `app` schema. It also sets `is_enforced = true` for the six event permission codes. The role requirements of section 3 apply (superuser or the Supabase `postgres` role).

Rules for this spec's tests:

- With `JORO_TEST_DATABASE_URL` set to a `127.0.0.1` URL, no test may skip. A skipped test is a failure. If the variable is unset or the host is not `127.0.0.1`, `db_guard.py` stops the run with an error.
- The URL in these examples is a placeholder. Use your own local credentials and never write a real password into a document, a script, or a commit: `postgresql://<user>:<password>@127.0.0.1:<port>/<test_database_name>`.

New database tests:

| File | Covers |
|---|---|
| `backend/tests/db/test_events_migration.py` | Apply on an empty database and on a Stage 5 database, `check-migrations.py`, earlier migration files unchanged, rollback note, six `is_enforced` flips, permission row count unchanged |
| `backend/tests/db/test_events_constraints.py` | Status pairs, windows, locked fields, ticket type rules, paid never `confirmed`, ticket column guard, duplicates, capacity trigger, check-in event match, reversal, DELETE and TRUNCATE rejected (direct SQL as the owner role) |
| `backend/tests/db/test_events_rls.py` | `relrowsecurity` and `relforcerowsecurity`, no write privileges for `PUBLIC`, `anon`, `authenticated`, `app_authenticated`, SELECT policy results per persona, `EXECUTE` limits on `app.*` functions |

New tests that also need the database:

- `backend/tests/api/test_events_*.py` (RBAC matrix, cross-organization, CRUD, registration rules, cancel and mine, paid never confirmed, exposure, token misuse, check-in flow, audit), with the helper `backend/tests/api/events_support.py`.
- `backend/tests/concurrency/test_events_concurrency.py` (last-place race, duplicate registration race, double scan, transition race).
- `backend/tests/property/test_events_*` for P3 to P8 and P11 to P14 (round trip, invalid bodies, locked events, gating, no overselling, capacity state machine, rotation, counts, pagination, list secrecy).

Tests with no database need: `backend/tests/property/test_events_states_properties.py`, `test_events_states_monotonic_properties.py`, `test_events_token_format_properties.py`, `test_events_token_hash_properties.py`, and `backend/tests/unit/test_events_cursor_rules_errors.py`.

Playwright: `frontend/e2e/events-registration-attendance.spec.ts` needs the real Backend and a freshly created test database. It runs only in the integration run (`npm run test:e2e:integration`, section 5) and is skipped in the default `npm run test:e2e`. Only the Supabase Auth boundary is mocked. Use a fresh database, as in section 5.

Test data from these tests adds events, registrations, check-ins, and append-only audit rows. Audit rows cannot be deleted, so rebuild the test database as described in section 6. Pass/fail/skip counts are recorded in `docs/reviews/06-events-registration-attendance-REVIEW.md` (task 19.1).
