# Traceability

Status: design. Maps each requirement group of `.kiro/specs/01-architecture-security/requirements.md` to the document section that satisfies it and to the negative authorization cases (NA-01 to NA-55, `THREAT_MODEL.md` section 5) that test it. Section numbers refer to the current documents.

Document short names: ARCH = `ARCHITECTURE.md`, DB = `DATABASE_SCHEMA.md`, RBAC = `RBAC_MATRIX.md`, API = `API_PLAN.md`, TM = `THREAT_MODEL.md`, STOR = `STORAGE_SECURITY.md`, SEC = `SECURITY_BASELINE.md`, DEV = `DEVELOPMENT_PLAN.md`.

"None" in the last column means the criterion is verified by a documentation check, a CI gate, or an implementation test outside the NA catalogue. Task 7.2 lists these gaps in full.

## 1. Requirement to document to NA case

| Req | Topic | Document and section | NA cases |
|---|---|---|---|
| 1 | Frontend-to-backend authentication | ARCH s3; SEC s5 | 1.6: NA-55. 1.1 to 1.5, 1.7: none |
| 2 | JWT verification | ARCH s4; SEC s2 | 2.3: NA-49. 2.5: NA-18. 2.6: NA-54. 2.1, 2.2, 2.4, 2.7, 2.8: none |
| 3 | Tenant resolution | ARCH s2, s5; RBAC s6 | NA-01 to NA-04 (3.4, 3.5). 3.2: NA-06. 3.4: NA-11. 3.6: NA-47. 3.8: NA-51. 3.1, 3.3, 3.7, 3.9: none |
| 4 | Backend authorization | ARCH s6; API s1, s2, s4 | 4.3: NA-10. 4.4, 4.5: NA-17, NA-18. 4.7, 4.9: NA-05, NA-07, NA-08, NA-09. 4.10: NA-41, NA-46. 4.1, 4.2 (route-table test): API s3. 4.6, 4.8, 4.11: none |
| 5 | Row Level Security | ARCH s8; DB s1, s5; STOR s1 | 5.2, 5.8: NA-38. 5.5, 5.6: NA-52. 5.7: NA-53. 5.9: NA-41, NA-46 (direct SQL). 5.1, 5.3, 5.4, 5.10: none |
| 6 | Role and permission resolution | ARCH s7; RBAC s2 to s6 | 6.6: NA-13. 6.7: NA-14. 6.8: NA-12. 6.9: NA-15, NA-16. 6.11: NA-48. 6.1 to 6.5, 6.10, 6.12: none |
| 7 | Private file access | ARCH s9; STOR s1 to s7 | NA-32 (7.10). NA-33 (7.7). NA-34 (7.8). NA-35 (7.8). NA-36 (7.9). NA-37 (7.1). NA-39 (7.3, 7.4). NA-40 (7.5). 7.2, 7.6, 7.11, 7.12, 7.13: none. NA-38 sits in the file group of Req 18.7 but tests Req 5.8 |
| 8 | Audit logging | ARCH s10; DB s4 (`audit_logs`); SEC s4 | 8.3: NA-46. 8.5: NA-54. 8.1, 8.2, 8.4, 8.6 to 8.8: none |
| 9 | Financial adjustment | ARCH s11; DB s4 (`financial_transactions`, `expense_approvals`) | 9.2: NA-41. 9.8: NA-42. 9.5: NA-43, NA-45. 9.6: NA-44. 9.1, 9.3, 9.4, 9.7, 9.9 to 9.11: none |
| 10 | QR tickets and attendance | ARCH s12; DB s4 (`event_checkins`, `event_registrations`) | NA-19 (10.10). NA-20 (10.11). NA-21, NA-22 (10.6). NA-23 (10.4). NA-24 (10.3). 10.1, 10.2, 10.5, 10.7 to 10.9, 10.12 to 10.14: none |
| 11 | Manual payment verification | ARCH s13; DB s4 (`payment_intents`, `payment_attempts`) | NA-25 (11.10, 11.12). NA-26 (11.11). NA-27 (11.13). NA-28 (11.8). NA-29 (11.7). NA-30 (11.3, 11.4). NA-31 (11.6). NA-07, NA-08 (11.2). 11.1, 11.5, 11.9, 11.14, 11.15: none |
| 12 | Environment separation | ARCH s14; SEC s5; DEV Stage 0 | None (startup validation and config tests in the foundation spec) |
| 13 | Error handling | ARCH s15; API s1 | 13.7: NA-50. 13.1 to 13.6, 13.8: none (NA-49 and NA-51 also assert the envelope status) |
| 14 | Logging and monitoring | ARCH s16 | 14.3: NA-54. 14.1, 14.2, 14.4 to 14.7: none |
| 15 | Backup and recovery | ARCH s17; STOR s6 | None (documentation criteria) |
| 16 | Database schema of 21 tables | DB s1 to s6 | 16.5: NA-31. 16.6: NA-50. 16.7: NA-09, NA-18. 16.12: NA-41, NA-46. 16.1 to 16.4, 16.8 to 16.11: none |
| 17 | Permission catalog and RBAC matrix | RBAC s2, s3, s5, s6, s7; API s2 | 17.3: NA-12 to NA-16. 17.4: NA-48. 17.1, 17.2, 17.5, 17.6: none (RBAC s7 traceability script) |
| 18 | Negative authorization catalogue | TM s5, s6, s7 | All cases (the catalogue). 18.11 is satisfied by the implementation specs |
| 19 | Specification scope and quality gates | ARCH s18, s19; SEC s6; DEV "Dependency plan"; `ARCHITECTURE_DECISIONS.md` | None (documentation criteria). NA-54 and NA-55 run in every stage's CI (TM s6) |

