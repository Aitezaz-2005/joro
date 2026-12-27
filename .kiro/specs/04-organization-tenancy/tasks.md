# Implementation Plan: Organization Tenancy

## Overview

The design specifies Python (FastAPI, SQLAlchemy 2 async, Hypothesis) and TypeScript (React, Vitest, fast-check), so no language question is needed. The plan builds bottom-up: one migration with tables, RLS, triggers, and helpers; pure Backend modules; schemas, audit service, and repository; tenant dependencies; services; routes; then Frontend foundations, screens, and routing; then documentation. Every step ends wired into the previous ones.

Working assumptions OI-1 to OI-10 and deviations D-1 to D-12 from the design apply. Run long-lived dev servers manually; use `--run` style single execution for tests. Add no dependency (Requirement 16.3).

## Tasks

- [x] 1. Database migration for tenancy
  - [x] 1.1 Write `supabase/migrations/20250101000200_organizations_tenancy.sql`
    - Start with the manual ROLLBACK NOTE comment block, enable `citext`, create schema `audit`
    - Create `organization_categories` (with six seeded codes), `organizations`, `organization_memberships`, `audit_logs` with all constraints, composite unique keys, partial unique owner index, and indexes from the design
    - Create `app.is_reserved_slug`, `app.is_active_member`, `app.is_active_owner`, `app.is_platform_admin`, `app.is_pending_creator`, `app.transfer_ownership`, and `audit.append` (SECURITY DEFINER, fixed `search_path`, revoked from PUBLIC, granted to `app_authenticated`)
    - Create triggers: status transition, immutable columns, column guard, owner guard, deferred owner constraint triggers, audit secret-key rejection, audit immutability (UPDATE, DELETE, TRUNCATE)
    - Create `public.public_organizations` view, enable and force RLS on all four tables, add policies, revoke from `anon`, `authenticated`, `PUBLIC`, and grant only the column-level privileges in the design
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 2.12, 2.13, 5.2, 5.6, 8.2, 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 11.4, 12.5, 13.1, 13.2, 13.4, 13.5_

  - [ ]* 1.2 Write database tests for the migration, RLS, and triggers
    - Cover all 16 status transition pairs, immutable columns, owner guard, deferred owner trigger, missing-organization membership insert, audit UPDATE/DELETE/TRUNCATE rejection as `app_authenticated` and as the migration owner
    - Cover the persona-by-operation table for each policy using the Isolation_Fixture, zero-row cross-organization SELECT/UPDATE/INSERT, non-admin status UPDATE and `approved` INSERT rejection
    - Catalog checks: RLS enabled and forced on every table with `organization_id`, privileges revoked for `anon`, `authenticated`, `PUBLIC`, indexes exist, ROLLBACK NOTE present, view returns rows under `app_authenticated` (D-11), reserved-slug SQL list parses equal to Python `RESERVED_SLUGS` once task 2.1 exists
    - _Requirements: 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 2.12, 10.1, 10.9, 10.10, 10.12, 12.5, 13.3, 15.7, 15.8_

  - [ ]* 1.3 Write property test for audit metadata free of secrets
    - **Property 11: Audit metadata is free of secrets and personal data**
    - Insert through `audit.append` and directly as the migration owner with generated keys (any case, any depth) and values
    - **Validates: Requirements 2.10, 12.2, 12.6**

- [x] 2. Pure Backend modules
  - [x] 2.1 Implement `backend/app/organizations/slug.py`
    - `normalize_slug` (ASCII A-Z only, D-3), `validate_slug` using `fullmatch`, `RESERVED_SLUGS` identical to the migration list
    - Create the shared JSON fixture `frontend/src/test/fixtures/slug-cases.json` with ASCII, Kelvin sign, dotted I, newline, space, and reserved cases
    - _Requirements: 1.4, 1.11, 11.5_

  - [x] 2.2 Implement `backend/app/organizations/transitions.py`
    - `Decision`, `TRANSITIONS`, `REASON_REQUIRED`, `apply_decision`
    - _Requirements: 2.3, 3.2, 3.3, 3.4, 3.5, 3.7_

  - [x] 2.3 Implement `backend/app/organizations/access.py`
    - `Relation`, `Kind`, `AccessResult`, `evaluate_access` matching the design table
    - _Requirements: 6.5, 7.3, 9.1, 9.2, 9.3, 9.4, 9.7_

  - [ ]* 2.4 Write property test for slug validation
    - **Property 1: Slug validation matches the reference rule**
    - Read the shared JSON fixture and generated strings against a reference predicate
    - **Validates: Requirements 1.4, 1.11, 14.1**

  - [ ]* 2.5 Write property test for transition rules (pure)
    - **Property 4: Decisions follow the transition table** (pure `apply_decision` part, including repeat is rejected)
    - **Validates: Requirements 3.7, 3.9**

  - [ ]* 2.6 Write property test for the access matrix (pure)
    - **Property 5: Status access matrix** (pure `evaluate_access` over the full input product)
    - **Validates: Requirements 9.1, 9.2, 9.3, 9.7, 6.5**

