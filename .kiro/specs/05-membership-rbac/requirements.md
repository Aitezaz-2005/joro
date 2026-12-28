# Requirements Document

## Introduction

This spec adds the people layer on top of the tenancy delivered by `04-organization-tenancy`. It covers Organization Membership lifecycle (apply, approve, reject, suspend, reinstate, remove, leave), Organization Owner protection, email invitations, a fixed permission catalog with configurable organization roles, privilege-escalation rules, database-resolved authorization, audit, the members, invitations, and roles screens, tests, and documentation.

The requirements are derived from `design.md` in this directory. The four open-question defaults of the design apply: `org.settings.manage` is not enforced, a removed person cannot reapply, no Member role is assigned automatically, and the target-permission rule covers suspend, reinstate, and remove.

Out of scope: events, finance, documents, payments, and enforcement of any permission marked "not enforced yet".

## Glossary

- **Joro_API**: The FastAPI backend that enforces authorization on every protected operation.
- **Membership_Database**: The PostgreSQL schema, `SECURITY DEFINER` functions in schema `app`, triggers, and RLS policies that store and guard membership data.
- **Membership_Service**: The Joro_API component that handles applications, decisions, leave, and listing.
- **Role_Service**: The Joro_API component that handles role creation, update, deletion, and assignment.
- **Invitation_Service**: The Joro_API component that creates, lists, revokes, and accepts invitations.
- **Permission_Resolver**: The function `app.my_permission_codes` and the `require_permission` dependency that resolve the permission set of the caller from the database.
- **Frontend_App**: The React application, including the members, applications, invitations, roles, join, and accept screens.
- **Organization**: A tenant, identified by `organization_id`.
- **Organization_Membership**: The record that a user belongs to an Organization. Its status is one of `pending`, `active`, `rejected`, `suspended`, `left`, `removed`.
- **Organization_Owner**: The user whose Organization_Membership has `is_owner` set. Exactly one active Organization_Owner exists per Organization.
- **Organization_Administrator**: A member holding the Administrator role template, which carries all 21 permission codes.
- **Core_Team**: Active members who hold at least one role.
- **Permission_Catalog**: The fixed set of 21 permission codes stored in the `permissions` table.
- **Enforced_Permission**: One of `members.view`, `members.manage`, `team.invite`, `roles.manage`.
- **Role**: A named set of codes from the Permission_Catalog, owned by one Organization.
- **Owner_Role**: The locked Role with `template_key = 'owner'`, used for display only.
- **Role_Template**: One of the five roles copied into every Organization: Owner, Administrator, Treasurer, Event Manager, Member.
- **Actor**: The signed-in user performing a request.
- **Target**: The Organization_Membership or Role that a request changes.
- **Invitation**: A record that lets one verified email address join an Organization with chosen roles.
- **Invitation_Token**: A 32-byte random value from `secrets`, shown once to the inviter.
- **Approved_Organization**: An Organization whose status is `approved`.
- **Audit_Log**: The append-only `audit_logs` table.
- **Matrix_Test**: The generated RBAC test that runs every route against every persona.
- **Review_File**: `docs/reviews/05-membership-rbac-REVIEW.md`.

## Requirements

### Requirement 1: Apply for Organization Membership

**User Story:** As a signed-in user, I want to apply to join an approved organization, so that I can become a member.

#### Acceptance Criteria

1. WHEN a signed-in user submits a slug of an Approved_Organization and the user has no Organization_Membership for that Organization, THE Membership_Service SHALL create one Organization_Membership with status `pending`, with `requested_at` set to the current UTC time and `decided_by` and `decided_at` empty, and SHALL return the created membership to the caller.
2. IF the submitted slug does not match an Approved_Organization (unknown slug, or Organization not approved), THEN THE Membership_Service SHALL return 404 `not_found`, SHALL create no Organization_Membership, and SHALL return the same response for both cases so that Organization existence is not revealed.
3. WHEN a user whose Organization_Membership has status `rejected` or `left` applies again, THE Membership_Service SHALL update that same row to status `pending`, set `requested_at` to the current UTC time, and clear `decided_by` and `decided_at`.
4. IF a user whose Organization_Membership has status `active` applies, THEN THE Membership_Service SHALL return 409 `already_member` and leave the row unchanged.
5. IF a user whose Organization_Membership has status `pending` applies, THEN THE Membership_Service SHALL return 409 `application_pending` and leave the row unchanged, including `requested_at`.
6. IF a user whose Organization_Membership has status `suspended` applies, THEN THE Membership_Service SHALL return 409 `membership_suspended` and leave the row unchanged.
7. IF a user whose Organization_Membership has status `removed` applies, THEN THE Membership_Service SHALL return 409 `membership_removed` and leave the row unchanged.
8. WHEN two or more applications by the same user for the same Organization are submitted concurrently, THE Membership_Database SHALL keep exactly one Organization_Membership row for that user and Organization, and THE Membership_Service SHALL return success for exactly one request and 409 `application_pending` for each of the others.
9. WHEN a signed-in user requests their own applications, THE Membership_Service SHALL return only that user's Organization_Memberships with status `pending` or `rejected`, each with the Organization slug, Organization name, status, and `requested_at`, ordered by `requested_at` descending, and SHALL return an empty list if there are none.
10. THE Membership_Service SHALL accept only the Organization slug (1 to 63 characters) in the request body, SHALL reject any additional body field with a validation error and create no row, and SHALL derive the user from the verified token.
11. IF the request has a missing, expired, or invalid token, THEN THE Membership_Service SHALL return 401 and SHALL create or change no Organization_Membership.
12. IF the submitted slug is missing, empty, longer than 63 characters, or not a string, THEN THE Membership_Service SHALL return a validation error identifying the slug field and SHALL create or change no Organization_Membership.
13. WHEN an application is created or re-opened under criterion 1 or 3, THE Membership_Database SHALL write one Audit_Log row identifying the user, the Organization, the previous status (if any), and the new status `pending`.

### Requirement 2: Approve or reject applications

**User Story:** As a holder of `members.manage`, I want to approve or reject applications, so that I control who joins the organization.

#### Acceptance Criteria

1. WHEN an Actor holding `members.manage` in the Organization approves an Organization_Membership of status `pending`, THE Membership_Database SHALL, in a single transaction, set the status to `active`, set `decided_by` to the Actor's user ID, and set `joined_at` to the current UTC time.
2. WHEN an Actor holding `members.manage` in the Organization rejects an Organization_Membership of status `pending`, THE Membership_Database SHALL, in a single transaction, set the status to `rejected`, set `decided_by` to the Actor's user ID, and delete all role assignments of the Target within that Organization.
3. IF the Target does not belong to the Organization in the request path, THEN THE Membership_Service SHALL return 404 `not_found`, identical in body to the response for a nonexistent Target, and leave all records unchanged.
4. IF the Actor is the user of the Target, THEN THE Membership_Service SHALL return 403 `self_change_not_allowed` and leave the Target unchanged.
5. IF the requested decision is not legal for the current status of the Target, THEN THE Membership_Service SHALL return 409 `invalid_transition` and leave the Target unchanged, including `decided_by`, `joined_at`, and role assignments.
6. IF the Actor does not hold `members.manage` in the Organization in the request path, THEN THE Membership_Service SHALL return 403 `forbidden` and leave the Target unchanged.
7. IF two decisions on the same `pending` Target are submitted concurrently, THEN THE Membership_Service SHALL apply exactly one decision and return 409 `invalid_transition` for the other.
8. WHEN a decision on an Organization_Membership succeeds, THE Membership_Database SHALL write one Audit_Log row recording the Actor, the Target, the Organization, the decision, and the time.

