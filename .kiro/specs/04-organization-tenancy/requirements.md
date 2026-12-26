# Requirements Document

## Introduction

This spec adds organization registration, platform approval, tenant isolation, and the organization switcher to Joro. An authenticated user submits an Organization Application with a unique public slug. The application starts as `pending`. A Platform Administrator approves or rejects it, and may later suspend and reinstate an approved organization. The submitter becomes the Organization Owner in the same database transaction that creates the organization. A user may belong to many organizations and switches the current organization in the Frontend. The Backend derives membership, ownership, and organization status from database rows and never from a value the client supplies. PostgreSQL Row Level Security (RLS) enforces the same isolation as defense in depth. Sensitive actions write append-only audit entries.

Source decisions: `docs/SCOPE.md`, `docs/ARCHITECTURE.md` sections 5 and 6, `docs/ARCHITECTURE_DECISIONS.md` (ADR-003, ADR-004, P-1, P-2, D-01, D-03), `docs/SECURITY_BASELINE.md`, `docs/DATABASE_SCHEMA.md` sections 4.2, 4.3, 4.4, 4.21, and 5, `docs/RBAC_MATRIX.md` sections 5 and 6, `docs/API_PLAN.md` section 2, `docs/REQUIREMENTS.md` R-ORG-1 to R-ORG-3, `docs/USER_JOURNEYS.md` J1, handoff items D1, C2, B2, C5, and the workspace rules (terminology, tech, security, product).

Repository state at spec time: specs `00` to `03` exist. The Backend has token verification (`get_identity`), `authenticated`, `rate_limit`, `parsed_body`, the RLS session (`get_rls_session`, `SET LOCAL ROLE app_authenticated`, claims `sub` only), the Error_Envelope, and `/api/v1/me` routes. The only migration is `20250101000100_profiles_auth.sql`, which created the `app` schema, the `app_authenticated` role, `app.current_user_id()`, `profiles` (with `is_platform_admin`), and `rate_limit_counters`. The Frontend has the session store, Route_Guard, API client, header, and shadcn/ui components. No organization table, membership table, audit table, or organization route exists.

### Scope boundaries

- In scope: tables `organization_categories`, `organizations`, `organization_memberships`, and a minimal `audit_logs` with its append function, the `app.is_active_member` and `app.is_platform_admin` helpers, RLS and constraints for those tables, the registration and decision routes, the tenant resolution dependency, the Operational_Guard, `GET /me/organizations`, the organization detail and owner settings update, ownership transfer, public organization read routes, the Frontend application form, organization list, organization switcher, status screens, Platform Administrator review screen, tests, and documentation.
- Out of scope: join requests and member management, invitations, the `permissions`, `organization_roles`, `role_permissions`, and `membership_roles` tables and role template seeding, the permission catalog resolution, an audit read route, `GET /platform/audit-logs`, category management routes, events, payments, documents, logo upload, and any other Product_Feature.

### Open items (recorded, not decided silently)

| ID | Item | Status | Handling in this spec |
|---|---|---|---|
| OI-1 | Spec split. `IMPLEMENTATION_HANDOFF.md` places the schema core, roles, permissions, and audit service under `03-identity-tenancy`, and registration under `04-organization-registration`. This spec is `04-organization-tenancy` and merges registration with the tenant resolution core. | Needs user confirmation. | The task list updates the handoff table and items B1, B2, C2, C5, D1. Roles, permissions, and the full audit service stay with a later spec. |
| OI-2 | Role templates. `API_PLAN.md` says approval seeds role templates. The role tables do not exist yet. | Recommendation: approval creates an active workspace without role templates. The later roles spec backfills templates for approved organizations. | Requirement 5.6. |
| OI-3 | Suspended and pending access. `RBAC_MATRIX.md` section 6 returns 403 `organization_not_operational` to members and 404 to non-members. A member still needs to see the status. | Recommendation: members may read the organization detail and `GET /me/organizations` in any status. Every other route is blocked. | Requirement 9. |
| OI-4 | Platform Administrator navigation. `GET /api/v1/me` must not expose `is_platform_admin` (spec 03, Property 8). The Frontend needs a hint to show the review link. | Recommendation: `GET /me/organizations` returns `is_platform_admin` as a navigation hint only. Authorization stays server-side. | Requirement 14.9. |
| OI-5 | Audit table timing. `audit_logs` belongs to the audit service (C5) but ownership and decision audits need it now. | Recommendation: create the full `audit_logs` table from `DATABASE_SCHEMA.md` 4.21 with the append function. No read route. | Requirement 12. |
| OI-6 | Pending application cap. No document limits applications per user. | Recommendation: at most 3 organizations in `pending` status per creator. | Requirement 1.8. |
| OI-7 | Currency. `organizations.currency` is required by the schema. | Recommendation: the form requires `currency`, prefilled `PKR` in the Frontend only. | Requirement 1.3. |
| OI-8 | Ownership transfer. `RBAC_MATRIX.md` rule 6 defines it, and the user asks for ownership-change audits. Other active members cannot exist until the membership spec. | Recommendation: deliver the transfer function and route now, and test with a membership row inserted by the test fixture. | Requirement 8. |
| OI-9 | Slug mutability. The slug is the public URL key. | Recommendation: the slug is immutable after creation. | Requirement 1.7. |
| OI-10 | Audit read access before roles exist. | Recommendation: RLS lets the Platform Administrator and the active owner of the organization select that organization's audit rows. The Platform Administrator selects rows with no organization. | Requirement 10.11. |

