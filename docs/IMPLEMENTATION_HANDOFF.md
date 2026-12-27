
# Implementation Handoff

Status: design complete. Specs 02, 03 (authentication and profiles), and 04 (organization tenancy, tests pending) are partly implemented, as noted per item. This checklist maps the work in the architecture and security documents to the later specs that will build it. Every item starts unchecked. An implementation spec ticks an item only when the code, tests, and docs for it are merged and the quality gates are green.

## How to read this document

- **Owning spec** names are placeholders. Only `00-product-scope` and `01-architecture-security` exist in `.kiro/specs` today. Later specs follow the stages in `DEVELOPMENT_PLAN.md`. Rename the placeholders when the specs are created.
- **Requirements** are criteria of `.kiro/specs/01-architecture-security/requirements.md`. Section references use the short names in `TRACEABILITY.md` (ARCH, DB, RBAC, API, TM, STOR, SEC, DEV).
- **NA cases** are the negative authorization cases NA-01 to NA-55 in `THREAT_MODEL.md` section 5. The mapping from requirement to NA case is in `TRACEABILITY.md`. Requirement 18.11 requires the implementation specs to automate them.
- **Blocking decisions**: all P-1 to P-9, D-01 to D-03, D-06, D-07, S-1, and S-2 are `APPROVED` in `ARCHITECTURE_DECISIONS.md`. No decision blocks implementation. Remaining items are Stage 0 tooling checks, named per item.
- Correctness properties 1 to 18 are defined in `design.md`. They are listed under the item that owns them.

## Spec map

| Placeholder spec | Plan stage | Scope |
|---|---|---|
| `02-project-foundation` | Stage 0 | Repository, tooling, CI, health endpoints, logging, error envelope |
| `03-identity-tenancy` | Stage 1 | Schema core, RLS, roles and permissions, audit service, authorization dependencies |
| `04-organization-registration` | Stage 2 | Organization registration and approval |
| `05-members-core-team` | Stage 3 | Memberships, invitations, role management |
| `06-events-registration` | Stage 4 | Events and free registrations |
| `07-paid-registration-tickets` | Stage 5 | Payments, proof upload, QR tickets |
| `08-attendance` | Stage 6 | Scan and check-in |
| `09-cashbook` | Stage 7 | Ledger, expenses, adjustments |
| `10-documents-announcements` | Stage 8 | Documents and signed URLs |
| `11-hardening-delivery` | Stage 9 | Security review, Playwright flows, deployment, backup runbook |

## Checklist

### A. Repository and CI setup

- [ ] **A1. Repository layout and tooling**
  - Create `frontend/`, `backend/`, `supabase/`, `docs/` layout, `.gitignore`, `.editorconfig`, version pins, `CONTRIBUTING.md`, real `README.md`.
  - Owning spec: `02-project-foundation`
  - Requirements: 19.1, 19.3, 12.1
  - NA cases: none (verified by CI and build)
  - Blocking decisions: none. P-8 (versions, component library, Python host, layout) is approved. Stage 0 task: confirm the exact Python and Node patch versions that install cleanly.

- [ ] **A2. Quality gates in GitHub Actions**
  - Frontend lint, TypeScript check, tests. Backend lint (Ruff), mypy, tests. Migration validation on a clean database. Policy audit (RLS enabled and forced on every tenant table, no private bucket policy for `anon` or `authenticated`). Authorization and tenant-isolation tests. Gate list is completed in the "Quality gates and performance" section.
  - Owning spec: `02-project-foundation`, extended by every later spec
  - Requirements: 19.3, 5.1, 5.3, 7.1, 18.11
  - NA cases: NA-54 and NA-55 run in every stage's CI (TM s6)
  - Blocking decisions: none

- [ ] **A3. `.env.example` and environment validation**
  - Placeholders only, startup settings validation that fails when a production-like environment lacks a required value, separate values per environment, service-role key backend only.
  - Owning spec: `02-project-foundation`
  - Requirements: 12.1 to 12.7, 1.5
  - NA cases: none (config tests)
  - Blocking decisions: none. P-9 (staging environment) is approved.

