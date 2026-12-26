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
| OI-2 | Role templates. `API_PLAN.md` says approval seeds role templates. The role tables do not exist yet. | Recommendation: approval creates an active workspace without role templates. The later roles spec backfills templates for approved organizations. | Requirement 5.5. |
| OI-3 | Suspended and pending access. `RBAC_MATRIX.md` section 6 returns 403 `organization_not_operational` to members and 404 to non-members. A member still needs to see the status. | Recommendation: members may read the organization detail and `GET /me/organizations` in any status. Every other route is blocked. | Requirement 9. |
| OI-4 | Platform Administrator navigation. `GET /api/v1/me` must not expose `is_platform_admin` (spec 03, Property 8). The Frontend needs a hint to show the review link. | Recommendation: `GET /me/organizations` returns `is_platform_admin` as a navigation hint only. Authorization stays server-side. | Requirement 14.6. |
| OI-5 | Audit table timing. `audit_logs` belongs to the audit service (C5) but ownership and decision audits need it now. | Recommendation: create the full `audit_logs` table from `DATABASE_SCHEMA.md` 4.21 with the append function. No read route. | Requirement 12. |
| OI-6 | Pending application cap. No document limits applications per user. | Recommendation: at most 3 organizations in `pending` status per creator. | Requirement 2.7. |
| OI-7 | Currency. `organizations.currency` is required by the schema. | Recommendation: the form requires `currency`, prefilled `PKR` in the Frontend only. | Requirement 1.3. |
| OI-8 | Ownership transfer. `RBAC_MATRIX.md` rule 6 defines it, and the user asks for ownership-change audits. Other active members cannot exist until the membership spec. | Recommendation: deliver the transfer function and route now, and test with a membership row inserted by the test fixture. | Requirement 8. |
| OI-9 | Slug mutability. The slug is the public URL key. | Recommendation: the slug is immutable after creation. | Requirement 1.6. |
| OI-10 | Audit read access before roles exist. | Recommendation: RLS lets the Platform Administrator and the active owner of the organization select that organization's audit rows. The Platform Administrator selects rows with no organization. | Requirement 12.6. |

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

1. WHEN an authenticated user sends `POST /api/v1/organizations` with valid `name`, `slug`, `category_id`, `description`, and `currency`, THE Backend SHALL create one Organization with Organization_Status `pending` and respond with 201 and the organization model, including `status` `pending` and `is_owner` true for the caller.
2. IF the request body contains a field other than `name`, `slug`, `category_id`, `description`, and `currency`, including `organization_id`, `status`, `is_owner`, `created_by`, and `decided_by`, THEN THE Backend SHALL respond with 422 and the Error_Envelope identifying the rejected field and SHALL create no Organization.
3. IF `name` is shorter than 3 or longer than 100 characters after trimming, `description` is longer than 1000 characters after trimming, `currency` is not exactly three uppercase ASCII letters, `category_id` is not a valid UUID, `category_id` is not the ID of an active row in `organization_categories`, or a required field (`name`, `slug`, `category_id`, `currency`) is missing, THEN THE Backend SHALL respond with 422 and the Error_Envelope identifying each invalid field and SHALL create no Organization. A missing `description` SHALL be treated as an empty string.
4. WHEN `slug` is submitted, THE Backend SHALL trim surrounding whitespace, normalize it to lowercase, and accept it only when the normalized value matches `^[a-z0-9][a-z0-9-]{2,48}$` (3 to 49 characters) and is not a Reserved_Slug.
5. IF the normalized `slug` does not match the pattern or is a Reserved_Slug, THEN THE Backend SHALL respond with 422 and the Error_Envelope identifying `slug` and SHALL create no Organization.
6. IF the normalized `slug` already belongs to any Organization in any Organization_Status, THEN THE Backend SHALL respond with 409 and error code `slug_taken` and SHALL create no Organization.
7. THE Backend SHALL leave `slug` unchanged after creation and SHALL expose no route that edits it.
8. IF the caller already has 3 Organizations in Organization_Status `pending` that the caller created, THEN THE Backend SHALL respond with 409 and error code `pending_limit_reached` and SHALL create no Organization.
9. WHEN two requests with the same normalized `slug` arrive concurrently, THE Backend SHALL create exactly one Organization, respond 201 to one request, and respond 409 `slug_taken` to the other.
10. WHEN a request creates an Organization, THE Backend SHALL set `created_by` from the verified identity of the caller and SHALL set `status` to `pending`, and the request body SHALL have no influence on either value.
11. IF the request carries no valid Access_Token, THEN THE Backend SHALL respond with 401 and the Error_Envelope before any database write.
12. IF the caller exceeds the Rate_Limiter write limit on `POST /api/v1/organizations`, THEN THE Backend SHALL respond with 429 and the Error_Envelope and SHALL create no Organization.
13. IF the creation transaction fails for any reason other than the cases above, THEN THE Backend SHALL respond with 500 and the Error_Envelope and SHALL leave no Organization row, owner Organization_Membership row, or Audit_Log row from that request.
14. FOR ALL strings `s`, THE slug validator SHALL accept `s` if and only if the trimmed lowercase form of `s` matches the slug pattern and is not a Reserved_Slug (validation property).

