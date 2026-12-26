# RBAC Matrix

Status: design. Permission names are provisional until the Stage 1 catalog review (`REQUIREMENTS.md` section 9, items 5 and 8). Terms follow `GLOSSARY.md`.

Related: `ARCHITECTURE.md` sections 5 to 7, `API_PLAN.md`, `DATABASE_SCHEMA.md`.

## 1. Levels

| Level | Source of truth | Notes |
|---|---|---|
| Visitor | No token | Public routes only |
| Registered User | Valid JWT, `profiles.status = 'active'` | Own profile, own memberships, organization registration, join requests |
| Platform Administrator | `profiles.is_platform_admin` in the database | Only `/platform/...` routes. Not a member of any organization by default |
| Member | Active Organization Membership | Baseline rights below. No permission row needed |
| Core Team member / Organization Administrator | Active membership plus roles from `membership_roles` | Permissions are the union of the assigned roles |
| Organization Owner | `organization_memberships.is_owner` | Holds every catalog permission implicitly. Cannot be removed by others |

## 2. Permission catalog (provisional, 21 permissions)

| Code | Allows |
|---|---|
| `org.settings.manage` | Edit organization name, description, logo |
| `members.view` | List members and membership requests |
| `members.manage` | Approve, reject, suspend, reinstate, remove memberships |
| `team.invite` | Send and revoke core-team invitations |
| `roles.manage` | Create, edit, archive roles. Assign and revoke roles (subject to escalation rules) |
| `events.manage` | Create and edit events and ticket types, cancel own organization's events |
| `events.publish` | Publish an event |
| `registrations.view` | List registrations of the organization |
| `payments.verify` | View payment proofs, approve or reject, in the organization |
| `attendance.scan` | Scan tickets (check in) |
| `attendance.view` | View attendance lists and counts |
| `attendance.reverse` | Reverse a check-in |
| `finance.view` | View the cashbook, summary, categories, and approvals |
| `finance.record` | Create income and expense entries and categories |
| `finance.approve_expense` | Approve or reject an expense (not one's own) |
| `finance.adjust` | Create adjustment entries |
| `documents.upload` | Upload documents |
| `documents.manage` | Archive documents, change access level, view all documents |
| `documents.view_restricted` | View documents with access level `restricted` |
| `announcements.manage` | Create and archive announcements |
| `audit.view` | Read the organization's audit log |

Not permissions: ownership transfer (owner only), Platform Administrator actions (database flag), organization registration (any registered user).

## 3. Role templates (created on organization approval, editable except Owner)

| Permission | Owner (implicit) | Administrator | Event Manager | Treasurer | Scanner | Member (no role) |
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

An organization can change any template role except Owner, and can create more roles from the same catalog. The Treasurer template can record and adjust but cannot approve expenses, so the demonstration shows separation of duties with a second person.

## 4. Baseline rights without any permission

| Subject | Right | Condition |
|---|---|---|
| Registered User | Create organization registration | Email confirmed (APPROVED P-7) |
| Registered User | Request to join an approved organization | No existing active or pending membership |
| Registered User | Accept an invitation | Token valid and JWT email matches the invitation email |
| Member | Read published events, public organization data, `members` audience announcements, `members` access level documents | Active membership |
| Member | Register for a published event and cancel own registration | Active membership, capacity, ticket sales window |
| Member | Submit payment proof for own pending payment | Own registration |
| Member | Show own ticket | Own confirmed registration |
| Member | Leave the organization | Not the owner |

## 5. Escalation and ownership rules

1. A user may assign a role only if they hold every permission in that role. The Owner is exempt.
2. A user cannot assign roles to themselves or revoke their own roles (separation).
3. The Owner role cannot be assigned, created, edited, or archived through role routes.
4. A role editor cannot add a permission to a role that they do not hold themselves (Owner exempt).
5. A user cannot revoke or suspend a membership that holds permissions they lack, except the Owner (who can act on anyone but themselves).
6. Ownership transfer: owner only, to an active member, in one transaction (old `is_owner` false, new `is_owner` true, both audited). The organization always has exactly one owner.
7. Nobody can edit `profiles.is_platform_admin` through the API. There is no route that sets it.
8. Suspended and removed members resolve to an empty permission set.
9. Archived roles stop granting permissions at once (join excludes `archived_at IS NOT NULL`).

## 6. Resolution outcomes

| Situation | Result |
|---|---|
| No token or invalid token | 401 |
| Valid token, disabled profile | 403 `account_disabled` |
| Organization ID unknown, or caller not an active member | 404 |
| Member, permission missing | 403 `forbidden` |
| Organization `pending`, `rejected`, `suspended` | 403 `organization_not_operational` for members. 404 for non-members |
| Object ID exists in another organization | 404 |
| Separation-of-duties violation | 403 `self_approval_not_allowed` |

## 7. Test matrix requirements

For each permission in section 2: one allow test (a role holding only that permission succeeds on its endpoint) and one deny test (a member with all other permissions and not this one gets 403). For each organization-scoped endpoint: a non-member test (404) and a foreign-object test (404). A traceability script fails when any permission lacks either test.