- [ ] **A4. Secret scanning**
  - gitleaks in CI and as a pre-commit check, real values only in host and GitHub secret stores.
  - Owning spec: `02-project-foundation`
  - Requirements: 12.4, 19.3
  - NA cases: none (CI gate)
  - Blocking decisions: none

- [ ] **A5. Dependency review and vulnerability audit**
  - Approve each dependency from the DEV "Dependency plan" with its purpose. Run `pip-audit` and `npm audit` in CI. Record each addition in the spec that introduces it.
  - Owning spec: `02-project-foundation`, then each spec that adds a dependency
  - Requirements: 19.3, 19.5, 19.6
  - NA cases: none (CI gate)
  - Blocking decisions: none. Remaining Stage 0 tooling item: the dependency list is "to be approved in Stage 0" in DEV, so confirm the final list when scaffolding.

- [ ] **A6. Health endpoints and first tests per tier**
  - One health test each for frontend build, backend, and database connectivity. CI green on an empty app.
  - Owning spec: `02-project-foundation`
  - Requirements: 19.1, 14.1
  - NA cases: none
  - Blocking decisions: none

### B. Database

- [ ] **B1. Migrations for the 21 tables**
  - Supabase CLI SQL migrations in `supabase/migrations` as the only schema source. UUID keys, UTC timestamps, `bigint` money plus currency, composite foreign keys, single-owner index, one active registration per user and event, partial unique index on check-ins, unique `source_payment_intent_id`, `seq` on `audit_logs`, price and capacity lock after registrations exist.
  - Done by `03-authentication-profiles` (partial): [x] `profiles` table (with `deactivation_requested_at`, `is_platform_admin`, RLS enabled and forced, column grants excluding `status` and `is_platform_admin`), [x] `rate_limit_counters` table, [x] `app.current_user_id()` and `app.current_email_confirmed()` helpers. The item stays open for the remaining tables.
  - Done by `04-organization-tenancy` (partial, code written, migration not yet validated against a database): [x] `organization_categories` (six seeded codes), `organizations`, `organization_memberships` (partial unique owner index, composite unique key `(organization_id, id)`), and `audit_logs` in `supabase/migrations/20250101000200_organizations_tenancy.sql`, [x] status transition, immutable column, owner guard, and audit immutability triggers, [x] `public.public_organizations` view, [x] manual ROLLBACK NOTE. Still open: the other tables listed above.
  - Owning spec: `03-identity-tenancy` (core tables), then the spec that owns each table (`06`, `07`, `08`, `09`, `10`)
  - Requirements: 16.1 to 16.12, 6.10, 9.1, 9.2, 10.9, 11.3
  - NA cases: NA-09 (16.7), NA-18, NA-31 (16.5), NA-41 and NA-46 (16.12), NA-50 (16.6)
  - Properties: 2, 7, 10, 13
  - Blocking decisions: none. P-1 approved. D-01 (platform admin flag on `profiles`), D-02 (ticket hash on `event_registrations`), D-03 (history through `audit_logs`), D-06 (join rejection stored as `removed`) approved.

- [ ] **B2. RLS policies and helper functions**
  - Enable and force RLS on every tenant table. Four `app.*` helper functions. No grants to `anon` and `authenticated` on tenant tables. Immutable ledger and audit tables for the application role.
  - Done by `04-organization-tenancy` (partial, not yet validated against a database): [x] RLS enabled and forced on the four new tables, [x] helpers `app.is_active_member`, `app.is_active_owner`, `app.is_platform_admin`, `app.is_pending_creator`, `app.is_reserved_slug`, [x] `app.transfer_ownership()` and `audit.append()` as the only write paths for ownership change and audit rows, [x] privileges revoked from `anon`, `authenticated`, and `PUBLIC`. The P-2 prototype against a real pooler is still open. Policies for later tables stay open.
  - Owning spec: `03-identity-tenancy`, extended by each spec that adds a table
  - Requirements: 5.1 to 5.10
  - NA cases: NA-38, NA-41, NA-46, NA-52, NA-53
  - Properties: 2, 13
  - Blocking decisions: none. Stage 0 or 1 task: prototype P-2 (`SET LOCAL ROLE`, `SET LOCAL request.jwt.claims`, asyncpg without prepared statements behind the transaction pooler) before building on it, as DEV risks require.