- [x] 3. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Schemas, audit service, and repository
  - [x] 4.1 Implement `backend/app/organizations/schemas.py`
    - `OrganizationCreate`, `OrganizationUpdate` (at least one field), `DecisionRequest` (reason required for reject/suspend), `OwnershipTransfer`, all `extra="forbid"` and strict
    - Response models `OrganizationModel`, `OrganizationOwnerModel`, `OrganizationAdminModel`, `PublicOrganization`, category and my-organizations models, plus field-by-field mapper functions chosen by caller kind
    - Frozen dataclasses `OrganizationContext`, `OrganizationRow`, `OrganizationAdminRow`, `AuditEntry`
    - _Requirements: 1.2, 1.3, 1.4, 3.6, 7.4, 7.6, 7.8, 8.5, 11.7, 13.5_

  - [ ]* 4.2 Write property test for field validation
    - **Property 2: Application field validation**
    - **Validates: Requirements 1.3, 7.8, 14.1**

  - [ ]* 4.3 Write property test for model exposure
    - **Property 15: Organization models expose fields by caller kind**
    - **Validates: Requirements 7.4**

  - [x] 4.4 Implement `backend/app/audit/service.py`
    - `AuditService.append(...)` calling `audit.append()` with no actor argument and no reason text or email in metadata
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.6_

  - [x] 4.5 Implement `backend/app/organizations/repository.py`
    - SQL methods for categories, my organizations, tenant lookup, create inserts (no RETURNING, D-5), update, decision (`FOR UPDATE`, guarded UPDATE), platform list, public view reads
    - Every tenant-row method takes `organization_id`
    - _Requirements: 6.2, 6.6, 3.1, 3.8, 7.1, 7.2, 11.1, 11.2, 11.4_

- [x] 5. Tenant resolution and access dependencies
  - [x] 5.1 Update `backend/app/auth/dependencies.py`
    - Add `access_kind` markers, `public_route` marker dependency, and `parsed_body(model, after=authenticated)` while keeping `/me` routes unchanged
    - _Requirements: 6.7, 6.9_

  - [x] 5.2 Implement `backend/app/auth/tenancy.py`
    - `member`, `operational_member`, `owner` (guard first, then owner check, D-8), `platform_admin` (database read every request), `OrganizationContext`
    - Single 404 call site for invalid UUID, unknown organization, and non-active membership; path-only organization ID
    - _Requirements: 4.1, 4.2, 4.3, 4.6, 6.1, 6.2, 6.3, 6.4, 6.5, 6.8, 7.7, 8.4, 8.7, 9.1, 9.7_

- [x] 6. Organization, decision, ownership, and public services
  - [x] 6.1 Implement `OrganizationService` in `backend/app/organizations/service.py`
    - `create` (advisory lock, pending cap, category check, UUID in Python, owner membership, two audit rows, `SET CONSTRAINTS ALL IMMEDIATE`, optional `fail_after` hook), `update`, `list_mine`, `detail`, `categories`
    - Map `UniqueViolation` on `organizations_slug_key` to 409 `slug_taken`
    - _Requirements: 1.1, 1.5, 1.7, 1.8, 1.9, 5.1, 5.2, 5.3, 5.5, 5.7, 7.1, 7.2, 7.3, 7.5, 12.1, 12.4_

  - [x] 6.2 Implement `DecisionService` in `backend/app/organizations/service.py`
    - Lock row, `apply_decision`, guarded UPDATE, audit append with `actor_type` `platform_admin` and `reason_length`, clear reason on reinstate, 409 `invalid_transition`, 404 for unknown
    - _Requirements: 3.2, 3.3, 3.4, 3.5, 3.7, 3.8, 3.9, 3.10, 5.4, 9.5, 9.6, 12.2, 12.8_

  - [x] 6.3 Implement `OwnershipService` in `backend/app/organizations/service.py`
    - Target checks (409 caller, 404 unknown or non-active), call `app.transfer_ownership`, map SQLSTATE `42501` to 403 `forbidden`
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.6, 12.3_

  - [x] 6.4 Implement `PublicService` in `backend/app/organizations/service.py`
    - Public list (limit at most 50, order by `name, slug`) and by-slug read using `normalize_slug`
    - _Requirements: 11.1, 11.2, 11.3, 11.5_