### Requirement 3: Suspend, reinstate, and remove members

**User Story:** As a holder of `members.manage`, I want to suspend, reinstate, and remove members, so that I can manage access to the organization.

#### Acceptance Criteria

1. WHEN an Actor holding `members.manage` suspends an `active` Organization_Membership, THE Membership_Database SHALL, in one transaction, set the status to `suspended`, keep the roles of the Target unchanged, and write one Audit_Log row identifying the Actor, the Target, and the status change.
2. WHEN an Actor holding `members.manage` reinstates a `suspended` Organization_Membership, THE Membership_Database SHALL, in one transaction, set the status to `active`, keep the original `joined_at` unchanged, and write one Audit_Log row identifying the Actor, the Target, and the status change.
3. WHEN an Actor holding `members.manage` removes an `active` or `suspended` Organization_Membership, THE Membership_Database SHALL, in one transaction, set the status to `removed`, delete all current role assignments of the Target, and write one Audit_Log row identifying the Actor, the Target, and the status change.
4. WHILE an Organization_Membership has status `suspended`, THE Permission_Resolver SHALL return an empty permission set for that membership.
5. IF the Target of a suspend, reinstate, or remove holds a permission code that the Actor does not hold and the Actor is not the Organization_Owner, THEN THE Membership_Service SHALL return 403 `escalation_not_allowed` and leave the status, roles, and `joined_at` of the Target unchanged.
6. IF the Target of a suspend or remove is the Organization_Owner, THEN THE Membership_Service SHALL return 409 `owner_protected` and leave the status, roles, and `joined_at` of the Target unchanged.
7. IF the Actor is the user of the Target, THEN THE Membership_Service SHALL return 403 `self_change_not_allowed` and leave the Target unchanged, and this check SHALL take precedence over the `owner_protected` and `escalation_not_allowed` checks.
8. THE Membership_Database SHALL acquire the membership lock of the Organization before checking the permission of the Actor, so that two concurrent suspend, reinstate, or remove operations on the same Organization are applied one after the other.
9. IF the Actor does not hold `members.manage` in the Organization, THEN THE Membership_Service SHALL return 403 `forbidden` and leave the Target unchanged.
10. IF the status of the Target is not valid for the requested operation (suspend requires `active`, reinstate requires `suspended`, remove requires `active` or `suspended`), THEN THE Membership_Service SHALL return 409 `invalid_transition` and leave the Target unchanged.
11. IF the Target Organization_Membership does not belong to the Organization identified in the request, THEN THE Membership_Service SHALL return 404 `not_found` and leave all memberships unchanged.

### Requirement 4: Leave an organization

**User Story:** As a member, I want to leave an organization, so that I stop being part of it.

#### Acceptance Criteria

1. WHEN an authenticated user whose Organization_Membership status is `active` and who is not the Organization_Owner requests to leave that organization, THE Membership_Database SHALL, in a single transaction, set the status to `left` and delete all role assignments of that member in that organization.
2. IF the Organization_Owner requests to leave the organization, THEN THE Membership_Service SHALL return 409 `owner_protected`, leave the Organization_Membership status and role assignments unchanged, and write no `membership.left` Audit_Log row.
3. WHEN a leave request completes successfully, THE Membership_Database SHALL write exactly one `membership.left` Audit_Log row in the same transaction as the status change, recording the organization, the acting user, and the UTC timestamp.
4. IF the requesting user has no `active` Organization_Membership in the organization (status `left`, `removed`, `suspended`, or no membership), THEN THE Membership_Service SHALL return 404 `not_found`, change no data, and write no Audit_Log row.
5. IF the status update, role deletion, or Audit_Log write fails, THEN THE Membership_Database SHALL roll back the whole transaction, and THE Membership_Service SHALL return an error response and leave the Organization_Membership status and role assignments as they were before the request.
6. WHEN a member who has left requests the organization's protected resources, THE Joro_API SHALL deny access in the same way as for a non-member.

### Requirement 5: Membership state machine

**User Story:** As a platform maintainer, I want one definition of the legal status transitions, so that every layer allows the same changes.

#### Acceptance Criteria

1. THE Membership_Database SHALL allow only these status changes: `pending` to `active`, `pending` to `rejected`, `rejected` to `pending`, `left` to `pending`, `active` to `suspended`, `suspended` to `active`, `active` to `removed`, `suspended` to `removed`, `active` to `left`, and invitation acceptance from `pending`, `rejected`, `left`, or `removed` to `active`.
2. IF an `UPDATE` of the status column requests a pair outside the allowed set in criterion 1, THEN THE Membership_Database SHALL raise error `23514` through the trigger `memberships_transition_guard`, roll back the statement, and leave the row's status, `joined_at`, and all other columns unchanged.
3. WHEN a row becomes `active` from `pending`, `rejected`, `left`, or `removed`, or is inserted as `active`, THE Membership_Database SHALL set `joined_at` to the current UTC timestamp.
4. WHEN a row changes between `active` and `suspended`, or from `active` or `suspended` to `removed` or `left`, THE Membership_Database SHALL leave the existing `joined_at` value unchanged.
5. THE Membership_Database SHALL expose the allowed pairs through one function `app.next_membership_status`, and both the decision function and the trigger `memberships_transition_guard` SHALL call it, with no second copy of the pair list in the database.
6. IF `app.next_membership_status` receives a pair outside the allowed set, or a NULL current or requested status, THEN THE Membership_Database SHALL return no next status, so the caller rejects the change.
7. THE Joro_API SHALL ship a pure Python module `rbac/transitions.py` that defines the same pairs as criterion 1, performs no database or network access, and serves as the test oracle.
8. WHEN the transition test suite runs, THE test suite SHALL compare every ordered pair of the six statuses against `app.next_membership_status`, and SHALL fail if any pair's allowed or rejected outcome differs from `rbac/transitions.py`.

### Requirement 6: Last-owner protection

**User Story:** As an Organization Owner, I want the owner seat protected, so that an organization never ends up without an owner.

#### Acceptance Criteria

1. THE Membership_Database SHALL keep exactly one active Organization_Owner per Organization after every committed transaction.
2. THE Membership_Database SHALL move ownership only through `app.transfer_ownership`.
3. WHEN `app.transfer_ownership` commits, THE Membership_Database SHALL set the previous Organization_Owner's `is_owner` to false and the new Organization_Owner's `is_owner` to true within the same transaction, and the new Organization_Owner SHALL be an Organization_Membership of the same Organization with status `active`.
4. IF a request targets the Organization_Owner for suspend, remove, or leave, THEN THE Joro_API SHALL refuse it with 409 `owner_protected`, leave the data unchanged, and write no Audit_Log row for a successful action.
5. IF a request assigns a role to the Organization_Owner, THEN THE Joro_API SHALL refuse it with 409 `owner_cannot_hold_roles` and leave the data unchanged.
6. IF a direct SQL `UPDATE` moves the owner row to any status other than `active`, THEN THE Membership_Database SHALL raise error `23514` and roll back the statement.
7. IF a direct SQL `UPDATE` or `DELETE` removes or clears `is_owner` on the only active Organization_Owner row outside `app.transfer_ownership`, THEN THE Membership_Database SHALL raise an error and roll back the statement.
8. IF a `membership_roles` row is inserted for an Organization_Membership with `is_owner` set, THEN THE Membership_Database SHALL raise error `23514` through the trigger `membership_roles_guard` and insert no row.
9. THE Membership_Database SHALL acquire the membership lock of the Organization before any other lock in every function that changes membership, role, or invitation data.
10. IF two concurrent transactions each try to change the owner of the same Organization, THEN THE Membership_Database SHALL serialize them on the membership lock so that exactly one commits and the Organization has exactly one active Organization_Owner afterwards.