- [ ] **B3. RLS-aware database access layer**
  - Limited-privilege application role, per-transaction RLS context, async SQLAlchemy session dependency.
  - Owning spec: `03-identity-tenancy`
  - Requirements: 5.4, 5.9
  - NA cases: NA-41, NA-46 (direct SQL as the application role)
  - Blocking decisions: none. Same P-2 prototype as B2.

- [ ] **B4. Seeds**
  - `permissions` and `organization_categories` seeded by migration. Demo data in a separate command, never run in production. Two-organization fixture for isolation tests. University wording appears only in demo seed data.
  - Owning spec: `03-identity-tenancy` (catalog and fixture), `11-hardening-delivery` (demo data)
  - Requirements: 16.10, 6.1, 17.1
  - NA cases: supports every NA case through the two-organization fixture
  - Blocking decisions: none

### C. Authentication and authorization

- [ ] **C1. Authentication and JWT verification**
  - Bearer-only, no cookies, exact CORS origins. Verify signature, algorithm allowlist, `exp`, audience, issuer, and `sub`. Reject `none`. Require the email-confirmed claim where RBAC says so. Platform Administrator status read from the database, never from a claim.
  - Done by `03-authentication-profiles` (partial): [x] bearer-only token verification (signature, algorithm allowlist, `exp`, `iss`, `aud`, `sub`, `role`, `none` rejected), [x] uniform 401 `unauthenticated`, [x] profile ensure on first call, [x] confirmed email read from `auth.users` through `app.current_email_confirmed()` (D-2), [x] account status check (403 `account_disabled`), [x] `/me` routes. Platform Administrator lookup from the database flag is not yet used by any route and stays open, with tenant-aware checks.
  - Owning spec: `03-identity-tenancy` (verification dependency, profile lookup, platform flag)
  - Requirements: 1.1 to 1.7, 2.1 to 2.8
  - NA cases: NA-18, NA-49, NA-54, NA-55
  - Blocking decisions: none. P-3 (JWKS preferred) and P-7 (confirmed email) approved. Stage 0 task: check the Supabase project signing mode and set `JWT_ALGORITHMS` to match.

- [ ] **C2. Tenant resolution dependency**
  - Organization taken only from the URL path, membership checked against the database, foreign or missing objects return the same 404 body, suspended or pending organizations handled per RBAC s6.
  - Done by `04-organization-tenancy`: [x] `backend/app/auth/tenancy.py` (`member`, `operational_member`, `owner`, `platform_admin`), organization ID from the URL path only, one 404 call site for invalid UUID, unknown organization, and non-active membership, [x] Operational_Guard driven by the pure `evaluate_access` table, [x] `platform_admin` reads the database flag on every request. Tests are pending (see section "Decisions and notes from `04-organization-tenancy`").
  - Owning spec: `03-identity-tenancy`
  - Requirements: 3.1 to 3.9
  - NA cases: NA-01 to NA-04, NA-06, NA-11, NA-29, NA-34, NA-47, NA-51
  - Properties: 1
  - Blocking decisions: none

- [ ] **C3. Authorization dependencies and route-table test**
  - One access dependency per route (public, authenticated, member, permission, platform admin). A test walks the registered routes and fails on any route without exactly one. `/platform` routes require the Platform Administrator flag. Write schemas use `extra="forbid"`.
  - Done by `04-organization-tenancy` (partial): [x] `access_kind` markers on `authenticated`, `member`, `operational_member`, `owner`, `platform_admin`, and a `public_route` marker, [x] `parsed_body(model, after=...)`, [x] `extra="forbid"` write schemas for the new routes. The route-table test (task 7.5) is not yet written, so the item stays open.
  - Owning spec: `03-identity-tenancy`, route-table test runs in every later spec
  - Requirements: 4.1 to 4.11
  - NA cases: NA-05 to NA-10, NA-17, NA-18, NA-41, NA-46
  - Properties: 3, 4
  - Blocking decisions: none