## 2. Confirmed group mappings

The group ranges of Requirement 18.2 to 18.10 map to requirements as follows. Where the expected mapping needed adjustment, the reason is given.

| NA range | Requirement 18 group | Primary requirement | Note |
|---|---|---|---|
| NA-01 to NA-04 | 18.2 | 3 | Confirmed. NA-04 is a foreign object under a foreign path, also 3.4 |
| NA-05 to NA-09 | 18.3 | 4 | NA-06 also tests 3.2. NA-07 and NA-08 also test 11.2. NA-09 also tests 16.7 |
| NA-10 to NA-18 | 18.4 | 4, 6 | NA-10, NA-17, NA-18 test Req 4. NA-12 to NA-16 test Req 6. NA-11 tests Req 3.4 |
| NA-19 to NA-24 | 18.5 | 10 | Confirmed |
| NA-25 to NA-31 | 18.6 | 11 | Confirmed. NA-29 also tests 3.5 |
| NA-32 to NA-40 | 18.7 | 7 | Confirmed except NA-38, which tests Req 5.8 (PostgREST on a tenant table). NA-34 also tests 3.5 |
| NA-41 to NA-46 | 18.8 | 9, 8, 5 | Not Req 5 as a block. NA-41 to NA-45 test Req 9 (NA-41 also 4.10, 5.9). NA-46 tests Req 8.3 and 5.9 |
| NA-47 to NA-51 | 18.9 | 3, 6, 2, 13 | NA-47 tests 3.6. NA-48 tests 6.11. NA-49 tests 2.3. NA-50 tests 13.7. NA-51 tests 3.8 |
| NA-52 to NA-53 | 18.10 | 5 | Confirmed. NA-52 tests 5.5 and 5.6. NA-53 tests 5.7 |
| NA-54 | 18.10 | 14 | Tests 14.3 and 2.6, 8.5 |
| NA-55 | 18.10 | 1 | Tests 1.6 |

## 3. Reverse index: NA case to requirement criteria

| NA | Criteria tested |
|---|---|
| 01, 02 | 3.4 |
| 03, 04 | 3.5 |
| 05 | 4.7 |
| 06 | 3.2 |
| 07, 08 | 4.7, 4.9, 11.2 |
| 09 | 4.7, 16.7 |
| 10 | 4.3 |
| 11 | 3.4 |
| 12 | 6.8, 17.3 |
| 13 | 6.6, 17.3 |
| 14 | 6.7, 17.3 |
| 15, 16 | 6.9, 17.3 |
| 17 | 4.5 |
| 18 | 2.5, 4.4, 16.7 |
| 19 | 10.10 |
| 20 | 10.11 |
| 21, 22 | 10.6 |
| 23 | 10.4 |
| 24 | 10.3 |
| 25 | 11.10, 11.12 |
| 26 | 11.11 |
| 27 | 11.13 |
| 28 | 11.8 |
| 29 | 11.7, 3.5 |
| 30 | 11.3, 11.4 |
| 31 | 11.6, 16.5 |
| 32 | 7.10 |
| 33 | 7.7 |
| 34, 35 | 7.8 |
| 36 | 7.9 |
| 37 | 7.1 |
| 38 | 5.2, 5.8 |
| 39 | 7.3, 7.4 |
| 40 | 7.5 |
| 41 | 9.2, 4.10, 5.9, 16.12 |
| 42 | 9.8 |
| 43 | 9.5 |
| 44 | 9.6 |
| 45 | 9.5 |
| 46 | 8.3, 5.9, 4.10, 16.12 |
| 47 | 3.6 |
| 48 | 6.11, 17.4 |
| 49 | 2.3 |
| 50 | 13.7, 16.6 |
| 51 | 3.8 |
| 52 | 5.5, 5.6 |
| 53 | 5.7 |
| 54 | 14.3, 2.6, 8.5 |
| 55 | 1.6 |

## 4. Gap check (task 7.2)