- [x] 7. Routes and wiring
  - [x] 7.1 Implement `backend/app/api/organizations.py`
    - `POST /organizations`, `GET /organization-categories`, `GET /me/organizations` (with `is_platform_admin`), `GET`/`PATCH /organizations/{organization_id}`, `POST /organizations/{organization_id}/ownership-transfer`, rate limits named per the design
    - _Requirements: 1.1, 1.10, 7.1, 7.3, 7.5, 8.1, 8.8, 16.2_

  - [x] 7.2 Implement `backend/app/api/platform.py`
    - `GET /platform/organizations` and `POST /platform/organizations/{organization_id}/decision` with `platform_admin` dependency and rate limits
    - _Requirements: 3.1, 3.2, 3.11, 4.1, 4.5, 16.2_

  - [x] 7.3 Implement `backend/app/api/public.py`
    - `GET /public/organizations` and `GET /public/organizations/{slug}` using the `public_route` marker and role `app_authenticated` with empty claims (D-10)
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.6_

  - [x] 7.4 Wire routers in `backend/app/factory.py`
    - Include the three routers, add error code mapping for new codes, extend `PUBLIC_ROUTES` with the `/api/v1/public` prefix
    - _Requirements: 15.11, 16.1_

  - [ ]* 7.5 Write route-table and source tests
    - Exactly one kind dependency per non-public route (D-7), public prefix listed, no route edits `slug` or `is_platform_admin`, every repository method takes `organization_id`, no `service_role` or `BYPASSRLS` use
    - _Requirements: 4.5, 6.6, 6.7, 10.11, 11.6, 15.11_

  - [ ]* 7.6 Write property test for unknown body fields
    - **Property 3: Unknown and forbidden body fields are rejected**
    - **Validates: Requirements 1.2, 3.6, 6.9, 7.6, 8.5, 15.9**

  - [ ]* 7.7 Write property test for the HTTP access matrix
    - **Property 5: Status access matrix** (HTTP over status, relation, kind, extra token claims; docs table parses to the same function once task 11.1 exists)
    - **Validates: Requirements 6.5, 7.3, 7.7, 8.4, 9.1, 9.2, 9.3, 9.7, 9.8, 4.2**

  - [ ]* 7.8 Write property test for uniform 404
    - **Property 6: Missing and inaccessible resources look identical**
    - **Validates: Requirements 6.3, 6.4, 9.7, 11.3**

  - [ ]* 7.9 Write property test for cross-organization isolation
    - **Property 7: Cross-organization isolation**
    - **Validates: Requirements 6.1, 6.8, 10.9, 10.10, 15.1**

  - [ ]* 7.10 Write property test for the public view
    - **Property 14: Public view exposes only approved Public_Fields**
    - **Validates: Requirements 9.4, 11.1, 11.2, 11.5, 11.7**

  - [ ]* 7.11 Write property test for my organizations
    - **Property 16: My organizations returns the caller's active memberships**
    - **Validates: Requirements 7.1, 7.2**

  - [ ]* 7.12 Write property test for the platform list
    - **Property 17: Platform list filters and orders**
    - **Validates: Requirements 3.1**

  - [ ]* 7.13 Write property test for platform authorization
    - **Property 18: Non-administrators cannot use platform routes**
    - **Validates: Requirements 4.2, 4.3, 4.4, 4.6**

  - [ ]* 7.14 Write property test for settings update
    - **Property 19: Settings update changes only name and description**
    - **Validates: Requirements 7.5**

  - [ ]* 7.15 Write property test for log content
    - **Property 20: Logs exclude personal and secret data**
    - **Validates: Requirements 16.8**

  - [ ]* 7.16 Write property test for decisions over HTTP
    - **Property 4: Decisions follow the transition table** (database-backed run through the decision route with generated decision lists, reason rules, unchanged columns on 409)
    - **Validates: Requirements 2.3, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.9**

  - [ ]* 7.17 Write example tests for status and authorization behavior
    - Owner of `pending` and `suspended` organizations gets 403 `organization_not_operational` on settings update, transfer, and other Active_Only_Operations with no changed row; owner who is not a Platform_Administrator gets 403 on decisions; duplicate slug case variants; concurrent creation of one slug; concurrent conflicting decisions; concurrent transfers; rate-limit examples
    - _Requirements: 1.5, 1.8, 3.8, 8.6, 15.2, 15.3, 15.4, 15.5, 15.10_

  - [ ]* 7.18 Write stateful property tests for owner and pending-cap invariants
    - **Property 8: Exactly one active owner at every committed state**
    - **Property 9: Pending applications per creator never exceed three**
    - Hypothesis `RuleBasedStateMachine` against a real database (transfer targets inserted by fixture, OI-8)
    - **Validates: Requirements 1.7, 2.5, 2.6, 2.7, 5.4, 5.6, 8.1, 8.2, 8.3**

  - [ ]* 7.19 Write stateful property test for audit counts
    - **Property 10: Audit rows match committed changes**
    - **Validates: Requirements 3.9, 12.1, 12.2, 12.3, 12.7, 12.8**

  - [ ]* 7.20 Write property test for atomic creation
    - **Property 12: Creation is atomic**
    - Inject failure after each creation step using the service `fail_after` hook
    - **Validates: Requirements 5.1, 5.2, 12.4, 15.6**

  - [ ]* 7.21 Write property test for suspend and reinstate
    - **Property 13: Suspend then reinstate preserves data**
    - **Validates: Requirements 9.5, 9.6**

