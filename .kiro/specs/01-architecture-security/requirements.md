# Requirements Document

## Introduction

This specification defines the architecture and security baseline of Joro. It covers 15 topics (authentication, JWT verification, tenant resolution, backend authorization, Row Level Security, role and permission resolution, private file access, audit logging, financial adjustment, QR tickets, manual payment verification, environment separation, error handling, logging and monitoring, backup and recovery), a 21-table schema, and a catalogue of 55 negative authorization cases (NA-01 to NA-55).

This is a design and documentation spec. The requirements describe the behavior that the approved design commits the future implementation to, and the content that the six deliverable documents must contain. No application feature, migration, or code is produced by this spec. Implementation happens in later specs and must satisfy these requirements.

The deliverable documents are `docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`, `docs/RBAC_MATRIX.md`, `docs/API_PLAN.md`, `docs/THREAT_MODEL.md`, and `docs/STORAGE_SECURITY.md`. Items still awaiting approval are tracked as pending decisions (P-1 to P-9, D-01, D-03, D-06, D-07, S-1, S-2).

## Glossary

- **Joro_API**: The FastAPI backend. The single gateway for tenant data and the primary authorization layer.
- **Frontend**: The React, Vite, and TypeScript browser application.
- **Supabase_Auth**: The Supabase authentication service that issues JWTs.
- **Database**: The Supabase PostgreSQL database, including Row Level Security (RLS) policies, triggers, and constraints.
- **Storage_Service**: Supabase Storage holding private and public buckets.
- **Storage_Adapter**: The Joro_API component that is the only user of the Supabase service-role key.
- **JWT_Verifier**: The Joro_API component `auth.jwt` that validates bearer tokens and returns an Identity.
- **Context_Resolver**: The Joro_API component `auth.context` that resolves the organization, membership, and permissions for a request.
- **Authorization_Layer**: The Joro_API dependencies `public`, `authenticated`, `org_member`, `require_permission`, and `platform_admin`.
- **Audit_Service**: The `audit.append` function and the `audit_logs` table.
- **Ledger**: The `financial_transactions` table and the `expense_approvals` table.
- **Cashbook_Balance**: Income, plus increase adjustments, minus approved expenses, minus decrease adjustments, in integer minor units. Not a bank balance.
- **Ticket_Service**: The `tickets` component that creates, hashes, and rotates QR tokens, and the check-in function.
- **Payment_Service**: The Joro_API service that manages payment intents, attempts, and decisions.
- **Organization**: The tenant. Identified by `organization_id`.
- **Organization_Owner**: The person controlling the organization workspace. Exactly one active membership per approved organization.
- **Organization_Administrator**: The person managing daily operations.
- **Platform_Administrator**: The administrator of the SaaS platform. Identified by a database flag on `profiles`.
- **Active_Member**: A user with a membership in status `active` in an Organization.
- **Permission_Catalog**: The fixed set of permission codes stored in `permissions` and listed in `RBAC_MATRIX.md`.
- **Foreign_Object**: An object that belongs to an Organization other than the Organization in the request path, or an object that does not exist.
- **Error_Envelope**: The single JSON error body format defined in `ARCHITECTURE.md` section 15.
- **Development_Simulation**: Any simulated payment provider. Always labelled "development simulation".
- **Spec_Documents**: The six deliverable documents in `d:\fyp\docs` named in the Introduction.
- **Negative_Case_Catalogue**: The 55 cases NA-01 to NA-55 in `docs/THREAT_MODEL.md` section 5.

## Requirements

### Requirement 1: Frontend-to-backend authentication

**User Story:** As a member, I want to sign in once and call the API securely, so that my identity is established without exposing credentials.

#### Acceptance Criteria

1. THE Frontend SHALL obtain and refresh sessions through Supabase_Auth.
2. WHEN the Frontend calls the Joro_API, THE Frontend SHALL send the access token in an `Authorization: Bearer` header.
3. THE Joro_API SHALL accept authentication only through the bearer header and SHALL set no authentication cookies.
4. THE Joro_API SHALL allow cross-origin requests only from the exact origins configured for the environment.
5. WHEN the Joro_API returns 401 for a request, THE Frontend SHALL refresh the session once and retry once, then sign the user out if the retry fails.
6. THE Frontend bundle SHALL contain no Supabase service-role key.
7. THE Frontend SHALL read and write tenant data only through the Joro_API.

