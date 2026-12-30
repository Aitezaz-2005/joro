# API Plan

Status: design, partly delivered. Section 2.9 lists the routes delivered by `04-organization-tenancy`. Section 2.10 lists the routes delivered by `05-membership-rbac`. Terms follow `GLOSSARY.md` (paths use `memberships` and `registrations`, never "subscriptions").

Related: `ARCHITECTURE.md`, `RBAC_MATRIX.md`, `DATABASE_SCHEMA.md`, `THREAT_MODEL.md`.

## 1. Conventions

| Topic | Rule |
|---|---|
| Base path | `/api/v1`. Organization routes: `/api/v1/organizations/{organization_id}/...` (UUID). Public routes: `/api/v1/public/...` (slug). Platform routes: `/api/v1/platform/...`. |
| Auth | `Authorization: Bearer <Supabase access token>` on everything except `/public/...`, `/health/live`, `/health/ready` (mounted outside `/api/v1`). |
| Tenant | Only from the URL path. Never from body, query, or header. |
| Inputs | One Pydantic v2 model per operation, `extra="forbid"`. Decisions use enums. |
| Outputs | Separate response models. No internal columns (`ticket_token_hash`, `storage_path`, `proof_path`, `token_hash`). |
| IDs | UUIDs. UUIDs are not secrets. Authorization always applies. |
| Pagination | `limit` (default 25, max 100) and `cursor`. |
| Errors | Envelope in `ARCHITECTURE.md` section 15. |
| Idempotency | Decision and check-in routes are safe to replay: same input returns the stored result, conflicting input returns 409. |
| Audit | The Audit column holds the action code written as one `audit_logs` row in the same transaction (`ARCHITECTURE.md` section 8). A dash means a read with no audit row. A route with several decision values writes one code per value. |
| Access dependency | The Auth column maps to the FastAPI dependencies of `ARCHITECTURE.md` section 6 (table in section 2). Every route declares exactly one. |
| Common errors | Not repeated per row: 401 `unauthenticated` (final code, replaces the earlier generic 401 code) on every non-public route, 404 for a non-member or foreign object, 403 for a member lacking the permission, 422 on invalid input for any write, 429 where rate limited. The Key errors column lists only route-specific errors. |
| Tenant failures | Non-member or foreign object: 404. Member without permission: 403. |
| Priority | M = Must, S = Should, C = Could (`REQUIREMENTS.md`). |

## 2. Endpoints

Auth column: P = public, U = any authenticated user, M = active member, `perm` = permission code, PA = Platform Administrator, Owner = organization owner.

| Auth value | FastAPI dependency |
|---|---|
| P | `public()` |
| U | `authenticated()` |
| M | `org_member()` |
| `perm` | `require_permission("perm")` |
| PA | `platform_admin()`. Reads `profiles.is_platform_admin` from the database, never a JWT claim. |
| Owner | `org_member()` plus owner-role check |
| Registrant, submitter | `org_member()` plus an ownership predicate in the query (`WHERE user_id = ctx.user_id`). Where "or `perm`" is shown, `require_permission` is the alternative path. |

Every route under `/api/v1/platform/` uses `platform_admin()` and nothing weaker. A non-administrator receives 403 `forbidden`.

### 2.1 Platform and identity

| Method and path | Auth | Purpose | Key errors | Audit | Pri |
|---|---|---|---|---|---|
| GET `/health/live`, GET `/health/ready` | P | Liveness, database readiness | 503 | | M |
| GET `/me` | U | Current profile | 403 `account_disabled` | | M |
| PATCH `/me` | U | Update own `display_name` | 422 | `profile.updated` | M |
| POST `/me/deactivation-request` | U | Request account deactivation (empty body, idempotent, sets a flag only, `status` stays `active`). Returns the profile with `deactivation_requested` | 422 non-empty body | | M |
| GET `/me/organizations` | U | Own memberships with status and role names | | | M |
| GET `/me/registrations` | U | Own Event Registrations across organizations | | | M |
| POST `/organizations` | U | Register organization (status `pending`, caller becomes Organization Owner) | 409 slug taken, 422 | `organization.registered` | M |
| GET `/platform/organizations?status=` | PA | Review queue | 403 | | M |
| POST `/platform/organizations/{id}/decision` | PA | `approve`, `reject`, `suspend`, `reinstate` with reason. Approval seeds role templates | 403, 409 invalid transition | `organization.approved`, `organization.rejected`, `organization.suspended`, `organization.reinstated` | M |
| GET `/platform/audit-logs` | PA | Platform-level and cross-organization audit | 403 | | S |
| POST, PATCH `/platform/organization-categories` | PA | Manage lookup | 403, 409 duplicate | `category.created`, `category.updated` | S |
| PATCH `/platform/profiles/{id}/status` | PA | Disable or enable an account | 403, 404 unknown profile | `profile.disabled`, `profile.enabled` | S |

