# RBAC Matrix

Status: implemented by spec `05-membership-rbac` (migration `20250101000300_membership_rbac.sql`, `backend/app/rbac`, `backend/app/api/{memberships,roles,invitations}.py`). Spec `06-events-registration-attendance` (migration `20250101000400_events_registration_attendance.sql`, `backend/app/api/{events,registrations,attendance}.py`) enforces six more codes, listed in section 7.1. The permission catalog is fixed at 21 codes. Terms follow `GLOSSARY.md`.

Related: `ARCHITECTURE.md` sections 5 to 7, `API_PLAN.md`, `DATABASE_SCHEMA.md`, `ORGANIZATION_STATUS_ACCESS.md`, `SECURITY_BASELINE.md`.

Sources that must agree: the `permissions` table, `backend/app/rbac/catalog.py` (`PERMISSION_CODES`, `ENFORCED_CODES`, `TEMPLATES`), and the tables in this document. Database-backed checks of that agreement are written but are not claimed as run here. This document describes the code. It is not a test report.

## 1. Levels

| Level | Source of truth | Notes |
|---|---|---|
| Visitor | No token | Public routes only |
| Registered User | Valid JWT, `profiles.status = 'active'` | Own profile, own memberships, organization registration, applying to join, accepting an invitation |
| Platform Administrator | `profiles.is_platform_admin` in the database | Only `/platform/...` routes. Never read from a token claim |
| Member | Active Organization Membership in an approved organization | Baseline rights in section 4. No permission row needed |
| Core Team member / Organization Administrator | Active membership plus roles in `membership_roles` | Permissions are the union of the assigned roles |
| Organization Owner | `organization_memberships.is_owner` | Holds every catalog permission implicitly. Holds no role rows. Cannot be suspended, removed, or leave |

Permissions are read from the database on every request. Token claims named `roles`, `permissions`, `is_owner`, or `is_platform_admin` are ignored.

## 2. Permission catalog (21 permissions, closed)

"Enforced now" is Yes when a backend route of spec 05 or 06 requires the code. No means the code is stored, assignable to roles, and shown in the UI with a "Not enforced yet" label, and no route checks it until a later spec adds the matching feature.