## Glossary

- **Backend**: The FastAPI application in `backend/`.
- **Frontend**: The React application in `frontend/`.
- **Organization**: A tenant row in `organizations`. The tenant boundary is `organization_id`.
- **Organization_Application**: The registration of an Organization by an authenticated user. It is the `organizations` row in status `pending`.
- **Organization_Status**: The value of `organizations.status`: `pending`, `approved`, `rejected`, or `suspended`.
- **Active_Workspace**: An Organization with Organization_Status `approved`.
- **Slug**: The unique, case-insensitive public identifier of an Organization.
- **Reserved_Slug**: A Slug from the fixed list in the migration that collides with an application route or a platform term.
- **Organization_Membership**: A row in `organization_memberships` that links one user to one Organization with a status.
- **Active_Membership**: An Organization_Membership with status `active`.
- **Organization_Owner**: The user whose Active_Membership in an Organization has `is_owner` true. Each Organization has exactly one.
- **Platform_Administrator**: A user whose `profiles.is_platform_admin` is true in the database.
- **Tenant_Resolver**: The Backend dependency that takes `organization_id` from the URL path, loads the caller's Organization_Membership and the Organization from the database, and returns an Organization_Context.
- **Organization_Context**: The value holding the Organization ID, Organization_Status, the caller's membership status, and the caller's owner flag, all read from the database.
- **Operational_Guard**: The Backend dependency that rejects a request when the Organization_Status is not `approved`.
- **Active_Only_Operation**: Any organization-scoped route other than the Status_Readable_Routes.
- **Status_Readable_Routes**: `GET /api/v1/organizations/{organization_id}` and `GET /api/v1/me/organizations`.
- **Decision_Service**: The Backend component that applies a Platform_Administrator decision (`approve`, `reject`, `suspend`, `reinstate`) to an Organization.
- **Ownership_Transfer**: The audited change of Organization_Owner from the current owner to another Active_Membership of the same Organization.
- **Public_Fields**: The fixed set `slug`, `name`, `description`, `category_code`, `category_label`, and `logo_path`.
- **Private_Fields**: Every other Organization column, including `id`, `status`, `status_reason`, `currency`, `created_by`, `decided_by`, `decided_at`, `created_at`, and `updated_at`.
- **Public_View**: The database view that exposes Public_Fields of Organizations with Organization_Status `approved`.
- **Organization_Switcher**: The Frontend control that selects the current organization among the caller's organizations.
- **Current_Organization**: The Organization the Frontend uses for organization-scoped screens. The value is a UI preference and carries no authority.
- **Audit_Log**: The append-only `audit_logs` table.
- **Audit_Append**: The database function `audit.append()` that inserts an Audit_Log row. It is the only insert path.
- **Application_Role**: The database role `app_authenticated`.
- **Error_Envelope**: The Backend JSON error body defined in `ARCHITECTURE.md` section 15.
- **Isolation_Fixture**: The test fixture that creates two approved Organizations (A and B), each with an owner, plus a Platform_Administrator and an unrelated user.
- **Development_Simulation**: The required label for any simulated provider. This spec uses none.

## Requirements

### Requirement 1: Submit an Organization Application

**User Story:** As an authenticated user, I want to submit an organization application with a public slug, so that my community can ask to use Joro.

#### Acceptance Criteria

1. WHEN an authenticated user sends `POST /api/v1/organizations` with valid `name`, `slug`, `category_id`, `description`, and `currency`, THE Backend SHALL create one Organization with Organization_Status `pending` and respond with 201 and the organization model.
2. THE Backend SHALL accept only `name`, `slug`, `category_id`, `description`, and `currency` in the request body and SHALL reject any other field, including `organization_id`, `status`, `is_owner`, `created_by`, and `decided_by`, with 422 and the Error_Envelope.
3. THE Backend SHALL validate `name` as 3 to 100 characters after trimming, `description` as 0 to 1000 characters after trimming, `currency` as three uppercase ASCII letters, and `category_id` as the ID of an active row in `organization_categories`.
4. THE Backend SHALL normalize `slug` to lowercase and SHALL accept it only when it matches `^[a-z0-9][a-z0-9-]{2,48}$` and is not a Reserved_Slug.
5. IF the normalized `slug` already belongs to any Organization in any Organization_Status, THEN THE Backend SHALL respond with 409 and error code `slug_taken` and SHALL create no Organization.
6. THE Backend SHALL leave `slug` unchanged after creation and SHALL expose no route that edits it.
7. IF the caller already has 3 Organizations in Organization_Status `pending` that the caller created, THEN THE Backend SHALL respond with 409 and error code `pending_limit_reached`.
8. WHEN two requests with the same normalized `slug` arrive concurrently, THE Backend SHALL create exactly one Organization, respond 201 to one request, and respond 409 `slug_taken` to the other.
9. THE Backend SHALL set `created_by` from the verified identity of the caller and SHALL set `status` to `pending` regardless of the request body.
10. THE Backend SHALL apply the Rate_Limiter write limit to `POST /api/v1/organizations`.
11. FOR ALL strings `s`, THE slug validator SHALL accept `s` if and only if the lowercase form of `s` matches the slug pattern and is not a Reserved_Slug (validation property).