- [ ] **C4. Roles and permissions**
  - Fixed permission catalog from `RBAC_MATRIX.md`, default role templates, organization-defined roles drawn only from the catalog, resolution as the union of active roles plus ownership, escalation rules, single Owner, ownership transfer, role and membership history.
  - Owning spec: `03-identity-tenancy` (catalog, resolution), `05-members-core-team` (role management and invitations)
  - Requirements: 6.1 to 6.12, 17.1 to 17.6
  - NA cases: NA-12 to NA-16, NA-48
  - Properties: 5, 6, 7
  - Blocking decisions: none. Stage 0 or 1 task: add the RBAC s7 traceability script that compares the catalog, migrations, and `API_PLAN.md` codes.

- [ ] **C5. Audit service**
  - Append-only `audit_logs`, written in the same transaction as the action, fail closed, metadata allowlist, `audit.view` for Owner and Administrator only, `seq` ordering. Covers membership, roles, invitations, event publish, payments, check-ins, finance, documents, and admin actions.
  - Done by `04-organization-tenancy` (partial): [x] `audit_logs` table with `seq`, secret-key rejection trigger, and append-only triggers (UPDATE, DELETE, TRUNCATE), [x] `audit.append()` taking no actor argument, [x] `AuditService.append`, [x] events `organization.registered`, `organization.owner_assigned`, the four decisions, and `organization.ownership_transferred`. Open: the `audit.view` read route (RLS lets the Platform Administrator and the active owner select, OI-10), role and membership audit events, and an audit row for organization settings changes (gap: `DATABASE_SCHEMA.md` 4.2 lists settings change, this spec writes none).
  - Owning spec: `03-identity-tenancy`, each later spec adds its actions
  - Requirements: 8.1 to 8.8
  - NA cases: NA-46, NA-54 (8.5)
  - Properties: 13, 16, 18
  - Blocking decisions: none. D-03 (history through `audit_logs`) approved.

### D. Feature domains

- [ ] **D1. Organization registration and approval**
  - Creator becomes Owner, status `pending`, Platform Administrator approve, reject, suspend, all audited.
  - Done by `04-organization-tenancy` (code written, tests pending): [x] `POST /organizations` creates the organization as `pending` with the creator as owner in one transaction, [x] platform list and decision routes (approve, reject, suspend, reinstate), all audited, [x] Frontend application form, organization list, switcher, status screens, and review screen. Approval creates no role templates (OI-2).
  - Owning spec: `04-organization-registration`
  - Requirements: 3.7, 4.10, 6.10, 8.1
  - NA cases: NA-05 to NA-09 (platform routes), NA-47
  - Blocking decisions: none

- [ ] **D2. Events and registrations**
  - Event CRUD, draft and publish, ticket types, capacity under row lock, free registration, cancellation, one active registration per user and event, server-side price snapshot, price and capacity lock after registrations exist.
  - Owning spec: `06-events-registration`
  - Requirements: 11.1 to 11.5, 16.3, 16.6
  - NA cases: NA-07, NA-08 (price and status in the body), NA-09, NA-30
  - Properties: 10, 12
  - Blocking decisions: none

- [ ] **D3. Payments and ledger**
  - Manual proof upload, payment intents and attempts, verification by a different user, idempotent decisions, single income transaction per intent, immutable `financial_transactions`, one-step expense approval with separation of duties, adjustments instead of edits, cashbook balance formula, label "cashbook balance". Any simulated provider is labeled "development simulation".
  - Owning spec: `07-paid-registration-tickets` (payments), `09-cashbook` (ledger, expenses, adjustments)
  - Requirements: 9.1 to 9.11, 11.6 to 11.15
  - NA cases: NA-25 to NA-31, NA-41 to NA-45
  - Properties: 11, 13, 14, 15
  - Blocking decisions: none. D-07 (income counts without approval) approved.