Checks performed:

- Every requirement 1 to 19 has at least one document location (section 1, column "Document and section").
- Every NA-01 to NA-55 appears in the reverse index (section 3) with at least one requirement criterion. No case is unmapped.
- Section 1, the reverse index, and the group table were reconciled. Corrections made: Req 2 row now credits NA-49 to 2.3 only; Req 4 row no longer credits NA-05 to 4.6 (it tests 4.7); the reverse index now lists 17.3 for NA-12 to NA-16, 16.7 for NA-18, and 4.10 and 16.12 for NA-46.

### Criteria without an NA case

Reason codes: DOC = verified by reading the documents (documentation criterion). CI = verified by a CI or migration-validation gate. IMPL = verified by an implementation test that is not a negative authorization case (positive-path, unit, or concurrency test). SCHEMA = verified by schema review and migration tests.

| Req | Criteria | Reason |
|---|---|---|
| 1 | 1.1, 1.2, 1.3, 1.4, 1.5, 1.7 | IMPL. Frontend and CORS behavior tested in frontend and API tests. 1.3 and 1.4 also by a config test |
| 2 | 2.1, 2.2, 2.4 | IMPL. JWT verifier unit tests (valid and invalid tokens). Failures return 401 and are covered by NA-49 |
| 2 | 2.7, 2.8 | IMPL for 2.7 (disabled profile test). 2.8 is DOC (decision P-3, APPROVED) |
| 3 | 3.1, 3.3, 3.7, 3.9 | IMPL. Context resolver unit tests and a multi-membership test. 3.1 is also implied by NA-01 and NA-02 |
| 4 | 4.1, 4.2 | CI. Route-table test fails when a route lacks an access dependency (API s3) |
| 4 | 4.6 | IMPL. Schema test that every write model sets `extra="forbid"`. Behavior covered by NA-05 to NA-09 |
| 4 | 4.8 | IMPL. Repository signature test or code review |
| 4 | 4.11 | DOC. API_PLAN.md content |
| 5 | 5.1, 5.10 | CI. Migration validation checks enabled and forced RLS on every tenant table |
| 5 | 5.3, 5.4 | IMPL. Database access-layer and helper function tests |
| 6 | 6.1, 6.10, 6.12 | SCHEMA. Seed, single-owner trigger, and `membership_roles` history tests |
| 6 | 6.2, 6.3, 6.4, 6.5 | IMPL. Permission resolution and approval-time template tests. Deny-by-default also exercised by NA-10 |
| 7 | 7.2, 7.6, 7.11 | IMPL. Storage adapter tests and a code search for the service-role key (7.11 also gated by NA-55) |
| 7 | 7.12 | IMPL. Audit entry test for signed URL issuance |
| 7 | 7.13 | DOC. Decision S-1, APPROVED |
| 8 | 8.1, 8.2, 8.4, 8.6 | IMPL. Same-transaction audit test with a forced insert failure, metadata allowlist test, `seq` ordering test |
| 8 | 8.7 | DOC. Decision D-03, APPROVED |
| 8 | 8.8 | IMPL. Positive and negative `audit.view` endpoint tests (denial uses the generic permission test, NA-10) |
| 9 | 9.1 | SCHEMA. Column type check |
| 9 | 9.3, 9.4, 9.7, 9.9, 9.11 | IMPL. Adjustment, expense status, balance, and row-lock tests |
| 9 | 9.10 | DOC. Decision D-07, APPROVED |
| 10 | 10.1, 10.2, 10.5, 10.7, 10.8, 10.9, 10.12 | IMPL. Token generation, hashing, scope, and audit tests. 10.9 is also SCHEMA |
| 10 | 10.13, 10.14 | DOC. Decisions P-6 and P-4, APPROVED |
| 11 | 11.1, 11.5, 11.9, 11.14 | IMPL. Snapshot, capacity error, guarded update, and rejection tests. 11.4 and 11.13 concurrency tests are the positive side of NA-30 and NA-27 |
| 11 | 11.15 | DOC and CI. Terminology search for "development simulation" and "Easypaisa" |
| 12 | 12.1 to 12.7 | DOC and IMPL. Startup validation and configuration tests. 12.4 and 12.5 are secret-scanning CI gates. 12.7 is DOC (decision P-9, APPROVED) |
| 13 | 13.1 to 13.6, 13.8 | IMPL. Error handler and envelope tests. NA-49 and NA-51 also assert the envelope |
| 14 | 14.1, 14.2, 14.4, 14.5, 14.6 | IMPL. Logging and health endpoint tests |
| 14 | 14.7 | DOC. Decision P-5, APPROVED |
| 15 | 15.1 to 15.5 | DOC. Backup and recovery are runbook statements in ARCH s17 and STOR s6, checked by restore drill |
| 16 | 16.1, 16.2, 16.3, 16.4, 16.10, 16.11 | DOC and SCHEMA. Table list, attributes, naming, seeds, and the price and capacity lock are verified by schema review and migration tests |
| 16 | 16.8, 16.9 | DOC. Decisions D-02 and D-06, APPROVED |
| 17 | 17.1, 17.2, 17.5, 17.6 | DOC and CI. RBAC s7 traceability script compares catalog and API codes. 17.6 is also covered by the deny-by-default test |
| 18 | 18.1, 18.11, 18.12 | DOC. They define the catalogue and risk list. 18.11 is satisfied when the implementation specs automate NA-01 to NA-55 |
| 19 | 19.1 to 19.6 | DOC and CI. Scope, quality gates, and dependency statements. Quality gates run in CI at every stage |