### Requirement 7: Concurrency safety

**User Story:** As an Organization Owner, I want simultaneous requests to resolve cleanly, so that races cannot break ownership or permissions.

#### Acceptance Criteria

1. WHEN an ownership transfer and a removal of the new owner candidate for the same organization are received before either has committed, THE Membership_Database SHALL commit exactly one of them, SHALL roll back the other with no partial changes, and SHALL return a 409 response to the rolled-back request.
2. WHEN two ownership transfers for the same organization, one by the current Organization_Owner and one by the candidate owner, are received before either has committed, THE Membership_Database SHALL commit exactly one of them, SHALL leave exactly one active Organization_Owner after both complete, and SHALL return an error response to the other request.
3. WHEN two or more suspend or remove requests targeting the Organization_Owner are received before any has committed, THE Membership_Database SHALL refuse every one of them, SHALL leave the Organization_Owner's membership status unchanged, and SHALL return the same error response that a single non-concurrent request would receive.
4. WHEN a request is queued behind the membership lock and the Actor loses the required permission before the request runs, THE Membership_Database SHALL re-evaluate the Actor's permission after acquiring the lock, SHALL return 403 `forbidden` for the queued request, and SHALL make no change to membership data.
5. WHEN two or more acceptances of the same Invitation are received before any has committed, THE Invitation_Service SHALL accept exactly one, SHALL create exactly one membership for that Invitation, and SHALL return 404 `not_found` for every other acceptance.
6. THE Membership_Database SHALL acquire locks in the same fixed order for every membership operation, so that no two concurrent requests wait on each other in a cycle.

### Requirement 8: Create Invitations

**User Story:** As a holder of `team.invite`, I want to invite a person by email with chosen roles, so that they can join directly.

#### Acceptance Criteria

1. WHEN an Actor holding `team.invite` creates an Invitation with a valid email address of at most 254 characters and between 0 and 5 Roles, THE Invitation_Service SHALL generate an Invitation_Token with `secrets.token_urlsafe(32)`, compute its SHA-256 hash, store only the hash in the database, and create the Invitation with status `pending`.
2. WHEN an Invitation is created, THE Membership_Database SHALL set `expires_at` of the Invitation to exactly 7 days after `created_at`.
3. WHEN an Invitation is created, THE Invitation_Service SHALL return the Invitation_Token and the accept path in the creation response only, with `delivery` set to `development_simulation`, and no later read of the Invitation SHALL return the Invitation_Token.
4. THE Invitation_Service SHALL send no email.
5. IF the Actor is not the Organization_Owner and does not hold every permission code of every invited Role, THEN THE Invitation_Service SHALL return 403 `escalation_not_allowed` and create no Invitation.
6. IF an invited Role is the Owner_Role, THEN THE Invitation_Service SHALL return 403 `role_locked` and create no Invitation.
7. IF an invited Role belongs to another Organization or does not exist, THEN THE Invitation_Service SHALL return 404 `not_found`, with an identical response for both cases, and create no Invitation.
8. IF a live `pending` Invitation (status `pending` and `expires_at` in the future) exists for the same email in the Organization, comparing emails case-insensitively, THEN THE Invitation_Service SHALL return 409 `invitation_exists` and create no Invitation.
9. IF the Organization already has 50 live `pending` Invitations, THEN THE Invitation_Service SHALL return 409 `invitation_limit_reached` and create no Invitation.
10. IF an Invitation request contains more than 5 Roles, duplicate Roles, or an invalid email, THEN THE Invitation_Service SHALL return 422 and create no Invitation.
11. WHEN an Invitation is created, THE Frontend_App SHALL display the link once with the label "Development simulation: no email was sent", and WHEN the dialog closes, THE Frontend_App SHALL remove the link and the Invitation_Token from the displayed page and from client-side state.
12. IF the Actor does not hold `team.invite`, THEN THE Invitation_Service SHALL return 403 `forbidden` and create no Invitation.

### Requirement 9: Accept Invitations

**User Story:** As an invited person, I want to accept my invitation with my own account, so that I join with the assigned roles.

#### Acceptance Criteria

1. WHEN a signed-in user with a confirmed email submits a valid Invitation_Token, THE Invitation_Service SHALL, in a single transaction, set the Organization_Membership to `active`, assign the invited roles that still exist, mark the Invitation `accepted`, and return success to the caller.
2. THE Membership_Database SHALL read the email and its confirmation status of the caller from `auth.users`, and SHALL NOT use any email or confirmation value supplied in the request.
3. IF the caller email is not confirmed, THEN THE Invitation_Service SHALL return 403 `email_not_verified` before looking up the token and SHALL leave the Invitation and Organization_Membership unchanged.
4. IF the token is unknown, expired, revoked, already used, or issued to a different email, or the Organization is not an Approved_Organization, THEN THE Invitation_Service SHALL return an identical 404 `not_found` response for every one of these cases and SHALL leave the Invitation and Organization_Membership unchanged.
5. IF the inviter is no longer an `active` member, or no longer holds every permission of the invited roles and is not the Organization_Owner, THEN THE Invitation_Service SHALL return 404 `not_found` and SHALL leave the Invitation and Organization_Membership unchanged.
6. IF the caller has an `active` Organization_Membership in the Organization, THEN THE Invitation_Service SHALL return 409 `already_member` and SHALL leave the Invitation unchanged.
7. IF the caller has a `suspended` Organization_Membership in the Organization, THEN THE Invitation_Service SHALL return 409 `membership_suspended` and SHALL leave the Invitation unchanged.
8. WHEN the caller has a `pending`, `rejected`, `left`, or `removed` Organization_Membership in the Organization, THE Membership_Database SHALL reuse that row, set it to `active`, and SHALL NOT create a second membership row for the same user and Organization.
9. THE Membership_Database SHALL compare the invited email and the caller email without regard to letter case.
10. WHEN an Invitation is accepted, THE Membership_Database SHALL skip any invited Role that has been deleted since the Invitation was created, and SHALL still accept the Invitation with the remaining roles, including the case where no invited Role remains.
11. IF the submitted Invitation_Token does not match exactly 43 URL-safe characters, THEN THE Joro_API SHALL return 422 without querying the Invitation and SHALL leave all data unchanged.
12. WHEN the Frontend_App loads an invitation acceptance URL, THE Frontend_App SHALL read the token from the URL fragment and remove it from the address bar and browser history entry before sending the request.
13. IF the Invitation_Service returns 404 `not_found`, THEN THE Frontend_App SHALL show the same single message regardless of which condition caused it.
14. IF two requests accept the same Invitation_Token concurrently, THEN THE Invitation_Service SHALL succeed for exactly one request and SHALL return 404 `not_found` for the other.

### Requirement 10: Invitation listing, revocation, and secrecy

