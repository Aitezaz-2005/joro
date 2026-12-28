# Implementation Plan: Membership, Invitations, and RBAC (05-membership-rbac)

## Overview

The plan follows the order requested: one new migration and its database tests, then backend code (catalog, oracles, errors, schemas, repository, `require_permission`, services, routers), then the backend test matrix and concurrency tests, then frontend (API modules, shared components, screens, navigation gating, tests), the Playwright flow, document updates, and finally the review file with a PASS or BLOCKED verdict.

Languages: SQL (PostgreSQL, Supabase CLI migration), Python 3.12 (FastAPI, SQLAlchemy 2 async, pytest, Hypothesis), TypeScript (React, Vitest, Playwright).

Project rules that apply to every task:

- Add only `supabase/migrations/20250101000300_membership_rbac.sql`. Never edit the two applied migrations.
- Add no dependency. Do not change `frontend/package.json`, `backend/pyproject.toml`, `package-lock.json`, or `uv.lock` (Requirement 28.6).
- Database tests run only against `JORO_TEST_DATABASE_URL` through `tests/db_guard.py`. They never touch the hosted Supabase project (Requirement 24.10).
- Never start dev servers or watchers from the agent shell. Run tests once (for example `vitest --run`, `pytest -rs`).
- Do not add events, finance, documents, or payments behavior. Permission codes marked "not enforced yet" are stored and shown only (Requirements 28.1, 28.2).
- Use "organization" and "Organization Membership" in code, schema, and UI. Label the invitation link "development simulation".
- Quality gates per stage: backend `ruff check`, `ruff format --check`, `mypy`, `pytest -rs`; `python scripts/check-migrations.py`; frontend `npm run check`; tenant-isolation tests; secret scan.

## Tasks