### Requirement 2: Organization schema, constraints, and indexes

**User Story:** As a platform operator, I want the database to enforce tenancy and lifecycle rules, so that a Backend defect cannot create an invalid organization state.

#### Acceptance Criteria

1. THE Supabase_Workspace SHALL contain SQL migrations in `supabase/migrations` that create `organization_categories`, `organizations`, `organization_memberships`, and `audit_logs` as designed in `DATABASE_SCHEMA.md` sections 4.2, 4.3, 4.4, and 4.21, and SHALL create no Alembic file.
2. THE migration SHALL give `organizations` a primary key `id uuid`, a `UNIQUE` constraint on `slug` of type `citext`, a slug pattern check equal to `^[a-z0-9][a-z0-9-]{2,48}$`, a name length check of 3 to 100 characters, a description length check of 0 to 1000 characters, a currency check of three uppercase ASCII letters, a `status_reason` length check of 1 to 500 characters when not null, and a status check of `pending`, `approved`, `rejected`, or `suspended`.
3. IF an UPDATE on `organizations` changes `status` to a value other than `pending` to `approved`, `pending` to `rejected`, `approved` to `suspended`, or `suspended` to `approved`, THEN THE database trigger SHALL reject the statement with an error, SHALL leave the row unchanged, and SHALL reject every change out of `rejected`.
4. IF an UPDATE on `organizations` changes `slug`, `created_by`, or `currency`, THEN THE database trigger SHALL reject the statement with an error and SHALL leave the row unchanged.
5. THE migration SHALL give `organization_memberships` a `UNIQUE (organization_id, user_id)` constraint, a `UNIQUE (organization_id, id)` constraint, a partial `UNIQUE (organization_id) WHERE is_owner` index, a status check of `pending`, `active`, `suspended`, or `removed`, and `CHECK (NOT is_owner OR status = 'active')`.
6. IF a statement changes `is_owner` on `organization_memberships` outside the ownership functions of this spec, or changes the status of the owner row away from `active`, THEN THE database trigger SHALL reject the statement with an error and SHALL leave the row unchanged.
7. IF a transaction would commit with an Organization that has no owner Organization_Membership with status `active`, THEN THE deferred constraint trigger SHALL reject the commit with an error and SHALL roll back every row of that transaction.
8. THE migration SHALL create indexes on `organizations (status)`, `organizations (category_id)`, `organizations (created_by, status)`, `organization_memberships (user_id, status)`, and `organization_memberships (organization_id, status)`.
9. THE migration SHALL seed `organization_categories` with exactly the six lookup codes `arts`, `sports`, `volunteer`, `professional`, `community`, and `other`, each with `is_active` true and a label of 1 to 60 characters, and SHALL use no university-specific term.
10. THE migration SHALL create `audit_logs` with a `seq bigint generated always as identity` column, the action pattern check `^[a-z_]+\.[a-z_]+$`, a metadata size cap of 8192 bytes, and a trigger that rejects metadata keys `token`, `password`, `secret`, `signed_url`, and `authorization` at any nesting depth, compared case-insensitively.
11. IF a statement runs UPDATE, DELETE, or TRUNCATE on `audit_logs`, THEN THE database trigger SHALL reject it with an error for every role, including the migration owner, and SHALL leave all rows unchanged.
12. THE migration SHALL revoke all privileges on the four tables from `anon`, `authenticated`, and `PUBLIC`, SHALL revoke UPDATE, DELETE, and TRUNCATE on `audit_logs` from the Application_Role, and SHALL revoke DELETE and TRUNCATE on the other three tables from the Application_Role.
13. THE migration SHALL contain a comment block that states the manual rollback steps, as `20250101000100_profiles_auth.sql` does.
14. WHEN the migrations run on an empty database and again on a database that already holds the `profiles` migration, THE Supabase CLI validation SHALL complete with exit code 0 and no error, and the second run of the full set SHALL leave the schema unchanged.