### Requirement 2: Organization schema, constraints, and indexes

**User Story:** As a platform operator, I want the database to enforce tenancy and lifecycle rules, so that a Backend defect cannot create an invalid organization state.

#### Acceptance Criteria

1. THE Supabase_Workspace SHALL contain SQL migrations in `supabase/migrations` that create `organization_categories`, `organizations`, `organization_memberships`, and `audit_logs` as designed in `DATABASE_SCHEMA.md` sections 4.2, 4.3, 4.4, and 4.21, and SHALL create no Alembic file.
2. THE migration SHALL give `organizations` a primary key `id uuid`, a `UNIQUE` constraint on `slug` of type `citext`, the slug pattern check, a name length check of 3 to 100, a description length check of at most 1000, a currency pattern check, and a status check of `pending`, `approved`, `rejected`, or `suspended`.
3. THE migration SHALL create a trigger on `organizations` that permits only the status transitions `pending` to `approved`, `pending` to `rejected`, `approved` to `suspended`, and `suspended` to `approved`, and rejects every other change, including any change out of `rejected`.
4. THE migration SHALL create a trigger on `organizations` that rejects any change to `slug`, `created_by`, and `currency`.
5. THE migration SHALL give `organization_memberships` a `UNIQUE (organization_id, user_id)` constraint, a `UNIQUE (organization_id, id)` constraint, a partial `UNIQUE (organization_id) WHERE is_owner` index, a status check of `pending`, `active`, `suspended`, or `removed`, and `CHECK (NOT is_owner OR status = 'active')`.
6. THE migration SHALL create a trigger that rejects a change of `is_owner` outside the ownership functions of this spec and rejects a status change of the owner row away from `active`.
7. THE migration SHALL create a deferred constraint trigger that rejects a transaction in which an Organization has no owner Organization_Membership at commit.
8. THE migration SHALL create indexes on `organizations (status)`, `organizations (category_id)`, `organizations (created_by, status)`, `organization_memberships (user_id, status)`, and `organization_memberships (organization_id, status)`.
9. THE migration SHALL seed `organization_categories` with the lookup codes `arts`, `sports`, `volunteer`, `professional`, `community`, and `other`, and SHALL use no university-specific term.
10. THE migration SHALL create `audit_logs` with a `seq bigint generated always as identity` column, the action pattern check `^[a-z_]+\.[a-z_]+$`, a metadata size cap of 8 KB, a trigger that rejects the metadata keys `token`, `password`, `secret`, `signed_url`, and `authorization`, and a trigger that raises on UPDATE, DELETE, and TRUNCATE.
11. THE migration SHALL revoke all privileges on the four tables from `anon`, `authenticated`, and `PUBLIC`, SHALL revoke UPDATE, DELETE, and TRUNCATE on `audit_logs` from the Application_Role, and SHALL revoke DELETE and TRUNCATE on the other three tables from the Application_Role.
12. THE migration SHALL contain a comment block that states the manual rollback steps, as `20250101000100_profiles_auth.sql` does.
13. WHEN the migrations run on an empty database and again on a database that already holds the `profiles` migration, THE Supabase CLI validation SHALL complete without error.

### Requirement 3: Platform Administrator review queue and decisions

**User Story:** As a Platform Administrator, I want to approve or reject pending applications and suspend or reinstate organizations, so that only vetted organizations operate.

#### Acceptance Criteria