### 2.2 Public

Public routes are read-only, use `public()`, and write no audit row.

| Method and path | Auth | Purpose | Key errors | Audit | Pri |
|---|---|---|---|---|---|
| GET `/public/organization-categories` | P | Category list | | | S |
| GET `/public/organizations` | P | Approved organizations. Fixed field set | | | S |
| GET `/public/organizations/{slug}` | P | One approved organization | 404 if not approved | | S |
| GET `/public/organizations/{slug}/events` | P | Published events. Excludes drafts, cancelled optional | 404 | | S |
| GET `/public/organizations/{slug}/events/{event_id}` | P | One published event with ticket types (name, price, availability flag). No counts of registrants | 404 | | S |

### 2.3 Organization, memberships, roles

| Method and path | Auth | Purpose | Key errors | Audit | Pri |
|---|---|---|---|---|---|
| GET `/organizations/{org}` | M, or Owner while not approved | Organization detail | 404 | | M |
| PATCH `/organizations/{org}` | `org.settings.manage` | Edit name, description | 403, 422 | `organization.updated` | M |
| POST `/organizations/{org}/memberships` | U | Request to join (self only, body empty) | 404 not approved, 409 already member | `membership.requested` | M |
| GET `/organizations/{org}/memberships` | `members.view` | List members and requests | 403 | | M |
| POST `/organizations/{org}/memberships/{id}/decision` | `members.manage` | `approve`, `reject`, `suspend`, `reinstate`, `remove` | 403 owner protected, 409 invalid transition | `membership.approved`, `membership.rejected`, `membership.suspended`, `membership.reinstated`, `membership.removed` | M |
| POST `/organizations/{org}/memberships/me/leave` | M | Leave (not owner) | 409 owner | `membership.left` | M |
| PUT `/organizations/{org}/memberships/{id}/roles` | `roles.manage` | Replace the role set of a membership | 403 escalation, 404 foreign role | `membership.roles_changed` | M |
| POST `/organizations/{org}/ownership-transfer` | Owner | Transfer to an active member | 403 not owner, 409 | `organization.ownership_transferred` | S |
| GET `/permissions` | U | Catalog | | | M |
| GET `/organizations/{org}/roles` | M | List roles | | | M |
| POST `/organizations/{org}/roles` | `roles.manage` | Create role | 422 unknown permission | `role.created` | M |
| PATCH `/organizations/{org}/roles/{id}` | `roles.manage` | Rename, replace permission set | 403 subset rule, 403 owner role | `role.updated` | M |
| POST `/organizations/{org}/roles/{id}/archive` | `roles.manage` | Archive | 409 owner role | `role.archived` | M |
| POST `/organizations/{org}/invitations` | `team.invite` | Create invitation, returns a copyable link once | 422, 409 pending exists | `invitation.created` | S |
| GET `/organizations/{org}/invitations` | `team.invite` | List (no tokens) | 403 | | S |
| POST `/organizations/{org}/invitations/{id}/revoke` | `team.invite` | Revoke | 409 not pending | `invitation.revoked` | S |
| POST `/invitations/accept` | U | Body `{token}`. Resolves the invitation by hash. Email must match the verified JWT email | 404 for unknown, expired, revoked, used, or email mismatch (one body) | `invitation.accepted` | S |

### 2.4 Events and registrations