### Requirement 3: Platform Administrator review queue and decisions

**User Story:** As a Platform Administrator, I want to approve or reject pending applications and suspend or reinstate organizations, so that only vetted organizations operate.

#### Acceptance Criteria

1. WHEN a Platform_Administrator sends `GET /api/v1/platform/organizations` with an optional `status` query value of `pending`, `approved`, `rejected`, or `suspended`, THE Backend SHALL respond with 200 and a list of Organizations in that Organization_Status, or in every status when the query value is absent, ordered by `created_at` ascending with `id` ascending as the tie-breaker, with a page size of at most 50.
2. IF the `status` query value is not one of `pending`, `approved`, `rejected`, or `suspended`, THEN THE Backend SHALL respond with 422 and the Error_Envelope and SHALL return no list.
3. WHEN a Platform_Administrator sends `POST /api/v1/platform/organizations/{organization_id}/decision` with `decision` `approve` and an Organization in `pending`, THE Decision_Service SHALL set Organization_Status to `approved`, set `decided_by` to the caller's user ID, set `decided_at` to the current UTC time, and respond with 200 and the organization model.
4. WHEN a Platform_Administrator sends a decision `reject` for an Organization in `pending`, THE Decision_Service SHALL set Organization_Status to `rejected`, store `reason` in `status_reason`, set `decided_by` and `decided_at`, and respond with 200 and the organization model.
5. WHEN a Platform_Administrator sends a decision `suspend` for an Organization in `approved`, THE Decision_Service SHALL set Organization_Status to `suspended`, store `reason` in `status_reason`, set `decided_by` and `decided_at`, and respond with 200 and the organization model.
6. WHEN a Platform_Administrator sends a decision `reinstate` for an Organization in `suspended`, THE Decision_Service SHALL set Organization_Status to `approved`, clear `status_reason`, set `decided_by` and `decided_at`, and respond with 200 and the organization model.
7. THE Backend SHALL accept only `decision` and `reason` in the decision body with `extra="forbid"`, SHALL accept `decision` only as `approve`, `reject`, `suspend`, or `reinstate`, SHALL require `reason` of 1 to 500 characters after trimming for `reject` and `suspend`, and SHALL accept an optional `reason` of 0 to 500 characters for `approve` and `reinstate`.
8. IF the decision body contains an unknown field, an unknown `decision` value, a missing `reason` for `reject` or `suspend`, a `reason` that is empty after trimming for `reject` or `suspend`, or a `reason` longer than 500 characters, THEN THE Backend SHALL respond with 422 and the Error_Envelope and SHALL leave the Organization unchanged.
9. IF the requested decision is not a permitted transition from the current Organization_Status, THEN THE Backend SHALL respond with 409 and error code `invalid_transition`, SHALL leave the Organization unchanged, and SHALL write no Audit_Log row. The permitted transitions are `approve` and `reject` from `pending`, `suspend` from `approved`, and `reinstate` from `suspended`.
10. WHEN two Platform_Administrators send conflicting decisions for the same Organization concurrently, THE Decision_Service SHALL apply exactly one decision, using an update guarded by the expected current status, and SHALL respond 409 `invalid_transition` to the other.
11. WHEN the same decision is sent twice for one Organization, THE Backend SHALL apply it once, write one Audit_Log row, and respond 409 `invalid_transition` to the second request.
12. IF the `organization_id` in the path is not a valid UUID or matches no Organization, THEN THE Backend SHALL respond with 404 and the Error_Envelope to a Platform_Administrator and SHALL change no row.
13. WHEN a decision commits, THE Decision_Service SHALL write the status change and the matching Audit_Log row in one transaction, and IF the transaction fails, THEN THE Backend SHALL respond with 500 and the Error_Envelope and SHALL leave the Organization_Status, `status_reason`, `decided_by`, and `decided_at` unchanged.
14. THE Backend SHALL apply the Rate_Limiter read limit to the review queue route and the Rate_Limiter write limit to the decision route.

### Requirement 4: Platform Administrator authorization