1. WHEN a Platform_Administrator sends `GET /api/v1/platform/organizations` with an optional `status` query value, THE Backend SHALL respond with 200 and a list of Organizations in that Organization_Status, or in every status when the query value is absent, ordered by `created_at` ascending.
2. WHEN a Platform_Administrator sends `POST /api/v1/platform/organizations/{organization_id}/decision` with `decision` `approve` and an Organization in `pending`, THE Decision_Service SHALL set Organization_Status to `approved`, set `decided_by` and `decided_at`, and respond with 200 and the organization model.
3. WHEN a Platform_Administrator sends a decision `reject` for an Organization in `pending`, THE Decision_Service SHALL set Organization_Status to `rejected`, store `reason` in `status_reason`, and set `decided_by` and `decided_at`.
4. WHEN a Platform_Administrator sends a decision `suspend` for an Organization in `approved`, THE Decision_Service SHALL set Organization_Status to `suspended`, store `reason` in `status_reason`, and set `decided_by` and `decided_at`.
5. WHEN a Platform_Administrator sends a decision `reinstate` for an Organization in `suspended`, THE Decision_Service SHALL set Organization_Status to `approved`, clear `status_reason`, and set `decided_by` and `decided_at`.
6. THE Backend SHALL require `reason` of 1 to 500 characters for the decisions `reject` and `suspend`, SHALL accept an optional `reason` for `approve` and `reinstate`, and SHALL accept only `decision` and `reason` in the body with `extra="forbid"`.
7. IF the requested decision is not a permitted transition from the current Organization_Status, THEN THE Backend SHALL respond with 409 and error code `invalid_transition` and SHALL leave the Organization unchanged.
8. WHEN two Platform_Administrators send conflicting decisions for the same Organization concurrently, THE Decision_Service SHALL apply exactly one decision, using an update guarded by the expected current status, and SHALL respond 409 `invalid_transition` to the other.
9. WHEN the same decision is sent twice for one Organization, THE Backend SHALL apply it once, write one Audit_Log row, and respond 409 `invalid_transition` to the second request.
10. IF the `organization_id` in the path matches no Organization, THEN THE Backend SHALL respond with 404 to a Platform_Administrator.
11. THE Backend SHALL apply the Rate_Limiter write limit to the decision route.

### Requirement 4: Platform Administrator authorization

**User Story:** As a platform operator, I want platform routes limited to Platform Administrators, so that no organization member can approve an organization.

#### Acceptance Criteria

1. THE Backend SHALL mount every `/api/v1/platform` route with the platform administrator dependency as its only access dependency besides `authenticated`.
2. THE platform administrator dependency SHALL read `profiles.is_platform_admin` for the verified user from the database on every request and SHALL ignore every token claim for that decision.
3. IF a caller who is not a Platform_Administrator sends a request to a `/api/v1/platform` route, THEN THE Backend SHALL respond with 403 and error code `forbidden`, including when the caller is an Organization_Owner, and SHALL change no data.
4. IF a caller who is not a Platform_Administrator sends a decision for an Organization, THEN THE Backend SHALL leave Organization_Status unchanged and SHALL write no Audit_Log row.
5. THE Backend SHALL expose no route that sets `profiles.is_platform_admin`.
6. WHEN a request to a `/api/v1/platform` route carries no valid Access_Token, THE Backend SHALL respond with 401 before any database write.

### Requirement 5: Approval creates an Active Workspace and the owner relationship

**User Story:** As an organization creator, I want to become the owner automatically and receive a working workspace when approved, so that I can start operating my organization.

#### Acceptance Criteria

1. WHEN THE Backend creates an Organization_Application, THE Backend SHALL insert the `organizations` row, the owner Organization_Membership (`user_id` equal to the caller, `status` `active`, `is_owner` true), and the registration Audit_Log rows in one database transaction.
2. IF any statement of the creation transaction fails, THEN THE Backend SHALL roll back all of its rows, so that no Organization exists without an owner Organization_Membership and no owner Organization_Membership exists without its Organization.
3. THE Backend SHALL derive the owner from the verified identity and SHALL NOT read an owner or user ID from the request body.
4. WHEN a Platform_Administrator approves an Organization, THE Organization SHALL become an Active_Workspace, THE Organization_Owner SHALL keep the same Organization_Membership, and THE Backend SHALL serve Active_Only_Operations for that Organization.
5. WHEN a Platform_Administrator approves an Organization, THE Backend SHALL create no role template rows and no other child rows in this spec (open item OI-2).
6. FOR ALL Organizations at any point in time, THE database SHALL hold exactly one Organization_Membership with `is_owner` true and status `active` (invariant).
7. WHEN the creation transaction commits, THE Backend SHALL return the organization model with `status` `pending` and `is_owner` true for the caller.

### Requirement 6: Tenant resolution and membership validation

**User Story:** As a platform operator, I want every private endpoint to validate organization membership against the database, so that a user cannot reach another organization's data by changing an identifier.

#### Acceptance Criteria