Criteria 18.2 to 18.10 are the NA catalogue groups themselves. Each is satisfied by the NA cases in section 2.

No requirement is left without a document location. No NA case is left without a requirement.

## 5. Spec `04-organization-tenancy`: requirement to code and test

Source: `.kiro/specs/04-organization-tenancy/requirements.md` (Requirements 1 to 16), `design.md`, and `tasks.md`. Property numbers are the correctness properties of that design (P1 to P22). Task numbers refer to `tasks.md`.

**Test status (2026-12-26).** All tasks in `tasks.md` are done, including the optional ones. The tests ran against a separate local PostgreSQL 16 test database (`docs/TEST_DATABASE.md`). Results and the verdict are in `docs/reviews/04-organization-tenancy-REVIEW.md`. Test files:

| Short name | File |
|---|---|
| PURE | `backend/tests/property/test_org_pure_properties.py` |
| ROUTES | `backend/tests/unit/test_org_route_table.py` |
| MIGDB | `backend/tests/integration/test_organizations_migration_db.py` |
| ISODB | `backend/tests/integration/test_organizations_isolation_db.py` |
| LIFEDB | `backend/tests/integration/test_organizations_lifecycle_db.py` |
| STATEDB | `backend/tests/integration/test_organizations_stateful_db.py` |
| FE-PROP | `frontend/src/lib/org/org.property.test.ts` |
| FE-UI | `frontend/src/test/organizations-ui.test.tsx` |
| E2E | `frontend/e2e/organization-tenancy.spec.ts` (mocked API) and `playwright.integration.config.ts` (real Backend and test database) |

The task references in the table below are kept. Each one now names a test that exists and passes.

Paths: backend code under `backend/app/`, frontend code under `frontend/src/`, migration `supabase/migrations/20250101000200_organizations_tenancy.sql` (MIG).

