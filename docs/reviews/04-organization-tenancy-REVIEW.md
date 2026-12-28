# Review: `04-organization-tenancy` (Stage 5 completion)

Date: 2026-12-26. Scope: the optional tasks left unchecked in `.kiro/specs/04-organization-tenancy/tasks.md` (1.2, 1.3, 2.4 to 2.6, 4.2, 4.3, 7.5 to 7.21, 9.5 to 9.8, 10.6, 10.7), plus the six test areas requested for Stage 5. No product feature was added.

## Verdict: **PASS**

All six requested test areas exist and pass. The 26 database tests that used to skip now run and pass. Every task in `tasks.md` is checked. Each tenancy requirement is backed by a test that asserts it against a real PostgreSQL database.

The verdict comes with conditions that do not block Stage 5 but must stay visible:

1. **Spec 03 Playwright test fails (pre-existing, outside this scope).** `e2e/auth-profile.spec.ts` "sign up ... sign out" expects `/sign-in` after sign-out, but the app lands on `/sign-in?next=%2Fprofile`. This change did not touch the code involved (header, session store, route guard, the spec), so the failure predates it. CI's `e2e` job will be red until it is fixed. See finding F-6.
2. **Not run on a Supabase stack.** Docker is not available on this machine, so the database tests ran on a plain local PostgreSQL 16.4 with a small bootstrap shim instead of `supabase start`. See "Test environment".
3. **The review screen has no paging** and shows only the oldest 50 organizations. See finding F-5.

## Results

| Gate | Command | Result |
|---|---|---|
| Backend tests, test database set | `pytest -rs` with `JORO_TEST_DATABASE_URL` | **577 passed, 0 skipped**, 0 failed (5 min 14 s) |
| Backend tests, no database | `pytest` | 369 passed, 208 skipped (the database tests skip with a reason) |
| Previously skipped tests | `test_profiles_rls_db.py` (19), `test_me_http_db.py` (7) | **26 of 26 run and pass** |
| Backend lint and types | `ruff check`, `ruff format --check`, `mypy` (strict) | Pass, pass, pass (39 files) |
| Frontend unit and component | `vitest run` (via `npm run check`) | **193 passed** in 16 files (106 new) |
| Frontend lint, types, format, build | `npm run check` | Pass |
| Playwright, mocked API (default) | `npm run test:e2e` | 6 passed, **1 failed** (F-6, spec 03). Both tenancy tests pass |
| Playwright, real Backend and test database | `npm run test:e2e:integration` | 1 passed, 1 skipped (the 320 px test runs in the mocked mode only, by design) |
| Root script tests | `pytest scripts/tests`, ruff | 19 passed, pass |
| Migration naming | `python scripts/check-migrations.py` | Pass |
| Migration apply on an empty database | `setup_test_db.py --recreate` | Both migrations apply in order |
| Dependency review | `npm audit --audit-level=high`, lockfile diff | 0 vulnerabilities. No dependency added (`package-lock.json`, `uv.lock` unchanged) |
| Secret scan | gitleaks | **Not run locally** (CI job). Test-only HS256 keys are marked `gitleaks:allow` |

### New backend tests by file (374)

| File | Tests | Covers |
|---|---|---|
| `tests/property/test_org_pure_properties.py` | 172 | P1, P2, P4 (pure), P5 (full input product and the docs table), P15, reserved-slug list equals the migration, ROLLBACK NOTE |
| `tests/unit/test_org_route_table.py` | 10 | Task 7.5: one access kind per route, public prefix, path-only organization ID, no SQL writes `slug`, `is_owner`, or `is_platform_admin`, tenant repository methods take `organization_id`, no `service_role` or `BYPASSRLS` |
| `tests/unit/test_db_guard.py` | 10 | The test database guard refuses Supabase-hosted, remote, and application hosts |
| `tests/integration/test_organizations_migration_db.py` | 105 | Tasks 1.2 and 1.3: 16 transition pairs, immutable columns, slug and field checks, owner guard, deferred owner trigger, audit UPDATE, DELETE, and TRUNCATE rejected (app role and migration owner), persona-by-operation RLS, cross-organization SQL, `is_platform_admin`, catalog checks, P11 |
| `tests/integration/test_organizations_isolation_db.py` | 22 | P5 (HTTP), P6, P7, P14, P18, cross-organization API isolation, forged claims |
| `tests/integration/test_organizations_lifecycle_db.py` | 54 | P3, P4 (HTTP), P9 examples, P11 (HTTP), P12, P13, P16, P17, P19, P20, task 7.17 examples (concurrency, rate limits, non-operational owners) |
| `tests/integration/test_organizations_stateful_db.py` | 1 state machine | P8, P9, P10 with `RuleBasedStateMachine` (15 runs of up to 20 steps) |