| Method and path | Auth | Purpose | Key errors | Audit | Pri |
|---|---|---|---|---|---|
| GET `/organizations/{org}/events` | M (drafts need `events.manage`) | List | | | M |
| POST `/organizations/{org}/events` | `events.manage` | Create draft | 403, 422 | `event.created` | M |
| GET `/organizations/{org}/events/{event}` | M | Detail (draft needs `events.manage`) | 404 foreign | | M |
| PATCH `/organizations/{org}/events/{event}` | `events.manage` | Edit draft or published fields that allow it | 403, 404 foreign, 409 locked field | `event.updated` | M |
| POST `/organizations/{org}/events/{event}/publish` | `events.publish` | Publish | 403, 409 no ticket type, wrong state | `event.published` | M |
| POST `/organizations/{org}/events/{event}/cancel` | `events.manage` | Cancel with reason | 403, 409 | `event.cancelled` | M |
| GET `/organizations/{org}/events/{event}/ticket-types` | M | List ticket types | 404 foreign | | M |
| POST `/organizations/{org}/events/{event}/ticket-types` | `events.manage` | Price and capacity | 403, 409 after registrations exist | `ticket_type.created` | M |
| POST `/organizations/{org}/events/{event}/registrations` | M | Register. Body `{ticket_type_id}` only | 409 `event_full`, `already_registered`, 409 not published | `registration.created` | M |
| GET `/organizations/{org}/events/{event}/registrations` | `registrations.view` | List | 403 | | M |
| POST `/organizations/{org}/registrations/{id}/cancel` | Registrant, or `events.manage` | Cancel | 404, 409 invalid transition | `registration.cancelled` | M |
| POST `/organizations/{org}/registrations/{id}/ticket` | Registrant | Issue or rotate ticket, returns the token once | 404, 409 not confirmed | `ticket.issued` | M |

### 2.5 Payments

| Method and path | Auth | Purpose | Key errors | Audit | Pri |
|---|---|---|---|---|---|
| GET `/organizations/{org}/registrations/{id}/payment-intent` | Registrant, or `payments.verify` | Status and amount snapshot | 404 | | S |
| POST `/organizations/{org}/payment-intents/{id}/attempts` | Registrant | Multipart: proof file and optional reference | 404, 413, 415, 409 open attempt exists | `payment.attempt_submitted` | S |
| GET `/organizations/{org}/payment-attempts?status=open` | `payments.verify` | Review queue | 403 | | S |
| POST `/organizations/{org}/payment-attempts/{id}/proof-url` | Submitter, or `payments.verify` | Signed URL for the proof | 404 | `payment.proof_url_issued` | S |
| POST `/organizations/{org}/payment-attempts/{id}/decision` | `payments.verify` | Body `{decision, reason?}`. Atomic: intent, registration, ticket, income | 403 `self_approval_not_allowed`, 409 `payment_already_decided` | `payment.verified`, `payment.rejected` | S |
| POST `/organizations/{org}/payment-intents/{id}/simulate` | `payments.verify` | Development simulation only. Absent unless `ENABLE_DEVELOPMENT_SIMULATION` and not production | 404 when disabled | `payment.simulated` | C |

### 2.6 Attendance

| Method and path | Auth | Purpose | Key errors | Audit | Pri |
|---|---|---|---|---|---|
| POST `/organizations/{org}/events/{event}/check-ins` | `attendance.scan` | Body `{token}` | 404 `ticket_not_found`, 409 `ticket_already_used`, 429 | `checkin.recorded` (success only) | M |
| POST `/organizations/{org}/check-ins/{id}/reversal` | `attendance.reverse` | Body `{reason}` | 403, 409 already reversed | `checkin.reversed` | S |
| GET `/organizations/{org}/events/{event}/attendance` | `attendance.view` | List and counts | 403 | | M |

### 2.7 Finance

| Method and path | Auth | Purpose | Key errors | Audit | Pri |
|---|---|---|---|---|---|
| GET `/organizations/{org}/finance/categories` | `finance.view` | List categories | 403 | | M |
| POST `/organizations/{org}/finance/categories` | `finance.record` | Create category | 403, 409 duplicate | `finance_category.created` | M |
| GET `/organizations/{org}/finance/transactions` | `finance.view` | List with approval state | 403 | | M |
| POST `/organizations/{org}/finance/transactions` | `finance.record` | Multipart or JSON: `kind` (income or expense), `category_id`, `amount_minor`, `occurred_on`, `description`, optional receipt file. Currency taken from the organization | 403, 422, 413, 415 | `finance.transaction_recorded` | M |
| POST `/organizations/{org}/finance/transactions/{id}/approval` | `finance.approve_expense` | `{decision, reason?}` for an expense | 403 own expense, 409 already decided, 409 not an expense | `finance.expense_approved`, `finance.expense_rejected` | M |
| POST `/organizations/{org}/finance/transactions/{id}/adjustments` | `finance.adjust` | `{effect, amount_minor, reason}` | 403, 409 target not adjustable, 409 exceeds original | `finance.adjustment_recorded` | M |
| POST `/organizations/{org}/finance/transactions/{id}/receipt-url` | `finance.view` | Signed URL | 404 | `finance.receipt_url_issued` | M |
| GET `/organizations/{org}/finance/summary` | `finance.view` | Cashbook balance and totals by category | 403 | | M |