- [x] 1. Migration and database layer
  - [x] 1.1 Create the migration file with membership and audit extensions
    - Create `supabase/migrations/20250101000300_membership_rbac.sql` with a ROLLBACK NOTE block
    - Replace `memberships_status_chk` with the six statuses, add `joined_at` and backfill it for active rows
    - Add `app.next_membership_status`, trigger `memberships_transition_guard`, trigger `memberships_set_joined_at`, and index `memberships_org_status_changed_idx`
    - Add `audit_logs.subject_user_id`, index `audit_logs_subject_idx`, and `audit.append_internal` (not granted to `app_authenticated`, `anon`, `authenticated`)
    - Grant `app_authenticated` no new UPDATE privilege on `organization_memberships`
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 6.6, 6.7, 18.4, 18.7, 20.5, 20.6, 20.7, 20.9_

  - [x] 1.2 Add the new tables, RLS, grants, seeds, and backfill to the migration
    - Create `permissions`, `organization_roles`, `role_permissions`, `membership_roles`, `organization_invitations`, `organization_invitation_roles` with the constraints, composite foreign keys, and guard triggers (`roles_owner_locked`, `role_permissions_owner_locked`, `membership_roles_guard`)
    - Enable and force RLS, write SELECT-only policies, revoke all from `PUBLIC`, `anon`, `authenticated`, grant SELECT only to `app_authenticated`, exclude `token_hash` from the column grant
    - Insert the 21 catalog rows with `area`, `is_enforced`, and unique `sort_order`
    - Add `app.seed_role_templates`, the `organizations_seed_roles` AFTER INSERT trigger, and the backfill loop, writing no audit rows
    - Add the RLS helper `app.can_see_membership_roles`
    - _Requirements: 6.8, 10.7, 11.1, 11.2, 11.8, 12.1, 12.2, 12.3, 12.4, 12.6, 12.7, 18.1, 18.2, 18.3, 18.5, 18.8, 18.9, 18.10_

  - [x] 1.3 Add the permission helpers and `SECURITY DEFINER` functions to the migration
    - Add `app.my_permission_codes`, `app.has_permission`, `app.codes_of_membership`, `app.role_codes`, `app.caller_can_grant`, `app.org_is_approved`, `app.lock_membership_set`, `app.require_operational`, `app.require_permission`, `app.inviter_still_allowed`
    - Add `app.apply_for_membership`, `app.decide_membership`, `app.leave_organization`, `app.set_membership_roles`
    - Add `app.create_role`, `app.update_role`, `app.delete_role`
    - Add `app.create_invitation`, `app.revoke_invitation`, `app.accept_invitation`
    - Add `app.list_members`, `app.member_directory`, `app.my_applications`
    - Take the membership lock first in every mutating function, re-check the permission after the lock, write audit rows through `audit.append_internal` with exactly the metadata keys of the design Audit table
    - Set a fixed `search_path`, revoke EXECUTE from `PUBLIC`, `anon`, `authenticated`, grant EXECUTE to `app_authenticated`
    - _Requirements: 1.1, 1.3, 1.8, 1.13, 2.1, 2.2, 2.8, 3.1, 3.2, 3.3, 3.8, 4.1, 4.3, 4.5, 6.9, 7.4, 7.6, 8.1, 8.2, 9.1, 9.2, 10.3, 10.9, 12.5, 13.1, 13.6, 13.7, 14.5, 15.1, 15.2, 15.9, 16.1, 16.2, 16.3, 16.4, 18.6, 20.1, 20.2, 20.3, 20.4, 20.8_

  - [ ]* 1.4 Write migration structure tests
    - Create `backend/tests/integration/test_rbac_migration_db.py` using `tests/db_guard.py` and `tests/db_support.py`
    - Verify constraints, composite foreign keys, triggers, RLS enabled and forced on all 6 tables, no privileges for `anon` and `authenticated`, SELECT-only for `app_authenticated`, `token_hash` not selectable, function privileges and `search_path`, seeding on insert, backfill idempotence, zero audit rows from seeding
    - Verify the owner row is refused in each of the five non-active statuses, `membership_roles_guard`, `is_owner` changes and deletes outside `app.transfer_ownership`, `audit.append_internal` denied to `authenticated`, audit update and delete rejected
    - Verify the migration applies on a database holding the two earlier migrations and that those files are unchanged
    - _Requirements: 5.2, 6.6, 6.7, 6.8, 10.7, 11.1, 11.8, 12.1, 12.2, 12.3, 18.1, 18.2, 18.3, 18.4, 18.5, 18.6, 18.7, 20.6, 20.9, 24.8_

  - [ ]* 1.5 Write database function and RLS behavior tests
    - Create `backend/tests/integration/test_rbac_functions_db.py`
    - Test apply and reapply paths, decisions, leave, role clearing, set roles, role CRUD, invitation create, revoke, accept, listing functions, directory privacy
    - Test RLS scoping for `membership_roles`, invitations, and sessions with no verified identity
    - Test that a failing audit write rolls back the data change
    - _Requirements: 1.1, 1.3, 1.4, 1.5, 1.6, 1.7, 2.1, 2.2, 3.1, 3.2, 3.3, 4.1, 4.5, 8.1, 8.2, 9.8, 10.3, 15.9, 18.8, 18.9, 18.10, 19.4, 20.1, 20.3_

- [~] 2. Checkpoint - Migration and database tests
  - Run `python scripts/check-migrations.py` and the database tests against `JORO_TEST_DATABASE_URL`. Ensure all tests pass, ask the user if questions arise.