### Requirement 2: JWT verification

**User Story:** As a platform operator, I want every token verified strictly, so that forged or stale tokens never reach business logic.

#### Acceptance Criteria

1. WHEN a request carries a bearer token, THE JWT_Verifier SHALL verify the signature, `iss`, `aud` equal to `authenticated`, `exp`, `nbf`, and a UUID `sub`.
2. THE JWT_Verifier SHALL accept only algorithms on a configured allowlist.
3. IF the token is missing, malformed, expired, signed with a disallowed algorithm (including `none`), has a wrong issuer or audience, or is a service-role token, THEN THE Joro_API SHALL return 401 `unauthenticated`.
4. THE JWT_Verifier SHALL return an Identity containing `user_id`, `email`, and `email_verified` only.
5. THE Authorization_Layer SHALL derive every authorization decision from the database and the verified `sub`, and SHALL ignore `user_metadata` and `app_metadata`.
6. THE JWT_Verifier SHALL not write the token to any log.
7. WHILE a profile has status `disabled`, THE Joro_API SHALL return 403 `account_disabled` for every authenticated request of that user.
8. WHERE a JWKS endpoint is configured, THE JWT_Verifier SHALL verify signatures with the JWKS keys, and WHERE a shared secret is configured, THE JWT_Verifier SHALL verify signatures with that secret (pending decision P-3).

### Requirement 3: Tenant resolution

**User Story:** As an organization member, I want my requests scoped to one organization, so that my data never mixes with another organization's data.

#### Acceptance Criteria

1. THE Context_Resolver SHALL take the organization identifier from the URL path only.
2. THE Joro_API SHALL ignore `organization_id` supplied in a header or query parameter.
3. IF the path organization identifier is not a valid UUID, THEN THE Joro_API SHALL return 404 `not_found`.
4. IF the organization does not exist or the caller has no active membership in it, THEN THE Joro_API SHALL return 404 `not_found` with a body identical to the body for a nonexistent identifier.
5. IF a requested object is a Foreign_Object, THEN THE Joro_API SHALL return 404 `not_found`.
6. IF the caller is an Active_Member of an Organization whose status is not `approved`, THEN THE Joro_API SHALL return 403 `organization_not_operational` for operations other than owner status reads.
7. WHEN the Context_Resolver succeeds, THE Context_Resolver SHALL return an OrgContext with `user_id`, `organization_id`, `membership_id`, `is_owner`, and the resolved permission set.
8. WHEN a user who is not a member requests to join a pending Organization, THE Joro_API SHALL return 404 `not_found`.
9. THE Joro_API SHALL allow a user to hold memberships in many Organizations with roles scoped per Organization.

### Requirement 4: Backend authorization

**User Story:** As a security reviewer, I want authorization enforced in the backend for every route, so that hidden UI controls are never the only protection.

#### Acceptance Criteria

1. THE Joro_API SHALL attach exactly one access dependency to every registered route.
2. IF a route lacks an access dependency, THEN THE route-table test SHALL fail.
3. WHEN a caller lacks the permission a route requires, THE Joro_API SHALL return 403 `forbidden`.
4. THE Joro_API SHALL require the Platform_Administrator database flag for every `/platform` route.
5. IF a caller who is the Organization_Owner of an Organization calls a `/platform` route without the flag, THEN THE Joro_API SHALL return 403 `forbidden`.
6. THE Joro_API SHALL define every write schema with Pydantic `extra="forbid"`.
7. IF a write body contains `organization_id`, `user_id`, `role`, `status`, `price`, `price_minor`, `payment_status`, or `is_platform_admin`, THEN THE Joro_API SHALL return 422 `validation_error`.
8. THE repositories SHALL accept `organization_id` on every method and SHALL not expose a method that looks up a tenant object by object identifier alone.
9. THE Joro_API SHALL derive price, payment status, user identifier, and organization identifier from the verified JWT, the URL, and the Database.
10. THE Joro_API SHALL expose no update or delete route for `financial_transactions` or `audit_logs`.
11. THE Joro_API SHALL expose the endpoints, permissions, errors, and audit actions listed in `API_PLAN.md`.

