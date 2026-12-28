# Review: `05-membership-rbac`

Scope: `.kiro/specs/05-membership-rbac/tasks.md`. This review records what was and was not verified. Anything not listed as run was not run. No result below is inferred.

## Verdict: **BLOCKED**

The design (section "Review document and verdict") requires all ten conditions to hold. These fail or cannot be confirmed:

| # | Condition | Status |
|---|---|---|
| 1 | Full backend suite passes with `JORO_TEST_DATABASE_URL` set, zero skipped | **Fails.** The variable was unset. The migration and the database functions have never been executed against a database. No full-suite run with a database exists. |
| 2 | Existing tests pass, and only the three listed additive edits touch existing test files | **Not confirmed.** The existing suites were not re-run for this review. Three test-typing fixes were made in organizations integration tests (F-5), and the `test_decision_reason_rules` oracle was loosened (F-4). Neither is among the three additive edits the design lists. |
| 3 | RBAC matrix covers every new route, persona, and enforced permission (one allow and one deny row) | **Fails.** The matrix tests (tasks 5.5 and 5.8) are not written. |
| 4 | Cross-organization tests cover every new endpoint and ID type with identical 404 bodies | **Fails.** Tasks 5.3 and 5.4 are not written. |
| 5 | Escalation, mass-assignment, last-owner (both concurrency groups), and invitation tests pass | **Fails.** Tasks 5.2 to 5.8 are not written. |
| 6 | Frontend `npm run check` passes, including the 320 px overflow test and axe checks | **Not confirmed.** Not run for this review. Task 9.1 is not written. |
| 7 | Playwright passes in the mocked mode, and in the real mode if available | **Not confirmed.** The Playwright e2e was not run in either mode. |
| 8 | Migration applies on an empty database, `check-migrations.py` passes, no applied migration changed | **Partly confirmed.** `git diff --stat supabase/migrations` shows no change to `20250101000100_profiles_auth.sql` or `20250101000200_organizations_tenancy.sql`. `20250101000300_membership_rbac.sql` is a new untracked file. It was **never applied to any database**, and `check-migrations.py` was not run for this review. |
| 9 | Documents updated and agree with the code, doc-versus-code property tests pass | **Not confirmed.** Task 10.6 is not written, so no test checks the documents against the code. `DATABASE_SCHEMA.md` 4.5 still has the old "14 days" text (F-9). |
| 10 | No dependency added | **Not confirmed as a whole.** `git diff --stat` of `frontend/package-lock.json` shows 46 added lines in the working tree. That diff is not attributed to a spec here, because the working tree also holds uncommitted changes from other specs. `backend/uv.lock` shows no diff. A dependency review of this spec was not done. |

The verdict becomes PASS only after the optional test tasks are written, the database suite runs against a real database, and the conditions above are re-checked.

## Results

| Gate | Command | Result |
|---|---|---|
| Backend tests with a database | `pytest -rs` with `JORO_TEST_DATABASE_URL` | **Not run.** Variable unset. |
| Backend tests without a database | `pytest` | Not recorded for this review |
| Migration apply on an empty database | `python backend/scripts/setup_test_db.py --recreate` | **Not run.** `20250101000300_membership_rbac.sql` has never been executed. |
| Database functions and RLS (`app.*` functions, triggers, policies in the new migration) | none | **Never executed against a database** |
| Backend lint and types | `ruff check`, `ruff format --check`, `mypy` | Not recorded for this review |
| Frontend unit and component | `npm run check` | Not recorded for this review |
| Playwright, mocked API | `npm run test:e2e` | **Not run** |
| Playwright, real Backend | `npm run test:e2e:integration` | **Not run** |
| Migration naming | `python scripts/check-migrations.py` | Not run |
| Applied migrations unchanged | `git diff --stat -- supabase/migrations` | No diff for the two earlier migrations |
| Lockfile diff | `git diff --stat` on lockfiles | `backend/uv.lock`: no diff. `frontend/package-lock.json`: +46 lines in the working tree, not attributed (see condition 10) |
| Secret scan | gitleaks | Not run locally (CI job) |

Passed, failed, and skipped counts per suite are not stated because no suite was run for this review.