| Code | Area | Enforced now | Allows |
|---|---|---|---|
| `org.settings.manage` | organization | No | Edit organization name, description, logo. `PATCH /organizations/{id}` stays owner-only in this stage |
| `members.view` | membership | Yes | List members and membership applications with email and status |
| `members.manage` | membership | Yes | Approve, reject, suspend, reinstate, remove memberships |
| `team.invite` | team | Yes | Create, list, and revoke core-team invitations |
| `roles.manage` | roles | Yes | Create, edit, delete roles. Assign and clear roles on members (subject to section 5) |
| `events.manage` | events | Yes | Create and edit events and ticket types |
| `events.publish` | events | Yes | Publish an event |
| `registrations.view` | registrations | Yes | List registrations of the organization |
| `payments.verify` | payments | No | View payment proofs, approve or reject |
| `attendance.scan` | attendance | Yes | Scan tickets (check in) |
| `attendance.view` | attendance | Yes | View attendance lists and counts |
| `attendance.reverse` | attendance | Yes | Reverse a check-in |
| `finance.view` | finance | No | View the cashbook, summary, categories, and approvals |
| `finance.record` | finance | No | Create income and expense entries and categories |
| `finance.approve_expense` | finance | No | Approve or reject an expense (not one's own) |
| `finance.adjust` | finance | No | Create adjustment entries |
| `documents.upload` | documents | No | Upload documents |
| `documents.manage` | documents | No | Archive documents, change access level, view all documents |
| `documents.view_restricted` | documents | No | View documents with access level `restricted` |
| `announcements.manage` | announcements | No | Create and archive announcements |
| `audit.view` | audit | No | Read the organization's audit log |

Not permissions: ownership transfer (owner only), Platform Administrator actions (database flag), organization registration and applying to join (any registered user), leaving an organization (any non-owner member).

## 3. Role templates

The `organizations_seed_roles` trigger creates these rows for every new organization. A backfill created them for existing organizations. Seeding writes no audit rows. Spec `09-core-flow-live` (migration `20250101000500_guest_registration_dashboard.sql`) adds the **Check-in Staff** template (`check_in_staff`: `attendance.scan` and `attendance.view` only) to `app.seed_role_templates` and backfills it for every existing organization.

The Owner role is locked: it cannot be assigned, invited with, renamed, edited, or deleted, and its permission rows cannot change. Any other template role can be edited or deleted by a caller who passes the section 5 rules. A role is deleted only when no membership holds it.

| Permission | Owner (implicit) | Administrator | Event Manager | Treasurer | Check-in Staff | Member (no extra permissions) |
|---|---|---|---|---|---|---|
| `org.settings.manage` | yes | yes | | | | |
| `members.view` | yes | yes | yes | | | |
| `members.manage` | yes | yes | | | | |
| `team.invite` | yes | yes | | | | |
| `roles.manage` | yes | yes | | | | |
| `events.manage` | yes | yes | yes | | | |
| `events.publish` | yes | yes | yes | | | |
| `registrations.view` | yes | yes | yes | | | |
| `payments.verify` | yes | yes | | yes | | |
| `attendance.scan` | yes | yes | yes | | yes | |
| `attendance.view` | yes | yes | yes | | yes | |
| `attendance.reverse` | yes | yes | | | | |
| `finance.view` | yes | yes | | yes | | |
| `finance.record` | yes | yes | | yes | | |
| `finance.approve_expense` | yes | yes | | | | |
| `finance.adjust` | yes | yes | | yes | | |
| `documents.upload` | yes | yes | yes | yes | | |
| `documents.manage` | yes | yes | | | | |
| `documents.view_restricted` | yes | yes | | yes | | |
| `announcements.manage` | yes | yes | yes | | | |
| `audit.view` | yes | yes | | | | |

### 3.1 Team page UI roles (spec 09)

The Team page shows three fixed UI roles. They map onto the existing roles. No new role concept, permission code, or table exists for them.

| UI role | Backend | What it can do (enforced by the routes in section 7) | What it cannot do |
|---|---|---|---|
| Owner | The owner membership (`organization_memberships.is_owner`). Holds every code implicitly and no role rows | Everything, including changing a member's role and removing a member | Be invited, assigned, demoted, removed, or leave. The organization always keeps exactly one active owner (section 5.3) |
| Manager | The `administrator` template | Events (create, edit, publish, cancel), registrations list, search, and CSV export, check-in and reversal, dashboard, invite and manage the team within the hold rule (5.1) | Change their own role (5.2), act on the Owner (5.3) |
| Check-in Staff | The `check_in_staff` template (`attendance.scan`, `attendance.view`) | Scan tickets and enter codes, see the attendance list, see the dashboard numbers | Edit or publish events, list or export registrations, invite, change roles, or remove members (403 on each route). Reverse a check-in |

Changing a member's UI role replaces their role set with the one mapped role ID (`PUT /organizations/{org}/memberships/{id}/roles`). Removing uses `POST .../memberships/{id}/decision` with `remove`. Both write audit rows (`membership.role_assigned` and `membership.role_revoked` for a role change, `membership.removed` for a removal). Invitations create a link that is shown once. Email delivery is a development simulation.

The Treasurer template can record and adjust but cannot approve expenses, so the demonstration shows separation of duties with a second person. The Member template is a named role with zero permissions. A plain Active member with no role row holds the same rights.

## 4. Baseline rights without any permission

| Subject | Right | Condition |
|---|---|---|
| Registered User | Create organization registration | Email confirmed |
| Registered User | Apply to join an approved organization (`POST /membership-applications`) | No active, pending, suspended, or removed membership. A user who left or was rejected can apply again |
| Registered User | Accept an invitation (`POST /invitations/accept`) | Token valid and unused, not expired, JWT email confirmed and equal to the invitation email, organization approved, caller not already active or suspended in it |
| Member | Read own permissions (`GET /organizations/{org}/me/permissions`) | Membership found by the `member` access check. Suspended members get an empty permission set |
| Member | Read the member directory (display names only) | Active membership in an approved organization |
| Member | Read the role list | Active membership in an approved organization |
| Member | Leave the organization | Active, not the owner, organization approved |
| Member | Read published events, public organization data, own registrations and tickets | Later specs. Not part of spec 05 |

## 5. Named rules

### 5.1 Hold rule (no privilege escalation)

A caller may assign, clear, or invite with a role, edit it, or delete it only when the caller holds every permission code in that role (for edits, the codes it holds now plus the codes being added). The Owner is exempt. The same rule applies to suspending, reinstating, and removing a membership: the caller must hold every code the target holds through roles. Approving or rejecting a pending application needs only `members.manage`, since a pending member holds no roles. The pure oracles are `can_grant`, `can_manage_role`, and `can_act_on` in `backend/app/rbac/escalation.py`. The SQL check is `app.caller_can_grant`. Failure returns `escalation_not_allowed`.

### 5.2 Self rule

Nobody can change their own membership status or roles. This includes the Owner. Decisions and role replacement on one's own membership return `self_change_not_allowed`. Leaving is the separate self-service route and is blocked for the Owner.

### 5.3 Owner-role rule

The Owner role cannot be assigned, invited with, created, edited, or deleted through any route (`role_locked`). The owner membership cannot hold role rows (`owner_cannot_hold_roles`). Suspending, removing, or leaving as the Owner returns `owner_protected`. Ownership changes only through `app.transfer_ownership`, never through the routes of spec 05. Triggers and an advisory lock keep exactly one active owner per organization.

### 5.4 Role-clearing rule

A membership holds roles only while it is Active or Suspended. Moving to `left`, `removed`, or `rejected` deletes its `membership_roles` rows in the same transaction. The cleared role IDs go into the audit metadata (`cleared_role_ids`). A user who applies again, or accepts an invitation, starts with no roles, except the roles named in the accepted invitation. Suspension keeps role rows but resolves to an empty permission set.

### 5.5 Role-deletion rule

A role that any membership still holds cannot be deleted (`role_in_use`). Deleting a role removes its permission rows and pending invitation links to it. Role names are unique per organization ignoring case (`role_name_taken`). Limits: 25 roles per organization (`role_limit_reached`), 5 roles per member or invitation, 50 pending invitations per organization (`invitation_limit_reached`).

### 5.6 Other rules

1. Platform Administrator status has no route that sets it.
2. Foreign-organization membership, role, and invitation IDs return 404, the same as a missing ID.
3. Request bodies use `extra="forbid"`. `organization_id`, status, `is_owner`, and similar fields are never accepted from the client.
4. Invitation links are labeled "development simulation". No email is sent. The token is shown once, stored only as a SHA-256 hash, and never written to logs or audit rows.

## 6. Membership statuses

| Status | Resolves permissions | Allowed next statuses (action) |
|---|---|---|
| `pending` | No | `active` (approve, accept invitation), `rejected` (reject) |
| `active` | Yes | `suspended` (suspend), `removed` (remove), `left` (leave) |
| `suspended` | No (empty set) | `active` (reinstate), `removed` (remove) |
| `rejected` | No | `pending` (apply), `active` (accept invitation) |
| `left` | No | `pending` (apply), `active` (accept invitation) |
| `removed` | No | `active` (accept invitation only). Applying returns `membership_removed` |

The table matches `backend/app/rbac/transitions.py` and the SQL function `app.next_membership_status`. The first application (no row) goes to `pending`, or to `active` by accepting an invitation.

## 7. Route to permission map (spec 05)

The organization ID always comes from the URL path. Every route below also requires the organization to be `approved` (the `operational_member` check runs first, or inside the permission dependency).

| Route | Access |
|---|---|
| `GET /permissions` | Any signed-in user |
| `POST /membership-applications` | Any signed-in user |
| `GET /me/membership-applications` | Any signed-in user |
| `POST /invitations/accept` | Any signed-in user (token and email checks inside the database function) |
| `GET /organizations/{org}/me/permissions` | Member (any membership status that can resolve) |
| `GET /organizations/{org}/directory` | Operational member |
| `GET /organizations/{org}/roles` | Operational member |
| `POST /organizations/{org}/memberships/me/leave` | Operational member |
| `GET /organizations/{org}/memberships` | `members.view` |
| `POST /organizations/{org}/memberships/{id}/decision` | `members.manage` plus section 5 |
| `PUT /organizations/{org}/memberships/{id}/roles` | `roles.manage` plus section 5 |
| `POST /organizations/{org}/roles` | `roles.manage` plus hold rule |
| `PATCH /organizations/{org}/roles/{id}` | `roles.manage` plus hold rule |
| `DELETE /organizations/{org}/roles/{id}` | `roles.manage` plus hold rule |
| `POST /organizations/{org}/invitations` | `team.invite` plus hold rule on every role |
| `GET /organizations/{org}/invitations` | `team.invite` |
| `POST /organizations/{org}/invitations/{id}/revoke` | `team.invite` |

The permission is also re-checked inside each mutating database function after the membership lock is taken, so a request queued behind another that removed the caller's permission fails.

### 7.1 Route to permission map (spec 06)

Source: `backend/tests/unit/test_org_route_table.py` and `backend/tests/api/test_events_rbac_matrix.py`. Access kinds: `permission` means a FastAPI permission dependency (checked before the body is parsed). `operational_member` means the route needs an active member of an approved organization, and the database function applies the rule in the Access column. Draft events return 404 to callers without `events.manage`.

| Route | Access kind | Rule |
|---|---|---|
| `GET /organizations/{org}/events` | `operational_member` | Any active member. Drafts only with `events.manage` |
| `GET /organizations/{org}/events/{event}` | `operational_member` | Same as the list |
| `POST /organizations/{org}/events` | `permission` | `events.manage` |
| `PATCH /organizations/{org}/events/{event}` | `permission` | `events.manage` |
| `POST .../events/{event}/publish` | `permission` | `events.publish` (checked in the database function) |
| `POST .../events/{event}/cancel` | `permission` | `events.manage` |
| `POST .../events/{event}/complete` | `permission` | `events.manage` |
| `POST .../events/{event}/archive` | `permission` | `events.manage` |
| `POST .../events/{event}/ticket-types` | `permission` | `events.manage` |
| `PATCH .../events/{event}/ticket-types/{id}` | `permission` | `events.manage` |
| `POST .../events/{event}/registrations` | `operational_member` | No permission code. Active membership. Registers the caller only |
| `GET .../events/{event}/registrations` | `operational_member` | `registrations.view`, checked in the database function after the event is found (unknown event is 404 before 403) |
| `POST /organizations/{org}/registrations/{id}/cancel` | `operational_member` | The registrant, or a caller with `events.manage`. Anyone else gets 404 |
| `POST /organizations/{org}/registrations/{id}/ticket` | `operational_member` | The registrant only. Not even the Owner can issue a ticket for another user |
| `POST .../events/{event}/check-ins` | `permission` | `attendance.scan` (rate-limit class `scan`) |
| `POST .../events/{event}/check-ins/manual` | `permission` | `attendance.scan` |
| `GET .../events/{event}/attendance` | `operational_member` | `attendance.view`, checked in the database function after the event is found |
| `POST /organizations/{org}/check-ins/{id}/reversal` | `permission` | `attendance.reverse`. `attendance.scan` alone gets 403. Returns 204 |
| `GET /me/registrations` | `authenticated` | Own rows only. Organizations that are not `approved` are hidden |
| `GET /public/organizations/{slug}/events` | `public` | Published `public` events of approved organizations |
| `GET /public/organizations/{slug}/events/{event}` | `public` | Same, fixed field set, no `online_url` |

### 7.2 Route to permission map (spec 09)

| Route | Access kind | Rule |
|---|---|---|
| `GET /public/events` | `public` | Published `public` events of approved organizations, every organization. Public fields only |
| `POST /public/organizations/{slug}/events/{event}/registrations` | `public` | Guest registration (name, email). Rate limited by client IP and by email. Free events only |
| `POST /public/registrations/{id}/cancel` | `public` | The ticket token in the body proves ownership. Any mismatch is 404 |
| `POST /public/tickets/lookup` | `public` | Ticket by link. The token is in the body. Rate limited by client IP |
| `GET /organizations/{org}/dashboard` | `operational_member` | Any active member of an approved organization |
| `GET .../events/{event}/registrations?q=` | `operational_member` | Unchanged rule (`registrations.view` in the database function). `q` adds a name search |
| `GET .../events/{event}/registrations/export` | `operational_member` | `registrations.view`, checked in the database function after the event is found. Audited (`registrations.exported`) |

Source: `backend/tests/unit/test_org_route_table.py`, `backend/tests/api/test_team_roles.py`, `backend/tests/api/test_registrations_export.py`.

The six codes enforced by spec 06 (flipped by `UPDATE public.permissions SET is_enforced = true`, no row added or removed): `events.manage`, `events.publish`, `registrations.view`, `attendance.scan`, `attendance.view`, `attendance.reverse`. `ENFORCED_CODES` in `backend/app/rbac/catalog.py` holds them with the spec 05 set.

## 8. Resolution outcomes

| Situation | Result |
|---|---|
| No token or invalid token | 401 |
| Valid token, disabled profile | 403 `account_disabled` |
| Organization ID unknown, or caller has no membership | 404 |
| Member, permission missing | 403 `forbidden` |
| Organization `pending`, `rejected`, `suspended` | Unchanged from `ORGANIZATION_STATUS_ACCESS.md`: 403 `organization_not_operational` for members, 404 for non-members |
| Object ID exists in another organization | 404 |
| Hold rule violated | 403 `escalation_not_allowed` |
| Own membership targeted | 403 `self_change_not_allowed` |
| Owner targeted for suspend, remove, leave | 409 `owner_protected` |
| Owner role targeted | 403 `role_locked` |
| Role still held | 409 `role_in_use` |
| Database trigger refusal (`23514`) | 409, logged as a defect signal |

The exact status code per error code is defined in `backend/app/rbac/errors.py`.

## 9. Test matrix requirements

For each enforced permission (`members.view`, `members.manage`, `team.invite`, `roles.manage`): one allow test (a role holding only that permission succeeds on its route) and one deny test (a member with all other permissions and not this one gets 403). For each organization-scoped route: a non-member test (404) and a foreign-object test (404). Spec 06 repeats this for its six codes in `backend/tests/api/test_events_rbac_matrix.py`: per endpoint, no token is 401, non-member, pending, suspended, and Platform Administrator without membership are 404, a member without the code is 403, and one allowed persona succeeds. Check order is 401, 404, 403, 422. A scan-only role cannot reverse, and a view-only role cannot list registrations or scan. Codes marked "No" in the Enforced now column have no route to test until a later spec enforces them. The test files and their status are listed in `TRACEABILITY.md` and the review file. The database-backed tests need `JORO_TEST_DATABASE_URL` and are not claimed as run by this document.