- [x] 3. Backend: catalog, oracles, schemas, repository, services, routers
  - [x] 3.1 Create `backend/app/rbac/catalog.py`
    - Define `PERMISSION_CODES` (21 codes with `area`), `ENFORCED_CODES` (the four enforced codes), `TEMPLATES` (Owner, Administrator, Treasurer, Event Manager, Member, no Scanner), and the `PermissionCode` Literal
    - Create `backend/app/rbac/__init__.py`
    - _Requirements: 11.1, 11.2, 11.6, 12.4, 12.6, 12.7, 12.10_

  - [x] 3.2 Create the pure oracles `rbac/transitions.py` and `rbac/escalation.py`
    - `transitions.py`: the allowed `(status, action)` pairs and `next_status(current, action)`, no database or network access
    - `escalation.py`: `can_grant`, `can_manage_role`, `can_act_on`
    - _Requirements: 5.7, 14.6_

  - [x] 3.3 Create `rbac/errors.py`
    - Map database error codes to `AppError` (`not_found`, `forbidden` for SQLSTATE `42501`, `escalation_not_allowed`, `self_change_not_allowed`, `role_locked`, `owner_protected`, `invalid_transition`, `role_in_use`, `role_name_taken`, `role_limit_reached`, `invitation_exists`, `invitation_limit_reached`, `already_member`, `application_pending`, `membership_suspended`, `membership_removed`, `membership_not_active`, `owner_cannot_hold_roles`, `email_not_verified`, `organization_not_operational`)
    - Map trigger `23514` to 409 and log it as a defect signal. Re-raise unknown errors for the generic 500 envelope
    - _Requirements: 1.4, 1.5, 1.6, 1.7, 2.3, 2.4, 2.5, 2.6, 3.5, 3.6, 13.4, 13.5, 13.8, 17.4, 17.7_

  - [x] 3.4 Create `rbac/schemas.py`
    - Request models with `extra="forbid"`: `ApplicationCreate`, `MembershipDecision`, `MembershipRolesReplace`, `RoleCreate`, `RoleUpdate`, `InvitationCreate`, `InvitationAccept` (43-character URL-safe pattern), the email type (strip, lowercase, at most 254 characters, pattern only, no new dependency), role name and description limits, uniqueness checks for IDs and codes
    - Response models and allow-list mapper functions: `PermissionModel`, `AccessModel`, `RoleModel`, `MembershipModel`, `DirectoryEntry`, `InvitationModel`, `InvitationCreatedModel` (with `delivery = "development_simulation"`), `ApplicationModel`, `Page[T]` (limit 1 to 50)
    - _Requirements: 1.10, 1.12, 8.3, 8.10, 9.11, 11.5, 13.2, 13.3, 15.8, 19.1, 19.2, 19.3, 19.6, 19.7_

  - [x] 3.5 Create `rbac/repository.py` and the additive tenancy lookup changes
    - `RbacRepository` with bound-parameter calls to every `app.*` function and the read queries (`GET /permissions`, roles list, invitation list without `token_hash`)
    - Add `membership_id` and `user_id` to `MembershipLookupRow`, `_TENANT_LOOKUP`, and `OrganizationContext` with defaults, without changing existing behavior
    - _Requirements: 10.1, 10.2, 11.3, 13.12, 16.1, 16.6, 16.8, 17.9_

  - [x] 3.6 Add `require_permission` to `backend/app/auth/tenancy.py`
    - Add `PERMISSION_ATTR`, `PermissionContext`, `require_permission(code)` marked with access kind `permission`, and module-level `MEMBERS_VIEW`, `MEMBERS_MANAGE`, `TEAM_INVITE`, `ROLES_MANAGE`
    - Resolve permissions from the database on each request, cache nothing, return 503-style service-unavailable on read failure, run after `operational_member`
    - Leave `access.py` and `ORGANIZATION_STATUS_ACCESS.md` behavior unchanged
    - _Requirements: 16.1, 16.5, 16.6, 16.8, 17.1, 17.2, 17.3, 17.4, 17.5, 17.6, 17.9, 17.10_

  - [x] 3.7 Create `rbac/service.py`
    - `MembershipService`, `RoleService`, `InvitationService`
    - `new_invitation_token` with `secrets.token_urlsafe(32)` and SHA-256 hash, one-time `token` and `accept_path` in the creation response, token kept out of logs and audit
    - Same-structure creation response whether or not an account exists for the email
    - Apply the error mapper to every repository call
    - _Requirements: 1.1, 1.2, 1.9, 2.1, 2.2, 3.1, 3.2, 3.3, 4.1, 4.2, 8.1, 8.3, 8.4, 9.1, 9.3, 9.4, 10.1, 10.3, 10.8, 12.8, 12.9, 13.1, 13.12, 15.1, 19.4, 19.5, 19.8_

  - [x] 3.8 Create the routers and wire them into the app
    - Create `backend/app/api/memberships.py`, `roles.py`, `invitations.py` with the routes in the design route table, including `GET /permissions`, `GET /organizations/{org}/me/permissions`, and `GET /organizations/{org}/directory`
    - Take `organization_id` from the path only, tag each route with exactly one access kind and one permission code, apply rate limits, use `parsed_body(..., after=<permission dependency>)`
    - Include the routers in `backend/app/factory.py` under `/api/v1`
    - Leave `PATCH /organizations/{id}` owner-only. Add no routes for events, finance, documents, or payments
    - _Requirements: 1.10, 1.11, 9.14, 11.3, 11.4, 16.9, 16.10, 17.5, 17.6, 17.8, 17.10, 22.10, 28.1, 28.3, 28.4, 28.5_

  - [ ]* 3.9 Write property tests for the pure modules
    - Create `backend/tests/property/test_rbac_pure_properties.py`
    - **Property 3: No privilege escalation (oracle monotonicity, owner always allowed)**
    - **Property 4: No self-change (`can_act_on` false for same user, including the owner)**
    - **Property 9: One state machine (every ordered status pair against `rbac/transitions.py`)**
    - **Property 13: Templates are fixed (Owner has 21 codes, Treasurer lacks `finance.approve_expense`, Member has none, no Scanner)**
    - **Property 14: No mass assignment (any extra field on any request model is rejected)**
    - **Validates: Requirements 5.7, 12.6, 12.7, 12.10, 14.6, 19.1**

  - [ ]* 3.10 Write database-backed property tests comparing SQL with the oracles
    - Create `backend/tests/property/test_rbac_sql_oracle_db.py` using `tests/db_guard.py`
    - **Property 9: One state machine (`app.next_membership_status` equals `rbac/transitions.py` for every pair and for NULL inputs)**
    - **Property 2: The catalog is closed (database catalog equals `PERMISSION_CODES`, area, and `is_enforced`)**
    - **Property 13: Seeded templates equal `TEMPLATES` for every new organization**
    - **Property 3: SQL escalation decisions equal `can_grant`, `can_manage_role`, `can_act_on` for generated permission sets**
    - **Validates: Requirements 5.5, 5.6, 5.8, 11.6, 12.10, 14.6, 24.9**

  - [ ]* 3.11 Write the route-table and unit tests
    - Add `"permission"` to `KINDS` in `backend/tests/unit/test_org_route_table.py` (additive edit only)
    - Create `backend/tests/unit/test_rbac_route_table.py`: every new route has exactly one access kind and one catalog permission code, the organization ID comes from the path, a failing route is named in the message
    - Create `backend/tests/unit/test_rbac_units.py`: error mapper, token generation (43 characters, hash only), email normalization, schema limits, response allow-lists
    - _Requirements: 8.1, 11.5, 13.2, 17.8, 17.10, 19.2, 19.3, 19.7, 24.11, 24.12_