| Req | Topic | Code | Tests |
|---|---|---|---|
| 1 | Submit an organization application | `organizations/schemas.py`, `organizations/slug.py`, `organizations/service.py` (`create`), `api/organizations.py`, MIG; `lib/org/schemas.ts`, `routes/organization-new.tsx` | P1 (tasks 2.4, 9.5), P2 (4.2, 9.6), P3 (7.6), P6 (7.8); example tests 7.17 (1.5, 1.8: duplicate slug variants, concurrent creation, rate limits); shared fixture `frontend/src/test/fixtures/slug-cases.json` is read by PURE and FE-PROP |
| 2 | Schema, constraints, indexes | MIG (tables, triggers, helpers, `audit.append`) | Task 1.2 database tests (all 16 transition pairs, immutable columns, owner guard, deferred owner trigger, audit UPDATE, DELETE, TRUNCATE rejection, catalog checks); P11 (1.3). 2.13: `setup_test_db.py --recreate` applies both migrations in order on an empty database |
| 3 | Platform review queue and decisions | `organizations/transitions.py`, `organizations/service.py` (`DecisionService`), `api/platform.py`; `routes/platform-organizations.tsx`, `lib/org/transitions.ts` | P4 pure (2.5), P4 over HTTP (7.16), P17 (7.12); concurrent decisions (7.17); component test 10.6 (reason required) |
| 4 | Platform Administrator authorization | `auth/tenancy.py` (`platform_admin`), `api/platform.py` | P18 (7.13); example 7.17 (owner who is not an administrator gets 403); route-table test 7.5 |
| 5 | Approval, owner relationship, atomic creation | `organizations/service.py` (`create`, `SET CONSTRAINTS ALL IMMEDIATE`, `fail_after` hook), MIG deferred owner trigger | P12 (7.20), P8 and P9 (7.18); task 1.2 |
| 6 | Tenant resolution and membership validation | `auth/tenancy.py`, `auth/dependencies.py` (`access_kind`, `public_route`, `parsed_body`), `organizations/repository.py` | P5 pure (2.6) and HTTP (7.7), P6 (7.8), P7 (7.9), P3 (7.6); route-table and source tests (7.5) |
| 7 | Detail, settings update, my organizations | `api/organizations.py`, `organizations/schemas.py` (mappers), `organizations/service.py`; `routes/organization-home.tsx`, `routes/organizations.tsx` | P15 (4.3), P16 (7.11), P19 (7.14), P2 (4.2, 9.6); example 7.17 |
| 8 | Ownership transfer | `organizations/service.py` (`OwnershipService`), MIG `app.transfer_ownership` | P8 (7.18); examples 7.17 (concurrent transfers, `organization_not_operational`); task 1.2 |
| 9 | Organization status access behavior | `organizations/access.py`, `auth/tenancy.py`; `components/organization-status-screen.tsx`; `docs/ORGANIZATION_STATUS_ACCESS.md` (task 11.1) | P5 (2.6, 7.7), P13 (7.21); example 7.17; component test 10.6 (status screens). 9.8: PURE parses the docs table and compares it with `evaluate_access` |
| 10 | RLS for organization tables | MIG (policies, grants, forced RLS) | Task 1.2 (persona-by-operation table, zero-row cross-organization access, catalog checks); P7 (7.9). The `organization_id` forced-RLS migration check (10.12) is part of task 1.2 |
| 11 | Public routes and field visibility | `api/public.py`, `organizations/service.py` (`PublicService`), MIG `public.public_organizations` view | P14 (7.10), P6 (7.8); route-table test 7.5 (public prefix) |
| 12 | Audit events | `audit/service.py`, MIG `audit.append` and triggers, call sites in `organizations/service.py` | P10 (7.19), P11 (1.3), P20 (7.15); task 1.2 |
| 13 | Data model integrity | MIG (composite unique keys, `ON DELETE RESTRICT`, UUID keys) | Task 1.2 catalog checks. 13.5 (no `seq` in responses) is covered by P15 (4.3) |
| 14 | Frontend workflows | `lib/org/*`, `lib/api/organizations.ts`, `lib/api/platform.ts`, `lib/auth/session-store.tsx`, `components/organization-switcher.tsx`, `components/app-header.tsx`, `routes/organization-*.tsx`, `routes/organizations.tsx`, `routes/platform-organizations.tsx`, `router.tsx` | P1 (9.5), P2 (9.6), P21 (9.7), P22 (9.8); component tests (10.6); Playwright flow (10.7) |
| 15 | Tests | All of the above | This table. 15.13 (quality gates): see the review document |
| 16 | Rate limits, errors, dependencies, documentation | `api/*` (limiter names), `factory.py` (error codes, `PUBLIC_ROUTES`), `docs/` | 16.2 and 16.1: tasks 7.5, 7.17 (ROUTES, LIFEDB). 16.3: no dependency added, see `DEPENDENCIES.md`. 16.4 to 16.7: documentation criteria checked by reading (tasks 11.1 and 11.2). 16.8: P20 (7.15) |

### Property to requirement index (spec 04)

| Property | Subject | Criteria | Task | Status |
|---|---|---|---|---|
| P1 | Slug validation matches the reference rule | 1.4, 1.11, 14.1 | 2.4, 9.5 | Passing (PURE, FE-PROP) |
| P2 | Application field validation | 1.3, 7.8, 14.1 | 4.2, 9.6 | Passing (PURE, FE-PROP) |
| P3 | Unknown and forbidden body fields rejected | 1.2, 3.6, 6.9, 7.6, 8.5, 15.9 | 7.6 | Passing (LIFEDB) |
| P4 | Decisions follow the transition table | 2.3, 3.2 to 3.7, 3.9 | 2.5, 7.16 | Passing (PURE, LIFEDB) |
| P5 | Status access matrix | 4.2, 6.5, 7.7, 8.4, 9.1 to 9.3, 9.7, 9.8 | 2.6, 7.7 | Passing (PURE, ISODB) |
| P6 | Missing and inaccessible resources look identical | 6.3, 6.4, 9.7, 11.3 | 7.8 | Passing (ISODB) |
| P7 | Cross-organization isolation | 6.1, 6.8, 10.9, 10.10, 15.1 | 7.9 | Passing (ISODB, MIGDB) |
| P8 | Exactly one active owner at every committed state | 2.5 to 2.7, 5.4, 5.6, 8.1 to 8.3 | 7.18 | Passing (STATEDB) |
| P9 | Pending applications per creator never exceed three | 1.7 | 7.18 | Passing (STATEDB, LIFEDB) |
| P10 | Audit rows match committed changes | 3.9, 12.1 to 12.3, 12.7, 12.8 | 7.19 | Passing (STATEDB) |
| P11 | Audit metadata free of secrets and personal data | 2.10, 12.2, 12.6 | 1.3 | Passing (MIGDB, LIFEDB) |
| P12 | Creation is atomic | 5.1, 5.2, 12.4, 15.6 | 7.20 | Passing (LIFEDB) |
| P13 | Suspend then reinstate preserves data | 9.5, 9.6 | 7.21 | Passing (LIFEDB) |
| P14 | Public view exposes only approved Public_Fields | 9.4, 11.1, 11.2, 11.5, 11.7 | 7.10 | Passing (ISODB) |
| P15 | Models expose fields by caller kind | 7.4 | 4.3 | Passing (PURE) |
| P16 | My organizations returns the caller's active memberships | 7.1, 7.2 | 7.11 | Passing (LIFEDB) |
| P17 | Platform list filters and orders | 3.1 | 7.12 | Passing (LIFEDB) |
| P18 | Non-administrators cannot use platform routes | 4.2 to 4.4, 4.6 | 7.13 | Passing (ISODB) |
| P19 | Settings update changes only name and description | 7.5 | 7.14 | Passing (LIFEDB) |
| P20 | Logs exclude personal and secret data | 16.8 | 7.15 | Passing (LIFEDB) |
| P21 | Current organization resolution | 14.5 | 9.7 | Passing (FE-PROP) |
| P22 | Organization ID appears only in the path | 14.16 | 9.8 | Passing (FE-PROP) |