No PUT, PATCH, or DELETE route exists for `financial_transactions`. Corrections use the `adjustments` route, which appends a new row.

### 2.8 Documents, announcements, audit

| Method and path | Auth | Purpose | Key errors | Audit | Pri |
|---|---|---|---|---|---|
| GET `/organizations/{org}/documents` | M (filtered by access level) | List metadata | | | M |
| POST `/organizations/{org}/documents` | `documents.upload` | Multipart upload | 403, 413, 415 | `document.uploaded` | M |
| POST `/organizations/{org}/documents/{id}/access-url` | M, subject to access level | Signed URL `{url, expires_at}` | 404 no access | `document.access_url_issued` | M |
| PATCH `/organizations/{org}/documents/{id}` | `documents.manage` | Title, access level | 403, 404 | `document.updated` | S |
| POST `/organizations/{org}/documents/{id}/archive` | `documents.manage` | Logical delete | 403, 404, 409 already archived | `document.archived` | M |
| GET `/organizations/{org}/announcements` | M | List | | | C |
| POST `/organizations/{org}/announcements` | `announcements.manage` | Create | 403 | `announcement.created` | C |
| POST `/organizations/{org}/announcements/{id}/archive` | `announcements.manage` | Archive | 403, 404, 409 already archived | `announcement.archived` | C |
| GET `/organizations/{org}/audit-logs` | `audit.view` | Filter by action, date, actor | 403 | | M |

No PUT, PATCH, or DELETE route exists for `audit_logs`. The only audit route is the read-only GET above and the platform GET in section 2.1.

### 2.9 Delivered by `04-organization-tenancy`

All routes sit under `/api/v1`. List routes return a JSON array. Access by status: `ORGANIZATION_STATUS_ACCESS.md`.

| Method and path | Access kind | Rate limit name | Body | Result |
|---|---|---|---|---|
| POST `/organizations` | `authenticated` | `orgs.create` (write) | `OrganizationCreate` | 201 `OrganizationModel`. Status `pending`, caller becomes owner. Audit `organization.registered`, `organization.owner_assigned` |
| GET `/organization-categories` | `authenticated` | `orgs.categories` (read) | none | Active categories: `id`, `code`, `label`. This is an authenticated read route, added for the application form (D-1). The earlier public route `/public/organization-categories` stays planned |
| GET `/me/organizations` | `authenticated` | `orgs.mine` (read) | none | Caller's active memberships with status, plus `is_platform_admin` |
| GET `/organizations/{organization_id}` | `member` (status readable) | `orgs.get` (read) | none | `OrganizationOwnerModel` for the owner (adds `status_reason`), otherwise `OrganizationModel` |
| PATCH `/organizations/{organization_id}` | `owner` (active only) | `orgs.update` (write) | `OrganizationUpdate` (`name`, `description`, at least one) | `OrganizationOwnerModel`. No audit row yet (gap in `DATABASE_SCHEMA.md` 4.2) |
| POST `/organizations/{organization_id}/ownership-transfer` | `owner` (active only) | `orgs.transfer` (write) | `OwnershipTransfer` (target user) | `OrganizationOwnerModel`. Audit `organization.ownership_transferred` |
| GET `/platform/organizations?status=&limit=&offset=` | `platform_admin` | `platform.orgs.list` (read) | none | `OrganizationAdminModel[]`, `limit` 1 to 100 |
| POST `/platform/organizations/{organization_id}/decision` | `platform_admin` | `platform.orgs.decide` (write) | `DecisionRequest` (`decision`, `reason`) | `OrganizationAdminModel`. Audit `organization.approved`, `.rejected`, `.suspended`, `.reinstated` |
| GET `/public/organizations?limit=&offset=` | `public` | none (D-2) | none | `PublicOrganization[]`, `limit` 1 to 50 |
| GET `/public/organizations/{slug}` | `public` | none (D-2) | none | `PublicOrganization`, 404 unless approved |

Not delivered here: `/organizations/{org}/memberships`, roles, invitations, and the platform category routes. Spec `05-membership-rbac` delivers the membership, role, and invitation routes (section 2.10). The platform category routes are still not delivered. The `PATCH /organizations/{org}` row in section 2.3 (permission `org.settings.manage`) stays the owner-only route above, because `org.settings.manage` is "not enforced yet".