- [x] 8. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Frontend foundations
  - [x] 9.1 Add organization helpers under `frontend/src/lib/org/`
    - `schemas.ts` (application, settings, decision Zod schemas with ASCII-only slug normalization), `reserved-slugs.ts`, `current-organization.ts` (`storageKey`, `resolveCurrentOrganization`, `readStored`, `writeStored`), `paths.ts` (`orgPath`), `transitions.ts`
    - _Requirements: 14.1, 14.5, 14.7, 14.16_

  - [x] 9.2 Add API hooks in `frontend/src/lib/api/organizations.ts` and `platform.ts`
    - `useMyOrganizations`, `useCategories`, `useOrganization`, `useCreateOrganization`, `useUpdateOrganization`, `usePlatformOrganizations`, `useDecideOrganization`; query keys start with `["organizations", organizationId]`; organization ID only in the path
    - _Requirements: 14.3, 14.7, 14.11, 14.16_

  - [x] 9.3 Update `frontend/src/lib/auth/session-store.tsx`
    - Clear the Query cache and Current_Organization when the user ID changes as well as on sign-out
    - _Requirements: 14.8_

  - [x] 9.4 Add shadcn `select.tsx` and `textarea.tsx` under `frontend/src/components/ui/`
    - Use the installed `radix-ui` package, no new dependency
    - _Requirements: 14.1, 14.4, 16.3_

  - [ ]* 9.5 Write property test for slug validation (Frontend)
    - **Property 1: Slug validation matches the reference rule** (fast-check plus the shared JSON fixture)
    - **Validates: Requirements 1.4, 1.11, 14.1**

  - [ ]* 9.6 Write property test for field validation (Frontend)
    - **Property 2: Application field validation**
    - **Validates: Requirements 1.3, 7.8, 14.1**

  - [ ]* 9.7 Write property test for current organization resolution
    - **Property 21: Current organization resolution**
    - **Validates: Requirements 14.5**

  - [ ]* 9.8 Write property test for path-only organization ID
    - **Property 22: Organization ID appears only in the path**
    - **Validates: Requirements 14.16**