### Requirement 5: Row Level Security

**User Story:** As a security reviewer, I want the Database to enforce tenant isolation independently, so that a backend defect does not expose another organization's data.

#### Acceptance Criteria

1. THE Database SHALL enable and force RLS on every tenant table.
2. THE Database SHALL grant no privileges on tenant tables to the `anon` and `authenticated` roles.
3. WHEN the Joro_API opens a transaction, THE Joro_API SHALL execute `SET LOCAL ROLE` and set the user claims for that transaction through `set_config`.
4. THE Database SHALL provide the helper functions `app.current_user_id()`, `app.is_active_member(org)`, `app.has_permission(org, code)`, and `app.is_platform_admin()`.
5. THE Database SHALL implement every child-to-parent relationship in a tenant table as a composite foreign key that includes `organization_id`.
6. IF a statement inserts a child row whose `organization_id` differs from the parent's `organization_id`, THEN THE Database SHALL reject the statement with a foreign key violation.
7. WHEN a query runs as a member, administrator, or owner of Organization A, THE Database SHALL return zero rows belonging to Organization B.
8. WHEN an anonymous or authenticated token calls PostgREST for a tenant table, THE Database SHALL deny the request.
9. THE Database SHALL reject UPDATE, DELETE, and TRUNCATE on `financial_transactions`, `expense_approvals`, and `audit_logs` for the application role.
10. THE migration validation SHALL fail IF a tenant table lacks enabled and forced RLS.

### Requirement 6: Role and permission resolution

**User Story:** As an Organization_Owner, I want to configure roles from a fixed catalog, so that I can delegate work without granting unintended power.

#### Acceptance Criteria

1. THE Database SHALL store the Permission_Catalog in `permissions` with a unique `code` per permission, seeded by migration.
2. THE Context_Resolver SHALL compute the permission set of an Active_Member as the union of the permissions of the member's active, non-archived roles, resolved on every request.
3. THE Context_Resolver SHALL grant all permissions to the Organization_Owner.
4. IF a permission code is absent from the resolved set, THEN THE Authorization_Layer SHALL deny the operation.
5. WHEN an Organization is approved, THE Joro_API SHALL create the role templates defined in `RBAC_MATRIX.md` section 3 for that Organization.
6. IF an assigner assigns a role whose permissions are not a subset of the assigner's permissions and the assigner is not the Organization_Owner, THEN THE Joro_API SHALL return 403 `forbidden`.
7. IF a role holder edits a role to add a permission the holder lacks, and the holder is not the Organization_Owner, THEN THE Joro_API SHALL return 403 `forbidden`.
8. IF a caller assigns a role to the caller's own membership, THEN THE Joro_API SHALL return 403 `forbidden`.
9. IF a caller who is not the Organization_Owner assigns the Owner role or removes the Organization_Owner, THEN THE Joro_API SHALL return 403 `forbidden`.
10. THE Database SHALL keep exactly one active membership with `is_owner = true` in each approved Organization at every commit.
11. WHILE a membership is suspended or removed, THE Context_Resolver SHALL resolve no permissions for that membership.
12. THE Joro_API SHALL record role assignment and revocation with history in `membership_roles` and in audit entries.

### Requirement 7: Private file access

**User Story:** As a member, I want confidential files kept private and shared only after authorization, so that documents and payment proofs stay confidential.

#### Acceptance Criteria