**User Story:** As a holder of `team.invite`, I want to list and revoke invitations, so that I can manage open offers.

#### Acceptance Criteria

1. WHEN an Actor holding `team.invite` lists Invitations for an organization, THE Invitation_Service SHALL return a page of at most 50 Invitations, ordered by creation time descending, containing only Invitations of that organization and no token or token hash in any field.
2. WHEN more Invitations exist than one page holds, THE Invitation_Service SHALL support `limit` and `offset` so that consecutive pages contain no duplicate or skipped Invitations.
3. WHEN an Actor holding `team.invite` revokes a `pending` Invitation that has not expired, THE Membership_Database SHALL set its status to `revoked` and record the revoking Actor and the revocation time in UTC in the same transaction.
4. IF an Invitation is not `pending` or has expired, THEN THE Invitation_Service SHALL reject the revoke request with 409 `invalid_transition`, leave the Invitation unchanged, and record no revocation Actor or time.
5. IF an Actor lacking `team.invite` lists or revokes Invitations, THEN THE Invitation_Service SHALL deny the request with 403 `forbidden` and leave all Invitations unchanged.
6. IF an Invitation identifier belongs to a different organization or does not exist, THEN THE Invitation_Service SHALL return 404 `not_found` on revoke and leave all Invitations unchanged.
7. THE Membership_Database SHALL deny `app_authenticated` the SELECT privilege on `organization_invitations.token_hash`.
8. THE Invitation_Service SHALL keep the Invitation_Token out of logs, Audit_Log rows, and every response after the creation response.
9. WHEN a Role is deleted, THE Membership_Database SHALL remove its links to pending Invitations and leave links on non-pending Invitations unchanged.

### Requirement 11: Permission catalog

**User Story:** As a platform maintainer, I want a fixed permission catalog, so that organizations can only grant known permissions.

#### Acceptance Criteria

1. THE Membership_Database SHALL contain exactly the 21 permission codes listed in the design, each with a unique `code`, a non-empty `description` of at most 200 characters, an `area`, an `is_enforced` boolean, and an integer `sort_order` that is unique across the catalog.
2. THE Membership_Database SHALL set `is_enforced` to true for exactly four codes, `members.view`, `members.manage`, `team.invite`, and `roles.manage`, and to false for the other 17 codes.
3. WHEN a signed-in user requests `GET /permissions`, THE Joro_API SHALL return all 21 catalog entries, each with `code`, `description`, `area`, and `is_enforced`, ordered by `sort_order` ascending.
4. IF a request to `GET /permissions` carries no valid authentication, THEN THE Joro_API SHALL return 401 `unauthenticated` and no catalog data.
5. IF a request carries a permission code outside the Permission_Catalog, THEN THE Joro_API SHALL return 422 with an error identifying the unknown code, and the request SHALL create, update, and delete no records.
6. THE Permission_Catalog SHALL have the same 21 codes, `area` values, and `is_enforced` values in the database, in `PERMISSION_CODES` in `rbac/catalog.py`, and in the table in `docs/RBAC_MATRIX.md`. An automated test SHALL fail if any of the three sources differs from the others in any of those fields.
7. WHEN the Frontend_App displays a permission code whose `is_enforced` is false, THE Frontend_App SHALL show the label "Not enforced yet" next to that code, and SHALL NOT show this label next to codes whose `is_enforced` is true.
8. THE Membership_Database SHALL reject every INSERT, UPDATE, and DELETE on `permissions` issued as `anon`, `authenticated`, or `app_authenticated`, and leave the table contents unchanged.

### Requirement 12: Role templates

**User Story:** As an Organization Owner, I want standard roles ready in my organization, so that I can assign them without setup.

#### Acceptance Criteria

1. WHEN an Organization row is inserted, THE Membership_Database SHALL create exactly five Role_Templates (Owner, Administrator, Treasurer, Event Manager, Member) for that Organization within the same transaction as the insert, each with the grants listed in the design.
2. WHEN the migration backfill runs, THE Membership_Database SHALL create the five Role_Templates for every existing Organization that lacks them, and SHALL create no duplicate Role_Template for an Organization that already has one.
3. WHEN the Membership_Database seeds Role_Templates, THE Membership_Database SHALL write zero Audit_Log rows for the seeding.
4. THE Membership_Database SHALL grant the Owner_Role all 21 permission codes for display.
5. IF a request attempts to assign, edit, or delete the Owner_Role, THEN THE Membership_Database SHALL reject the request, leave the Owner_Role and its grants unchanged, and return an error indicating the Owner_Role is protected.
6. THE Membership_Database SHALL grant the Treasurer template no `finance.approve_expense` code.
7. THE Membership_Database SHALL give the Member template zero permission codes.
8. WHEN a membership is approved, THE Membership_Service SHALL assign zero roles to the member automatically.
9. WHEN an Actor edits or deletes the Administrator, Treasurer, Event Manager, or Member template, THE Role_Service SHALL apply the same validation, authorization, and audit rules that apply to custom roles.
10. THE Role_Templates SHALL match `TEMPLATES` in `rbac/catalog.py` and the table in `docs/RBAC_MATRIX.md` exactly, in template names and permission codes, and neither source SHALL list a Scanner template.

### Requirement 13: Create, update, and delete Roles

**User Story:** As a holder of `roles.manage`, I want to manage roles, so that the organization can model its own team.

#### Acceptance Criteria

1. WHEN an Actor holding `roles.manage` creates a Role with a valid name and a list of zero or more permission codes from the fixed permission catalog, THE Role_Service SHALL store the Role and its grants in one transaction, write a `role.created` Audit_Log row, and return the created Role.
2. THE Role_Service SHALL require a Role name of 2 to 50 characters after trimming leading and trailing whitespace and a description of at most 200 characters, and SHALL accept between 0 and 21 unique permission codes per Role.
3. IF a create or update request has a name or description outside the limits in criterion 2, a permission code not in the fixed permission catalog, or a field not defined in the request schema, THEN THE Role_Service SHALL return 422, store no change, and write no Audit_Log row.
4. IF a Role name already exists in the Organization, compared ignoring letter case and excluding the Role being updated, THEN THE Role_Service SHALL return 409 `role_name_taken`, store no change, and write no Audit_Log row.
5. IF the Organization already has 25 roles, including the Owner_Role, THEN THE Role_Service SHALL return 409 `role_limit_reached` on create, store no change, and write no Audit_Log row.
6. WHEN an Actor holding `roles.manage` updates a Role, THE Role_Service SHALL apply the new name, description, and codes in one transaction and write a `role.updated` Audit_Log row listing the added codes and the removed codes.
7. WHEN an Actor holding `roles.manage` deletes a Role that no Organization_Membership holds, THE Role_Service SHALL delete the Role and its grants, write a `role.deleted` Audit_Log row, and return 204.
8. IF at least one Organization_Membership holds the Role, THEN THE Role_Service SHALL return 409 `role_in_use` on delete, change nothing, and write no Audit_Log row.
9. IF the Target Role is the Owner_Role, THEN THE Role_Service SHALL return 403 `role_locked` on update and delete, and change nothing.
10. IF the Target Role belongs to another Organization or does not exist, THEN THE Role_Service SHALL return 404 `not_found`, and the response SHALL be identical for both cases.
11. IF the Actor does not hold `roles.manage` in the Organization, THEN THE Role_Service SHALL return 403 `forbidden` on create, update, and delete, and change nothing.
12. WHEN any member of an Approved_Organization requests the role list, THE Role_Service SHALL return every Role of that Organization, each with its permission codes and its count of Organization_Memberships holding it.