**User Story:** As a platform operator, I want platform routes limited to Platform Administrators, so that no organization member can approve an organization.

#### Acceptance Criteria

1. THE Backend SHALL mount every `/api/v1/platform` route with the platform administrator dependency as its only access dependency besides `authenticated`.
2. WHEN a request reaches a `/api/v1/platform` route, THE platform administrator dependency SHALL read `profiles.is_platform_admin` for the verified user from the database inside the RLS session, on every request, with no caching between requests, and SHALL ignore every token claim for that decision.
3. IF a caller who is not a Platform_Administrator sends a request to a `/api/v1/platform` route, THEN THE Backend SHALL respond with 403 and error code `forbidden` in the Error_Envelope with the request ID, including when the caller is an Organization_Owner, and SHALL change no data.
4. IF a caller whose `profiles` row is missing or whose `is_platform_admin` is false or null sends a request to a `/api/v1/platform` route, THEN THE Backend SHALL treat the caller as not a Platform_Administrator and respond as in criterion 3.
5. IF a caller who is not a Platform_Administrator sends a decision for an Organization, THEN THE Backend SHALL respond with 403 and error code `forbidden` regardless of whether the `organization_id` exists, SHALL leave Organization_Status, `status_reason`, `decided_by`, and `decided_at` unchanged, and SHALL write no Audit_Log row.
6. WHEN a user's `profiles.is_platform_admin` changes in the database, THE Backend SHALL apply the new value to the next `/api/v1/platform` request from that user, without requiring a new Access_Token.
7. THE Backend SHALL expose no route that sets `profiles.is_platform_admin`, and THE Application_Role SHALL have no UPDATE privilege on the `is_platform_admin` column.
8. IF a request to a `/api/v1/platform` route carries no Access_Token, an expired Access_Token, or an Access_Token that fails verification, THEN THE Backend SHALL respond with 401 and the Error_Envelope before any database write and before the platform administrator dependency reads `profiles`.
9. THE Backend test suite SHALL include a test for each `/api/v1/platform` route that expects 401 for a missing token, 403 `forbidden` for an Organization_Owner who is not a Platform_Administrator, 403 `forbidden` for a user with a token claim that asserts administrator status, and success for a Platform_Administrator.

### Requirement 5: Approval creates an Active Workspace and the owner relationship

**User Story:** As an organization creator, I want to become the owner automatically and receive a working workspace when approved, so that I can start operating my organization.

#### Acceptance Criteria

1. WHEN THE Backend receives a valid Organization_Application from an authenticated user, THE Backend SHALL insert the `organizations` row, the owner Organization_Membership (`user_id` equal to the caller, `status` `active`, `is_owner` true), and the Audit_Log rows `organization.registered` and `organization.owner_assigned` in one database transaction.
2. IF any statement of the creation transaction fails, THEN THE Backend SHALL roll back all rows of that transaction, respond with 500 and the Error_Envelope, and leave no Organization without an owner Organization_Membership, no owner Organization_Membership without its Organization, and no Audit_Log row for the failed request.
3. THE Backend SHALL derive the owner from the verified identity and SHALL reject any owner or user ID in the request body with 422 and the Error_Envelope.
4. WHEN the creation transaction commits, THE Backend SHALL respond with 201 and the organization model with `status` `pending` and `is_owner` true for the caller.
5. WHEN a Platform_Administrator approves an Organization in `pending`, THE Organization SHALL become an Active_Workspace, THE Organization_Owner SHALL keep the same Organization_Membership row with `is_owner` true and `status` `active`, and THE Backend SHALL serve Active_Only_Operations for that Organization to its Active_Membership holders on the next request.
6. WHEN a Platform_Administrator approves an Organization, THE Backend SHALL insert no role template rows and no other child rows beyond the Audit_Log row of Requirement 12.2 (open item OI-2), and SHALL change no `organization_memberships` row.
7. IF an Organization has Organization_Status `pending` or `rejected`, THEN THE Backend SHALL keep the owner Organization_Membership at `status` `active` and `is_owner` true, so that the owner can read the Status_Readable_Routes and see the status.
8. FOR ALL Organizations at any committed point in time, THE database SHALL hold exactly one Organization_Membership with `is_owner` true and `status` `active` (invariant).

### Requirement 6: Tenant resolution and membership validation

**User Story:** As a platform operator, I want every private endpoint to validate organization membership against the database, so that a user cannot reach another organization's data by changing an identifier.