- [~] 4. Checkpoint - Backend code
  - Run `ruff check`, `ruff format --check`, `mypy`, and the unit and property tests. Ensure all tests pass, ask the user if questions arise.

- [x] 5. Backend test matrix, isolation, and concurrency tests
  - [x] 5.1 Extend the shared test helpers
    - Add `Api.role`, `Api.grant`, `Api.invite`, `Api.persona` and the 14 personas (anonymous, non-member, pending, rejected, left, removed, suspended, owner, administrator, treasurer, event manager, member, only-X, all-but-X) to `backend/tests/support_org.py` without replacing existing helpers
    - Route all database access through `tests/db_guard.py`
    - _Requirements: 24.1, 24.10_

  - [ ]* 5.2 Write the full RBAC matrix test
    - Create `backend/tests/integration/test_rbac_matrix_db.py`, generated from one route table so no route is skipped
    - Compute expected results from the catalog and `TEMPLATES`, include one allow and one deny row for each enforced permission
    - Run every route against organizations in `pending`, `rejected`, and `suspended` status and compare bodies with the spec 04 responses
    - **Property 12: Organization status rules hold**
    - **Property 1: Permissions come from the database (revoking a role or suspending a member changes the next response with the same token)**
    - **Validates: Requirements 3.4, 16.2, 16.7, 17.1, 17.2, 17.3, 17.4, 17.5, 17.6, 24.1, 24.2, 24.3**

  - [ ]* 5.3 Write cross-organization isolation tests
    - Create `backend/tests/integration/test_rbac_isolation_db.py`
    - Call every ID-taking endpoint with foreign and nonexistent membership, role, and invitation IDs, assert identical 404 body and headers and an unchanged database snapshot, including foreign roles in role assignment and invitation creation, and acceptance of another organization's token
    - **Property 6: Tenant isolation**
    - **Validates: Requirements 2.3, 3.11, 8.7, 9.4, 13.10, 15.7, 17.7, 24.4**

  - [ ]* 5.4 Write escalation, self-change, mass-assignment, and ignored-claim tests
    - Create `backend/tests/integration/test_rbac_escalation_db.py` with one test per case in the design escalation table
    - **Property 3: No privilege escalation**
    - **Property 4: No self-change**
    - **Property 14: No mass assignment (forbidden fields return 422 and the database is unchanged)**
    - **Property 1: Claims `roles`, `permissions`, `is_owner`, `is_platform_admin` in the token are ignored**
    - **Validates: Requirements 2.4, 3.5, 3.7, 8.5, 8.6, 13.9, 14.1, 14.2, 14.3, 14.4, 14.5, 14.7, 14.8, 15.5, 15.6, 16.5, 19.1, 24.5**

  - [ ]* 5.5 Write last-owner and concurrency tests
    - Create `backend/tests/integration/test_rbac_owner_db.py`
    - Single-request owner protection for leave, suspend, remove, role assignment, and direct SQL
    - The five concurrency races of the design table using `asyncio.gather` on separate connections, including a queued request whose actor loses the permission
    - **Property 5: Exactly one active owner**
    - **Validates: Requirements 4.2, 6.1, 6.2, 6.3, 6.4, 6.5, 6.10, 7.1, 7.2, 7.3, 7.4, 7.6, 24.6**

  - [ ]* 5.6 Write invitation tests
    - Create `backend/tests/integration/test_rbac_invitations_db.py`
    - Cover expiry, reuse, wrong account, demoted inviter, case-insensitive email, unconfirmed email, revoke, deleted role skipped, simultaneous accept (exactly one succeeds), limits (5 roles, 50 pending), duplicate, listing pages, token absent from logs, audit rows, and every response after creation
    - **Property 7: Invitation safety**
    - **Property 16: Invitation secrecy**
    - **Validates: Requirements 7.5, 8.1, 8.2, 8.3, 8.8, 8.9, 9.1, 9.3, 9.4, 9.5, 9.6, 9.7, 9.8, 9.9, 9.10, 9.14, 10.1, 10.2, 10.3, 10.4, 10.6, 10.8, 24.7**

  - [ ]* 5.7 Write membership flow, audit, and privacy tests
    - Create `backend/tests/integration/test_rbac_membership_db.py`
    - Apply and reapply (including concurrent applications), decisions, suspend and reinstate, remove then apply (409 `membership_removed`), leave, roles cleared on leave, remove, and reject, role CRUD and limits, role deletion blocked while held, directory privacy, list paging and filters, audit rows and exact metadata keys, `PATCH /organizations/{id}` still owner-only
    - **Property 8: Role deletion safety**
    - **Property 10: Audit completeness (success writes rows, failure writes none, no email, token, or hash in metadata)**
    - **Property 11: Fresh start after leaving**
    - **Property 15: Privacy of member data**
    - **Validates: Requirements 1.1, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.13, 2.1, 2.2, 2.5, 2.7, 2.8, 3.1, 3.2, 3.3, 4.1, 4.3, 4.4, 4.6, 12.8, 13.1, 13.6, 13.7, 13.8, 13.12, 15.1, 15.2, 15.3, 15.9, 19.4, 19.5, 20.1, 20.2, 20.4, 20.7, 20.8, 28.3, 28.4, 28.5**

  - [ ]* 5.8 Write the Hypothesis state machine
    - Create `backend/tests/integration/test_rbac_stateful_db.py`
    - Random interleavings of apply, decide, leave, role assign, role delete, transfer, and invite operations, at least 100 examples, using `tests/db_guard.py`
    - **Property 5: Exactly one active owner after each step**
    - **Property 8: A role is deleted only when no membership holds it**
    - **Property 11: left, removed, and rejected memberships hold no roles**
    - **Validates: Requirements 6.1, 13.7, 13.8, 15.9, 24.6**

  - [x] 5.9 Confirm existing tests are unaffected
    - Run the full backend suite and confirm the existing 577 tests pass with the only permitted existing-test edit being `KINDS`
    - Confirm `access.py` and the `ORGANIZATION_STATUS_ACCESS.md` pin test are unchanged and passing
    - _Requirements: 17.9, 24.11_