### Requirement 14: Privilege escalation rules

**User Story:** As an Organization Owner, I want no one to grant more power than they hold, so that delegation cannot escalate privilege.

#### Acceptance Criteria

1. IF a non-owner Actor creates a Role containing at least one permission code that the Actor does not hold in the target organization, THEN THE Role_Service SHALL reject the request with 403 `escalation_not_allowed`, create no Role, and leave all existing Roles, Role codes, and assignments unchanged.
2. IF a non-owner Actor updates or deletes a Role and the Actor does not hold every permission code currently attached to that Role, THEN THE Role_Service SHALL reject the request with 403 `escalation_not_allowed` and leave the Role, its codes, and its assignments unchanged.
3. IF a non-owner Actor adds a permission code to a Role and the Actor does not hold that code, THEN THE Role_Service SHALL reject the request with 403 `escalation_not_allowed` and leave the Role's codes unchanged, including any other codes in the same request.
4. IF a non-owner Actor assigns a Role to a membership, or revokes a Role from a membership, and the Actor does not hold every permission code of that Role, THEN THE Role_Service SHALL reject the request with 403 `escalation_not_allowed` and leave the membership's Role assignments unchanged.
5. THE Membership_Database SHALL apply the hold rule to every Actor except the Organization_Owner of the target organization. An Organization_Administrator or any other Actor holding the `roles.manage` permission SHALL NOT be exempt.
6. THE Joro_API SHALL provide the pure functions `can_grant`, `can_manage_role`, and `can_act_on` in `rbac/escalation.py` as the test oracle. For every generated combination of Actor permission set, Role code set, and owner flag, the Membership_Database rules SHALL return the same allow or deny decision as these functions.
7. IF an Actor attempts to add, remove, or replace a Role on the Actor's own membership, including when the Actor is the Organization_Owner, THEN THE Membership_Database SHALL reject the change with 403 `self_change_not_allowed` and leave the Actor's Role assignments unchanged.
8. IF a request to the `ownership-transfer` operation is made by an Actor who is not the Organization_Owner of the target organization, THEN THE Joro_API SHALL return 403 `forbidden` and leave organization ownership unchanged.

### Requirement 15: Role assignment

**User Story:** As a holder of `roles.manage`, I want to set the roles of a member, so that members have the access they need.

#### Acceptance Criteria

1. WHEN an Actor holding `roles.manage` replaces the roles of an `active` member with a submitted list of 0 to 5 unique role IDs, THE Role_Service SHALL make the roles of that member equal the submitted list in a single transaction, and an empty list SHALL leave the member with no roles.
2. WHEN a role replacement changes the roles of a member, THE Membership_Database SHALL write exactly one `membership.role_assigned` Audit_Log row per role added and exactly one `membership.role_revoked` Audit_Log row per role removed, in the same transaction as the change.
3. WHEN a role replacement submits a list identical to the current roles of the member, THE Role_Service SHALL write 0 Audit_Log rows and leave the roles unchanged.
4. IF the Target Organization_Membership is not `active`, THEN THE Role_Service SHALL return 409 `membership_not_active`, write 0 Audit_Log rows, and leave the roles of the Target unchanged.
5. IF the Target is the Organization_Owner, THEN THE Role_Service SHALL return 409 `owner_cannot_hold_roles`, write 0 Audit_Log rows, and leave the roles of the Target unchanged.
6. IF a submitted role is the Owner_Role, THEN THE Role_Service SHALL return 403 `role_locked`, write 0 Audit_Log rows, and leave the roles of the Target unchanged.
7. IF a submitted role or the Target belongs to another Organization, THEN THE Role_Service SHALL return 404 `not_found`, write 0 Audit_Log rows, and leave the roles of the Target unchanged.
8. IF the submitted list has more than 5 roles or contains duplicate IDs, THEN THE Role_Service SHALL return 422, write 0 Audit_Log rows, and leave the roles of the Target unchanged.
9. WHEN an Organization_Membership becomes `left`, `removed`, or `rejected`, THE Membership_Database SHALL hold 0 `membership_roles` rows for it after the status change commits.
10. WHEN a role is revoked from a member, THE Membership_Database SHALL delete the corresponding `membership_roles` row and rely on Audit_Log rows for history.

### Requirement 16: Authorization resolved from the database

**User Story:** As a security reviewer, I want permissions read from the database on every request, so that changes take effect at once and tokens carry no authority.

#### Acceptance Criteria

1. WHEN a protected request is received, THE Permission_Resolver SHALL compute the permission set of the Actor from the database for that request, using only the verified user identifier from the token and the Organization identified by the request URL.
2. WHILE the Actor has no `active` Organization_Membership in the Organization (including when the membership status is `pending`, `suspended`, `removed`, or `left`, or when no membership record exists), THE Permission_Resolver SHALL return an empty permission set.
3. WHILE the Actor has an `active` Organization_Membership and is the Organization_Owner, THE Permission_Resolver SHALL return every code of the Permission_Catalog.
4. WHILE the Actor has an `active` Organization_Membership and is not the Organization_Owner, THE Permission_Resolver SHALL return the union of the Permission_Catalog codes granted by the roles assigned to the Actor in that Organization, and SHALL exclude roles belonging to any other Organization.
5. THE Permission_Resolver SHALL ignore `roles`, `permissions`, `is_owner`, and `is_platform_admin` claims in the token, so that a token carrying any value for these claims yields the same permission set as a token without them.
6. THE Joro_API SHALL retain no permission set between requests, so that each protected request triggers a new database read.
7. WHEN a role, role permission, role assignment, or membership status of the Actor changes in the database, THE Permission_Resolver SHALL return the updated permission set on the next protected request using the same unexpired token.
8. IF the permission set cannot be read from the database, THEN THE Permission_Resolver SHALL return an error indicating the service is unavailable, SHALL deny the request, and SHALL NOT return a partial or default permission set.
9. WHEN an active member requests `GET /organizations/{org}/me/permissions`, THE Joro_API SHALL return the membership ID, the owner flag, and the permission set of that caller for that Organization as a list of Permission_Catalog codes.
10. IF the caller is not an active member of the Organization in `GET /organizations/{org}/me/permissions`, or the Organization does not exist, THEN THE Joro_API SHALL return 404 `not_found` and SHALL NOT disclose whether the Organization exists.

### Requirement 17: Access order, 404 and 403 rules

**User Story:** As a security reviewer, I want a fixed order of access checks, so that tenants cannot learn about each other.

#### Acceptance Criteria