### New frontend tests (106 Vitest, 2 Playwright)

| File | Tests | Covers |
|---|---|---|
| `src/lib/org/org.property.test.ts` | 47 | P1 with the shared fixture, P2, P21, P22 (tasks 9.5 to 9.8) |
| `src/test/organizations-ui.test.tsx` | 59 | Task 10.6: application form, list, layout and status screens, settings, review screen, switcher, session clearing, redirects, axe, terminology |
| `e2e/organization-tenancy.spec.ts` | 2 | Task 10.7: the requested flow, plus the 320 px check |

## The six requested areas

### 1. Cross-organization isolation (API and database)

- **API.** `test_user_in_a_cannot_read_or_change_anything_of_b`: the owner and a member of A call every organization-scoped route with B's ID (GET, both PATCH fields, transfer to a B member and to themselves). Every call gets 404 `not_found`, no response contains B's name, slug, or user IDs, platform routes give 403, and a snapshot of row counts and a hash of B's organization, membership, and audit rows is unchanged. Property 7 repeats this over generated routes, extra body fields, and an organization ID injected into a header, query, or body (60 examples).
- `test_organization_id_outside_the_path_never_selects_the_organization`: a header or query naming B never changes the resolved organization, and a body `organization_id` is a 422.
- `test_a_member_of_both_organizations_...`: roles are per organization. The same user owns A and is a plain member of B, and gets 403 on B's settings.
- **Database.** `test_user_of_a_cannot_read_or_change_organization_b_in_sql`: as `app_authenticated` with A-owner claims, SELECT returns zero rows of B from `organizations`, `organization_memberships`, and `audit_logs`. UPDATEs affect 0 rows. Membership insert, `audit.append`, and `app.transfer_ownership` for B are refused. B's row hash is unchanged.

### 2. Uniform 404

`test_missing_and_inaccessible_organizations_look_identical` compares status, body without `request_id`, and the sorted header names across random UUIDs, another organization, memberships in `pending`, `suspended`, and `removed`, and malformed values. It covers GET, PATCH (valid, invalid, and empty bodies), and transfer. A foreign organization returns 404 before its body is validated. Property 6 adds generated path strings (60 examples) and generated pairs of ID and route (40 examples). Public slugs: unknown, `pending`, `rejected`, and `suspended` give the same 404, in any ASCII case. Finding F-1 records the one exception, which does not leak anything.

### 3. Access matrix

`test_property_5_http_access_matrix` runs every relation (owner, member, pending member, non-member, Platform Administrator who is not a member, anonymous) against every kind (`status_readable`, `active_only`, `owner_active_only`) for each status (pending, approved, rejected, suspended). Each combination is sent with and without forged claims (`is_platform_admin`, `is_owner`, `app_metadata`, `organization_id`). The result must equal `evaluate_access`, and denied calls must change no row. The `active_only` kind has no product route yet, so the test registers a throw-away route that uses the real `operational_member` dependency. Platform routes are checked per status, and transfer follows the `owner_active_only` row. The pure test covers all 120 input combinations, and a separate test parses `docs/ORGANIZATION_STATUS_ACCESS.md` and checks it cell by cell against the function.

### 4. Migration and RLS database tests