1. THE Tenant_Resolver SHALL take the Organization ID only from the URL path segment `/organizations/{organization_id}` and SHALL ignore an `organization_id` supplied in a header, a query string, or a request body.
2. WHEN a request reaches an organization-scoped route, THE Tenant_Resolver SHALL load the caller's Organization_Membership and the Organization from the database inside the RLS session before any handler logic runs.
3. IF the `organization_id` is not a valid UUID, matches no Organization, or the caller has no Active_Membership in that Organization, THEN THE Tenant_Resolver SHALL respond with 404 and the same Error_Envelope body for all three cases.
4. WHERE the caller's Organization_Membership has status `pending`, `suspended`, or `removed`, THE Tenant_Resolver SHALL respond with the same 404 as for a non-member.
5. THE Tenant_Resolver SHALL derive the caller's owner flag only from `organization_memberships.is_owner` in the database and SHALL NOT read an owner flag, role, or Organization_Status from the request or from the token.
6. THE Backend SHALL pass `organization_id` to every repository method that reads or writes an organization-scoped row, and no repository method SHALL look up a tenant row by object ID alone.
7. WHEN a test enumerates the registered routes, THE Backend SHALL pass a check that every route outside the public set has exactly one access dependency from the set `public`, `authenticated`, `member`, `operational_member`, `owner`, and `platform_admin`, and SHALL fail the check for any route that has none.
8. IF a caller who is an Active_Membership holder of Organization A sends a request for an object path of Organization B, THEN THE Backend SHALL respond with 404, return no field of Organization B, and write no row.
9. WHEN the Frontend sends a request whose path names one Organization and whose body names another `organization_id`, THE Backend SHALL respond with 422 because the schema forbids the field.

### Requirement 7: Organization detail, settings update, and `my organizations`

**User Story:** As an organization member, I want to see my organizations with their status and let the owner edit public details, so that I know where I belong and can keep the public page accurate.

#### Acceptance Criteria

1. WHEN an authenticated user sends `GET /api/v1/me/organizations`, THE Backend SHALL respond with 200, the list of Organizations in which the caller has an Active_Membership, with `id`, `slug`, `name`, `status`, and `is_owner` per item, and the boolean `is_platform_admin` (open item OI-4).
2. THE Backend SHALL return in `GET /api/v1/me/organizations` only rows whose membership `user_id` equals the caller, and SHALL return an empty list for a caller with no membership.
3. WHEN an Active_Membership holder sends `GET /api/v1/organizations/{organization_id}`, THE Backend SHALL respond with 200 and the organization model for every Organization_Status.
4. THE organization model SHALL include `status_reason` only when the caller is the Organization_Owner and SHALL exclude `decided_by` and `created_by` for every caller except a Platform_Administrator.
5. WHEN the Organization_Owner of an Active_Workspace sends `PATCH /api/v1/organizations/{organization_id}` with `name`, `description`, or both, THE Backend SHALL update only those columns, set `updated_at`, and respond with 200 and the organization model.
6. THE settings update schema SHALL accept only `name` and `description` and SHALL reject `slug`, `status`, `currency`, `category_id`, `organization_id`, and every other field with 422.
7. IF a caller who is an Active_Membership holder but not the Organization_Owner sends `PATCH /api/v1/organizations/{organization_id}`, THEN THE Backend SHALL respond with 403 and error code `forbidden`.
8. THE Backend SHALL apply the same `name` and `description` validation as Requirement 1.3 to the settings update.

### Requirement 8: Ownership transfer

**User Story:** As an Organization Owner, I want to transfer ownership to another active member, so that the organization continues under a new owner.

#### Acceptance Criteria

1. WHEN the Organization_Owner of an Active_Workspace sends `POST /api/v1/organizations/{organization_id}/ownership-transfer` with `new_owner_user_id` that identifies another Active_Membership of the same Organization, THE Backend SHALL perform the Ownership_Transfer in one transaction that sets `is_owner` false on the current owner row, sets `is_owner` true on the new owner row, and writes the Audit_Log row.
2. THE Ownership_Transfer function SHALL leave exactly one owner row at every committed state, using the deferred check of Requirement 2.7.
3. IF `new_owner_user_id` equals the caller, has no Active_Membership in the Organization, or has a membership in another Organization only, THEN THE Backend SHALL respond with 404 for an unknown or foreign user and 409 and error code `invalid_transfer_target` for the caller, and SHALL change no row.
4. IF a caller who is not the Organization_Owner sends an ownership transfer, THEN THE Backend SHALL respond with 403 and error code `forbidden` and SHALL change no row.
5. THE ownership transfer schema SHALL accept only `new_owner_user_id` and SHALL reject every other field with 422.
6. WHEN two ownership transfers for one Organization arrive concurrently, THE Backend SHALL apply exactly one and respond 409 `invalid_transfer_target` or 403 `forbidden` to the other, because the former owner no longer holds `is_owner`.
7. THE Backend SHALL apply the Operational_Guard to the ownership transfer route.
8. THE Backend SHALL apply the Rate_Limiter write limit to the ownership transfer route.

### Requirement 9: Organization status access behavior

**User Story:** As a platform operator, I want a documented rule for what each organization status can do, so that pending, rejected, and suspended organizations cannot operate.

#### Acceptance Criteria