## New tests by file

Optional test tasks that are **not written**: 1.4, 1.5, 3.9, 3.10, 3.11, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 7.9, 7.10, 7.11, 7.12, 7.13, 7.14, 9.1, 10.6.

Consequently there is no test file in this spec for the migration, the database functions, the RBAC matrix, cross-organization isolation of the new routes, escalation, last-owner concurrency, invitations, the frontend screens, or the doc-versus-code checks. Test files that exist in the working tree belong to spec 04 and `05b-ui-alignment` and are not credited to this spec.

Edits to existing tests made during this spec:

- `backend/tests/property/test_org_pure_properties.py`, `test_decision_reason_rules`: the oracle was **loosened with user approval** (F-4).
- Organizations integration tests: **3 test-typing fixes** (F-5).

## Requirement-to-test coverage

No requirement of this spec is covered by a test written for it, because the test tasks above are not written. Requirements 1 to 28 are all **unmapped**. Tasks 1.4 to 10.6 would map them. Requirements 27.x and 28.6 (this review) are covered only by this document.

## Test environment

- `JORO_TEST_DATABASE_URL` was **unset**. No database was available to the tests, so every database-backed test would skip.
- Instructions for setting up a database are in `docs/TEST_DATABASE.md`. Never point the variable at the hosted Supabase project. `backend/tests/db_guard.py` refuses it.
- The real Supabase `auth` schema and `supabase db reset` were not exercised.

## Findings

| ID | Severity | Finding | Action |
|---|---|---|---|
| F-1 | **High, open** | The migration `20250101000300_membership_rbac.sql` and every database function in it have never been run against a database. Syntax errors, privilege errors, and logic errors in the SQL are undetected. | Set `JORO_TEST_DATABASE_URL`, run `setup_test_db.py --recreate`, then write and run tasks 1.4 and 1.5. |
| F-2 | **High, open** | The optional test tasks listed above are not written. Verdict conditions 1 to 7 and 9 are unmet. | Write the tasks, or accept BLOCKED. |
| F-3 | Medium, open | The Playwright e2e was not run. The new screens have not been exercised in a browser. | Run `npm run test:e2e` and, with a database, `npm run test:e2e:integration`. |
| F-4 | Info | The `test_decision_reason_rules` oracle was loosened. This was done with user approval. The previous, stricter rule is no longer asserted. | Recorded here so the change is visible. |
| F-5 | Info | Three test-typing fixes were made in organizations integration tests. They change type annotations only. | The files were not re-run against a database. |
| F-6 | Info | The leave route returns `{membership_id, status}`. | Document it where the API is described, if the design says otherwise. |
| F-7 | Info | `invited_by_display_name` shows only for the user's own invitations. Other invitations show no inviter name. | Behavior is intended to limit what a member can see. No test pins it. |
| F-8 | Low, open | After a decision on a membership application, the frontend finds the member by scanning list pages, because there is no direct lookup. This is slower for large organizations. | Add a lookup endpoint if organizations grow past a few pages. |
| F-9 | Low, open | `docs/DATABASE_SCHEMA.md` 4.5 still says "14 days" in its old text. | Update the text so it agrees with the migration and design. |
| F-10 | Info | `DELETE` role returns 204. The frontend hook `useDeleteRole` handles 204 as success. | No test pins it. |
| F-11 | Info | No applied migration was changed (`git diff --stat -- supabase/migrations` is empty for the two earlier files). The `frontend/package-lock.json` diff is not attributed (condition 10). `backend/uv.lock` is unchanged. | A dependency review is still due. |

## Conditions

1. **Database not available.** The migration and functions are unverified (F-1). This is the main reason for BLOCKED.
2. **Playwright real-API mode did not run.** Neither did the mocked mode. The e2e was not run at all (F-3).
3. **Optional test tasks not written** (F-2). Verdict conditions 1 to 7 and 9 stay unmet until they are.
4. **Gates not re-run for this review:** backend lint and types, `npm run check`, `check-migrations.py`, gitleaks, and the existing suites.
5. **Documentation drift.** `DATABASE_SCHEMA.md` 4.5 still says "14 days" (F-9). Review the other listed documents against the code once tests exist.