The NA cases of section 3 that this spec makes testable (NA-01 to NA-06, NA-10, NA-47, NA-51, NA-52, NA-53) are covered by ISODB and MIGDB (cross-organization 404, foreign writes, platform 403, forged claims).

## 6. Spec `05-membership-rbac`: requirement to code and test

Source: `.kiro/specs/05-membership-rbac/requirements.md` (Requirements 1 to 28), `design.md`, and `tasks.md`.

**Test status.** The implementation tasks (migration, backend, frontend) are done. **None of the optional test tasks is written**: 1.4, 1.5, 3.9, 3.10, 3.11, 5.2 to 5.8, 7.9 to 7.14, and 9.1 (and the document consistency tests, 10.6). No test file named for this spec exists. The "Tests" column therefore records the planned test task, marked "not written", and never claims a passing test. The only test-related deliverables that exist are the shared helper `backend/tests/support_org.py` (task 5.1, 14 personas, no tests) and the confirmation in task 5.9 that existing suites are unaffected. Do not read this table as coverage. The review document (task 11.1) records the real counts once tests exist.

Paths: backend code under `backend/app/` (`rbac/`, `api/memberships.py`, `api/invitations.py`, `auth/tenancy.py`), frontend code under `frontend/src/` (`components/rbac/`, `lib/rbac/`, `lib/api/invitations.ts`, `routes/`), migration `supabase/migrations/20250101000300_membership_rbac.sql` (MIG2).

| Req | Topic | Code | Tests |
|---|---|---|---|
| 1 to 3 | Apply, approve or reject, suspend, reinstate, remove | `rbac/service.py`, `rbac/repository.py`, `api/memberships.py`, MIG2; `routes/membership-applications.tsx`, `routes/members-invitations.tsx` | Not written: 1.5, 3.10, 5.3, 5.7, 7.10 |
| 4 | Leave an organization | `rbac/service.py`, `api/memberships.py`, MIG2 | Not written: 1.5, 5.5, 5.7 |
| 5 | Membership state machine | `rbac/transitions.py`, MIG2 | Not written: 3.9 (pure), 3.10 (SQL versus oracle), 5.8 (state machine) |
| 6, 7 | Last-owner protection, concurrency | MIG2 (owner guard, row locks), `rbac/service.py` | Not written: 1.5, 5.5, 5.8 |
| 8 to 10 | Create, accept, list, and revoke invitations; token secrecy | `rbac/service.py`, `api/invitations.py`, MIG2; `routes/invitation-accept.tsx`, `components/rbac/copy-once-field.tsx` | Not written: 5.6, 7.14 |
| 11, 12 | Permission catalog, role templates | `rbac/catalog.py`, MIG2 (seeds); `lib/rbac/schemas.ts` | Not written: 1.4, 3.9, 10.6 (catalog versus docs) |
| 13 to 15 | Roles, privilege escalation rules, role assignment | `rbac/escalation.py`, `rbac/service.py`, `rbac/schemas.py`; `components/rbac/permission-checklist.tsx` | Not written: 3.9, 3.10, 5.2, 5.4, 7.12 |
| 16, 17 | Authorization from the database, 404 and 403 order | `auth/tenancy.py` (`require_permission`), `rbac/repository.py`, MIG2 helpers | Not written: 3.11 (route table), 5.2 (matrix), 5.3 (isolation), 5.4 |
| 18 | RLS and database privileges | MIG2 | Not written: 1.4, 1.5, 5.3 |
| 19 | Input validation and data privacy | `rbac/schemas.py` (`extra="forbid"`) | Not written: 3.11, 5.4, 5.7 |
| 20 | Audit | `rbac/service.py`, MIG2 (audit extensions) | Not written: 1.5, 5.7 |
| 21 to 23 | Frontend screens, navigation gating, responsive layout and accessibility | `routes/`, `components/rbac/`, `permission-gate.tsx`, `section-tabs.tsx` | Not written: 7.9 to 7.13, 9.1 |
| 24, 25 | Backend, database, and frontend test coverage | This table | Not met until the optional test tasks are written |
| 26 | Documentation | `docs/RBAC_MATRIX.md`, `API_PLAN.md`, `DATABASE_SCHEMA.md`, `ORGANIZATION_STATUS_ACCESS.md`, `SECURITY_BASELINE.md`, `TEST_DATABASE.md`, this file (tasks 10.1 to 10.5) | Not written: 10.6 (document-versus-code consistency tests) |
| 27 | Review file and verdict | `docs/reviews/05-membership-rbac-REVIEW.md` (task 11.1) | Pending |
| 28 | Scope limits | Whole spec | None (documentation criterion) |