- [ ] **D4. Tickets and check-in**
  - Opaque random token from `secrets`, stored hashed, QR payload equals the raw token, issued after confirmation, atomic single-use check-in, check-in window, reversal audited, rotation on each show, rate limiting on scans.
  - Owning spec: `07-paid-registration-tickets` (issuance), `08-attendance` (scan and check-in)
  - Requirements: 10.1 to 10.14
  - NA cases: NA-19 to NA-24
  - Properties: 8, 9
  - Blocking decisions: none. P-4 (database rate counter), P-6 (2 hour window), D-02, S-2 (ticket rotation on each show) approved.

- [ ] **D5. Documents and storage**
  - Private buckets, upload through the backend adapter, MIME allowlist plus magic bytes, size caps, random object keys, per-document access level, signed URLs capped at 300 seconds and issued only after authorization, 404 on denial, payment proof access rule. No malware scanning (residual risk in TM).
  - Owning spec: `07-paid-registration-tickets` (payment proof), `10-documents-announcements` (documents)
  - Requirements: 7.1 to 7.13
  - NA cases: NA-32 to NA-40
  - Properties: 17
  - Blocking decisions: none. S-1 (upload size caps) approved.

### E. Operations

- [ ] **E1. Logging and error handling**
  - Structured logging with request ID, redaction of JWTs, passwords, Authorization headers, token hashes, and signed URLs. Error envelope with request ID. Status table of ARCH s15 (401, 403, 404, 409, 413, 415, 422, 429, 500, 503). No stack traces or SQL in responses.
  - Owning spec: `02-project-foundation` (logging and envelope), every later spec (domain error codes)
  - Requirements: 13.1 to 13.8, 14.1 to 14.7
  - NA cases: NA-50 (13.7), NA-54 (14.3)
  - Properties: 18
  - Blocking decisions: none. P-5 (no external error tracking for the demo) approved.

- [ ] **E2. Backup and restore runbook**
  - Document backup assumptions for Supabase database and storage, restore drill steps, retention of audit and financial records, and where files and database are restored together.
  - Owning spec: `11-hardening-delivery`
  - Requirements: 15.1 to 15.5
  - NA cases: none (documentation criteria)
  - Blocking decisions: none. Stage 0 task: confirm the backup tier of the chosen Supabase plan before writing the runbook.

- [ ] **E3. Frontend authorization and states**
  - Supabase Auth in the browser with the anon key only, API calls with bearer tokens, loading, empty, error, and permission-denied states for every screen. React visibility is never the authorization.
  - Done by `03-authentication-profiles` (partial): [x] Supabase Auth client with the anon key only (PKCE), [x] bearer calls to the backend, [x] sign-up, sign-in, verify-email, reset-password, and profile screens with loading, error, and permission-denied states. Feature screens of later specs and the accessibility pass remain open.
  - Owning spec: each feature spec, `11-hardening-delivery` for the accessibility pass
  - Requirements: 1.1 to 1.7, 4.1
  - NA cases: NA-55
  - Blocking decisions: none

- [ ] **E4. Final security review and critical-flow tests**
  - Review against `SECURITY_BASELINE.md`, Playwright flows (register organization, approve, create event, register, pay, ticket, check-in, expense approval, cross-organization denial), confirm all NA-01 to NA-55 are automated.
  - Owning spec: `11-hardening-delivery`
  - Requirements: 18.1 to 18.12, 19.1
  - NA cases: all NA-01 to NA-55
  - Properties: 1 to 18
  - Blocking decisions: none

## Decisions and notes from `03-authentication-profiles`

All items below are working assumptions, pending user confirmation. Full text is in `.kiro/specs/03-authentication-profiles/design.md`.