- [~] 6. Checkpoint - Backend complete
  - Run `ruff check`, `ruff format --check`, `mypy`, `python scripts/check-migrations.py`, and `pytest -rs` with `JORO_TEST_DATABASE_URL` set. Ensure no database test is skipped and all tests pass, ask the user if questions arise.

- [x] 7. Frontend: API modules, components, screens, navigation
  - [x] 7.1 Create the frontend API modules and Zod schemas
    - Add `frontend/src/lib/api/members.ts`, `roles.ts`, `invitations.ts`, `permissions.ts`, `public.ts` using `apiFetch` and the `["organizations", organizationId, ...]` query keys
    - Add `frontend/src/lib/rbac/schemas.ts` (role form: name 2 to 50, description at most 200, codes from the fetched catalog. Invitation form: email, at most 5 roles) and the single constant holding the four enforced navigation codes
    - Add the five new API files to the exclusion list in `frontend/src/lib/api/no-product-routes.test.ts` (additive edit only)
    - Map server error codes to plain-text messages with a generic fallback
    - _Requirements: 8.10, 11.7, 21.5, 21.8, 24.11_

  - [x] 7.2 Create the shared components in `frontend/src/components/rbac/`
    - `SectionTabs`, `FilterChips`, `MemberList` and `MemberItem` (single DOM tree, stacked below 768 px and a row from 768 px), `PermissionChecklist` ("Not enforced yet" label, disabled boxes with visible text for codes the caller lacks), `ConfirmDialog`, `CopyOnceField` (label "Development simulation: no email was sent"), `PermissionGate`, `MembershipStatusBadge` with text labels
    - Keep every interactive target at least 40 by 40 px, move focus into dialogs and return it on close
    - _Requirements: 8.11, 11.7, 21.6, 21.7, 21.9, 21.10, 21.11, 23.2, 23.3, 23.4, 23.5, 23.6_

  - [x] 7.3 Build the members list and directory screen
    - Members route with status and Core team filters, paging, suspend, reinstate, remove with `ConfirmDialog`
    - Callers without `members.view` see the display-name directory only
    - Loading, empty, error (with retry), and permission-denied states with the design texts
    - _Requirements: 3.1, 3.2, 3.3, 19.4, 19.5, 21.1, 21.2, 21.3, 21.4, 21.6, 21.11_

  - [x] 7.4 Build the applications screen
    - Pending applications list with approve and reject, the four states, in-flight button disabling
    - _Requirements: 2.1, 2.2, 21.1, 21.2, 21.4, 21.5, 21.11_

  - [x] 7.5 Build the invitations screen
    - List, create form (email and up to 5 roles), revoke with confirmation, one-time link dialog that clears the link and token from the page and client state on close
    - _Requirements: 8.11, 10.1, 10.3, 21.1, 21.2, 21.5, 21.6, 21.11_

  - [x] 7.6 Build the roles and permissions screen
    - Role list with member counts, create, edit, delete with confirmation, member role assignment, `PermissionChecklist` from `GET /permissions`, error state with no checkboxes when the catalog request fails, plain-text server errors with input kept
    - _Requirements: 13.1, 13.6, 13.7, 13.12, 15.1, 21.5, 21.7, 21.8_

  - [x] 7.7 Build the join and accept screens
    - `/organizations/join`: open organizations, apply action, "Your applications"
    - `/invitations/accept`: read the token from the URL fragment, remove it from the address bar and history entry before the request, one message for every 404, email-not-verified screen
    - _Requirements: 1.9, 9.12, 9.13, 21.1, 21.2, 21.5, 21.11_

  - [x] 7.8 Wire routes, navigation gating, and the home card
    - Register the six routes, add the "Members" link in `AppShell` only for approved organizations, add the access query (`GET /organizations/{org}/me/permissions`) with refetch once on 403 `forbidden`, apply `PermissionGate` to tabs and routes, show loading while permissions load and an error state with retry if they fail
    - Add the "Join an organization" button on `/organizations` and the "Pending applications" home card (`members.view`)
    - Add the members link to the app-shell test fixture (additive edit only)
    - _Requirements: 21.1, 21.4, 22.1, 22.2, 22.3, 22.4, 22.5, 22.6, 22.7, 22.8, 22.9, 22.10, 24.11_

  - [ ]* 7.9 Write shared component tests
    - Create `frontend/src/components/__tests__/rbac-components.test.tsx`
    - One test per documented variant (default, disabled, loading, error) for each shared component, with `vitest-axe` checks
    - _Requirements: 23.7, 25.1_

  - [ ]* 7.10 Write screen state tests
    - Create `frontend/src/test/membership-screens.test.tsx`
    - Loading, empty, error, permission-denied, and populated states for each new screen, directory-only view without `members.view`, `vitest-axe` on every state, confirmation dialog confirm and cancel paths, in-flight disabling
    - _Requirements: 21.2, 21.3, 21.6, 21.11, 23.7, 25.2_

  - [ ]* 7.11 Write navigation gating tests
    - Create `frontend/src/test/membership-nav.test.tsx`
    - Links, tabs, and routes hidden or denied without the permission and shown with it, no protected request on denied routes, loading and failed permission states, refetch after 403
    - _Requirements: 22.1, 22.2, 22.3, 22.4, 22.5, 22.6, 22.7, 22.8, 22.9, 25.3_

  - [ ]* 7.12 Write form validation tests
    - Create `frontend/src/test/membership-forms.test.tsx`
    - For the role and invitation forms, submit one invalid input per Zod rule, assert the field-level error, no API call, values preserved, server errors (`role_in_use`, `escalation_not_allowed`, `role_name_taken`) shown in plain text, unknown code shows the generic text
    - _Requirements: 8.10, 13.2, 21.5, 21.7, 25.4_

  - [ ]* 7.13 Write layout and target size tests
    - Create `frontend/src/test/membership-layout.test.tsx`
    - Render each new screen at 320 px and assert `scrollWidth <= clientWidth`, assert every interactive element is at least 40 by 40 px, assert dialog focus and Escape behavior
    - _Requirements: 23.1, 23.2, 23.3, 23.4, 23.5, 25.7, 25.8_

  - [ ]* 7.14 Write one-time link and accept page tests
    - Create `frontend/src/test/membership-invitations.test.tsx`
    - Link shown once, absent after dismissal or reload, failed copy shows an error, accept page for valid, expired, already-used, invalid, and API failure cases with no token text in the page, fragment removed from the address bar
    - _Requirements: 8.11, 9.12, 9.13, 25.5, 25.6_