- [x] 10. Frontend screens and routing
  - [x] 10.1 Build the switcher, status screen, and header changes
    - `components/organization-switcher.tsx` (name and status, clears previous organization queries, navigates by `orgPath`), `components/organization-status-screen.tsx` (reason shown only when present), update `components/app-header.tsx` with switcher, list link, and review link when `is_platform_admin`
    - _Requirements: 9.9, 14.4, 14.5, 14.6, 14.7, 14.10, 14.15_

  - [x] 10.2 Build `routes/organizations.tsx` and `routes/organization-new.tsx`
    - List with loading, empty (call to action), error with retry, permission-denied states; application form with React Hook Form, `PKR` default, `slug_taken` field error keeping values, `pending_limit_reached` alert, pending-review confirmation
    - _Requirements: 14.1, 14.2, 14.3, 14.9, 14.13, 14.15_

  - [x] 10.3 Build `routes/organization-layout.tsx` and `routes/organization-home.tsx`
    - Layout loads detail, sets Current_Organization, shows the status screen unless `approved` or on 403 `organization_not_operational`, 404 state with link back and stale-ID cleanup; home shows detail and owner settings form
    - _Requirements: 7.3, 7.5, 9.9, 14.9, 14.10, 14.13_

  - [x] 10.4 Build `routes/platform-organizations.tsx`
    - Status filter, table, decision buttons from `lib/org/transitions.ts`, `AlertDialog` with required 1 to 500 character reason for reject and suspend, buttons disabled while pending, 409 `invalid_transition` message with refetch, permission-denied state on 403 `forbidden`
    - _Requirements: 14.9, 14.11, 14.12, 14.13_

  - [x] 10.5 Wire routes in `frontend/src/router.tsx`
    - Add `/organizations`, `/organizations/new`, `/organizations/:organizationId` with index child, and `/platform/organizations` under `RequireAuth`
    - _Requirements: 14.4, 14.6, 14.7, 14.11_

  - [ ]* 10.6 Write component tests
    - Form validation and `slug_taken`, switcher selection and stored-ID fallback, cache invalidation, sign-out and user-change clearing, status screens per status, list and review states (loading, empty, error, permission-denied), reason required, plain-text rendering of markup, `vitest-axe` on form and review screen, terminology check for "society" and "club" in `frontend/src`
    - _Requirements: 14.1, 14.2, 14.5, 14.8, 14.9, 14.10, 14.11, 14.12, 14.13, 14.14, 14.15, 15.12_

  - [ ]* 10.7 Write Playwright critical-flow test
    - Submit an application, see pending review, approve as Platform_Administrator against a mocked API boundary, owner sees the workspace; 320 px check for no horizontal scroll
    - _Requirements: 14.3, 14.11, 14.15_

- [x] 11. Documentation updates
  - [x] 11.1 Write `docs/ORGANIZATION_STATUS_ACCESS.md` and update schema, API, and security docs
    - New status access matrix; update `docs/DATABASE_SCHEMA.md` (delivered tables, `audit_logs`, helpers, `is_active`, public view, settings-change audit gap), `docs/API_PLAN.md` (delivered routes, `organization-categories`, new error codes), `docs/SECURITY_BASELINE.md` (public routes without per-user limiter, D-2), and the public-route role note (D-10)
    - _Requirements: 9.8, 16.1, 16.4, 16.5_

  - [x] 11.2 Update handoff and traceability docs
    - `docs/IMPLEMENTATION_HANDOFF.md` (items B1, B2, C2, C3, C5, D1 and OI-1 to OI-10 with assumptions), `docs/TRACEABILITY.md` (requirement to test mapping), `docs/DEPENDENCIES.md` note that no dependency was added
    - _Requirements: 16.3, 16.6, 16.7_

- [x] 12. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise. Run frontend lint, TypeScript check and tests, backend ruff, mypy and tests, and migration validation.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP.
- Each task references specific requirements for traceability.
- Property tests validate universal correctness properties; unit and example tests cover edge cases.
- Tasks 6.1 to 6.4 all edit `backend/app/organizations/service.py`, so they run in separate waves.
- Test helpers: audit tables reject DELETE and TRUNCATE, so tests use unique slugs and UUIDs and never clean up `audit_logs`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1", "2.2", "2.3", "9.1", "9.4"] },
    { "id": 1, "tasks": ["1.2", "1.3", "2.4", "2.5", "2.6", "4.1", "4.4", "4.5", "9.2", "9.3", "9.5", "9.6", "9.7", "9.8"] },
    { "id": 2, "tasks": ["4.2", "4.3", "5.1", "10.1", "10.2", "10.4"] },
    { "id": 3, "tasks": ["5.2", "10.3"] },
    { "id": 4, "tasks": ["6.1", "10.5"] },
    { "id": 5, "tasks": ["6.2", "10.6", "10.7"] },
    { "id": 6, "tasks": ["6.3", "7.2"] },
    { "id": 7, "tasks": ["6.4", "7.1"] },
    { "id": 8, "tasks": ["7.3"] },
    { "id": 9, "tasks": ["7.4"] },
    { "id": 10, "tasks": ["7.5", "7.6", "7.7", "7.8", "7.9", "7.10", "7.11", "7.12", "7.13", "7.14", "7.15", "7.16", "7.17", "7.18", "7.19", "7.20", "7.21", "11.1", "11.2"] }
  ]
}
```