### Spec split (OI-2)

The spec is named `03-authentication-profiles`. It covers authentication and profiles only. The spec `03-identity-tenancy` keeps tenant resolution, roles and permissions, the audit service, and the authorization dependencies (items B2, B3, C2 to C5 and the rest of B1, C1, C3).

### No audit row for profile changes (OI-7)

`display_name` changes write no audit row. `API_PLAN.md` may list an audit entry for profile updates. The design departs from it. Confirm, or add the audit row when the audit service (C5) exists. Logs never include `display_name` or `email`.

### Deviations from requirements (D-1 to D-5)

| ID | Working assumption | Status |
|---|---|---|
| D-1 | `nbf` is validated with 30 seconds of leeway when present, not required, because Supabase tokens do not document it. Requirement 3.3 needs amending. | Pending user confirmation |
| D-2 | `email_verified` comes from `app.current_email_confirmed()` (reads `auth.users.email_confirmed_at`), not from token metadata. | Pending user confirmation |
| D-3 | Mutating routes read the body in a `parsed_body` dependency after `authenticated`, so a bad token returns 401 before any 422. | Pending user confirmation |
| D-4 | The frontend password schema counts characters (12 to 72) and also rejects more than 72 UTF-8 bytes (bcrypt limit). | Pending user confirmation |
| D-5 | The rate limiter increments in its own committed transaction, so a rejected request keeps its count. | Pending user confirmation |

### Implementation notes

- Backend `rate_limit(name, kind)` takes a `kind` argument (`"read"` or `"write"`). It selects `RATE_LIMIT_READ_PER_MINUTE` or `RATE_LIMIT_WRITE_PER_MINUTE`. Later specs must pass the right kind.
- `CounterStore.hit` returns `(count, window_start, store_now)`. `store_now` is the database clock used to pick the window. Pass it to `evaluate_window` so the window and `Retry-After` share one clock. Custom stores must return it.
- Needs review: the `cn` npm package in `frontend/package.json` is suspicious and not approved. The usual shadcn/ui `cn` helper is a local function built from `clsx` and `tailwind-merge`, so the package is probably a mistaken install. Decide whether to remove it and use the local helper. Dependencies need approval per the tech rules.

## Decisions and notes from `04-organization-tenancy`

Spec: `.kiro/specs/04-organization-tenancy`. Items B1, B2, C2, C3, C5, and D1 above are updated with the parts this spec delivers. All items below are working assumptions, pending user confirmation. Full text is in that spec's `requirements.md` and `design.md`.

### Open items OI-1 to OI-10

| ID | Working assumption | Status |
|---|---|---|
| OI-1 | The spec stays `04-organization-tenancy` and merges registration with the tenant resolution core. Roles, permissions, and the rest of the audit service stay with a later spec. | Pending user confirmation |
| OI-2 | Approval creates no role templates. The later roles spec backfills them for approved organizations. | Pending user confirmation |
| OI-3 | Members read the organization detail and `GET /me/organizations` in any status. Every other route needs `approved`. | Pending user confirmation |
| OI-4 | `GET /me/organizations` returns `is_platform_admin` as a navigation hint only. Authorization stays server-side. | Pending user confirmation |
| OI-5 | The full `audit_logs` table and `audit.append()` are created now. No audit read route. | Pending user confirmation |
| OI-6 | At most 3 `pending` applications per creator, enforced under an advisory lock. | Pending user confirmation |
| OI-7 | The form requires `currency`, prefilled `PKR` in the Frontend only. | Pending user confirmation |
| OI-8 | The ownership transfer function and route are delivered now. Tests insert the second membership through a fixture. | Pending user confirmation |
| OI-9 | The slug is immutable after creation. | Pending user confirmation |
| OI-10 | RLS lets the Platform Administrator and the active owner select audit rows of the owner's organization. The Platform Administrator also selects rows with no organization. | Pending user confirmation |

### Design deviations D-1 to D-12