- **FORCE RLS.** `test_rls_enabled_and_forced_on_every_tenant_table` finds every public table with an `organization_id` column plus the four tenancy tables, `profiles`, and `rate_limit_counters`, and requires `relrowsecurity` and `relforcerowsecurity`.
- **The app role cannot set `is_platform_admin`.** `test_app_role_cannot_set_is_platform_admin` checks that `app_authenticated` has no INSERT or UPDATE privilege on the column. As a regular user and as an administrator, UPDATE of the flag, for self or for all rows, is refused. A new user cannot insert a profile with the flag. Only the seeded administrator holds the flag afterwards. `test_is_platform_admin_reads_the_database_flag_not_claims`: forged claims never make `app.is_platform_admin()` true.
- Also covered: the persona-by-operation table for every policy, privileges revoked from `anon`, `authenticated`, and `PUBLIC` (tables, columns, view, functions), `app_authenticated` is NOSUPERUSER NOBYPASSRLS NOLOGIN, column grants, the indexes, composite keys, and the public view under empty claims.
- **The tests fail when the schema is broken.** Two deliberate breaks were applied and then undone. Changing the `organizations_select` policy to `USING (true)` failed 3 database tests. `NO FORCE ROW LEVEL SECURITY` on memberships failed the FORCE test. With the policy weakened, the HTTP isolation tests still passed because the tenant lookup also joins memberships, which is the intended second layer.

### 5. Frontend component tests

`organizations-ui.test.tsx` renders the real router, the session provider, and the TanStack Query client, with `apiFetch` stubbed at the fetch boundary. It covers:

- **Application form:** validation, `slug_taken` that keeps the other values and focuses the field, `pending_limit_reached`, 422 mapping, the pending state, and the confirmation. The body has exactly five fields.
- **Organization list:** loading, empty, error with retry, and permission-denied states.
- **Status screens:** each status, the reason shown only when present, and 403 `organization_not_operational`.
- **Not-found state:** shows a link back and clears a stale stored ID.
- **Owner settings:** sends only name and description.
- **Review screen:** decisions allowed per status, reason required and trimmed, cancel, buttons disabled while pending, 409 message and refetch, and 403.
- **Switcher:** stored-ID fallback, and dropping cached queries of the previous organization.
- **Session changes:** sign-out and a change of user clear the cache and the stored ID.
- **Other checks:** markup rendered as plain text, axe on the form and the review screen, protected routes redirect to sign-in without any API call, and a terminology check that `frontend/src` never says "society", "club", or "bank balance".

### 6. Playwright flow

`e2e/organization-tenancy.spec.ts`: sign up, sign in, apply, see "pending review", sign out. Then the Platform Administrator approves the application in the review screen. The owner then sees the workspace and settings. A second user signs up and sees an empty list, gets the not-found state at the organization URL with no name visible, and gets permission-denied on the review screen.

- **Default mode.** Auth and the API are mocked. The API mock is a stateful fake that follows the Backend's membership rules.
- **Integration mode** (`npm run test:e2e:integration`). Only Supabase Auth is mocked. The browser uses the real FastAPI app on the test database with HS256 test tokens. The test also checks directly against the API that the second user's 404 equals an unknown ID's (same message and header names), that PATCH gives 404, decision gives 403, and anonymous gives 401, and that the public page shows exactly the public fields.
- The 320 px test checks the list with the switcher, the form, and the review table.

## Findings

| ID | Severity | Finding | Action |
|---|---|---|---|
| F-1 | Info | `GET /organizations/%2F` (and any segment ending in `/`) returns FastAPI's 307 trailing-slash redirect instead of the 404. The response is the same for every caller and organization, so nothing leaks. | Test `test_trailing_slash_redirect_is_independent_of_data` proves this. Property 6 excludes such segments. Not changed: turning off `redirect_slashes` changes routing for the whole app and needs your approval. |
| F-2 | Medium, **fixed** | A NUL character (U+0000) in a name, description, or decision reason caused a 500 (`invalid byte sequence for encoding "UTF8"`). Found by the new tests. | `backend/app/organizations/schemas.py` rejects NUL with a 422. The Frontend schemas do the same. Tests added. |
| F-3 | High, **fixed** | The review screen expected `{items: [...]}`, but `GET /platform/organizations` returns a plain array (as `API_PLAN.md` 2.9 states). Against the real Backend the screen would not have listed anything. The mocked tests could not see this. `design.md` still shows `{items}` for this route and the public list. | `frontend/src/lib/api/platform.ts` and `routes/platform-organizations.tsx` now use the array. The integration Playwright run confirms it. `design.md` was not edited. |
| F-4 | Low, **fixed** | The Frontend counted name, description, and reason length in UTF-16 units, the Backend in code points. A name of 3 emoji was refused in the browser but valid on the server. | `frontend/src/lib/org/schemas.ts` counts code points. Tests added. |
| F-5 | Medium, open | The review screen requests the default page (50, oldest first) and has no paging. Once more than 50 organizations exist, new applications are not visible to the Platform Administrator. This showed up in the integration run on the shared test database. | Not fixed. Paging is a product change. Recommended before the demo grows past 50 organizations. |
| F-6 | Medium, **fixed in `05b-ui-alignment`** (the behavior changed: an explicit sign-out now lands on plain `/sign-in`, and a session loss keeps `next`. The spec 03 test is unchanged and passes) | After sign-out from a protected page, `RequireAuth` redirects to `/sign-in?next=...` before the header's `navigate("/sign-in")` runs. The spec 03 Playwright test expects a clean `/sign-in` and fails. The tenancy spec's sign-out helper accepts the `next` parameter. | Not fixed (outside this scope). Either the header navigates before calling `signOut()`, or the test accepts `?next=`. Needs your choice. |
| F-7 | Info | Settings updates write no audit row (known gap, `DATABASE_SCHEMA.md` 4.2). | A test keeps this behavior pinned, so it cannot change silently. |
| F-8 | Info | `design.md` asks for at least 100 examples per property. Database-backed properties use 12 to 60 examples, and the state machine 15 runs of up to 20 steps, because each example makes several real HTTP and database round trips. Pure and Frontend properties use 100 to 500, and the access matrix is checked over every combination. | Counts are recorded in each test. |