#### Acceptance Criteria

1. THE Tenant_Resolver SHALL take the Organization ID only from the URL path segment `/organizations/{organization_id}` and SHALL ignore an `organization_id` supplied in a header, a query string, or a request body.
2. WHEN a request reaches an organization-scoped route, THE Tenant_Resolver SHALL load the caller's Organization_Membership and the Organization from the database inside the RLS session, using the user ID from the verified identity, before any handler logic runs, and SHALL return an Organization_Context holding the Organization ID, Organization_Status, membership status, and owner flag.
3. IF the `organization_id` is not a valid UUID, matches no Organization, or the caller has no Active_Membership in that Organization, THEN THE Tenant_Resolver SHALL respond with 404 and an Error_Envelope whose status, error code, and message are identical for all three cases, and SHALL run no handler logic and write no row.
4. IF the caller's Organization_Membership in the Organization has status `pending`, `suspended`, or `removed`, THEN THE Tenant_Resolver SHALL respond with the same 404 and Error_Envelope body as for a non-member, regardless of Organization_Status.
5. THE Tenant_Resolver SHALL derive the caller's owner flag only from `organization_memberships.is_owner` in the database and SHALL NOT read an owner flag, role, or Organization_Status from the request or from the token.
6. WHEN the Tenant_Resolver handles a request, THE Tenant_Resolver SHALL read membership and Organization state from the database on that request and SHALL NOT reuse state cached from an earlier request, so that a membership or status change takes effect on the next request.
7. THE Backend SHALL pass `organization_id` to every repository method that reads or writes an organization-scoped row, and no repository method SHALL look up a tenant row by object ID alone.
8. WHEN a test enumerates the registered routes, THE Backend SHALL pass a check that every route outside the public set has exactly one access dependency from the set `public`, `authenticated`, `member`, `operational_member`, `owner`, and `platform_admin`, and SHALL fail the check, naming the route, for any route that has none or more than one.
9. IF a caller who holds an Active_Membership in Organization A sends a request whose path names an object of Organization B, THEN THE Backend SHALL respond with 404 and the same Error_Envelope body as for a nonexistent object, return no field of Organization B, and write no row.
10. IF a request path names one Organization and the request body contains an `organization_id` field, THEN THE Backend SHALL respond with 422 and the Error_Envelope because the schema forbids the field, and SHALL change no row.
11. THE Backend SHALL complete tenant resolution with no more than 2 database queries per request.
12. IF the database is unavailable while the Tenant_Resolver loads the membership, THEN THE Backend SHALL respond with 503 and the Error_Envelope, and SHALL NOT treat the caller as a member or as a non-member.

### Requirement 7: Organization detail, settings update, and `my organizations`

**User Story:** As an organization member, I want to see my organizations with their status and let the owner edit public details, so that I know where I belong and can keep the public page accurate.

#### Acceptance Criteria

1. WHEN an authenticated user sends `GET /api/v1/me/organizations`, THE Backend SHALL respond with 200 and a list of the Organizations in which the caller has an Active_Membership, ordered by `name` ascending with ties broken by `id` ascending, containing `id`, `slug`, `name`, `status`, and `is_owner` for each item, and the boolean `is_platform_admin` read from `profiles.is_platform_admin` in the database (open item OI-4).
2. THE Backend SHALL return in `GET /api/v1/me/organizations` only Organizations for which a membership row has `user_id` equal to the caller and status `active`, SHALL return an empty list and `is_platform_admin` for a caller with no Active_Membership, and SHALL return at most 100 items.
3. WHEN an Active_Membership holder sends `GET /api/v1/organizations/{organization_id}`, THE Backend SHALL respond with 200 and the organization model for every Organization_Status.
4. THE organization model SHALL include `status_reason` only when the caller is the Organization_Owner, and SHALL include `decided_by` and `created_by` only when the caller is a Platform_Administrator, with the key absent (not null) when excluded.
5. WHEN the Organization_Owner of an Active_Workspace sends `PATCH /api/v1/organizations/{organization_id}` with `name`, `description`, or both, THE Backend SHALL update only the supplied columns, set `updated_at` to the current UTC time, leave every other column unchanged, and respond with 200 and the organization model.
6. THE settings update schema SHALL accept only `name` and `description`, SHALL require at least one of them, and SHALL reject `slug`, `status`, `currency`, `category_id`, `organization_id`, and every other field, and an empty body, with 422 and the Error_Envelope, changing no row.
7. IF a caller who is an Active_Membership holder but not the Organization_Owner sends `PATCH /api/v1/organizations/{organization_id}`, THEN THE Backend SHALL respond with 403 and error code `forbidden` and SHALL change no row.
8. THE Backend SHALL apply the same `name` (3 to 100 characters after trimming) and `description` (0 to 1000 characters after trimming) validation as Requirement 1.3 to the settings update, and IF a value violates it, THEN THE Backend SHALL respond with 422 and the Error_Envelope identifying the failing field and SHALL change no row.
9. IF a caller sends `PATCH /api/v1/organizations/{organization_id}` for an Organization that is not an Active_Workspace, THEN THE Backend SHALL respond with 403 and error code `organization_not_operational` and SHALL change no row (Requirement 9).
10. IF the `organization_id` is not a valid UUID, matches no Organization, or the caller has no Active_Membership in it, THEN THE Backend SHALL respond with 404 and the same Error_Envelope body for `GET` and `PATCH` on `/api/v1/organizations/{organization_id}`.
11. WHEN a `PATCH /api/v1/organizations/{organization_id}` request succeeds, THE Backend SHALL write no Audit_Log row, and THE Backend SHALL apply the read limit to `GET /api/v1/me/organizations` and `GET /api/v1/organizations/{organization_id}` and the write limit to `PATCH /api/v1/organizations/{organization_id}`.