- [~] 8. Checkpoint - Frontend
  - Run `npm run check` (lint, type check, format check, `vitest --run`, build). Ensure all tests pass, ask the user if questions arise.

- [ ] 9. Playwright flow
  - [ ]* 9.1 Write the end-to-end membership and roles flow
    - Create `frontend/e2e/membership-rbac.spec.ts` following `organization-tenancy.spec.ts`: a second user applies, the owner approves, creates "Membership Viewer" with `members.view`, assigns it, attempts to delete it, sees the "Members still hold this role" message, and the role and assignment remain
    - Repeat the flow at 320 px with a no horizontal scroll check at each step
    - Add the real-backend run in the integration config only when the test database is available, otherwise skip with a reported reason and never report it as passed
    - Do not start any server from the agent. The user runs the Playwright command
    - _Requirements: 25.9, 25.10, 25.11, 25.12_

- [x] 10. Documentation updates
  - [x] 10.1 Update `docs/RBAC_MATRIX.md`
    - Remove the Scanner role, add the Member role, add the "Enforced now" column (Yes or No for every permission row), add named entries for the hold rule, self rule, owner-role rule, and role-clearing rule
    - _Requirements: 26.1, 12.10, 11.6_

  - [x] 10.2 Update `docs/API_PLAN.md`
    - List every new route with method, path, required permission, and allowed organization status values, plus a "Delivered by 05-membership-rbac" section
    - _Requirements: 26.2, 26.5_

  - [x] 10.3 Update `docs/DATABASE_SCHEMA.md`
    - Separate entries for the six statuses, `joined_at`, invitation roles, permission columns, role deletion behavior, `subject_user_id`, `audit.append_internal`, seeding on insert, and the function list
    - _Requirements: 26.3, 26.5_

  - [x] 10.4 Update `docs/ORGANIZATION_STATUS_ACCESS.md` and `docs/SECURITY_BASELINE.md`
    - Add the `permission` route kind (after `operational_member`) without changing the status matrix
    - Add escalation rules, the three last-owner layers, invitation token handling, and the "development simulation" label
    - _Requirements: 26.4, 26.5, 17.9_

  - [x] 10.5 Update `docs/TEST_DATABASE.md` and `docs/TRACEABILITY.md`
    - Update test counts and new files, map each requirement of this spec to its test files
    - _Requirements: 26.4, 26.5_

  - [ ]* 10.6 Write the document-versus-code consistency tests
    - Create `backend/tests/property/test_rbac_docs_consistency.py`
    - **Property 2: The catalog is closed (three-way equality of the database, `PERMISSION_CODES`, and the `docs/RBAC_MATRIX.md` table for code, area, and `is_enforced`)**
    - **Property 9: One state machine (the oracle equals the state table in the docs)**
    - **Property 13: Templates (the `TEMPLATES` constant equals the docs table, no Scanner)**
    - Fail if any doc mentioning the invitation link lacks the "development simulation" label
    - **Validates: Requirements 11.6, 12.10, 24.9, 26.1, 26.5, 26.6**