1. WHILE an Organization has Organization_Status `pending`, `rejected`, or `suspended`, THE Operational_Guard SHALL respond to every Active_Only_Operation of an Active_Membership holder with 403 and error code `organization_not_operational`.
2. WHILE an Organization has Organization_Status `pending`, `rejected`, or `suspended`, THE Backend SHALL serve the Status_Readable_Routes to Active_Membership holders of that Organization.
3. WHILE an Organization has Organization_Status `suspended`, THE Operational_Guard SHALL reject every mutation of that Organization and of its child rows, including settings update and ownership transfer, and THE Backend SHALL change no row.
4. WHILE an Organization has Organization_Status other than `approved`, THE Public_View SHALL exclude it and THE Backend SHALL respond 404 on the public organization routes for its slug.
5. WHILE an Organization has Organization_Status `suspended`, THE Backend SHALL keep the Organization row, its Organization_Membership rows, and its Audit_Log rows unchanged and SHALL still allow a Platform_Administrator to read and reinstate it.
6. WHEN a Platform_Administrator reinstates a `suspended` Organization, THE Backend SHALL serve Active_Only_Operations for it again without any other data change.
7. IF a user who is not an Active_Membership holder requests any route of a pending, rejected, or suspended Organization, THEN THE Backend SHALL respond with 404.
8. THE `docs/` directory SHALL contain a table that states, for each Organization_Status, the result for a member, a non-member, a Platform_Administrator, and the public routes, and the table SHALL match the tests of this requirement.
9. WHEN the Frontend receives 403 with error code `organization_not_operational`, THE Frontend SHALL show the status screen for the Organization with the status and, for the Organization_Owner, the `status_reason`.

### Requirement 10: Row Level Security for organization tables

**User Story:** As a platform operator, I want the database to enforce organization isolation too, so that a Backend defect cannot expose or change another organization's rows.

#### Acceptance Criteria

1. THE migration SHALL enable and force RLS on `organizations`, `organization_memberships`, `organization_categories`, and `audit_logs`.
2. THE migration SHALL create `app.is_active_member(org uuid)` and `app.is_platform_admin()` as `SECURITY DEFINER` functions with a fixed `search_path`, readable by the Application_Role, that read `organization_memberships` and `profiles` for `app.current_user_id()`.
3. THE RLS policy on `organizations` SHALL allow SELECT where `app.is_active_member(id)` is true or `app.is_platform_admin()` is true.
4. THE RLS policy on `organizations` SHALL allow INSERT only where `created_by` equals `app.current_user_id()` and `status` equals `pending`.
5. THE RLS policy on `organizations` SHALL allow UPDATE of `status`, `status_reason`, `decided_by`, and `decided_at` only where `app.is_platform_admin()` is true, and UPDATE of `name`, `description`, and `updated_at` only for the active owner of that Organization.
6. THE RLS policy on `organization_memberships` SHALL allow SELECT of rows where `user_id` equals `app.current_user_id()` or `app.is_active_member(organization_id)` is true, and SHALL allow INSERT only for the owner row created together with an Organization the caller created.
7. THE RLS policy on `organization_categories` SHALL allow SELECT to the Application_Role and SHALL allow no INSERT, UPDATE, or DELETE.
8. THE RLS policy on `audit_logs` SHALL allow SELECT to a Platform_Administrator and to the active owner of the row's Organization (open item OI-10) and SHALL grant no INSERT, UPDATE, or DELETE to the Application_Role except through Audit_Append.
9. WHEN a test runs SQL as the Application_Role with the claims of the owner of Organization A, THE database SHALL return zero rows of Organization B from `organizations`, `organization_memberships`, and `audit_logs`, and SHALL update and insert zero rows of Organization B.
10. WHEN a test runs SQL as the Application_Role with claims of a user who is not a Platform_Administrator, THE database SHALL update zero rows of `organizations.status` and SHALL reject an INSERT that sets `status` to `approved`.
11. THE Backend SHALL read and write the four tables through the RLS session of ADR-004 only, and SHALL use no service-role key and no `BYPASSRLS` role for these routes.
12. THE migration validation SHALL fail when any table with an `organization_id` column lacks enabled and forced RLS.

### Requirement 11: Public organization routes and field visibility

**User Story:** As a visitor, I want to see approved organizations by slug, so that I can learn about a community before joining.

#### Acceptance Criteria

1. WHEN an unauthenticated caller sends `GET /api/v1/public/organizations/{slug}` for an Organization in `approved`, THE Backend SHALL respond with 200 and only the Public_Fields.
2. WHEN an unauthenticated caller sends `GET /api/v1/public/organizations`, THE Backend SHALL respond with 200 and a list of Public_Fields rows of Organizations in `approved`, ordered by `name` ascending, with a page size of at most 50.
3. IF the slug matches no Organization or an Organization not in `approved`, THEN THE Backend SHALL respond with the same 404 body.
4. THE Backend SHALL read the public routes through the Public_View only, and the Application_Role and the public routes SHALL have no privilege that returns a Private_Field to an unauthenticated caller.
5. THE public routes SHALL accept the slug in lowercase and uppercase and SHALL return the same result.
6. THE Backend SHALL leave `/api/v1/public` routes without the Authenticate_Dependency and SHALL list them as the `public` access kind in the route-table check of Requirement 6.7.
7. FOR ALL Organizations, THE public model keys SHALL equal the Public_Fields set exactly (invariant).

### Requirement 12: Audit events