1. IF a request to a protected route has a missing, malformed, expired, or invalidly signed bearer token, THEN THE Joro_API SHALL return 401 `unauthenticated` before evaluating organization existence, membership, organization status, or permission, and SHALL change no data.
2. IF the Actor has no `active` Organization_Membership in the path Organization (including when the Organization does not exist, or the Actor's membership is `suspended`, `removed`, or `left`), THEN THE Joro_API SHALL return 404 `not_found` with a status, body, and response headers identical to those returned for an unknown Organization, and SHALL change no data.
3. IF the Actor has an `active` Organization_Membership in an Organization that is not an Approved_Organization, THEN THE Joro_API SHALL return 403 `organization_not_operational`, SHALL do so before the permission check, and SHALL change no data.
4. IF the Actor has an `active` Organization_Membership in an Approved_Organization and lacks the permission required by the route, THEN THE Joro_API SHALL return 403 `forbidden` and SHALL change no data.
5. THE Joro_API SHALL evaluate access checks in this fixed order and stop at the first failure: (1) authentication, (2) active membership in the path Organization, (3) Approved_Organization status, (4) required permission, (5) request body parsing and validation.
6. IF an access check in steps 1 to 4 fails, THEN THE Joro_API SHALL NOT parse or validate the request body, so a malformed body on an unauthorized request returns the access error and never a validation error.
7. IF a membership, role, or invitation ID in the path belongs to another Organization or does not exist, THEN THE Joro_API SHALL return 404 `not_found` with an identical status, body, and response headers for both cases, and SHALL change no data.
8. THE Joro_API SHALL take `organization_id` only from the URL path, except for the application route, which takes an Organization slug from the request body, and SHALL ignore any `organization_id` in the request body, query string, or headers.
9. THE Joro_API SHALL keep the behavior defined in `access.py` and `ORGANIZATION_STATUS_ACCESS.md` unchanged, and the existing tests for those files SHALL pass without modification.
10. THE Joro_API SHALL tag every new permission route with exactly one access kind and exactly one permission code from the fixed permission catalog, and a test SHALL fail if any new permission route has zero tags, more than one access kind, or a permission code not in the catalog.

### Requirement 18: Row Level Security and database privileges

**User Story:** As a security reviewer, I want the database to refuse unsafe access on its own, so that a defect in Python cannot break tenant isolation.

#### Acceptance Criteria

1. THE Membership_Database SHALL enable and force RLS on `permissions`, `organization_roles`, `role_permissions`, `membership_roles`, `organization_invitations`, and `organization_invitation_roles`, so that a catalog query of RLS status returns enabled and forced as true for all 6 tables.
2. THE Membership_Database SHALL grant `anon`, `authenticated`, and `PUBLIC` no privilege (SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER) on these 6 tables, so that any statement run as `anon` or `authenticated` against them fails with a permission-denied error and changes no data.
3. THE Membership_Database SHALL grant `app_authenticated` the SELECT privilege only on these 6 tables, and no INSERT, UPDATE, DELETE, or TRUNCATE privilege on them.
4. THE Membership_Database SHALL grant `app_authenticated` no UPDATE privilege on `organization_memberships` beyond the privileges it held before this migration.
5. THE Membership_Database SHALL define every tenant-owned child table among these 6 tables with a composite foreign key on `(organization_id, id)` of its parent, so that an insert or update referencing a parent in a different Organization is rejected with a constraint violation and the row is not stored.
6. THE Membership_Database SHALL configure every `SECURITY DEFINER` function added by this migration with a fixed `search_path`, revoke EXECUTE on it from `PUBLIC`, `anon`, and `authenticated`, and grant EXECUTE on it to `app_authenticated`.
7. THE Membership_Database SHALL add the new schema in one new migration file and leave the two applied migration files byte-for-byte unchanged, and the new migration SHALL apply without error on a database that already has those two migrations applied.
8. WHILE a member's database session is scoped to Organization A, THE Membership_Database SHALL return from `membership_roles` only rows of Organization A that belong to the member's own membership, or all Organization A rows if the member holds `members.view` or `roles.manage` in Organization A, and return zero rows of any other Organization.
9. WHILE a member's database session is scoped to Organization A, THE Membership_Database SHALL return rows from `organization_invitations` and `organization_invitation_roles` only for Organization A and only if the member holds `team.invite` in Organization A, and otherwise return zero rows without raising an error.
10. IF a session has no verified user identity, THEN THE Membership_Database SHALL return zero rows from each of the 6 tables except `permissions`, and change no data.

### Requirement 19: Input validation and data privacy

**User Story:** As a security reviewer, I want strict input and minimal personal data exposure, so that clients cannot set protected fields.

#### Acceptance Criteria

1. IF a request body contains a field that is not declared in the request schema for that operation, THEN THE Joro_API SHALL reject the request with a validation error response, identify the unrecognized field names in the error, and leave all stored data unchanged.
2. WHEN a request supplies an email address, THE Joro_API SHALL strip leading and trailing whitespace, convert the value to lowercase, and accept it only if the result is 254 characters or fewer and matches the email format.
3. IF a supplied email address is empty after stripping, exceeds 254 characters, or does not match the email format, THEN THE Joro_API SHALL reject the request with a validation error response identifying the email field and leave all stored data unchanged.
4. WHEN a caller without the `members.view` permission requests the member directory, THE Membership_Service SHALL return only the display names of members whose membership status is active, and SHALL NOT include email, user ID, membership ID, or status for any entry.
5. WHEN a caller holding the `members.view` permission lists members, THE Membership_Service SHALL return a page of 0 to 50 items, ordered consistently across pages, and SHALL support filtering by membership status and by Core_Team.
6. IF a list request specifies a page size greater than 50 or less than 1, THEN THE Membership_Service SHALL reject the request with a validation error response identifying the page size field.
7. THE Joro_API SHALL build every response body only from an explicit allow-list of fields defined for that operation, so that fields not on the allow-list, including password data, tokens, and internal database columns, never appear in a response.
8. WHEN a caller creates an Invitation, THE Invitation_Service SHALL return a response with the same structure and the same status whether or not an account exists for that email address.

### Requirement 20: Audit

**User Story:** As an Organization Owner, I want every sensitive change recorded, so that I can review who did what.

#### Acceptance Criteria

1. WHEN a membership, role, or invitation change commits, THE Membership_Database SHALL write at least one Audit_Log row in the same transaction, and each row SHALL record the organization, the Actor, the action name, the target, and a UTC timestamp.
2. IF a membership, role, or invitation change fails, THEN THE Membership_Database SHALL roll back the whole transaction, persist no Audit_Log row and no data change, and return an error to the caller.
3. IF writing the Audit_Log row fails, THEN THE Membership_Database SHALL roll back the data change it describes and return an error to the caller.
4. WHEN a change listed in the design Audit table commits, THE Membership_Database SHALL write the Audit_Log row for that action with exactly the metadata keys the table lists for it, and no other keys.
5. THE Membership_Database SHALL provide `audit.append_internal`, callable only from the new functions, which derives the Actor from the verified claims and accepts no caller-supplied Actor value.
6. IF any other caller, including the `anon` and `authenticated` roles, invokes `audit.append_internal` directly, THEN THE Membership_Database SHALL reject the call with a permission error and write no Audit_Log row.
7. WHEN an Audit_Log row describes an action about a user, THE Membership_Database SHALL store that user's ID in `subject_user_id`, and an index on `subject_user_id` SHALL support listing one member's rows within one organization in time order.
8. THE Membership_Database SHALL keep email addresses, tokens, token hashes, free-text reasons, and display names out of Audit_Log metadata for every action.
9. IF any role, including an Organization Owner, attempts to update or delete an Audit_Log row, THEN THE Membership_Database SHALL reject the statement and leave the row unchanged.

### Requirement 21: Frontend screens and states

**User Story:** As a member or administrator, I want clear screens for members, applications, invitations, roles, join, and accept, so that I can do the work without confusion.

#### Acceptance Criteria

1. THE Frontend_App SHALL provide the routes `/organizations/:id/members`, `/members/applications`, `/members/invitations`, `/members/roles`, `/organizations/join`, and `/invitations/accept`.
2. THE Frontend_App SHALL show exactly one of the loading, empty, error, or permission-denied states, with the texts listed in the design, on each of the members, applications, invitations, join, and accept screens. The error state SHALL include a retry action that repeats the failed request.
3. WHILE the caller lacks `members.view`, THE Frontend_App SHALL show the display-name directory instead of the members list, and SHALL NOT show any member field other than display name.
4. WHEN a request fails with 403 `forbidden`, THE Frontend_App SHALL refetch the access query once for that failed request. IF the refetched access data still lacks the required permission, THEN THE Frontend_App SHALL show the permission-denied state for that screen.
5. WHEN a server error such as `role_in_use`, `escalation_not_allowed`, or `role_name_taken` is returned, THE Frontend_App SHALL show the error text in plain text on the screen or form that sent the request, and SHALL keep the user's entered input. IF the error code is not recognized, THEN THE Frontend_App SHALL show a generic error text.
6. WHEN the user activates suspend, remove, revoke, or delete, THE Frontend_App SHALL show a confirmation dialog that names the action and the target and offers confirm and cancel. THE Frontend_App SHALL NOT send the request until the user confirms, and SHALL send no request if the user cancels.
7. THE Frontend_App SHALL disable each permission checkbox for a code the caller does not hold, and SHALL show visible text next to it that states the caller does not hold that permission.
8. THE Frontend_App SHALL load the permission code list from `GET /permissions` and hard-code only the four Enforced_Permission codes for navigation. IF the `GET /permissions` request fails, THEN THE Frontend_App SHALL show the error state on the roles screen and SHALL NOT show permission checkboxes.
9. THE Frontend_App SHALL show every membership status as a visible text label, and SHALL NOT rely on colour alone to convey status.
10. THE Frontend_App SHALL use the terms "organization" and "Organization Membership" in all user-visible text, and SHALL NOT use "society" or "club".
11. WHILE a create, update, suspend, remove, revoke, delete, join, or accept request is in flight, THE Frontend_App SHALL disable the control that submitted it, so that one user action sends at most one request.

### Requirement 22: Navigation gating

**User Story:** As a member, I want to see only the actions I can use, so that the interface stays simple.

#### Acceptance Criteria

1. WHILE the current Organization is an Approved_Organization, THE Frontend_App SHALL show a "Members" link in the organization navigation.
2. WHILE the current Organization is not an Approved_Organization, THE Frontend_App SHALL NOT show the "Members" link in the organization navigation.
3. WHILE the caller lacks `members.view` in the current Organization, THE Frontend_App SHALL NOT render the Applications tab.
4. WHILE the caller lacks `team.invite` in the current Organization, THE Frontend_App SHALL NOT render the Invitations tab or the invite action.
5. WHILE the caller lacks `roles.manage` in the current Organization, THE Frontend_App SHALL NOT render the Roles tab.
6. WHEN the caller opens a URL for a screen whose required permission the caller lacks in the current Organization, THE Frontend_App SHALL render the permission-denied state in place of the screen content and SHALL NOT request that screen's protected data.
7. IF the caller's permissions are still loading when a protected URL is opened, THEN THE Frontend_App SHALL show a loading state and SHALL NOT show the protected screen content or the permission-denied state until the permissions have loaded.
8. IF loading the caller's permissions fails, THEN THE Frontend_App SHALL show an error state with a retry action and SHALL NOT render any permission-gated tab or action.
9. WHILE the caller holds `members.view` in the current Organization, THE Frontend_App SHALL show a "Pending applications" card on the organization home that links to the Applications tab and displays the current count of pending applications.
10. THE Joro_API SHALL enforce every permission on every protected operation regardless of what the Frontend_App shows or hides, and SHALL reject a request from a caller lacking the required permission without performing the operation.

### Requirement 23: Responsive layout and accessibility

**User Story:** As a member on a phone, I want the screens to work at 320 px, so that I can manage membership anywhere.

#### Acceptance Criteria

1. WHEN the viewport width is between 320 px and 1920 px inclusive, THE Frontend_App SHALL render each new screen with a document scroll width no greater than the viewport width, so that no horizontal scrolling is needed to reach any content or action.
2. THE Frontend_App SHALL render every interactive action target (button, link, menu item, checkbox, select, and icon button) on each new screen with a height of at least 40 px and a width of at least 40 px.
3. WHEN a dialog opens, THE Frontend_App SHALL move keyboard focus to the first focusable element inside the dialog within 100 ms, and SHALL keep the dialog within the viewport at widths from 320 px to 1920 px, scrolling the dialog body vertically when its content exceeds the viewport height.
4. WHEN a dialog closes, THE Frontend_App SHALL return keyboard focus to the element that opened it. IF that element is no longer in the page, THEN THE Frontend_App SHALL move focus to the main content region of the screen.
5. WHILE a dialog is open, THE Frontend_App SHALL keep keyboard focus inside the dialog when the user presses Tab or Shift+Tab, and SHALL close the dialog when the user presses Escape.
6. WHILE the viewport width is below 768 px, THE Frontend_App SHALL render each member as a stacked item. WHILE the viewport width is 768 px or more, THE Frontend_App SHALL render each member as a row. THE Frontend_App SHALL produce both layouts from a single DOM tree per member, with no duplicated member elements in the DOM.
7. THE Frontend_App SHALL produce zero `vitest-axe` violations of any impact level in the automated tests for each new shared component and each new screen, including its loading, empty, error, and permission-denied states.

### Requirement 24: Backend and database test coverage

**User Story:** As a reviewer, I want automated tests for every rule, so that a regression is caught.

#### Acceptance Criteria

1. THE Matrix_Test SHALL run every new route against each of these 14 personas: anonymous, non-member, pending, rejected, left, removed, suspended, owner, administrator, treasurer, event manager, member, only-X (holds only permission X), and all-but-X (holds every permission except X).
2. THE Matrix_Test SHALL compute expected results from the permission catalog and `TEMPLATES`, and SHALL include at least one allow row and at least one deny row for each Enforced_Permission.
3. THE Matrix_Test SHALL run every route against one organization in each of the `pending`, `rejected`, and `suspended` statuses, and SHALL fail if any response body differs from the corresponding spec-04 response body for that status.
4. THE test suite SHALL request every endpoint that takes an ID using the ID of an object owned by a foreign organization, and SHALL fail unless the response is a 404 identical in body and headers (excluding request-specific identifiers and timestamps) to the 404 for a nonexistent ID, and the database snapshot of the affected tables is unchanged afterward.
5. THE test suite SHALL include at least one test for each escalation, self-change, mass-assignment, and ignored-claim case listed in the design document, and SHALL fail if a listed case has no test.
6. THE test suite SHALL include one test for each of the five last-owner concurrency races, and SHALL include a Hypothesis state machine that runs at least 100 examples of random interleavings and asserts that every organization retains exactly one active owner after each step.
7. THE test suite SHALL include at least one test for each of these invitation cases: expiry, reuse, wrong account, demoted inviter, case-insensitive email match, unconfirmed email, revoke, simultaneous accept (exactly one accept succeeds), and token absence from logs and audit records.
8. THE test suite SHALL include migration tests that verify constraints, triggers, RLS, privileges, seeding, and backfill, and that verify the database refuses an owner row in each of the five non-active statuses.
9. THE test suite SHALL include Hypothesis tests that fail when the catalog, templates, or state table in code differs from the corresponding content in the design documents or in the SQL migrations.
10. THE test suite SHALL run database tests only against the database named by `JORO_TEST_DATABASE_URL` through `tests/db_guard.py`. IF `JORO_TEST_DATABASE_URL` is unset or resolves to the hosted Supabase project, THEN THE guard SHALL abort the test run before opening any connection and SHALL report the reason.
11. WHEN the full suite runs, THE existing 577 backend tests and 193 frontend tests SHALL pass, and the only permitted edits to existing tests SHALL be: adding `permission` to `KINDS`, adding the new API files to the `no-product-routes` exclusion list, and adding the members link to the app-shell fixture.
12. IF a route in the route table lacks an access kind or a permission attribute, THEN THE route-table test SHALL fail and SHALL name the offending route.

### Requirement 25: Frontend tests

**User Story:** As a reviewer, I want automated frontend tests for the new screens, so that UI behavior stays correct.

#### Acceptance Criteria

1. THE frontend test suite SHALL include, for each shared component introduced by this spec, at least one Vitest and React Testing Library test per documented variant (including default, disabled, loading, and error variants where the component defines them), and each test SHALL fail if that variant's rendered output or accessible role and name changes.
2. THE frontend test suite SHALL include Vitest and React Testing Library tests for each new screen that cover its loading, empty, error, permission-denied, and populated states, with at least one test per state.
3. THE frontend test suite SHALL include tests showing that navigation items and routes for a protected area are hidden or redirected for a user who lacks the required permission in the active organization, and are shown for a user who has it.
4. THE frontend test suite SHALL include, for each form introduced by this spec, tests that submit at least one invalid input per Zod validation rule and verify that a field-level error message is shown, that the form is not submitted to the API, and that the entered values are preserved.
5. THE frontend test suite SHALL include tests for the one-time link that verify the link is shown once after creation, is not shown again after dismissal or reload, and that a failed copy action shows an error indication.
6. THE frontend test suite SHALL include tests for the accept page that cover a valid token, an expired token, an already-used token, an invalid token, and an API failure. Each case SHALL verify the displayed outcome and that no sensitive token value appears in the page text.
7. THE frontend test suite SHALL include a test that renders each new screen at a 320 px viewport width and verifies that the document's horizontal scroll width does not exceed its client width.
8. THE frontend test suite SHALL include a test that verifies every interactive element on each new screen has a rendered target size of at least 40 px by 40 px.
9. THE Playwright suite SHALL include one end-to-end flow that runs these steps in order: a signed-in user applies to join an approved organization, a member holding `members.manage` approves the application, a member holding `roles.manage` creates a role, assigns that role to the new member, and attempts to delete the role while it is assigned. The flow SHALL verify that the deletion is blocked, that an error indication is shown, and that the role and its assignment remain.
10. THE Playwright suite SHALL run the flow from criterion 9 at a 320 px viewport width and verify that no horizontal scrolling occurs at any step.
11. WHERE the test database is available, THE Playwright suite SHALL also run the flow from criterion 9 against the real FastAPI backend with no mocked API responses.
12. IF the test database is not available, THEN THE Playwright suite SHALL skip the real-backend run with a reported skip reason and SHALL NOT report it as passed.

### Requirement 26: Documentation

**User Story:** As a maintainer, I want the documents to match the code, so that the spec stays the source of truth.

#### Acceptance Criteria

1. WHEN the membership and RBAC spec is implemented, THE Joro team SHALL update `docs/RBAC_MATRIX.md` so that it contains no Scanner role, lists the Member role, has an "Enforced now" column with a Yes or No value for every permission row, and records each of the hold rule, self rule, owner-role rule, and role-clearing rule as its own named entry.
2. WHEN the membership and RBAC spec is implemented, THE Joro team SHALL update `docs/API_PLAN.md` so that every route introduced by this spec is listed with its HTTP method, path, required permission, and the organization status values in which it is allowed.
3. WHEN the membership and RBAC spec is implemented, THE Joro team SHALL update `docs/DATABASE_SCHEMA.md` so that each of the following has its own entry: the six membership statuses with their allowed values, `joined_at`, invitation roles, permission columns, role deletion behavior, `subject_user_id`, `audit.append_internal`, and seeding on insert.
4. WHEN the membership and RBAC spec is implemented, THE Joro team SHALL update `docs/ORGANIZATION_STATUS_ACCESS.md`, `docs/SECURITY_BASELINE.md`, `docs/TEST_DATABASE.md`, and `docs/TRACEABILITY.md`, so that each file contains every change the design document lists for that file.
5. IF a document in `docs/` mentions the invitation link, THEN THE Joro team SHALL label that link "development simulation" at every mention in that document.
6. WHEN the Joro team finishes the documentation updates, THE Joro team SHALL confirm that every route, status value, permission, and rule named in criteria 1 to 4 matches the implemented code, and SHALL correct the document or the code for each mismatch found before the work is reported complete.

### Requirement 27: Review file and verdict

**User Story:** As a project supervisor, I want a clear review verdict, so that I know whether the spec is done.

#### Acceptance Criteria

1. THE Review_File SHALL contain these seven sections, each under its own heading: verdict, results table, new tests by file, requirement-to-test coverage, test environment, findings, and conditions.
2. THE Review_File SHALL present the verdict as exactly one of two values, PASS or BLOCKED, in the verdict section.
3. THE Review_File SHALL list in the results table one row per test suite run, with the passed, failed, and skipped counts for each row.
4. WHEN all ten verdict conditions in the design hold, THE Review_File SHALL state the verdict PASS.
5. IF any verdict condition fails, THEN THE Review_File SHALL state the verdict BLOCKED and name every failing condition by its number and description in the verdict section.
6. IF the Playwright real-API mode was not run, THEN THE Review_File SHALL record in the conditions section that it was not run and the reason it was not run.
7. THE Review_File SHALL confirm in the findings section that no dependency was added and that no applied migration file changed.
8. IF a dependency was added or an applied migration file changed, THEN THE Review_File SHALL name each added dependency or changed migration file in the findings section.
9. IF a requirement has no mapped test in the requirement-to-test coverage section, THEN THE Review_File SHALL list that requirement by number as unmapped.

### Requirement 28: Scope limits

**User Story:** As a project owner, I want a fixed scope, so that this stage delivers only the people layer.

#### Acceptance Criteria

1. THE Joro_API SHALL expose no route, database table, or permission-gated behavior for events, finance, documents, or payments that is added by this spec.
2. THE Joro_API SHALL store, return in role and permission responses, and count in permission totals each permission code marked "not enforced yet", and SHALL allow no request to succeed or be denied on the basis of such a code.
3. WHEN a user other than the Organization Owner sends `PATCH /organizations/{id}`, THE Joro_API SHALL reject the request, leave the organization unchanged, and return the same error that applied before this spec, regardless of any role or permission the user holds in that organization.
4. WHEN a person whose Organization Membership has status removed applies to join the organization, THE Joro_API SHALL return 409 `membership_removed` and create no new membership or application record.
5. WHILE a person's Organization Membership has status removed, THE Joro_API SHALL restore that membership only by accepting a new Invitation addressed to that person, and SHALL reject every other restoration path.
6. THE Joro team SHALL add no entry to `frontend/package.json` or `backend/pyproject.toml` dependencies and make no change to `package-lock.json` or `uv.lock` package versions in this spec.