| ID | Working assumption | Status |
|---|---|---|
| D-1 | Added `GET /api/v1/organization-categories` (access kind `authenticated`) so the application form can list categories. | Pending user confirmation |
| D-2 | Public routes use no per-user rate counter. The page size cap (50) bounds abuse. Recorded in `SECURITY_BASELINE.md`. | Pending user confirmation |
| D-3 | Slug normalization lowercases only ASCII `A` to `Z`, so the Kelvin sign and dotted I are rejected. The Frontend does the same. | Pending user confirmation |
| D-4 | Slug CHECK constraints cast `citext` to `text` and add `slug::text = lower(slug::text)`, because `citext` regex matching is case-insensitive. | Pending user confirmation |
| D-5 | The Backend generates the organization UUID in Python and inserts without `RETURNING`. The owner membership INSERT policy uses `app.is_pending_creator(org)`. | Pending user confirmation |
| D-6 | Every write service runs `SET CONSTRAINTS ALL IMMEDIATE` last, so deferred trigger failures raise before the response. | Pending user confirmation |
| D-7 | Each access-kind dependency carries an `access_kind` attribute. The route-table test requires exactly one direct kind per route. | Pending user confirmation |
| D-8 | The `owner` kind includes the Operational_Guard. Order: member lookup, guard, owner check. | Pending user confirmation |
| D-9 | Ownership transfer: unknown, foreign, or non-active target gives 404. The caller as target gives 409 `invalid_transfer_target`. | Pending user confirmation |
| D-10 | Public routes run as `app_authenticated` with empty claims and read only `public.public_organizations`. A dedicated `app_public` role is the alternative. | Pending user confirmation |
| D-11 | `SECURITY DEFINER` functions and the public view rely on the owner role bypassing RLS (Supabase `postgres` has `BYPASSRLS`). A migration test must confirm this. | Pending user confirmation, unverified |
| D-12 | A Platform Administrator who is not a member gets 404 on organization-scoped routes. Platform Administrators use `/platform` routes. | Pending user confirmation |

### Not yet implemented or verified

- **Migration not validated against a database.** `supabase/migrations/20250101000200_organizations_tenancy.sql` has not been applied to an empty database or to one that holds the `profiles` migration. Run the Supabase CLI validation before relying on it. D-11 is part of that check.
- **Optional test tasks not yet implemented** (marked `*` in `.kiro/specs/04-organization-tenancy/tasks.md`): 1.2 and 1.3 (database and audit-secret tests), 2.4 to 2.6 (slug, transition, access properties), 4.2 and 4.3 (schema validation and model exposure properties), 7.5 to 7.21 (route-table and source tests, HTTP properties, example and stateful tests), 9.5 to 9.8 (Frontend properties), 10.6 and 10.7 (component tests and Playwright flow). No test file for this spec exists yet. `docs/TRACEABILITY.md` section 5 marks each as pending.
- Item NA-01 to NA-55 coverage from this spec depends on those tests and is therefore not yet automated.
- Backend and Frontend quality gates for this spec (lint, TypeScript check, mypy, tests) are run in task 12, not recorded here.

## Quality gates and performance

### Quality gates

Every implementation stage must pass these gates before it is complete (Requirement 19.3):

1. Frontend lint.
2. Frontend TypeScript check.
3. Frontend tests.
4. Backend lint.
5. Backend tests.
6. Migration validation.
7. Authorization and tenant-isolation tests, where applicable.
8. Secret scanning.
9. Dependency vulnerability review.

Gate automation is owned by `02-project-foundation` (checklist item A2) and extended by every later spec.

### Performance targets

- NFR-PERF-1: permission-checked requests meet 500 ms at p95 at demo scale (about 5 organizations, 300 members each).
- NFR-PERF-2: QR check-in completes within 2 seconds.

### Scope of the architecture and security spec

This spec produces documentation and tasks only. It creates no application code, no migration, and no dependency. Any dependency proposed by a later spec must be listed with its purpose and approved before use.