**User Story:** As a platform operator, I want sensitive organization actions recorded in an append-only log, so that approvals, suspensions, and ownership changes can be reviewed.

#### Acceptance Criteria

1. WHEN an Organization_Application is created, THE Audit_Append function SHALL write `organization.registered` and `organization.owner_assigned` rows in the creation transaction, with `organization_id`, `actor_user_id` equal to the creator, and `target_type` `organization`.
2. WHEN the Decision_Service applies `approve`, `reject`, `suspend`, or `reinstate`, THE Audit_Append function SHALL write `organization.approved`, `organization.rejected`, `organization.suspended`, or `organization.reinstated` in the same transaction, with `actor_type` `platform_admin`, the previous status, the new status, and the reason length but not the reason text.
3. WHEN an Ownership_Transfer commits, THE Audit_Append function SHALL write one `organization.ownership_transferred` row in the same transaction with the previous owner user ID and the new owner user ID.
4. IF the Audit_Append call fails, THEN THE Backend SHALL roll back the whole transaction and respond with 500 and the Error_Envelope, so that no audited action commits without its Audit_Log row.
5. THE Audit_Log SHALL reject UPDATE, DELETE, and TRUNCATE for every role, and a test SHALL run each statement as the Application_Role and as the migration owner and expect failure.
6. THE Audit_Log metadata SHALL exclude the user email, the Access_Token, and the reason text.
7. THE Backend SHALL write no Audit_Log row for a request that the Backend rejects with 401, 403, 404, 409, or 422.
8. FOR ALL committed decisions, THE number of Audit_Log rows with the decision's action and target SHALL equal the number of committed status changes of that Organization to that status (invariant).

### Requirement 13: Organization data model integrity

**User Story:** As a developer, I want child tables to be unable to point at another organization's parent, so that tenant isolation holds below the application layer.

#### Acceptance Criteria

1. THE `organizations` table SHALL carry `UNIQUE (id)` as its primary key, and THE `organization_memberships` and `audit_logs` tables SHALL carry `organization_id uuid NOT NULL` or, for `audit_logs`, `organization_id` nullable only for platform-level actions, each referencing `organizations(id)` with `ON DELETE RESTRICT`.
2. THE `organization_memberships` and `audit_logs` tables SHALL carry `UNIQUE (organization_id, id)` so that later child tables reference `(organization_id, id)`.
3. WHEN a test inserts an Organization_Membership whose `organization_id` references a missing Organization, THE database SHALL reject the insert.
4. THE database SHALL record `created_at` in UTC for every new row and `decided_at` in UTC for every decision.
5. THE Backend SHALL use UUIDs for every externally exposed identifier and SHALL expose no sequence number from `audit_logs`.

### Requirement 14: Frontend organization workflows

**User Story:** As a user who belongs to several organizations, I want to apply for an organization and switch between my organizations, so that I can work in the right one.

#### Acceptance Criteria

1. THE Frontend SHALL provide a form that submits an Organization_Application with visible labels for `name`, `slug`, `category`, `description`, and `currency`, with `currency` prefilled `PKR`, and with validation that mirrors Requirement 1.3 and 1.4.
2. WHEN the Backend responds 409 `slug_taken`, THE Frontend SHALL show the message next to the `slug` field and SHALL keep the other entered values.
3. WHEN the Backend responds 201, THE Frontend SHALL show a confirmation that the application is pending review and SHALL add the Organization to the Organization_Switcher.
4. THE Organization_Switcher SHALL list the Organizations returned by `GET /api/v1/me/organizations`, show each name with its status, and set the Current_Organization when the user selects one.
5. THE Frontend SHALL store only the Current_Organization ID in browser storage under a key scoped to the signed-in user ID, and WHEN the stored ID is absent from the latest `GET /api/v1/me/organizations` response, THE Frontend SHALL select the first listed Organization or show the empty state.
6. WHERE the response of `GET /api/v1/me/organizations` has `is_platform_admin` true, THE Frontend SHALL show a link to the review screen, and THE Frontend SHALL treat the value as a navigation hint only.
7. WHEN the user switches the Current_Organization, THE Frontend SHALL navigate to the organization route that names the new Organization ID in the URL path and SHALL invalidate cached organization-scoped queries of the previous Organization.
8. WHEN the user signs out or a different user signs in, THE Frontend SHALL clear the Current_Organization value and the TanStack Query cache.
9. THE Frontend SHALL show loading, empty (no organizations, with a call to action to apply), error with retry, and permission-denied states for the organization list, the organization detail, and the review screen.
10. WHILE the Current_Organization has Organization_Status `pending`, `rejected`, or `suspended`, THE Frontend SHALL show a status screen with the status, the `status_reason` when present, and no operational navigation.
11. THE Frontend SHALL provide a Platform_Administrator review screen that lists applications by status, shows `name`, `slug`, `category`, and `created_at`, and offers the decisions `approve`, `reject`, `suspend`, and `reinstate`, and SHALL require a reason before `reject` and `suspend`.
12. WHEN a Platform_Administrator confirms a decision, THE Frontend SHALL disable the decision buttons while the request is pending and SHALL show the Backend error message for 409 `invalid_transition`.
13. THE Frontend SHALL render Organization names, descriptions, and reasons as plain text.
14. THE Frontend SHALL use only the Joro terminology in user-facing text and code, and SHALL contain no university-specific wording outside demo seed data.
15. THE Frontend SHALL show the organization forms and the switcher without horizontal scrolling at a viewport width of 320 CSS pixels, with an associated label and `aria-describedby` error text on every input.
16. THE Frontend SHALL send the Current_Organization only as the path segment of a request and SHALL send it in no header, query string, or body.