## Test environment and `JORO_TEST_DATABASE_URL`

Full instructions: `docs/TEST_DATABASE.md`. Summary:

- **Never** point `JORO_TEST_DATABASE_URL` at the hosted Supabase project. The tests write users, organizations, and append-only audit rows that cannot be deleted. The guard in `backend/tests/db_guard.py` stops the run for `*.supabase.co`, `*.supabase.com`, or `*.supabase.net` hosts, for a non-local host unless `JORO_TEST_DATABASE_ALLOW_REMOTE=1` is set, and for a non-local host equal to the application `DATABASE_URL`.
- **Option A (Docker):** `supabase start`, then `supabase db reset`, then `$env:JORO_TEST_DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"`.
- **Option B (no Docker), used for this review:** a local PostgreSQL 15 or newer. Then `$env:JORO_TEST_DATABASE_URL = "postgresql://postgres:<local password>@127.0.0.1:<port>/joro_test"` and `python scripts/setup_test_db.py --recreate`, which creates the database, applies `tests/sql/plain_postgres_bootstrap.sql` (roles `anon` and `authenticated`, a minimal `auth.users`, schema `extensions`), and applies both migrations.

This review used PostgreSQL 16.4 portable binaries in `%LOCALAPPDATA%\joro-test-pg`, outside the repository, on `127.0.0.1:55432`, with databases `joro_test` (pytest) and `joro_e2e` (a fresh database for the integration Playwright run, because of F-5). The real Supabase `auth` schema, Supabase role settings, and `supabase db reset` were not exercised. Run Option A once where Docker is available, to close that gap.

CI: a new `backend-db` job in `.github/workflows/ci.yml` runs the database suite on a `postgres:16` service container with placeholder credentials that exist only for that job. It has not run on GitHub yet.

## Files changed

- Backend code: `app/organizations/schemas.py` (F-2).
- Backend tests and tools: `tests/db_guard.py`, `tests/db_support.py`, `tests/support_org.py`, `tests/integration/conftest.py`, `tests/sql/plain_postgres_bootstrap.sql`, the seven new test files above, `scripts/setup_test_db.py`, `scripts/seed_e2e_users.py`. `test_profiles_rls_db.py` and `test_me_http_db.py` now read the URL through the guard. `pyproject.toml` allows long lines and look-alike characters in tests only.
- Frontend code: `lib/org/schemas.ts` (F-2, F-4), `lib/api/platform.ts`, `routes/platform-organizations.tsx` (F-3).
- Frontend tests and config: `lib/org/org.property.test.ts`, `test/organizations-ui.test.tsx`, `e2e/organization-tenancy.spec.ts`, `playwright.integration.config.ts`, `package.json` (`test:e2e:integration` script), `tsconfig.node.json`, `eslint.config.js`, `.prettierignore`.
- Repository: `.gitignore` (`dist-e2e`, integration report), `.github/workflows/ci.yml` (`backend-db` job).
- Documentation: `docs/TEST_DATABASE.md` (new), `docs/TRACEABILITY.md` (test status), this review, `tasks.md` (30 optional tasks checked).