### Requirement 8: Ownership transfer

**User Story:** As an Organization Owner, I want to transfer ownership to another active member, so that the organization continues under a new owner.

#### Acceptance Criteria

1. WHEN the Organization_Owner of an Active_Workspace sends `POST /api/v1/organizations/{organization_id}/ownership-transfer` with `new_owner_user_id` that identifies another Active_Membership of the same Organization, THE Backend SHALL perform the Ownership_Transfer in one transaction that sets `is_owner` false on the current owner row, sets `is_owner` true on the new owner row, and writes the `organization.ownership_transferred` Audit_Log row, and SHALL respond with 200 and the organization model with `is_owner` false for the caller.
2. THE Ownership_Transfer function SHALL leave exactly one owner row at every committed state, using the deferred check of Requirement 2.7, and SHALL leave the status of both Organization_Membership rows `active`.
3. IF `new_owner_user_id` is not a valid UUID, THEN THE Backend SHALL respond with 422 and the Error_Envelope and SHALL change no row.
4. IF `new_owner_user_id` equals the caller's user ID, THEN THE Backend SHALL respond with 409 and error code `invalid_transfer_target` and SHALL change no row.
5. IF `new_owner_user_id` identifies no user, a user with no Active_Membership in the Organization (including a user whose membership has status `pending`, `suspended`, or `removed`), or a user whose only membership is in another Organization, THEN THE Backend SHALL respond with 404 and the same Error_Envelope body for all three cases, and SHALL change no row and write no Audit_Log row.
6. IF a caller who is an Active_Membership holder but not the Organization_Owner sends an ownership transfer, THEN THE Backend SHALL respond with 403 and error code `forbidden`, SHALL change no row, and SHALL write no Audit_Log row.
7. THE ownership transfer schema SHALL accept only `new_owner_user_id` and SHALL reject every other field, including `organization_id`, `is_owner`, and `user_id`, with 422 and the Error_Envelope.
8. WHEN two ownership transfers for one Organization arrive concurrently, THE Backend SHALL apply exactly one, write exactly one `organization.ownership_transferred` row, and respond to the other with 403 `forbidden` (former owner no longer holds `is_owner`) or 409 `invalid_transfer_target`, leaving exactly one owner row.
9. WHILE an Organization has Organization_Status other than `approved`, THE Operational_Guard SHALL respond to the ownership transfer route of an Active_Membership holder with 403 and error code `organization_not_operational` and SHALL change no row.
10. IF any statement of the Ownership_Transfer transaction, including the Audit_Append call, fails, THEN THE Backend SHALL roll back the whole transaction, respond with 500 and the Error_Envelope, and leave the previous owner row unchanged.
11. IF a caller who is not an Active_Membership holder of the Organization sends an ownership transfer, THEN THE Backend SHALL respond with 404 and SHALL change no row.
12. THE Backend SHALL apply the Rate_Limiter write limit to the ownership transfer route.