All bodies use `extra="forbid"`. A foreign or unknown organization ID, an invalid UUID, and a non-active membership all return the same 404 `not_found`.

New error codes:

| Status | Code | When |
|---|---|---|
| 403 | `organization_not_operational` | Active member or owner calls an active-only or owner route while the organization is `pending`, `rejected`, or `suspended`. The guard runs before the owner check. |
| 403 | `forbidden` | Caller is not a Platform Administrator on `/platform`, or a non-owner member on an owner route of an approved organization. |
| 404 | `not_found` | Unknown, foreign, or inaccessible organization, or unapproved public slug. |
| 409 | `slug_taken` | Slug already used (case-insensitive). |
| 409 | `pending_limit_reached` | Creator already has three pending applications. |
| 409 | `invalid_transition` | Decision not allowed from the current status. |
| 409 | `invalid_transfer_target` | Transfer target is the caller. |
| 422 | `validation_error` | Invalid field, unknown field, or missing `reason` for `reject` or `suspend`. |

An unknown or non-active transfer target returns 404 `not_found` (D-9).

### 2.10 Delivered by `05-membership-rbac`

All routes sit under `/api/v1`. Where a row here differs from section 2.3, this section is the delivered contract: applying uses `POST /membership-applications` with a slug (the public view hides organization IDs), role removal is `DELETE` (not archive), and the invitation and ownership rows follow the table below. Access kinds are those of the route table test. `permission` is the new kind: `rate_limit`, `authenticated`, `member`, `operational_member`, then `require_permission(code)`, which reads permissions from the database on every request. Only four codes are enforced now: `members.view`, `members.manage`, `team.invite`, `roles.manage`. The other 17 are stored and shown as "not enforced yet".

Allowed organization status: "approved" means the route returns 403 `organization_not_operational` for a member of a `pending`, `rejected`, or `suspended` organization. A non-member or foreign organization returns 404 first. List routes of Page type return `{items, total, limit, offset}` with `limit` 1 to 50 (default 50) and `offset` 0 to 100000.