### Requirement 15: Tests

**User Story:** As a developer, I want automated tests for isolation, lifecycle, and authorization, so that regressions in tenancy are caught before release.

#### Acceptance Criteria

1. THE Backend test suite SHALL include a test that, using the Isolation_Fixture, expects 404 and no data from Organization B for every organization-scoped route when called by the owner of Organization A, for reads and mutations (NA-01 to NA-04).
2. THE Backend test suite SHALL include a test that expects 403 `organization_not_operational` when the owner of a `pending` Organization calls an Active_Only_Operation.
3. THE Backend test suite SHALL include a test that expects 403 `forbidden` and no status change when an Organization_Owner who is not a Platform_Administrator sends a decision.
4. THE Backend test suite SHALL include a test that expects 409 `slug_taken` for a duplicate slug that differs only in case, and a concurrency test with two simultaneous creations of one slug.
5. THE Backend test suite SHALL include a test that expects 403 `organization_not_operational` and no changed row when the Organization_Owner of a `suspended` Organization sends a settings update or an ownership transfer.
6. THE Backend test suite SHALL include a test that forces a failure after the Organization insert and expects no Organization and no Organization_Membership row, and a test that expects exactly one owner row after a successful creation.
7. THE Backend test suite SHALL include database tests that run SQL as the Application_Role with the claims of each persona in the Isolation_Fixture and verify every policy of Requirement 10.
8. THE Backend test suite SHALL include tests for each status transition, each rejected transition, the audit rows of Requirement 12, and the append-only rejection of UPDATE, DELETE, and TRUNCATE on `audit_logs`.
9. THE Backend test suite SHALL include tests that send `organization_id`, `status`, `is_owner`, `created_by`, `slug` (on update), and `currency` (on update) in request bodies and expect 422.
10. THE Backend test suite SHALL include a property test for the slug validator of Requirement 1.11 and a property test that every status sequence of decisions either follows the permitted transitions or yields 409 with no state change.
11. THE Backend test suite SHALL include a route-table test that fails when a registered route lacks the access dependency of Requirement 6.7, and SHALL extend the existing `PUBLIC_ROUTES` check to include the `/api/v1/public` prefix explicitly.
12. THE Frontend test suite SHALL include tests for the application form validation, the Organization_Switcher selection and stored-ID fallback, the status screens, and the review screen decisions with loading, empty, error, and permission-denied states.
13. WHEN the quality gates of `docs/IMPLEMENTATION_HANDOFF.md` run, THE repository SHALL pass frontend lint, TypeScript check, tests, backend lint, mypy, tests, migration validation, tenant-isolation tests, secret scanning, and dependency review.

### Requirement 16: Rate limiting, errors, dependencies, and documentation

**User Story:** As a developer, I want the new routes to follow existing conventions and be documented, so that later specs build on a consistent base.

#### Acceptance Criteria

1. THE Backend SHALL return every error of this spec in the Error_Envelope with the request ID, and SHALL add the codes `slug_taken`, `pending_limit_reached`, `invalid_transition`, `invalid_transfer_target`, `organization_not_operational`, and `forbidden` to the code list in `docs/API_PLAN.md` where absent.
2. THE Backend SHALL apply the read limit to the `GET` routes of this spec and the write limit to the `POST` and `PATCH` routes of this spec through the existing `rate_limit(name, kind)` dependency.
3. THE Backend SHALL add no dependency, and THE Frontend SHALL add no dependency, unless the task list lists it with its purpose in `docs/DEPENDENCIES.md` after user approval.
4. THE `docs/DATABASE_SCHEMA.md` file SHALL record the delivered tables and the deviation that `audit_logs` and the helper functions are created in this spec.
5. THE `docs/API_PLAN.md` file SHALL record the delivered routes, including `POST /organizations/{organization_id}/ownership-transfer` and `PATCH /organizations/{organization_id}`.
6. THE `docs/IMPLEMENTATION_HANDOFF.md` file SHALL mark the covered parts of items B1, B2, C2, C3, C5, and D1 as done and SHALL record open items OI-1 to OI-10 with their working assumptions.
7. THE `docs/TRACEABILITY.md` file SHALL map each requirement of this spec to its tests.
8. THE Backend SHALL write no Display_Name, email, slug-owner email, or Access_Token to logs for these routes.