1. THE Storage_Service SHALL hold documents, payment proofs, and receipts in private buckets with no policy for `anon` or `authenticated`.
2. WHEN a user uploads a file, THE Joro_API SHALL upload it to the Storage_Service through the Storage_Adapter.
3. THE Joro_API SHALL accept only allowlisted MIME types and SHALL verify the magic bytes of the content.
4. IF the file content does not match an allowed type, THEN THE Joro_API SHALL return 415 `unsupported_media_type`.
5. IF the file exceeds the size cap for its bucket, THEN THE Joro_API SHALL return 413 `payload_too_large`.
6. WHEN the Joro_API stores a file, THE Joro_API SHALL use a random object key containing no user-supplied file name.
7. WHEN the access rule passes for a document, THE Joro_API SHALL issue a signed URL with an expiry of at most 300 seconds, regardless of a configured larger value.
8. IF the caller is not an Active_Member of the document's Organization, or lacks permission for the document's access level, THEN THE Joro_API SHALL return 404 `not_found`.
9. IF the caller is neither the submitter of a payment proof nor the holder of `payments.verify`, THEN THE Joro_API SHALL return 404 `not_found` for the proof URL.
10. THE Storage_Service SHALL deny use of a signed URL after expiry.
11. THE Storage_Adapter SHALL be the only component that holds the service-role key.
12. THE Joro_API SHALL write an audit entry for a signed URL issuance without recording the URL.
13. THE Spec_Documents SHALL record the upload size caps (10 MB documents, 5 MB proofs and receipts, 2 MB public images) as pending decision S-1.

### Requirement 8: Audit logging

**User Story:** As an Organization_Administrator, I want a tamper-resistant record of sensitive actions, so that disputes can be resolved from evidence.

#### Acceptance Criteria

1. WHEN a sensitive action listed in `SECURITY_BASELINE.md` section 4 commits, THE Audit_Service SHALL insert exactly one audit row in the same transaction.
2. IF the audit insert fails, THEN THE Joro_API SHALL roll back the action and return 500 `internal_error`.
3. THE Database SHALL reject UPDATE, DELETE, and TRUNCATE on `audit_logs`.
4. THE Audit_Service SHALL restrict audit metadata to an allowlist of fields.
5. THE Audit_Service SHALL exclude passwords, tokens, token hashes, signed URLs, and provider secrets from audit metadata.
6. THE `audit_logs` table SHALL carry a `seq` identity column that gives stable ordering.
7. THE Joro_API SHALL record membership, role, registration, check-in, and financial adjustment history through `audit_logs` (pending decision D-03).
8. THE Joro_API SHALL return audit entries only to callers holding `audit.view` in the Organization, or to the Platform_Administrator for platform entries.

### Requirement 9: Financial adjustment

**User Story:** As a treasurer, I want corrections recorded without altering history, so that the cashbook remains auditable.

#### Acceptance Criteria

1. THE Database SHALL store money as `bigint` minor units with a currency code.
2. THE Ledger SHALL reject UPDATE and DELETE of any row.
3. WHEN a correction is needed, THE Joro_API SHALL insert an `adjustment` row that references the original transaction and leave the original unchanged.
4. WHEN a caller creates an adjustment, THE Joro_API SHALL require `finance.adjust`, a positive amount, and a non-empty reason.
5. IF the target is an adjustment, a pending expense, or a rejected expense, THEN THE Joro_API SHALL return 409 `conflict`.
6. IF an adjustment would make the net reversal against the original exceed the original amount, THEN THE Joro_API SHALL return 409 `conflict`.
7. WHEN an expense is created, THE Joro_API SHALL treat the expense as pending until an approval row exists in `expense_approvals`.
8. IF the approver of an expense is the creator of that expense, THEN THE Joro_API SHALL return 403 `self_approval_not_allowed`, and THE Database SHALL reject the approval row through a trigger.
9. THE Joro_API SHALL compute the Cashbook_Balance by the formula in the Glossary and SHALL label the figure "cashbook balance".
10. WHERE income requires no approval (pending decision D-07), THE Joro_API SHALL count income in the Cashbook_Balance when recorded.
11. THE Joro_API SHALL perform adjustment creation with a row lock on the original transaction.

### Requirement 10: QR tickets and attendance

**User Story:** As an event organizer, I want tickets that cannot be forged or reused, so that attendance is trustworthy.

#### Acceptance Criteria