Negative authorization cases that this spec will make testable (NA-05 to NA-18, NA-47, NA-48, NA-52, NA-53) have no spec-05 test yet. Their coverage from spec 04 (section 5) applies only to organization-level behavior, not to membership or role endpoints.

## 7. Spec `06-events-registration-attendance`: requirement to code and test

Source: `.kiro/specs/06-events-registration-attendance/requirements.md` (Requirements 1 to 26), `design.md`, and `tasks.md`. Property numbers (P1 to P14) are the correctness properties of that design.

Paths: migration `supabase/migrations/20250101000400_events_registration_attendance.sql` (MIG3); backend code under `backend/app/events/` and `backend/app/api/` (`events.py`, `registrations.py`, `attendance.py`, `public.py`, `me.py`); frontend code under `frontend/src/` (`routes/`, `components/`, `lib/api/events.ts`, `lib/events/`). Test paths are relative to `backend/tests/` unless they start with `frontend/`.

Short names: DB = `db/test_events_migration.py`, `db/test_events_constraints.py`, `db/test_events_rls.py`. API = `api/test_events_<name>.py`. PROP = `property/test_events_<name>.py`. UNIT = `unit/test_events_cursor_rules_errors.py`. CONC = `concurrency/test_events_concurrency.py`. E2E = `frontend/e2e/events-registration-attendance.spec.ts`. Shared helper: `api/events_support.py` (no tests).