| Method and path | Access kind | Permission | Org status allowed | Rate limit name | Body | Result |
|---|---|---|---|---|---|---|
| POST `/membership-applications` | `authenticated` | none | approved (target organization, by slug) | `orgs.apply` (write) | `ApplicationCreate` (`slug`) | 201 `ApplicationModel`. Audit `membership.requested`. Errors 404 unknown or unapproved slug, 409 `already_member`, `application_pending`, `membership_suspended`, `membership_removed` |
| GET `/me/membership-applications` | `authenticated` | none | any | `orgs.applications` (read) | none | Caller's own `pending` and `rejected` applications |
| GET `/permissions` | `authenticated` | none | not applicable | `orgs.permissions` (read) | none | The 21-code catalog with `area` and `is_enforced` |
| GET `/organizations/{org}/me/permissions` | `member` | none | any (status readable) | `orgs.access` (read) | none | `AccessModel`: `membership_id`, `is_owner`, `permissions[]`. Used by the frontend for navigation gating only |
| GET `/organizations/{org}/directory?limit=&offset=` | `operational_member` | none | approved | `orgs.directory` (read) | none | Page of `DirectoryEntry` (display name only, no email, ID, or status) |
| GET `/organizations/{org}/memberships?status=&core_team=&limit=&offset=` | `permission` | `members.view` | approved | `orgs.members` (read) | none | Page of `MembershipModel` (includes email and role list) |
| POST `/organizations/{org}/memberships/{membership_id}/decision` | `permission` | `members.manage` | approved | `orgs.decide_member` (write) | `MembershipDecision` (`decision`: approve, reject, suspend, reinstate, remove) | `MembershipModel`. Audit `membership.approved`, `.rejected`, `.suspended`, `.reinstated`, `.removed`. Errors 403 `self_change_not_allowed`, `escalation_not_allowed`, 404 foreign ID, 409 `owner_protected`, `invalid_transition` |
| POST `/organizations/{org}/memberships/me/leave` | `operational_member` | none | approved | `orgs.leave` (write) | none | 200 `{membership_id, status: "left"}`. Audit `membership.left`. Roles are cleared. Error 409 `owner_protected` |
| PUT `/organizations/{org}/memberships/{membership_id}/roles` | `permission` | `roles.manage` | approved | `orgs.member_roles` (write) | `MembershipRolesReplace` (`role_ids`) | `MembershipModel`. Audit `membership.role_assigned` and `membership.role_revoked`, one row per role added or removed. Errors 403 `self_change_not_allowed`, `escalation_not_allowed`, `role_locked`, 404 foreign member or role, 409 `owner_cannot_hold_roles`, `membership_not_active` |
| GET `/organizations/{org}/roles` | `operational_member` | none | approved | `orgs.roles` (read) | none | `RoleModel[]` with permission codes and member counts |
| POST `/organizations/{org}/roles` | `permission` | `roles.manage` | approved | `orgs.role_create` (write) | `RoleCreate` (`name`, `description?`, `permission_codes`) | 201 `RoleModel`. Audit `role.created`. Errors 403 `escalation_not_allowed`, 409 `role_name_taken`, `role_limit_reached`, 422 unknown code |
| PATCH `/organizations/{org}/roles/{role_id}` | `permission` | `roles.manage` | approved | `orgs.role_update` (write) | `RoleUpdate` (`name?`, `description?`, `permission_codes?`) | `RoleModel`. Audit `role.updated`. Errors 403 `role_locked`, `escalation_not_allowed`, 404, 409 `role_name_taken` |
| DELETE `/organizations/{org}/roles/{role_id}` | `permission` | `roles.manage` | approved | `orgs.role_delete` (write) | none | 204. Audit `role.deleted`. Errors 403 `role_locked`, 404, 409 `role_in_use` |
| POST `/organizations/{org}/invitations` | `permission` | `team.invite` | approved | `orgs.invite_create` (write) | `InvitationCreate` (`email`, up to 5 `role_ids`) | 201 `InvitationCreatedModel` with the one-time `token`, `accept_path`, and `delivery: "development_simulation"`. No email is sent. Audit `invitation.created`. Errors 403 `escalation_not_allowed`, 409 `invitation_exists`, `invitation_limit_reached`, `already_member` |
| GET `/organizations/{org}/invitations?status=&limit=&offset=` | `permission` | `team.invite` | approved | `orgs.invite_list` (read) | none | Page of `InvitationModel` (`status` pending, accepted, revoked, or expired). Never returns a token or hash |
| POST `/organizations/{org}/invitations/{invitation_id}/revoke` | `permission` | `team.invite` | approved | `orgs.invite_revoke` (write) | none | `InvitationModel`. Audit `invitation.revoked`. Error 404, 409 `invalid_transition` |
| POST `/invitations/accept` | `authenticated` | none | approved | `orgs.invite_accept` (write) | `InvitationAccept` (`token`, 43-character URL-safe) | 200 `{organization_id}`. Audit `invitation.accepted`. One 404 `not_found` body for an unknown, expired, revoked, used, wrong-account, or inviter-no-longer-allowed token. 403 `email_not_verified`. 409 `already_member`, `membership_suspended` |

Notes:

- Every body uses `extra="forbid"`. The organization ID comes from the path only. Role, permission, and status values are never read from the token.
- A foreign or nonexistent membership, role, or invitation ID returns the same 404 `not_found` as an unknown organization.
- Invitation tokens are opaque (`secrets.token_urlsafe(32)`), stored as SHA-256 hashes, shown once at creation, and never logged or audited. The link is labelled "development simulation".
- Leave and role replacement are the only routes that change a membership's roles other than `decision` with `reject` or `remove`, which also clear roles.
- `PATCH /organizations/{org}` stays owner-only.
- New error codes in this section: `escalation_not_allowed`, `self_change_not_allowed`, `role_locked`, `owner_protected`, `role_in_use`, `role_name_taken`, `role_limit_reached`, `invitation_exists`, `invitation_limit_reached`, `already_member`, `application_pending`, `membership_suspended`, `membership_removed`, `membership_not_active`, `owner_cannot_hold_roles`, `email_not_verified`.

### 2.11 Delivered by `06-events-registration-attendance`

All routes sit under `/api/v1`. Where a row here differs from sections 2.2, 2.4, and 2.6, this section is the delivered contract. Source: `app/api/events.py`, `registrations.py`, `attendance.py`, `public.py`, `me.py`. Every route runs the rate limit first, then one access kind (`operational_member` or `permission`), then body parsing, so a non-member gets 404 and a member without the permission gets 403 before any body is read. `organization_id` comes from the URL only.