1. WHEN a ticket is issued, THE Ticket_Service SHALL generate a token with `secrets.token_urlsafe(32)`.
2. THE Database SHALL store only the SHA-256 hash of the token and never the raw token.
3. THE QR payload SHALL equal the raw token and SHALL contain no user identifier, registration identifier, name, or event identifier.
4. WHEN a user requests to show a ticket, THE Ticket_Service SHALL rotate the token and invalidate the previous token (pending decision S-2).
5. WHEN a scanner submits a token, THE Joro_API SHALL require `attendance.scan` in the Organization from the path.
6. IF no registration within the path Organization and event has the hash of the submitted token, THEN THE Joro_API SHALL return 404 `ticket_not_found`.
7. IF the token is not shaped like a ticket token, THEN THE Joro_API SHALL return 404 `ticket_not_found` without a database lookup.
8. IF the registration is not `confirmed` or the event is not open for check-in, THEN THE Joro_API SHALL return 409 `ticket_not_valid`.
9. THE Database SHALL enforce at most one `event_checkins` row per registration with `reversed_at IS NULL` through a partial unique index.
10. IF the token has already been checked in, THEN THE Joro_API SHALL return 409 `ticket_already_used` and create no new row.
11. WHEN N scans of one token run in parallel, THE Joro_API SHALL return exactly one 201 and create exactly one check-in row.
12. WHEN a check-in succeeds, THE Joro_API SHALL write one audit entry.
13. THE Joro_API SHALL apply a check-in window from 2 hours before the event start to 2 hours after the event end (pending decision P-6).
14. THE Joro_API SHALL apply rate limiting to the scan and signed URL issuance endpoints (pending decision P-4).

### Requirement 11: Manual payment verification

**User Story:** As a verifier, I want payment proofs reviewed once and consistently, so that registrations are confirmed correctly and income is never duplicated.

#### Acceptance Criteria

1. WHEN a user registers for a paid ticket type, THE Payment_Service SHALL snapshot the ticket type price into `price_minor_snapshot` from the Database.
2. WHEN a user registers for a ticket type, THE Joro_API SHALL ignore any price in the request body.
3. THE Database SHALL enforce the registration capacity per ticket type under a row lock, counting `pending_payment` and `confirmed` registrations.
4. WHEN 50 parallel registrations target a ticket type of capacity 10, THE Joro_API SHALL create exactly 10 active registrations.
5. IF the ticket type is at capacity, THEN THE Joro_API SHALL return 409 `event_full`.
6. IF the user already holds an active registration for the event, THEN THE Joro_API SHALL return 409 `already_registered`.
7. WHEN a decision is submitted, THE Payment_Service SHALL require `payments.verify` and an attempt inside the path Organization.
8. IF the verifier is the submitter of the attempt, THEN THE Joro_API SHALL return 403 `self_approval_not_allowed`.
9. WHEN a decision is submitted, THE Payment_Service SHALL apply the decision through a guarded update that matches only an attempt with no decision.
10. WHEN the same decision is submitted again, THE Payment_Service SHALL return 200 with the stored result and create no new row.
11. IF a different decision is submitted after a decision exists, THEN THE Joro_API SHALL return 409 `payment_already_decided`.
12. WHEN a payment is approved, THE Payment_Service SHALL mark the intent verified, confirm the registration, issue the ticket, and insert one income transaction with a unique `source_payment_intent_id`.
13. WHEN 10 parallel approvals of one attempt run, THE Payment_Service SHALL create one income row and one confirmed registration.
14. WHEN a payment is rejected, THE Payment_Service SHALL set the intent to rejected.
15. THE Payment_Service SHALL label any simulated provider "development simulation" and SHALL claim no Easypaisa integration.

### Requirement 12: Environment separation

**User Story:** As a platform operator, I want separate environments with validated configuration, so that development mistakes cannot reach production data.

#### Acceptance Criteria

1. THE Joro_API SHALL use one Supabase project per environment.
2. WHEN the Joro_API starts, THE Joro_API SHALL validate required settings and exit with an error if any setting is missing or invalid.
3. WHILE the environment is production, THE Joro_API SHALL disable interactive API documentation.
4. THE repository SHALL contain `.env.example` files with placeholders only.
5. THE Spec_Documents SHALL keep real secrets in host and GitHub secret stores.
6. IF the environment is production and the CORS origin list contains a wildcard or a localhost origin, THEN THE Joro_API SHALL refuse to start.
7. WHERE a staging environment is approved (pending decision P-9), THE Spec_Documents SHALL define staging settings separate from development and production.