| Req | Topic | Code | Tests |
|---|---|---|---|
| 1 | Data model, stored states, DELETE rejected | MIG3 (tables, triggers) | DB constraints (status pairs, windows, locked fields, DELETE and TRUNCATE) |
| 2 | Derived states | `events/states.py` | PROP `states_properties` (P1), `states_monotonic_properties` (P2); UNIT |
| 3 | Create and edit events | `events/service.py`, `events/schemas.py`, `api/events.py` | API `crud`; PROP `roundtrip_properties` (P3), `invalid_body_properties` (P4), `locked_properties` (P5); API `audit` (3.9) |
| 4 | Ticket types | `events/service.py`, MIG3 triggers | API `crud`; DB constraints; API `audit` (4.10) |
| 5 | Publish, cancel, complete, archive | `events/service.py`, MIG3 (`transition_event`) | API `crud`; CONC (5.10); API `audit` (5.8, 5.9) |
| 6 | Event list and detail | `events/service.py`, `events/cursor.py` | API `crud` (status filter, cursor); API `exposure` (6.5, 6.6); PROP `pagination_properties` (P13); UNIT (cursor) |
| 7 | Free registration | `events/service.py`, `api/registrations.py` | API `registration_rules`; API `audit` (7.5) |
| 8 | Paid registration stays `pending_payment` | `events/service.py`, MIG3 (`registrations_status_guard`) | API `paid_never_confirmed`; API `registration_rules` (8.7); DB constraints (8.3) |
| 9 | Capacity, windows, duplicates | MIG3 (`register_for_event`, capacity trigger) | API `registration_rules`; CONC (9.1, 9.3, 9.7); PROP `registration_gating_properties` (P6), `no_oversell_properties` (P7); DB constraints (9.4, 9.5) |
| 10 | Cancellation | MIG3 (`cancel_registration`), `api/registrations.py` | API `cancel_and_mine`; PROP `capacity_state_machine` (P8); API `audit` (10.6) |
| 11 | QR ticket token | `events/tokens.py`, MIG3 (`issue_ticket`) | PROP `token_format_properties` (P9), `token_hash_properties` (P10), `rotation_properties` (P11); API `token_misuse`; API `checkin_flow` (11.4); frontend `components/qr-ticket.test.tsx` (11.9) |
| 12 | Check-in by QR scan | `events/service.py`, `api/attendance.py`, MIG3 (`record_check_in`) | API `token_misuse`; API `checkin_flow` (12.1, 12.6, 12.10); CONC (12.7); API `rbac_matrix` (12.12); API `audit` (12.8, 12.9) |
| 13 | Manual attendance | `api/attendance.py`, MIG3 (`record_manual_check_in`) | API `checkin_flow`; API `paid_never_confirmed` (13.2); frontend `routes/event-attendance.test.tsx` (13.6) |
| 14 | Check-in reversal | `api/attendance.py`, MIG3 (`reverse_check_in`) | API `checkin_flow`; API `rbac_matrix` (14.3); DB constraints (14.6, 14.7); API `audit` (14.4) |
| 15 | Participant list, attendance summary | `events/service.py`, MIG3 (`list_event_registrations`, `event_attendance`) | PROP `attendance_counts_properties` (P12), `list_exposure_properties` (P14), `pagination_properties` (P13); API `exposure` (15.4); API `cross_org` (15.6); UNIT (15.7) |
| 16 | My registrations | `api/me.py`, MIG3 (`my_registrations`) | API `cancel_and_mine`; frontend `routes/my-tickets.test.tsx` |
| 17 | Public event routes | `api/public.py`, MIG3 (`public_list_events`, `public_get_event`) | API `exposure`; DB rls (17.6) |
| 18 | Tenant isolation, error shape | `auth/tenancy.py`, `events/errors.py` | API `cross_org`; API `rbac_matrix`; DB rls; UNIT (error mapping, 18.2) |
| 19 | Permission enforcement | `auth/tenancy.py`, `rbac/catalog.py` | API `rbac_matrix` (incl. Platform Administrator without membership, 19.7) |
| 20 | Audit trail | MIG3 (`audit.append` in each function) | API `audit` |
| 21 | Event screens | `routes/events.tsx`, `event-detail.tsx`, `event-form.tsx` | frontend `routes/event-form.test.tsx`, `routes/events.test.tsx`, `routes/events-a11y.test.tsx`, `lib/events/helpers.test.ts`; E2E |
| 22 | Public page, registration, tickets | `routes/public-event.tsx`, `routes/my-tickets.tsx`, `components/qr-ticket.tsx` | frontend `routes/public-event.test.tsx`, `routes/my-tickets.test.tsx`, `components/qr-ticket.test.tsx`, `lib/api/events.test.ts` (22.10); E2E |
| 23 | Participant list, attendance screens | `routes/event-registrations.tsx`, `event-attendance.tsx`, `lib/events/use-qr-scanner.ts` | frontend `routes/event-registrations.test.tsx`, `routes/event-attendance.test.tsx`, `lib/events/use-qr-scanner.test.tsx`, `routes/events-a11y.test.tsx` (23.9); E2E |
| 24 | Migration | MIG3 | DB migration (apply on empty and Stage 5 databases, earlier files unchanged, rollback note, six `is_enforced` flips, no row count change); DB constraints; DB rls |
| 25 | Test coverage | This table | See the Requirement 25 table below |
| 26 | Documentation and review | `docs/DATABASE_SCHEMA.md`, `API_PLAN.md`, `RBAC_MATRIX.md`, this file, `TEST_DATABASE.md`; `docs/reviews/06-events-registration-attendance-REVIEW.md` (task 19.1) | Documentation criteria, checked by reading. 26.5 to 26.7: review file |

### Requirement 25 to test file

| Criterion | Test files |
|---|---|
| 25.1 | DB migration, DB constraints, DB rls |
| 25.2 | API `rbac_matrix` |
| 25.3 | API `cross_org` |
| 25.4 | CONC; PROP `no_oversell_properties`, `capacity_state_machine` |
| 25.5 | API `registration_rules` (windows, duplicate, cancelled event), API `checkin_flow` and CONC (duplicate check-in) |
| 25.6 | API `exposure`; PROP `list_exposure_properties` |
| 25.7 | API `token_misuse` |
| 25.8 | API `paid_never_confirmed`; DB constraints |
| 25.9 | API `audit` |
| 25.10 | The frontend test files named in Requirements 21 to 23 |
| 25.11 | E2E |
| 25.12 | PROP `states_properties`, `roundtrip_properties`, `registration_gating_properties`, `no_oversell_properties`, `capacity_state_machine`, `token_format_properties`, `token_hash_properties`, `attendance_counts_properties` and the other `property/test_events_*` files |
| 25.13, 25.14 | `db_guard.py` and `unit/test_db_guard.py` (unchanged); verified by the full run with `JORO_TEST_DATABASE_URL` set |
| 25.15 | Route-table test (updated, no assertion weakened) and the Stage 1 to 5 suites |

Test counts are recorded in `docs/reviews/06-events-registration-attendance-REVIEW.md` (task 19.1), not here. The Playwright flow is written. It runs only in the integration run (real Backend and test database) and is skipped in the default run. Whether it ran is recorded in the review.