| Method and path | Access | Success | Notes |
|---|---|---|---|
| GET `/organizations/{org}/events` | `operational_member` | 200 page | Query `status`, `limit`, `cursor`. Drafts are hidden from callers without `events.manage` |
| POST `/organizations/{org}/events` | `events.manage` | 201 | Creates a draft. `event.created` |
| GET `/organizations/{org}/events/{event}` | `operational_member` | 200 | Draft is 404 without `events.manage` |
| PATCH `/organizations/{org}/events/{event}` | `events.manage` | 200 | `event_locked`, `event_field_locked` (409). `event.updated` |
| POST `.../events/{event}/publish` | `events.publish` | 200 | `event_incomplete`, `no_ticket_type` (409). `event.published` |
| POST `.../events/{event}/cancel` | `events.manage` | 200 | Body `{reason}`. `event.cancelled` |
| POST `.../events/{event}/complete` | `events.manage` | 200 | `event_not_ended` (409). `event.completed` |
| POST `.../events/{event}/archive` | `events.manage` | 200 | `event.archived` |
| POST `.../events/{event}/ticket-types` | `events.manage` | 201 | `ticket_type.created` |
| PATCH `.../events/{event}/ticket-types/{ticket_type}` | `events.manage` | 200 | `ticket_type_locked`, `ticket_type_name_taken` (409). `ticket_type.updated` |
| POST `.../events/{event}/registrations` | `operational_member` | 201 | Body `{ticket_type_id}`. Free: confirmed, one-time `ticket_token`. Paid: `pending_payment`, no token. `registration.created` |
| GET `.../events/{event}/registrations` | `operational_member`, function checks `registrations.view` | 200 page | Query `status`, `limit`, `cursor`. Default limit 50 |
| POST `/organizations/{org}/registrations/{id}/cancel` | `operational_member`, registrant or `events.manage` | 200 or 204 | See below. `registration.cancelled` |
| POST `/organizations/{org}/registrations/{id}/ticket` | `operational_member`, registrant | 200 | Issues or rotates, token returned once. `ticket.issued` |
| POST `.../events/{event}/check-ins` | `attendance.scan` | 201 | Body `{token}`, rate-limit class `scan`. `checkin.recorded` |
| POST `.../events/{event}/check-ins/manual` | `attendance.scan` | 201 | Body by registration ID or pasted token. `checkin.recorded` |
| GET `.../events/{event}/attendance` | `operational_member`, function checks `attendance.view` | 200 | Summary and participants. Query `limit` |
| POST `/organizations/{org}/check-ins/{id}/reversal` | `attendance.reverse` | 204 | Body `{reason}`. `checkin.reversed` |
| GET `/me/registrations` | `authenticated` | 200 page | Own registrations. Hides organizations that are not `approved` |
| GET `/public/organizations/{slug}/events` | public | 200 page | Published events only |
| GET `/public/organizations/{slug}/events/{event_id}` | public | 200 | Fixed field set, no `online_url`, counts, or organization IDs |

Behaviors that differ from the earlier tables:

- Reversal returns 204 with no body, not 200.
- Registration cancel returns 200 with a `RegistrationModel`. It returns 204 with no body when the caller cannot read the row back after the commit (a manager with `events.manage` but without `registrations.view` cancelling another user's registration). The cancel is committed in both cases.
- Event create, update, and cancel bodies accept up to 64 KiB (`EVENT_BODY_MAX_BYTES`). Other routes keep the default 4 KiB cap and answer 413 above it.
- The public events list returns 404 `not_found` when the organization is not `approved`, not an empty page. Draft, members-only, and cancelled events never appear.
- A failed audit write rolls the change back and returns 503 `service_unavailable`.
- Paging uses an opaque `cursor` (max 512 characters) and `limit` from 1 to 50. Default is 20 for events, public events, and my registrations, and 50 for the participant list. A bad cursor returns 422 `invalid_cursor`, a limit outside 1 to 50 returns 422.
- The scan route uses the `scan` rate-limit class (`RATE_LIMIT_SCAN_PER_MINUTE`, default 120 per minute per caller). Other check-in writes use the `write` class. Over the limit returns 429 with `Retry-After`.
- The scan token is checked for format before any database call. Any unusable token (malformed, unknown, rotated, cancelled registration, other event or organization) returns the same 404 `ticket_not_found` body.
- New error codes: `event_locked`, `event_field_locked`, `cost_designation_conflict`, `event_incomplete`, `no_ticket_type`, `invalid_event_transition`, `event_not_ended`, `ticket_price_invalid`, `ticket_type_locked`, `ticket_type_name_taken`, `event_cancelled`, `event_not_open`, `registration_closed`, `ticket_type_unavailable`, `already_registered`, `event_full`, `invalid_registration_transition`, `registration_checked_in`, `registration_not_confirmed`, `ticket_not_found`, `ticket_already_used`, `event_not_open_for_check_in`, `checkin_already_reversed`, `invalid_cursor`.

### 2.12 Delivered by `09-core-flow-live`

Source: `app/api/public.py`, `app/api/dashboard.py`, `app/api/registrations.py`, `app/events/guest.py`, `app/events/export.py`, migration `20250101000500_guest_registration_dashboard.sql`. Public routes run as `app_authenticated` with empty claims and call `app.*` SECURITY DEFINER functions only.

| Method and path | Access | Rate limit | Body | Result |
|---|---|---|---|---|
| GET `/public/events?q=&category=&limit=&cursor=` | public | none | none | 200 page of `PublicSearchEventModel`: id, title, description, format, location (physical and hybrid only), times, cost designation, registration and timing states, organization slug, name, category code and label, ticket type availability. Published `public` events of `approved` organizations only. `limit` 1 to 50 (default 20). `q` up to 100 characters. `category` is a category code |
| POST `/public/organizations/{slug}/events/{event_id}/registrations` | public | `public.register`: 20 per minute per client IP, 5 per minute per normalized email | `GuestRegistrationCreate` (`name` 1 to 120, `email` up to 254) | 201 `{registration_id, status: "confirmed", ticket_token}`. The token is shown once and only its SHA-256 hash is stored. Audit `registration.created` and `ticket.issued` (actor `system`, no email). Errors: 404 `not_found` (unknown slug, unapproved organization, unknown, draft, cancelled, completed, archived, or members-only event), 409 `registration_closed`, `ticket_type_unavailable`, `event_full`, `already_registered`, 422 `payment_arranged_with_organizer` (paid event, nothing created), 422 validation, 429 `rate_limited` |
| POST `/public/registrations/{registration_id}/cancel` | public | `public.cancel`: 20 per minute per client IP | `GuestCancel` (`token`) | 204. The place is freed and the ticket hash is cleared. Audit `registration.cancelled` (actor `system`). A wrong token, unknown ID, member registration, or already cancelled registration share one 404 `not_found`. 409 `registration_checked_in` |
| POST `/public/tickets/lookup` | public | `public.ticket`: 60 per minute per client IP | `TicketLookup` (`token`) | 200 `PublicTicketModel`: registration ID, token, status, event title, times, format, location, organization name, holder name. No email. Any unusable token is one 404 `not_found`. The token is never in a URL |
| GET `/organizations/{org}/dashboard` | `operational_member` | `orgs.dashboard` (read) | none | 200 `{upcoming_events, registrations_this_week, check_in_rate, checked_in_count, confirmed_count}` from one database call |
| GET `/organizations/{org}/events/{event}/registrations?q=` | unchanged | unchanged | none | `q` (up to 100 characters) adds a case-insensitive name search. Wildcards are literal |
| GET `/organizations/{org}/events/{event}/registrations/export` | `operational_member`, function checks `registrations.view` | `registrations.export` (write) | none | 200 `text/csv` attachment, `Cache-Control: no-store`. Columns Name, Email, Ticket type, Status, Registered at, Checked in at. Cells that start with `=`, `+`, `-`, `@`, tab, or carriage return get a leading `'`. Audit `registrations.exported` with the row count only. 422 `export_too_large` above 10,000 rows |

New error codes: `payment_arranged_with_organizer`, `export_too_large`.

## 3. Cross-cutting API tests

| Test | Expectation |
|---|---|
| Route table walk | Every route declares an authorization dependency (NFR-SEC-2) |
| Platform route walk | Every route under `/api/v1/platform/` uses `platform_admin()`. An organization owner and a normal user get 403. |
| No mutation of ledgers | No route with method PUT, PATCH, or DELETE targets `financial_transactions` or `audit_logs` |
| Unknown field in any body | 422 for every write endpoint (NFR-SEC-4) |
| Foreign organization on every `{org}` route | 404 |
| Foreign child object on every `{id}` route | 404 |
| Expired, forged, wrong-audience, `alg=none` token | 401 |
| Error body | Contains `request_id`, no stack, no SQL |
| Rate limits (when mechanism approved) | 429 on scan and URL issuance after the limit |

## 4. Out of the API on purpose

Setting `is_platform_admin`, editing or deleting financial transactions or audit logs, setting a price or payment status from the client, listing storage objects, returning storage paths, reading another user's ticket token.