### Requirement 13: Error handling

**User Story:** As a client developer, I want consistent error responses, so that the Frontend can handle each failure predictably without leaking information.

#### Acceptance Criteria

1. THE Joro_API SHALL return every error in the Error_Envelope.
2. THE Joro_API SHALL use the status codes 401, 403, 404, 409, 413, 415, 422, 429, 500, and 503 as defined in `ARCHITECTURE.md` section 15.
3. THE Joro_API SHALL map database integrity errors to Error_Envelope responses in one place.
4. IF an unhandled exception occurs, THEN THE Joro_API SHALL return 500 `internal_error` without a stack trace or SQL text.
5. IF the Database is unreachable, THEN THE Joro_API SHALL return 503.
6. IF a request is rate limited, THEN THE Joro_API SHALL return 429 with a retry hint.
7. THE Joro_API SHALL return an identical body for an invalid, expired, used, revoked, and wrong-recipient invitation link, with status 404.
8. THE Joro_API SHALL include the request identifier in every Error_Envelope.

### Requirement 14: Logging and monitoring

**User Story:** As an operator, I want structured logs without secrets, so that I can troubleshoot incidents safely.

#### Acceptance Criteria

1. THE Joro_API SHALL emit JSON logs through `structlog`.
2. WHEN a request arrives, THE Joro_API SHALL assign a request identifier and include the identifier in every log line of that request.
3. THE Joro_API SHALL redact JWTs, passwords, `Authorization` headers, token hashes, signed URLs, and provider secrets from logs.
4. WHEN a scan is rejected, THE Joro_API SHALL write a WARN log entry.
5. THE Joro_API SHALL expose a health endpoint that reports process liveness.
6. THE Joro_API SHALL expose a readiness endpoint that fails IF the Database is unreachable.
7. WHERE an error-tracking service is approved (pending decision P-5), THE Joro_API SHALL send events through the same redaction rules.

### Requirement 15: Backup and recovery

**User Story:** As an operator, I want a defined backup and restore routine, so that data survives failures.

#### Acceptance Criteria

1. THE Spec_Documents SHALL state the assumption of managed daily Database backups.
2. THE Spec_Documents SHALL define a separate export of Storage_Service objects.
3. THE Spec_Documents SHALL define a restore drill and the intervals at which the drill is rehearsed.
4. THE Spec_Documents SHALL list the data classes that must be restored together (Database rows and Storage objects).
5. THE Spec_Documents SHALL state the recovery limits of the demo environment.

### Requirement 16: Database schema of 21 tables

**User Story:** As a developer, I want a complete table specification, so that migrations can be written without design decisions left open.

#### Acceptance Criteria

1. THE `DATABASE_SCHEMA.md` document SHALL specify exactly these 21 tables: `profiles`, `organizations`, `organization_categories`, `organization_memberships`, `organization_invitations`, `permissions`, `organization_roles`, `role_permissions`, `membership_roles`, `events`, `event_ticket_types`, `event_registrations`, `event_checkins`, `financial_categories`, `financial_transactions`, `expense_approvals`, `payment_intents`, `payment_attempts`, `documents`, `announcements`, and `audit_logs`.
2. THE `DATABASE_SCHEMA.md` document SHALL specify for each table its purpose, primary key, organization ownership, foreign keys, constraints, indexes, deletion policy, RLS intent, and audit.
3. THE Database SHALL use `uuid` primary keys, UTC timestamps, and `bigint` minor-unit money.
4. THE `DATABASE_SCHEMA.md` document SHALL use the term "organization" and no university-specific term in table, column, and constraint names.
5. THE Database SHALL enforce one active registration per user and event.
6. THE Database SHALL store the invitation token only as a hash with an expiry and single use.
7. THE Database SHALL store the Platform_Administrator flag on `profiles` and SHALL prevent the flag from being written through any user-facing schema (pending decision D-01).
8. THE Database SHALL store the current ticket hash on `event_registrations` (pending decision D-02).
9. THE Database SHALL store a rejected join request as membership status `removed` (pending decision D-06).
10. THE `DATABASE_SCHEMA.md` document SHALL seed `permissions` and `organization_categories` by migration, and SHALL keep demo seed data in a separate command.
11. THE Database SHALL block changes to a ticket type price or capacity after registrations exist.
12. THE Database SHALL hard-delete no financial transaction, audit entry, or registration history.