- [x] 11. Review file and verdict
  - [x] 11.1 Create `docs/reviews/05-membership-rbac-REVIEW.md`
    - Follow the layout of `04-organization-tenancy-REVIEW.md` with the seven sections: verdict, results table (passed, failed, skipped per suite), new tests by file, requirement-to-test coverage (list unmapped requirements by number), test environment, findings, conditions
    - Set the verdict to PASS only if all ten design verdict conditions hold, otherwise BLOCKED naming each failing condition by number
    - Record in findings that no dependency was added and no applied migration changed (`git diff --stat supabase/migrations`, lockfile diff), and record in conditions whether the Playwright real-API mode ran
    - _Requirements: 27.1, 27.2, 27.3, 27.4, 27.5, 27.6, 27.7, 27.8, 27.9, 28.6_

- [~] 12. Final checkpoint - Full quality gates
  - Run all backend and frontend gates and confirm the review verdict matches the results. Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional test tasks and can be skipped for a faster MVP. Skipping them will leave verdict conditions 1 to 7 of the design unmet, so the review would be BLOCKED.
- Each task references granular acceptance criteria for traceability.
- Property tests cover Properties 1 to 16: P1 (5.2, 5.4), P2 (3.10, 10.6), P3 (3.9, 3.10, 5.4), P4 (3.9, 5.4), P5 (5.5, 5.8), P6 (5.3), P7 (5.6), P8 (5.7, 5.8), P9 (3.9, 3.10, 10.6), P10 (5.7), P11 (5.7, 5.8), P12 (5.2), P13 (3.9, 3.10, 10.6), P14 (3.9, 5.4), P15 (5.7), P16 (5.6).
- Database tests must go through `tests/db_guard.py` and `JORO_TEST_DATABASE_URL`.
- Do not run dev servers from the agent. Give the user the command instead.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "3.1", "3.2", "3.3"] },
    { "id": 1, "tasks": ["1.2", "3.4"] },
    { "id": 2, "tasks": ["1.3", "3.9"] },
    { "id": 3, "tasks": ["1.4", "1.5", "3.5"] },
    { "id": 4, "tasks": ["3.6"] },
    { "id": 5, "tasks": ["3.7"] },
    { "id": 6, "tasks": ["3.8"] },
    { "id": 7, "tasks": ["3.10", "3.11", "5.1", "7.1", "7.2"] },
    { "id": 8, "tasks": ["5.2", "5.3", "5.4", "5.5", "5.6", "5.7", "5.8", "7.3", "7.4", "7.5", "7.6", "7.7", "7.9"] },
    { "id": 9, "tasks": ["5.9", "7.8"] },
    { "id": 10, "tasks": ["7.10", "7.11", "7.12", "7.13", "7.14"] },
    { "id": 11, "tasks": ["9.1"] },
    { "id": 12, "tasks": ["10.1", "10.2", "10.3", "10.4", "10.5"] },
    { "id": 13, "tasks": ["10.6"] },
    { "id": 14, "tasks": ["11.1"] }
  ]
}
```