### Requirement 17: Permission catalog and RBAC matrix

**User Story:** As an Organization_Owner, I want a documented permission catalog and role templates, so that role configuration is predictable.

#### Acceptance Criteria

1. THE `RBAC_MATRIX.md` document SHALL list every permission code in the Permission_Catalog with a description.
2. THE `RBAC_MATRIX.md` document SHALL define role templates and map each template to permission codes from the Permission_Catalog.
3. THE `RBAC_MATRIX.md` document SHALL define the escalation rules of Requirement 6.
4. THE `RBAC_MATRIX.md` document SHALL define the 403 versus 404 behavior for suspended members and non-members.
5. THE `API_PLAN.md` document SHALL reference only permission codes present in the Permission_Catalog.
6. THE Authorization_Layer SHALL deny every permission code not present in the Permission_Catalog.

### Requirement 18: Negative authorization catalogue

**User Story:** As a security reviewer, I want 55 documented negative cases, so that isolation and authorization failures are tested explicitly.

#### Acceptance Criteria

1. THE `THREAT_MODEL.md` document SHALL list the cases NA-01 to NA-55 with setup, request, and expected result.
2. THE Negative_Case_Catalogue SHALL include cross-organization reads and foreign child objects (NA-01 to NA-04, NA-11, NA-29, NA-34).
3. THE Negative_Case_Catalogue SHALL include forged identifiers and mass assignment (NA-05 to NA-09).
4. THE Negative_Case_Catalogue SHALL include permission and escalation cases (NA-10 to NA-18).
5. THE Negative_Case_Catalogue SHALL include ticket and check-in cases (NA-19 to NA-24).
6. THE Negative_Case_Catalogue SHALL include payment and registration cases (NA-25 to NA-31).
7. THE Negative_Case_Catalogue SHALL include file and storage cases (NA-32 to NA-40).
8. THE Negative_Case_Catalogue SHALL include ledger and audit tamper cases (NA-41 to NA-46).
9. THE Negative_Case_Catalogue SHALL include organization state, token, invitation, and join cases (NA-47 to NA-51).
10. THE Negative_Case_Catalogue SHALL include database-level cases: composite foreign key (NA-52), RLS as each role (NA-53), log leakage (NA-54), and bundle scan (NA-55).
11. WHEN the implementation specs run, THE test suite SHALL implement each case NA-01 to NA-55 as an automated test with the expected result stated in the catalogue.
12. THE `THREAT_MODEL.md` document SHALL list threats, controls, and residual risks, including browser token storage and XSS, signed URL lifetime, absence of malware scanning, manual verification diligence, and superuser bypass of RLS.

### Requirement 19: Specification scope and quality gates

**User Story:** As a project owner, I want this spec limited to design and documentation with clear gates, so that no feature is built before approval.

#### Acceptance Criteria

1. THE spec SHALL produce documentation and tasks only and SHALL create no application code, migration, or dependency.
2. THE Spec_Documents SHALL mark every unapproved choice as PENDING and list the choices in the design's pending decisions table.
3. THE Spec_Documents SHALL describe the quality gates: frontend lint, TypeScript check, tests, backend lint, tests, migration validation, tenant-isolation tests, secret scanning, and dependency vulnerability review.
4. THE Spec_Documents SHALL state the performance targets of 500 ms p95 for permission-checked requests (NFR-PERF-1) and 2 seconds for check-in (NFR-PERF-2).
5. THE Spec_Documents SHALL list any new dependency with its purpose and require approval before use.
6. THE Spec_Documents SHALL use the terminology of the Joro glossary: "organization", "cashbook balance", and "development simulation".
