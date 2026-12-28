# Design Document: Membership, Invitations, and RBAC (05-membership-rbac)

## Overview

This spec adds the people layer on top of the tenancy delivered by `04-organization-tenancy`. That spec already created `organizations`, `organization_memberships`, `audit_logs`, the helper functions, and `app.transfer_ownership`. The user called that work "Stage 5". This spec extends those tables and adds six new ones. It does not duplicate any existing table.

What is delivered:

- **Membership lifecycle.** A signed-in user applies to an approved organization. A holder of `members.manage` approves or rejects. Members can be suspended, reinstated, removed, and can leave. Six states: `pending`, `active`, `rejected`, `suspended`, `left`, `removed`.
- **Invitations.** A holder of `team.invite` creates an email invitation with a 7-day expiry. The 32-byte token is stored only as a SHA-256 hash. The matching signed-in account accepts it once. There is no email sending. The link is shown once to the inviter and labelled "development simulation".
- **Roles and permissions.** A fixed catalog of 21 permissions. Five role templates (Owner, Administrator, Treasurer, Event Manager, Member) are copied into every organization. Organizations can create, rename, and delete custom roles and choose permissions only from the catalog.
- **Backend authorization.** A new `require_permission(code)` dependency resolves permissions from the database on every request. Escalation rules, last-owner protection, and audit are enforced inside the database transaction as well, so a Python defect cannot bypass them.
- **Frontend.** Members list with status filters, applications, invitations, and a roles and permissions editor in the Official Blue theme. Navigation hides what the caller cannot use, while the backend still enforces everything.

Out of scope: events, finance, documents, payments, and any enforcement of the "not enforced yet" permissions.

### How the existing code shapes this design

These findings from inspecting the repository drive the choices below.

| ID | Finding | Consequence |
|---|---|---|
| F-1 | `test_app_role_is_limited_and_columns_are_restricted` asserts `app_authenticated` has no UPDATE on `organization_memberships.status` or `is_owner`, and no DELETE or TRUNCATE on the tenancy tables. | Every membership state change goes through a `SECURITY DEFINER` function, the same pattern as `app.transfer_ownership`. No new UPDATE grants. |
| F-2 | `audit.append()` requires the caller to be an active member or a Platform Administrator. An applicant or an invitee is neither. | Add `audit.append_internal()`, callable only from the new `SECURITY DEFINER` functions. It still derives the actor from the verified claims. |
| F-3 | The RLS session sets only `{"sub": ...}` in `request.jwt.claims`. | Nothing in the database can read an email or a role from the claims, which matches the rule "no roles or permissions in the JWT". The invitee email is read from `auth.users` inside the function. |
| F-4 | `profiles` RLS allows a user to read only their own row. | The member list and directory need `SECURITY DEFINER` read functions for display names and emails. |
| F-5 | `test_org_route_table.py` requires exactly one direct access kind per route, from a fixed `KINDS` set. | New kind `permission`. The test constant gains one entry. No existing assertion changes. |
| F-6 | `evaluate_access` in `access.py` is pinned to `ORGANIZATION_STATUS_ACCESS.md` by a test. | `access.py` is not changed. Permission routes run `operational_member` first, then check the permission. Suspended and pending organizations behave exactly as today. |
| F-7 | `frontend/src/lib/api/no-product-routes.test.ts` allows `/organizations` paths only in `organizations.ts` and `platform.ts`. | The new API modules are added to that exclusion list, as spec 04 did. |
| F-8 | `parsed_body` caps bodies at 4 KB. | Enough for every request in this spec (largest is a role with 21 codes, about 700 bytes). |
| F-9 | Test helpers insert organizations directly as the migration owner (`db_support.create_organization`). | Role templates are seeded by an `AFTER INSERT` trigger on `organizations`, so API-created and helper-created organizations both get them. Existing audit-count assertions stay valid because seeding writes no audit row. |

## Decisions

### User-approved decisions

| ID | Decision | Where it lands |
|---|---|---|
| U-1 | Six membership statuses. The CHECK is replaced. Owner must be active (kept). | Data Models, migration step 1 |
| U-2 | One owner per organization (`memberships_one_owner_idx`). The owner cannot leave, be removed, be suspended, or lose ownership except through `app.transfer_ownership`. | Last-owner protection |
| U-3 | `is_owner` is the authority. A locked Owner role row with all 21 permissions exists for display and cannot be assigned, edited, or deleted. | Data Models, role routes |
| U-4 | Reapply after rejection or leaving reuses the `(organization_id, user_id)` row. History lives in `audit_logs`. | `app.apply_for_membership` |
| U-5 | The 21 permission codes of `RBAC_MATRIX.md` are the catalog. Later-stage codes are marked "not enforced yet". The Scanner template is dropped. | Permission catalog |
| U-6 | No self role assignment or revocation. A user may assign a role or grant a permission only if they hold every permission in it. Only the Owner is exempt from the hold rule. | Escalation rules |
| U-7 | Member listing requires `members.view`. Plain members get a directory of display names only. | Routes, `app.member_directory` |
| U-8 | "Public organization" means `organizations.status = 'approved'`. No `is_public` column. | `app.apply_for_membership` |
| U-9 | Invitations: 7 days, 32-byte token, SHA-256 hash, single use, verified matching email, carries role IDs, no email sending, "development simulation" label. | Invitations |
| U-10 | Role deletion is a hard delete only when no membership holds the role, otherwise 409. Names are unique per organization, case-insensitive. Template roles other than Owner are editable and deletable. | Role functions |
| U-11 | Lock the organization's membership rows `FOR UPDATE` in a fixed order, plus a trigger backstop for the last-owner rule. | Concurrency |
| U-12 | Database tests use `JORO_TEST_DATABASE_URL`, local only, through `tests/db_guard.py`. | Testing Strategy |
| U-13 | The frontend extends `members_desktop` and `members_mobile` with shared components for invitations and roles. | Frontend |

### Design decisions made here

| ID | Decision | Reason |
|---|---|---|
| D-1 | All writes are `SECURITY DEFINER` functions in schema `app`. Each one takes the membership lock, checks the organization is `approved`, checks the caller's permission with `app.has_permission`, applies the escalation rules, writes the change, and writes the audit row. | F-1. The permission check must happen under the lock, or a request that lost its permission a moment ago could still succeed. |
| D-2 | Python also checks the permission before reading the body (`require_permission`). | Keeps the existing order: 401, then 404 for non-members, then 403, then body validation. The database check is the second, authoritative one. |
| D-3 | Permission set resolution is one function, `app.my_permission_codes(org)`. Python and the database functions both call it. | One source of truth. The owner returns all 21 codes from the catalog table, not from `role_permissions`. |
| D-4 | Role templates are seeded when an organization row is inserted, not at approval. `RBAC_MATRIX.md` and `DATABASE_SCHEMA.md` section 6 say "on approval". | Test helpers and the API insert organizations as `pending`. Seeding at insert needs no extra hook, and a backfill covers existing rows. Pending organizations cannot use roles anyway. |
| D-5 | `membership_roles` rows are deleted on revocation. `DATABASE_SCHEMA.md` 4.9 planned `revoked_at` history. | U-10 allows a hard delete of a role when no membership holds it. Revoked history rows would block that through the foreign key. History is in `audit_logs` (`DATABASE_SCHEMA.md` D-03). |
| D-6 | A member's roles are deleted when the membership becomes `left`, `removed`, or `rejected`. Suspension keeps them, and a suspended member resolves to no permissions. | A reapplicant must not return with old privileges. Reinstatement restores a suspended member. |
| D-7 | An invitation stores role IDs in a child table. The inviter must hold every permission of each role at creation and again at acceptance. If not, acceptance returns the uniform 404. | Stops a demoted inviter's old invitation from granting privileges. |
| D-8 | Acceptance reads the invitee email and its confirmation from `auth.users` for the caller, not from a parameter. | F-3. The email cannot be supplied by the client. |
| D-9 | `permissions.is_enforced` is a boolean column. Four codes are enforced now: `members.view`, `members.manage`, `team.invite`, `roles.manage`. | The UI labels the rest "not enforced yet". Flipping the flag in a later spec is a data update, and no code changes. |
| D-10 | `org.settings.manage` stays "not enforced yet". `PATCH /organizations/{id}` stays owner-only. | F-6 and the existing tests pin it. See Open questions. |
| D-11 | Applying to join is `POST /membership-applications` with `{slug}`, not `POST /organizations/{id}/memberships`. | The public view hides organization IDs, and a non-member cannot resolve one. The slug is public data. |
| D-12 | `access.py` and `ORGANIZATION_STATUS_ACCESS.md` are not changed. | F-6. |
| D-13 | The pure Python modules `rbac/transitions.py` and `rbac/escalation.py` are test oracles and the source of the generated docs tables. Runtime logic lives in SQL only. | One runtime implementation, no drift, and the property tests compare SQL against the oracle. |

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        NAV[AppShell nav + PermissionGate]
        PAGES[Members, Applications, Invitations, Roles, Join, Accept]
        API[API_Client + TanStack Query]
        NAV --> PAGES --> API
    end
    subgraph FastAPI
        RL[rate_limit] --> AU[authenticated]
        AU --> MB[member] --> OM[operational_member]
        OM --> RP[require_permission code]
        RP --> PB[parsed_body]
        PB --> SV[MembershipService / RoleService / InvitationService]
        SV --> RE[RbacRepository]
        SV --> ER[db error mapper]
    end
    subgraph PostgreSQL
        FN[app.* SECURITY DEFINER functions]
        TR[triggers: owner guard, transition guard, last owner, role guards]
        TB[(memberships, roles, role_permissions, membership_roles, invitations, audit_logs)]
        FN --> TB
        TB --> TR
    end
    API --> RL
    RE --> FN
```

Dependency order on a permission route: `rate_limit`, `authenticated`, `member` (404 for non-members), `operational_member` (403 `organization_not_operational`), `require_permission` (403 `forbidden`), then `parsed_body(after=<same permission dependency>)`. A foreign organization returns 404 before any body is read.

### Entity relationships

```mermaid
erDiagram
    organizations ||--o{ organization_memberships : has
    organizations ||--o{ organization_roles : has
    organizations ||--o{ organization_invitations : has
    permissions ||--o{ role_permissions : granted
    organization_roles ||--o{ role_permissions : holds
    organization_memberships ||--o{ membership_roles : has
    organization_roles ||--o{ membership_roles : assigned
    organization_invitations ||--o{ organization_invitation_roles : carries
    organization_roles ||--o{ organization_invitation_roles : referenced
    profiles ||--o{ audit_logs : subject
```

New tables: `permissions`, `organization_roles`, `role_permissions`, `membership_roles`, `organization_invitations`, `organization_invitation_roles`. These are the names planned in `DATABASE_SCHEMA.md` sections 4.5 to 4.9. None exists yet. `organization_invitation_roles` is new because U-9 says an invitation carries several role IDs, and 4.5 planned a single `role_id`.

### Membership state machine

```mermaid
stateDiagram-v2
    [*] --> pending: apply
    pending --> active: approve
    pending --> rejected: reject
    rejected --> pending: reapply
    left --> pending: reapply
    active --> suspended: suspend
    suspended --> active: reinstate
    active --> removed: remove
    suspended --> removed: remove
    active --> left: leave
    pending --> active: accept invitation
    rejected --> active: accept invitation
    left --> active: accept invitation
    removed --> active: accept invitation
    [*] --> active: accept invitation (new row)
```

| Current status | Action | New status | Who |
|---|---|---|---|
| none | apply | `pending` | Any signed-in user, approved organization |
| `rejected`, `left` | apply (reapply) | `pending` | The same user |
| `pending` | approve | `active` | `members.manage` |
| `pending` | reject | `rejected` | `members.manage` |
| `active` | suspend | `suspended` | `members.manage` |
| `suspended` | reinstate | `active` | `members.manage` |
| `active`, `suspended` | remove | `removed` | `members.manage` |
| `active` | leave | `left` | The member, not the owner |
| any except `active`, `suspended` | accept invitation | `active` | The invited account |
| `suspended` | apply, accept invitation | no change | 409 `membership_suspended` |
| `removed` | apply | no change | 409 `membership_removed` |
| `active` | apply, accept invitation | no change | 409 `already_member` |
| `pending` | apply | no change | 409 `application_pending` |

Every other pair is rejected with 409 `invalid_transition`. A trigger enforces the same pairs on `UPDATE OF status` (backstop).

## Components and Interfaces

### Backend modules

| Path | Purpose | New or changed |
|---|---|---|
| `supabase/migrations/20250101000300_membership_rbac.sql` | Schema, functions, seeds, grants | New |
| `backend/app/rbac/catalog.py` | `PERMISSION_CODES` (21), `ENFORCED_CODES`, `TEMPLATES`, `PermissionCode` Literal | New |
| `backend/app/rbac/transitions.py` | Pure state table and 
ext_status(current, action)` (test oracle, docs source) | New |
| `backend/app/rbac/escalation.py` | Pure `can_grant`, `can_manage_role`, `can_act_on` (test oracle) | New |
| `backend/app/rbac/errors.py` | Maps database error codes to `AppError` | New |
| `backend/app/rbac/repository.py` | `RbacRepository`. Bound-parameter calls to the `app.*` functions and read queries | New |
| `backend/app/rbac/schemas.py` | Request models (`extra="forbid"`), response models, mappers | New |
| `backend/app/rbac/service.py` | `MembershipService`, `RoleService`, `InvitationService` | New |
| `backend/app/api/memberships.py`, `roles.py`, `invitations.py` | Routers | New |
| `backend/app/auth/tenancy.py` | Add `require_permission`, `PermissionContext`, and the module-level permission dependencies | Changed (additive) |
| `backend/app/organizations/repository.py` | `MembershipLookupRow` and `_TENANT_LOOKUP` also return `membership_id` and `user_id` | Changed (additive) |
| `backend/app/organizations/schemas.py` | `OrganizationContext` gains `membership_id` and `user_id` with defaults | Changed (additive) |
| `backend/app/factory.py` | Include the three routers under `/api/v1` | Changed |
| `backend/app/audit/service.py` | Unchanged. New actions are written by the SQL functions | Unchanged |

### Permission dependency

```python
# backend/app/auth/tenancy.py (additions)
PERMISSION_ATTR = "__permission__"

@dataclass(frozen=True)
class PermissionContext(OrganizationContext):
    permissions: frozenset[str] = frozenset()

def require_permission(code: PermissionCode) -> Callable[..., Awaitable[PermissionContext]]:
    @mark_access_kind("permission")
    async def _dependency(
        ctx: Annotated[OrganizationContext, Depends(operational_member)],
        session: Annotated[AsyncSession, Depends(get_rls_session)],
    ) -> PermissionContext:
        codes = await RbacRepository().my_permission_codes(session, ctx.organization_id)
        if code not in codes:
            raise AppError(403, "forbidden", "Access denied.")
        return PermissionContext(**asdict(ctx), permissions=frozenset(codes))

    setattr(_dependency, PERMISSION_ATTR, code)
    return _dependency

# One object per code, so FastAPI caches it and parsed_body(after=...) reuses it.
MEMBERS_VIEW = require_permission("members.view")
MEMBERS_MANAGE = require_permission("members.manage")
TEAM_INVITE = require_permission("team.invite")
ROLES_MANAGE = require_permission("roles.manage")
```

`my_permission_codes` runs `SELECT app.my_permission_codes(:organization_id)` and nothing is cached across requests. The `OrganizationContext` returned by `member` carries the membership ID, so the functions below can compare it with the target.

### HTTP routes

All paths are under `/api/v1`. Kind is the access kind the route table test sees. Rate-limit names follow `orgs.*`.

| Method and path | Kind | Permission | Body | Success | Route-specific errors |
|---|---|---|---|---|---|
| GET `/permissions` | `authenticated` | none | | 200 catalog | |
| POST `/membership-applications` | `authenticated` | none | `{slug}` | 201 application | 404 unknown or not approved, 409 `already_member`, `application_pending`, `membership_suspended`, `membership_removed` |
| GET `/me/membership-applications` | `authenticated` | none | | 200 own `pending` and `rejected` rows | |
| POST `/invitations/accept` | `authenticated` | none (matching verified email) | `{token}` | 200 `{organization_id}` | 403 `email_not_verified`, 404 
ot_found` for unknown, expired, revoked, used, wrong account, or inviter no longer allowed. 409 `already_member`, `membership_suspended` |
| GET `/organizations/{org}/me/permissions` | `member` | none | | 200 `{membership_id, is_owner, permissions[]}` | |
| GET `/organizations/{org}/directory` | `operational_member` | none | | 200 display names only | |
| GET `/organizations/{org}/memberships` | `permission` | `members.view` | query `status`, `core_team`, `limit`, `offset` | 200 page | 422 bad filter |
| POST `/organizations/{org}/memberships/{id}/decision` | `permission` | `members.manage` | `{decision}` | 200 membership | 403 `self_change_not_allowed`, `escalation_not_allowed`. 404 foreign ID. 409 `owner_protected`, `invalid_transition` |
| POST `/organizations/{org}/memberships/me/leave` | `operational_member` | none | empty | 200 membership | 409 `owner_protected` |
| PUT `/organizations/{org}/memberships/{id}/roles` | `permission` | `roles.manage` | `{role_ids}` | 200 membership | 403 `self_change_not_allowed`, `escalation_not_allowed`, `role_locked`. 404 foreign member or role. 409 `owner_cannot_hold_roles`, `membership_not_active` |
| GET `/organizations/{org}/roles` | `operational_member` | none | | 200 roles with permission codes | |
| POST `/organizations/{org}/roles` | `permission` | `roles.manage` | `{name, description?, permission_codes}` | 201 role | 403 `escalation_not_allowed`. 409 `role_name_taken`, `role_limit_reached` |
| PATCH `/organizations/{org}/roles/{id}` | `permission` | `roles.manage` | `{name?, description?, permission_codes?}` | 200 role | 403 `role_locked`, `escalation_not_allowed`. 404. 409 `role_name_taken` |
| DELETE `/organizations/{org}/roles/{id}` | `permission` | `roles.manage` | none | 204 | 403 `role_locked`, `escalation_not_allowed`. 404. 409 `role_in_use` |
| POST `/organizations/{org}/invitations` | `permission` | `team.invite` | `{email, role_ids}` | 201 invitation plus one-time `token` | 403 `escalation_not_allowed`, `role_locked`. 404 foreign role. 409 `invitation_exists`, `invitation_limit_reached` |
| GET `/organizations/{org}/invitations` | `permission` | `team.invite` | query `status`, `limit`, `offset` | 200 page, no tokens | |
| POST `/organizations/{org}/invitations/{id}/revoke` | `permission` | `team.invite` | empty | 200 invitation | 404. 409 `invalid_transition` |

Existing `POST /organizations/{org}/ownership-transfer` (kind `owner`) is unchanged and remains the only way ownership moves.

`GET /permissions` and the role routes read global or org-scoped rows under RLS. All other reads and every write call a `SECURITY DEFINER` function.

### Request and response models

Every request model uses `ConfigDict(extra="forbid")` and strict strings, as in `organizations/schemas.py`. A client cannot send `organization_id`, `user_id`, `status`, `is_owner`, `assigned_by`, `permission_id`, or any other field.

```python
PermissionCode = Literal[...]  # the 21 codes, generated from PERMISSION_CODES
RoleName = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=2, max_length=50), AfterValidator(_reject_nul)]

class ApplicationCreate(BaseModel):  slug: Slug
class MembershipDecision(BaseModel): decision: Literal["approve", "reject", "suspend", "reinstate", "remove"]
class MembershipRolesReplace(BaseModel): role_ids: list[UUID] = Field(max_length=5)   # unique, validated
class RoleCreate(BaseModel):  name: RoleName; description: Description = ""; permission_codes: list[PermissionCode] = Field(max_length=21)
class RoleUpdate(BaseModel):  name: RoleName | None = None; description: Description | None = None; permission_codes: list[PermissionCode] | None = None
class InvitationCreate(BaseModel): email: InviteEmail; role_ids: list[UUID] = Field(default_factory=list, max_length=5)
class InvitationAccept(BaseModel): token: Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9_-]{43}$")]
```

`InviteEmail` is a `StringConstraints` type that strips, lowercases, caps at 254 characters, and matches a simple `local@domain.tld` pattern. No dependency is added (the project has no `email-validator`). Duplicate role IDs or codes are a 422.

Response models are built only by mapper functions with an allow-list of fields, as in spec 04.

| Model | Fields |
|---|---|
| `PermissionModel` | `code`, `description`, `area`, `is_enforced` |
| `AccessModel` | `membership_id`, `is_owner`, `permissions` |
| `RoleModel` | `id`, 
ame`, `description`, `template_key`, `is_locked`, `permission_codes`, `member_count`, `created_at`, `updated_at` |
| `MembershipModel` | `id`, `user_id`, `display_name`, `email`, `status`, `is_owner`, `roles` (`id`, 
ame`), `requested_at`, `joined_at`, `status_changed_at` |
| `DirectoryEntry` | `display_name` only |
| `InvitationModel` | `id`, `email`, `status` (`expired` computed), `role_ids`, `expires_at`, `created_at`, `invited_by_display_name` |
| `InvitationCreatedModel` | `InvitationModel` plus `token`, `accept_path`, `delivery = "development_simulation"` |
| `ApplicationModel` | `id`, `organization_slug`, `organization_name`, `status`, `requested_at`, `decided_at` |
| `Page[T]` | `items`, `total`, `limit`, `offset` (limit at most 50) |

`MembershipModel.email` is present only because the caller holds `members.view`. `DirectoryEntry` never carries an email, an ID, or a status.

## Data Models

### Migration `20250101000300_membership_rbac.sql`

A new file. The two applied migrations are not edited. The file starts with a ROLLBACK NOTE block, like the first two.

#### Step 1. Extend `organization_memberships`

```sql
ALTER TABLE public.organization_memberships DROP CONSTRAINT memberships_status_chk;
ALTER TABLE public.organization_memberships ADD CONSTRAINT memberships_status_chk
  CHECK (status IN ('pending', 'active', 'rejected', 'suspended', 'left', 'removed'));
ALTER TABLE public.organization_memberships ADD COLUMN joined_at timestamptz NULL;
UPDATE public.organization_memberships
   SET joined_at = COALESCE(decided_at, created_at) WHERE status = 'active' AND joined_at IS NULL;
```

`memberships_owner_active`, `memberships_org_user_key`, `memberships_org_id_key`, `memberships_one_owner_idx`, and the existing triggers stay. Added:

| Object | Purpose |
|---|---|
| Trigger `memberships_transition_guard` (`BEFORE UPDATE OF status`) | Allows only the pairs in the state table. Raises `23514`. Fires after `memberships_owner_guard` (alphabetical), so an owner status change still reports the owner error first. |
| Trigger `memberships_set_joined_at` (`BEFORE INSERT OR UPDATE`) | Sets `joined_at = now()` when a row becomes `active` from `pending`, `rejected`, `left`, or `removed`, and on an `active` insert. Reinstatement keeps it. |
| Index `memberships_org_status_changed_idx (organization_id, status, status_changed_at DESC)` | Serves the list filters. |

`app_authenticated` gets no new column privileges on this table. `joined_at` is read through the existing SELECT grant.

#### Step 2. Extend `audit_logs`

```sql
ALTER TABLE public.audit_logs ADD COLUMN subject_user_id uuid NULL REFERENCES public.profiles(id);
CREATE INDEX audit_logs_subject_idx ON public.audit_logs (organization_id, subject_user_id, seq DESC)
  WHERE subject_user_id IS NOT NULL;
```

`subject_user_id` is the user whose membership or invitation changed, so a member's history is a single indexed query. `audit.append_internal(action, org, target_type, target_id, subject, request_id, metadata)` is new. It derives the actor from `app.current_user_id()`, sets `actor_type = 'user'`, skips the active-member check, and is not granted to `app_authenticated`. Immutability triggers, the secret-key trigger, and the 8 KB cap apply unchanged. The `audit_logs_select` policy is unchanged (`audit.view` is "not enforced yet").

#### Step 3. New tables

All new tables have RLS enabled and forced. `anon`, `authenticated`, and `PUBLIC` have no privileges. `app_authenticated` has SELECT only. There is no INSERT, UPDATE, or DELETE policy, so direct DML is denied by default. Every write goes through the functions in the next section.

**`permissions`** (global)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | `gen_random_uuid()` |
| `code` | text NOT NULL UNIQUE | CHECK `^[a-z_]+(\.[a-z_]+)+$` |
| `description` | text NOT NULL | Not empty |
| `area` | text NOT NULL | One of `organization`, `membership`, `team`, `roles`, `events`, `registrations`, `payments`, `attendance`, `finance`, `documents`, `announcements`, `audit` |
| `is_enforced` | boolean NOT NULL | Four codes `true` now |
| `sort_order` | smallint NOT NULL | Stable UI order |

Policy: SELECT `USING (true)`. The 21 rows are inserted by the migration.

**`organization_roles`**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `organization_id` | uuid NOT NULL | FK `organizations(id)` `ON DELETE RESTRICT` |
| 
ame` | text NOT NULL | CHECK 2 to 50 characters after `btrim` |
| `description` | text NOT NULL DEFAULT `''` | CHECK at most 200 |
| `template_key` | text NULL | CHECK in `owner`, `administrator`, `treasurer`, `event_manager`, `member` |
| `is_owner_role` | boolean NOT NULL DEFAULT false | CHECK `is_owner_role = (template_key = 'owner')` |
| `created_by` | uuid NULL | FK `profiles(id)`. Null for templates |
| `created_at`, `updated_at` | timestamptz | |

Constraints: `UNIQUE (organization_id, id)` (target of composite foreign keys). Unique index `(organization_id, lower(name))`. Unique `(organization_id, template_key)` where `template_key IS NOT NULL`. Partial unique `(organization_id) WHERE is_owner_role`. Trigger `roles_owner_locked`: UPDATE or DELETE of an owner-role row raises `23514`. Policy: SELECT `USING (app.is_active_member(organization_id))`.

**`role_permissions`**

PK `(organization_id, role_id, permission_id)`. Composite FK `(organization_id, role_id)` to `organization_roles(organization_id, id)` `ON DELETE CASCADE`. FK `permission_id` to `permissions(id)`. Trigger `role_permissions_owner_locked`: any change on an owner-role row raises `23514` unless the transaction-local setting `app.role_seed` is `on` (set only by the seeding function). The Owner row carries all 21 grants for display. Authority still comes from `is_owner`. Policy: SELECT for active members.

**`membership_roles`**

PK `(organization_id, membership_id, role_id)`. `assigned_by uuid NOT NULL` FK `profiles(id)`, `assigned_at timestamptz NOT NULL DEFAULT now()`. Composite FK `(organization_id, membership_id)` to `organization_memberships(organization_id, id)`. Composite FK `(organization_id, role_id)` to `organization_roles(organization_id, id)` `ON DELETE RESTRICT`. Trigger `membership_roles_guard` (`BEFORE INSERT`) rejects an owner role and a membership with `is_owner` (`23514`). Index `(organization_id, role_id)` for the "in use" check. Policy: SELECT when the row belongs to the caller's own membership, or the caller holds `members.view` or `roles.manage` (`app.can_see_membership_roles(org, membership_id)`).

**`organization_invitations`**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `organization_id` | uuid NOT NULL | FK `organizations(id)` `ON DELETE RESTRICT` |
| `email` | `extensions.citext` NOT NULL | CHECK length at most 254 and a single `@` |
| `token_hash` | char(64) NOT NULL UNIQUE | CHECK `~ '^[0-9a-f]{64}$'` |
| `status` | text NOT NULL DEFAULT `'pending'` | CHECK `pending`, `accepted`, `revoked`, `expired` |
| `invited_by` | uuid NOT NULL | FK `profiles(id)` |
| `created_at`, `expires_at` | timestamptz NOT NULL | CHECK `expires_at > created_at AND expires_at <= created_at + interval '7 days'` |
| `accepted_by`, `accepted_at`, `revoked_by`, `revoked_at` | nullable | CHECKs tie each pair to the matching status |

Constraints: `UNIQUE (organization_id, id)`. Partial unique `(organization_id, email) WHERE status = 'pending'`. Index `(organization_id, status, created_at DESC)`. Policy: SELECT `USING (app.has_permission(organization_id, 'team.invite'))`. Column grant: SELECT on every column **except `token_hash`**.

**`organization_invitation_roles`**

PK `(organization_id, invitation_id, role_id)`. Composite FKs to `organization_invitations(organization_id, id)` and `organization_roles(organization_id, id)`, both `ON DELETE CASCADE`. Trigger rejects an owner role. Same policy as invitations.

#### Step 4. Seeds

The catalog and templates below are inserted by the migration. `app.seed_role_templates(org)` creates the five roles with their grants and is called by the `organizations_seed_roles` `AFTER INSERT` trigger (`SECURITY DEFINER`, idempotent through `ON CONFLICT DO NOTHING`). A backfill loop runs it for every existing organization. Seeding writes no audit row.

### Permission catalog

| Code | Area | Enforced now | Allows |
|---|---|---|---|
| `org.settings.manage` | organization | no | Edit organization profile |
| `members.view` | membership | **yes** | List members, applications |
| `members.manage` | membership | **yes** | Approve, reject, suspend, reinstate, remove |
| `team.invite` | team | **yes** | Create, list, revoke invitations |
| `roles.manage` | roles | **yes** | Create, edit, delete roles. Assign and revoke roles |
| `events.manage` | events | no | Create and edit events |
| `events.publish` | events | no | Publish an event |
| `registrations.view` | registrations | no | List registrations |
| `payments.verify` | payments | no | Verify payment proofs |
| `attendance.scan` | attendance | no | Scan tickets |
| `attendance.view` | attendance | no | View attendance |
| `attendance.reverse` | attendance | no | Reverse a check-in |
| `finance.view` | finance | no | View the cashbook |
| `finance.record` | finance | no | Create income and expense entries |
| `finance.approve_expense` | finance | no | Approve or reject an expense |
| `finance.adjust` | finance | no | Create adjustment entries |
| `documents.upload` | documents | no | Upload documents |
| `documents.manage` | documents | no | Archive, change access level |
| `documents.view_restricted` | documents | no | View restricted documents |
| `announcements.manage` | announcements | no | Create and archive announcements |
| `audit.view` | audit | no | Read the audit log |

A role may hold "not enforced yet" codes today. They are stored, shown, and counted by the escalation rule like any other. They grant nothing until a later spec enforces them. The catalog never gains or loses a code.

### Role templates

| Template (`template_key`) | Permission codes |
|---|---|
| Owner (`owner`, locked) | All 21 |
| Administrator (`administrator`) | All 21 |
| Treasurer (`treasurer`) | `payments.verify`, `finance.view`, `finance.record`, `finance.adjust`, `documents.upload`, `documents.view_restricted` |
| Event Manager (`event_manager`) | `members.view`, `events.manage`, `events.publish`, `registrations.view`, `attendance.scan`, `attendance.view`, `documents.upload`, `announcements.manage` |
| Member (`member`) | none |

The Owner row is locked and its grants are for display. Administrator holds all 21 codes (as in `RBAC_MATRIX.md`). Treasurer deliberately lacks `finance.approve_expense`. The Member role has no permissions and is not assigned automatically. Every active member already has baseline rights without a role. `RBAC_MATRIX.md` section 3 is updated to remove the Scanner column and add the Member role as a row, and a test compares the doc table with `TEMPLATES`.

## Key Functions with Formal Specifications

All functions are `SECURITY DEFINER` with `SET search_path = pg_catalog, public`, revoked from `PUBLIC`, `anon`, and `authenticated`, and granted to `app_authenticated`. Each mutating function takes `request_id uuid` as its last argument so the audit row carries the request ID. Failures use `RAISE EXCEPTION '<code>' USING ERRCODE = 'P0001'`, except the missing permission, which uses `42501` (the convention of `app.transfer_ownership`).

### Shared preamble

Every mutating function begins the same way, in this order:

```sql
-- app.lock_membership_set(org): the single lock order used by every function and by transfer_ownership.
PERFORM 1 FROM public.organization_memberships m
 WHERE m.organization_id = org ORDER BY m.id FOR UPDATE;

-- then:
IF app.current_user_id() IS NULL THEN RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501'; END IF;
IF NOT app.org_is_approved(org) THEN RAISE EXCEPTION 'organization_not_operational'; END IF;
IF NOT app.has_permission(org, '<required code>') THEN RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501'; END IF;
```

The membership rows are the single lock class. Role changes, invitation changes, and membership changes all take it first, so two requests on one organization serialize and the lock order cannot deadlock. The permission check runs after the lock, so it sees committed state.

### Helper functions

| Function | Returns | Specification |
|---|---|---|
| `app.my_permission_codes(org)` | `text[]` | **Pre:** none. **Post:** empty unless the caller has an `active` membership in `org`. The owner gets every code in `permissions`. Others get the union of the codes of their roles. Never reads the claims beyond `sub`. |
| `app.has_permission(org, code)` | boolean | `code = ANY(app.my_permission_codes(org))` |
| `app.codes_of_membership(org, membership)` | `text[]` (internal, not granted) | Codes of the target, with the same rule. Used by the escalation check. |
| `app.role_codes(org, role)` | `text[]` (internal) | The role's codes. |
| `app.caller_can_grant(org, codes)` | boolean (internal) | `is_owner(caller) OR codes <@ my_permission_codes(org)` |
| `app.org_is_approved(org)` | boolean (internal) | `organizations.status = 'approved'` |
| `app.lock_membership_set(org)` | void (internal) | The lock statement of the shared preamble |
| `app.require_operational(org)`, `app.require_permission(org, code)` | void (internal) | Raise `organization_not_operational` or `forbidden` (`42501`) |
| `app.next_membership_status(current, decision)` | text (internal, immutable) | The state table. `NULL` when the pair is illegal. Also used by `memberships_transition_guard` |
| `app.inviter_still_allowed(org, invitation)` | boolean (internal) | The inviter has an `active` membership and is the owner or holds every code of every invited role |
| `app.can_see_membership_roles(org, membership)` | boolean | RLS helper for `membership_roles` |

### `app.apply_for_membership(slug, request_id)`

Returns `(membership_id uuid, status text)`.

- **Pre:** an authenticated caller.
- **Post:** the organization with that slug is `approved` (else 
ot_found`). With no row, a `pending` row exists for the caller. With a `rejected` or `left` row, the same row is `pending`, `requested_at = now()`, `decided_by` and `decided_at` are null. With a `pending`, `active`, `suspended`, or `removed` row, nothing changes and the matching 409 code is raised. One audit row `membership.requested` is written on success.
- Implementation: `INSERT ... ON CONFLICT (organization_id, user_id) DO UPDATE ... WHERE organization_memberships.status IN ('rejected','left') RETURNING ...`. No row returned means the existing status decides the error. The unique key makes concurrent applications by one user safe without a lock.

### `app.decide_membership(org, membership_id, decision, request_id)`

Returns the new `status`.

- **Pre:** caller holds `members.manage` (checked under the lock).
- **Check order:** target exists in `org` (else 
ot_found`), then `target.user_id <> caller` (`self_change_not_allowed`), then owner target with `suspend` or `remove` (`owner_protected`), then the transition is legal (`invalid_transition`), then for `suspend`, `reinstate`, `remove` the escalation rule (`escalation_not_allowed`).
- **Post:** the status moves along the table, `decided_by = caller`, `decided_at = status_changed_at = now()`. `reject` and `remove` also delete the target's `membership_roles`. The audit row (`membership.approved`, `.rejected`, `.suspended`, `.reinstated`, `.removed`) records `previous_status`, 
ew_status`, and any `role_ids` cleared.
- **Invariant:** after commit the organization still has exactly one active owner.

### `app.leave_organization(org, request_id)`

- **Pre:** the caller has an `active` membership.
- **Post:** `owner` caller: `owner_protected`, nothing changes. Otherwise status `left`, roles deleted, one audit row `membership.left`.

### `app.set_membership_roles(org, membership_id, role_ids, request_id)`

- **Pre:** caller holds `roles.manage`.
- **Check order:** target exists (
ot_found`), not the caller (`self_change_not_allowed`), target `active` (`membership_not_active`), target not the owner (`owner_cannot_hold_roles`), every role exists in `org` (
ot_found`), no role is the Owner role (`role_locked`).
- **Escalation:** let `added = desired \ current` and `removed = current \ desired`. For every role in `added ∪ removed`, `caller_can_grant(org, role_codes(role))` must be true (`escalation_not_allowed`). The Owner skips this.
- **Post:** the target's role set equals `role_ids`. One audit row per change: `membership.role_assigned`, `membership.role_revoked`, with `role_id`. No change writes nothing.

### Role functions

| Function | Extra checks beyond the preamble (`roles.manage`) | Post |
|---|---|---|
| `app.create_role(org, name, description, codes, request_id)` returns `uuid` | Every code is in the catalog. `caller_can_grant(org, codes)`. Fewer than 25 roles (`role_limit_reached`). Name free (`role_name_taken`) | Role and grants exist. Audit `role.created` with `permission_codes` |
| `app.update_role(org, role_id, name, description, codes, request_id)` | Role exists (
ot_found`). Not the Owner role (`role_locked`). Caller holds **every current code** of the role and every added code (`escalation_not_allowed`). New name free | Changes applied. Audit `role.updated` with `added_codes`, `removed_codes`, and `renamed` |
| `app.delete_role(org, role_id, request_id)` | Role exists. Not the Owner role. Caller holds every current code. No `membership_roles` row references it (`role_in_use`) | Role, grants, and pending-invitation links deleted. Audit `role.deleted` with `pending_invitations_affected` |

A role editor therefore cannot edit a role that holds a permission they lack, which covers "edit a role you do not manage". A role holding no permissions can be edited by any `roles.manage` holder.

### Invitation functions

| Function | Specification |
|---|---|
| `app.create_invitation(org, email, role_ids, token_hash, request_id)` returns `(id, created_at, expires_at)` | Preamble with `team.invite`. At most 5 roles, all in `org`, none the Owner role. `caller_can_grant` for each role. At most 50 pending invitations (`invitation_limit_reached`). First marks this email's stale pending invitations `expired`. A live pending invitation for the same email raises `invitation_exists`. `expires_at = now() + 7 days`. Audit `invitation.created` with `invitation_id` and `role_ids` (never the email or token) |
| `app.revoke_invitation(org, invitation_id, request_id)` | Preamble with `team.invite`. Invitation in `org` (
ot_found`). Status `pending` and not expired (`invalid_transition`). Sets `revoked`. Audit `invitation.revoked` |
| `app.accept_invitation(token_hash, request_id)` returns `(organization_id, membership_id)` | See the algorithm below |

### Read functions

| Function | Specification |
|---|---|
| `app.list_members(org, status, core_team, limit, offset)` | Requires `members.view`. Returns rows with `display_name` and `email` joined from `profiles` and `auth.users`, the role list, and `count(*) OVER ()`. Order `status_changed_at DESC, id` |
| `app.member_directory(org, limit, offset)` | Any active member of an approved organization. Returns `display_name` of active members only, sorted. No email, no ID |
| `app.my_applications()` | The caller's own `pending` and `rejected` rows with the organization slug and name |
| `app.list_invitations` | Not a function. A plain SELECT under RLS (no `token_hash` column) |

### Last-owner protection

The rule has three independent layers.

1. **Functions.** `decide_membership` and `leave_organization` refuse the owner (`owner_protected`). `set_membership_roles` refuses to give the owner roles. No function writes `is_owner`.
2. **Existing triggers, unchanged.** `memberships_owner_guard` rejects any status other than `active` for an owner row, rejects deleting it, and rejects `is_owner` changes outside `app.transfer_ownership`. The deferred `memberships_has_owner` trigger requires an active owner at commit.
3. **New backstop.** `memberships_transition_guard` is the only new membership trigger. `membership_roles_guard` blocks roles on the owner. A database test updates the owner row to each of the five other statuses as the migration owner and expects `23514` every time.

`app.transfer_ownership` already locks every membership row of the organization `ORDER BY id`. The new functions use the same lock, so a transfer and a removal that race are serialized. Whichever commits second sees the committed owner and fails cleanly, and the organization ends with one active owner.

## Algorithmic Pseudocode

### Escalation rule (test oracle in `rbac/escalation.py`, mirrored by SQL)

```python
def can_grant(actor_is_owner: bool, actor_codes: frozenset[str], role_codes: frozenset[str]) -> bool:
    return actor_is_owner or role_codes <= actor_codes

def can_manage_role(actor_is_owner, actor_codes, current_codes, added_codes) -> bool:
    # Edit, rename, or delete: hold what the role holds now and what is being added.
    return actor_is_owner or (current_codes | added_codes) <= actor_codes

def can_act_on(actor_is_owner, actor_codes, target_codes, same_user: bool) -> bool:
    # Suspend, reinstate, remove. Never on oneself, including for the owner.
    return (not same_user) and (actor_is_owner or target_codes <= actor_codes)
```

Preconditions: sets are finite subsets of the 21-code catalog. Postconditions: pure, no mutation. `can_grant` is monotone in `actor_codes`, and the owner returns `True` for every input.

### `app.decide_membership`

```sql
CREATE FUNCTION app.decide_membership(org uuid, membership uuid, decision text, request_id uuid)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  target public.organization_memberships%ROWTYPE;
  new_status text;
  cleared uuid[];
BEGIN
  PERFORM app.lock_membership_set(org);
  PERFORM app.require_operational(org);                    -- organization_not_operational
  PERFORM app.require_permission(org, 'members.manage');   -- 42501 forbidden

  SELECT * INTO target FROM public.organization_memberships m
   WHERE m.organization_id = org AND m.id = membership;
  IF NOT FOUND THEN RAISE EXCEPTION 'not_found'; END IF;
  IF target.user_id = caller THEN RAISE EXCEPTION 'self_change_not_allowed'; END IF;
  IF target.is_owner AND decision IN ('suspend', 'remove') THEN RAISE EXCEPTION 'owner_protected'; END IF;

  new_status := app.next_membership_status(target.status, decision);  -- NULL when illegal
  IF new_status IS NULL THEN RAISE EXCEPTION 'invalid_transition'; END IF;

  IF decision IN ('suspend', 'reinstate', 'remove')
     AND NOT app.caller_can_grant(org, app.codes_of_membership(org, target.id)) THEN
    RAISE EXCEPTION 'escalation_not_allowed';
  END IF;

  IF decision IN ('reject', 'remove') THEN
    WITH d AS (DELETE FROM public.membership_roles
                WHERE organization_id = org AND membership_id = target.id RETURNING role_id)
    SELECT COALESCE(array_agg(role_id), '{}') INTO cleared FROM d;
  END IF;

  UPDATE public.organization_memberships
     SET status = new_status, decided_by = caller, decided_at = now(), status_changed_at = now()
   WHERE organization_id = org AND id = target.id;

  PERFORM audit.append_internal('membership.' || app.decision_past_tense(decision), org,
            'membership', target.id, target.user_id, request_id,
            jsonb_build_object('previous_status', target.status, 'new_status', new_status,
                               'cleared_role_ids', COALESCE(cleared, '{}')));
  RETURN new_status;
END $$;
```

**Preconditions:** authenticated caller, `org` and `membership` are UUIDs. **Postconditions:** on return the row has 
ew_status`, exactly one audit row exists, and `app.org_owner_count(org) = 1`. On any exception the transaction rolls back, so no audit row and no partial change survive. **Loop invariants:** none (no loops).

### `app.accept_invitation`

```sql
-- caller email and confirmation come from auth.users, never from a parameter
SELECT lower(u.email), u.email_confirmed_at IS NOT NULL INTO caller_email, confirmed
  FROM auth.users u WHERE u.id = caller;
IF NOT confirmed THEN RAISE EXCEPTION 'email_not_verified' USING ERRCODE = '42501'; END IF;

SELECT organization_id INTO org FROM public.organization_invitations WHERE token_hash = p_hash;
IF NOT FOUND THEN RAISE EXCEPTION 'not_found'; END IF;

PERFORM app.lock_membership_set(org);
SELECT * INTO inv FROM public.organization_invitations
 WHERE organization_id = org AND token_hash = p_hash FOR UPDATE;

IF inv.status <> 'pending' OR inv.expires_at <= now()
   OR inv.email::text <> caller_email OR NOT app.org_is_approved(org)
   OR NOT app.inviter_still_allowed(org, inv.id) THEN
  RAISE EXCEPTION 'not_found';                 -- one outcome for every invalid case; nothing consumed
END IF;

-- membership row
SELECT * INTO mem FROM public.organization_memberships WHERE organization_id = org AND user_id = caller;
IF NOT FOUND THEN INSERT ... status 'active' RETURNING * INTO mem;
ELSIF mem.status = 'active'    THEN RAISE EXCEPTION 'already_member';
ELSIF mem.status = 'suspended' THEN RAISE EXCEPTION 'membership_suspended';
ELSE UPDATE ... SET status = 'active', decided_by = inv.invited_by, decided_at = now(), status_changed_at = now(); END IF;

INSERT INTO public.membership_roles (organization_id, membership_id, role_id, assigned_by)
  SELECT org, mem.id, ir.role_id, inv.invited_by
    FROM public.organization_invitation_roles ir WHERE ir.invitation_id = inv.id;

UPDATE public.organization_invitations SET status = 'accepted', accepted_by = caller, accepted_at = now() WHERE id = inv.id;
PERFORM audit.append_internal('invitation.accepted', org, 'invitation', inv.id, caller, request_id,
          jsonb_build_object('membership_id', mem.id, 'role_ids', role_ids));
```

`app.inviter_still_allowed` is evaluated against the inviter, not the caller. A caller whose email is not confirmed gets `403 email_not_verified` before any token lookup, so that answer reveals nothing about any token. Every later failure returns the same 
ot_found`.

**Postconditions:** an invitation is accepted at most once. A failed attempt leaves the invitation `pending`. The row lock makes two simultaneous acceptances serialize, and the second sees `accepted`.

### Token creation (Python)

```python
def new_invitation_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)                  # 43 characters, 256 bits
    return token, hashlib.sha256(token.encode("ascii")).hexdigest()
```

The service passes only the hash to `app.create_invitation`. The response carries `token` and `accept_path = "/invitations/accept#token=<token>"` once. The token is never logged, never put in `audit_logs`, and not readable again (the column grant excludes `token_hash`, and there is no token column).

### Error mapping

```python
_DB_CODES: Final[dict[str, tuple[int, str, str]]] = {
    "not_found": (404, "not_found", "Resource not found."),
    "organization_not_operational": (403, "organization_not_operational", "Organization is not operational."),
    "forbidden": (403, "forbidden", "Access denied."),
    "escalation_not_allowed": (403, "escalation_not_allowed", "You cannot grant permissions you do not hold."),
    "self_change_not_allowed": (403, "self_change_not_allowed", "You cannot change your own membership or roles."),
    "role_locked": (403, "role_locked", "This role cannot be changed."),
    "email_not_verified": (403, "email_not_verified", "Verify your email address first."),
    "owner_protected": (409, "owner_protected", "The organization owner cannot be changed this way."),
    "invalid_transition": (409, "invalid_transition", "That action is not allowed in the current status."),
    "role_in_use": (409, "role_in_use", "Members still hold this role."),
    "role_name_taken": (409, "role_name_taken", "A role with that name exists."),
    # ... remaining 409 codes from the route table
}
```

An unknown database error is re-raised and becomes the existing generic 500 envelope. SQLSTATE `42501` maps to `forbidden`. `23514` from a trigger backstop maps to 409 `invalid_transition` or `owner_protected` and is treated as a defect signal in logs.

## Example Usage

```python
# Route (backend/app/api/memberships.py)
@router.post("/organizations/{organization_id}/memberships/{membership_id}/decision",
             openapi_extra=_body_schema(MembershipDecision))
async def decide_membership(
    organization_id: str, membership_id: UUID,
    _limit: Annotated[None, Depends(rate_limit("members.decide", "write"))],
    ctx: Annotated[PermissionContext, Depends(MEMBERS_MANAGE)],
    body: Annotated[MembershipDecision, Depends(parsed_body(MembershipDecision, after=MEMBERS_MANAGE))],
    session: _Session,
) -> MembershipModel:
    return await MembershipService().decide(session, ctx, membership_id, body.decision)
```

```typescript
// frontend/src/lib/api/members.ts
export function useDecideMembership(organizationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (v: { membershipId: string; decision: Decision }) =>
      apiFetch<Membership>(`${orgPath(organizationId)}/memberships/${v.membershipId}/decision`,
        { method: "POST", body: { decision: v.decision } }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: organizationQueryKey(organizationId) }),
  });
}
```

```python
# Test (RBAC matrix cell)
resp = await api.post(f"/organizations/{org.id}/memberships/{target.id}/decision", treasurer,
                      {"decision": "suspend"})
assert resp.status_code == 403 and resp.json()["error"]["code"] == "forbidden"   # no members.manage
```

## Audit

Every mutation writes its audit rows inside the same transaction through `audit.append_internal`, so a rolled-back change leaves no row and a committed change always has one. Metadata holds IDs, statuses, role IDs, permission codes, and counts. It never holds an email, a token, a reason text, or a display name (the existing secret-key trigger and `AuditService` key list already reject `token`, `reason`, `email`).

| Action | Written by | Subject | Metadata keys |
|---|---|---|---|
| `membership.requested` | `apply_for_membership` | applicant | `previous_status`, `reapplied` |
| `membership.approved`, `.rejected`, `.suspended`, `.reinstated`, `.removed` | `decide_membership` | target | `previous_status`, 
ew_status`, `cleared_role_ids` |
| `membership.left` | `leave_organization` | caller | `previous_status`, `cleared_role_ids` |
| `membership.role_assigned`, `membership.role_revoked` | `set_membership_roles` | target | `role_id` |
| `role.created` | `create_role` | none | `role_id`, `permission_codes` |
| `role.updated` | `update_role` | none | `role_id`, `renamed`, `added_codes`, `removed_codes` |
| `role.deleted` | `delete_role` | none | `role_id`, `pending_invitations_affected` |
| `invitation.created`, `invitation.revoked` | invitation functions | none | `invitation_id`, `role_ids` |
| `invitation.accepted` | `accept_invitation` | acceptor | `invitation_id`, `membership_id`, `role_ids` |
| `organization.ownership_transferred` | existing function | new owner | unchanged |

Membership history ("keep history for membership and roles") is the ordered audit rows for a `subject_user_id` in an organization. The member's history is read through the new index. No history table is added.

## Frontend Design

### Routes and navigation

All routes are children of the existing `/organizations/:organizationId` layout, which already shows the status screen for organizations that are not `approved`.

| Route | Screen | Visible when |
|---|---|---|
| `/organizations/:id/members` | Members list (with `members.view`), otherwise the display-name directory | Every active member |
| `/organizations/:id/members/applications` | Applications (status `pending`) with approve and reject | `members.view` (actions need `members.manage`) |
| `/organizations/:id/members/invitations` | Invitations list, create, revoke | `team.invite` |
| `/organizations/:id/members/roles` | Roles and permissions editor | `roles.manage` |
| `/organizations/join` | Public organization list with "Apply to join", plus "Your applications" | Any signed-in user |
| `/invitations/accept` | Accept an invitation. Reads `#token=` from the fragment | Any signed-in user |

`AppShell` adds a "Members" link when the current organization is `approved`. The section tabs inside the members area show only the entries the caller may use. The route elements also wrap their content in `PermissionGate`, which renders `PermissionDeniedState` when the caller types a URL they lack the permission for. That is a convenience only. A direct API call without the permission still returns 403.

The caller's access comes from `GET /organizations/{org}/me/permissions`, cached under `["organizations", orgId, "access"]`. It is invalidated after any mutation on the roles screen, and re-fetched when any call returns 403 `forbidden`, so a revoked permission removes the navigation item without a reload.

`/organizations` gains a "Join an organization" button. `OrganizationHomeRoute` gains one "Pending applications" summary card linking to the applications tab (the `organization_dashboard` "Pending applications, Needs review" tile), shown with `members.view`. No other dashboard content changes.

### Stitch mapping (Official Blue)

| Stitch screen | Maps to |
|---|---|
| `members_desktop` header, "Invite member" button, tabs, member rows, "Showing N of M", "Page x of y" | `PageHeader` with the invite action (`team.invite`), `SectionTabs`, `MemberList`, a count line, previous and next paging |
| `members_desktop` tabs "Active members", "Core team", "Pending invites" | Filter chips `Active`, `Core team` (active members holding a role), `Suspended`, `Left`, `Removed`, `Rejected`. Pending invitations are the Invitations tab |
| `members_mobile` stacked member cards | The same `MemberList` markup. One DOM tree. A CSS grid turns each item into a row from 768 px |
| `organization_dashboard` "Pending applications" tile | The summary card above |
| Invitations and roles editor | No Stitch screen exists (U-13). Built from the same shared components and tokens |

### Shared components

New files under `frontend/src/components/rbac/`. Each is built from the existing primitives (`Button`, `Card`, `Input`, `Select`, `AlertDialog`, `Form`) and the existing states.

| Component | Purpose |
|---|---|
| `SectionTabs` | 
av` with `aria-label="Members sections"` and `aria-current`. Wraps at narrow widths, no horizontal scroll |
| `FilterChips` | Single-select group of buttons with `aria-pressed`, 40 px minimum height |
| `MemberList`, `MemberItem` | `ul` of items. Name, status badge, role chips, joined date, and an actions menu. Email shown only when present in the response. Long values use `break-words` |
| `PermissionChecklist` | Grouped checkboxes by `area`. Each shows the description and a "Not enforced yet" badge when `is_enforced` is false. Codes the caller does not hold are disabled with an explanation (a hint only, the backend decides) |
| `ConfirmDialog` | `AlertDialog` for suspend, remove, revoke, and delete. Names the consequence |
| `CopyOnceField` | Shows the invitation link once after creation, a copy button, and the label "Development simulation: no email was sent". The link disappears when the dialog closes |
| `PermissionGate` | Renders children when the access query allows, otherwise nothing or `PermissionDeniedState` |
| `MembershipStatusBadge` | Tones in `status-badge.tsx`: `pending` warning, `active` success, `rejected` error, `suspended` neutral, `left` neutral, `removed` error |

### Data layer

`frontend/src/lib/api/members.ts`, `roles.ts`, `invitations.ts`, `permissions.ts`, `public.ts` use `apiFetch` and the query key prefix `["organizations", organizationId, ...]`. Zod schemas for the role form (
ame` 2 to 50 characters, codes taken from the fetched catalog) and the invitation form (email, up to 5 roles) live in `lib/rbac/schemas.ts`, validated on the client for feedback and again by the server. The permission codes are never hard-coded in the frontend. The catalog comes from `GET /permissions`. The sole exception is the four enforced codes used for navigation, held in one constant and covered by a test that compares it with the API response in the integration run.

### States and responsive rules

| Screen | Loading | Empty | Error | Permission denied |
|---|---|---|---|---|
| Members | `LoadingState` | "No members match this filter." with a clear-filter action | `ErrorState` with retry | `PermissionDeniedState` on 403 |
| Applications | same | "No applications are waiting." | same | same |
| Invitations | same | "No invitations yet." with the create action when allowed | same | same |
| Roles | same | not reachable (five templates exist) | same | same |
| Join | same | "No organizations are open for applications." | same | not applicable |
| Accept | spinner while posting | not applicable | "This invitation is not valid for your account." (one message for every 404) | email-not-verified screen with a link to the verification page |

At 320 px the page has no horizontal scroll, every action is at least 40 px high, dialogs fit the viewport, and the roles editor stacks the role list above the editor. Focus moves into dialogs and returns on close. Status never relies on colour alone, because each badge carries text.

## Correctness Properties

Each property is "for all" over the stated inputs and is covered by a named test group (see Testing Strategy).

### Property 1: Permissions come from the database

For any user and organization, the resolved permission set is empty unless the user has an `active` membership. For the owner it equals the catalog. For others it equals the union of the codes of their roles. Changing a role or membership in the database changes the next request's answer with no token change.

**Validates: Requirements 3.4, 16.1, 16.2, 16.3, 16.4, 16.5, 16.7, 22.7**

### Property 2: The catalog is closed

Every code stored in `role_permissions` exists in `permissions`, and the API rejects any code outside the 21 with 422. The catalog table equals `PERMISSION_CODES` and the `RBAC_MATRIX.md` table.

**Validates: Requirements 11.4, 11.5**

### Property 3: No privilege escalation

For every successful role create, update, delete, assign, revoke, or invitation by a non-owner actor, the codes involved are a subset of the actor's codes. A request that would break this returns 403 and changes nothing.

**Validates: Requirements 3.5, 8.5, 14.1, 14.2, 14.3, 14.4, 14.5, 14.6**

### Property 4: No self-change

No request changes the roles or status of the actor's own membership through the decision, roles, or invitation routes.

**Validates: Requirements 2.4, 3.7, 14.7**

### Property 5: Exactly one active owner

After every committed transaction each organization has exactly one membership with `is_owner` and status `active`, under any interleaving of leave, decision, role, and transfer requests.

**Validates: Requirements 4.2, 6.1, 6.3, 7.1, 7.2, 7.3**

### Property 6: Tenant isolation

For every new endpoint and every ID (membership, role, invitation) that belongs to another organization or does not exist, the response is the same 404 body and status as for a made-up ID, and the database is unchanged.

**Validates: Requirements 2.3, 13.9, 15.6, 17.2, 17.6, 24.4**

### Property 7: Invitation safety

A token yields at most one acceptance. Only the account whose confirmed email matches can accept. Expired, revoked, used, wrong-account, and inviter-demoted cases return the same 404, and none consumes the invitation.

**Validates: Requirements 7.5, 9.1, 9.4, 9.5, 9.9**

### Property 8: Role deletion safety

A role is deleted only when no `membership_roles` row references it. Otherwise 409 and no change.

**Validates: Requirements 13.6, 13.7**

### Property 9: One state machine

The set of legal `(status, action)` pairs is identical in the SQL function, the SQL trigger, the Python oracle, and `RBAC_MATRIX.md` or this design's table.

**Validates: Requirements 1.3, 1.4, 1.5, 1.6, 1.7, 2.1, 2.2, 2.5, 3.1, 3.2, 3.3, 5.1, 5.2, 5.4, 5.5**

### Property 10: Audit completeness

Every successful mutation writes at least one audit row in its transaction. A failed mutation writes none and changes nothing. No audit row contains an email, a token, or a hash.

**Validates: Requirements 4.3, 15.2, 20.1, 20.2, 20.6**

### Property 11: Fresh start after leaving

A membership that becomes `left`, `removed`, or `rejected` holds no roles.

**Validates: Requirements 2.2, 3.3, 4.1, 15.8**

### Property 12: Organization status rules hold

Permission and operational routes return 403 `organization_not_operational` for members and 404 for non-members when the organization is not `approved`. `ORGANIZATION_STATUS_ACCESS.md` still equals `evaluate_access`.

**Validates: Requirements 17.2, 17.3, 17.8, 24.3**

### Property 13: Templates are fixed and the Owner role is locked

Every organization has the five template roles whose grants equal `TEMPLATES`. The Owner role cannot be assigned, edited, or deleted, and the owner can never hold a role.

**Validates: Requirements 6.5, 12.1, 12.2, 12.4, 12.8, 13.8, 15.4**

### Property 14: No mass assignment

Any request body with a field outside its model returns 422 and changes nothing.

**Validates: Requirements 19.1**

### Property 15: Privacy of member data

A response to a caller without `members.view` contains no email, no user ID, and no membership ID of any other user.

**Validates: Requirements 19.3**

### Property 16: Invitation secrecy

`token_hash` is never selectable by `app_authenticated`, and no log line, audit row, or response after creation contains the token.

**Validates: Requirements 8.1, 10.4, 10.5**

## Error Handling

| Scenario | Condition | Response | Recovery |
|---|---|---|---|
| No token | Missing or invalid bearer | 401 `unauthenticated` | Sign in |
| Not a member, unknown organization | Path ID does not resolve | 404 
ot_found`, same body | None |
| Organization not approved | Member of a `pending`, `rejected`, or `suspended` organization | 403 `organization_not_operational` | Wait for the platform decision |
| Missing permission | Member lacks the code | 403 `forbidden` | Ask the owner for a role |
| Escalation | Actor lacks a code in the role or target | 403 `escalation_not_allowed` | Ask someone who holds it |
| Self change | Target is the actor | 403 `self_change_not_allowed` | Ask another administrator |
| Locked role | Owner role | 403 `role_locked` | None |
| Foreign or unknown object | Membership, role, or invitation outside the organization | 404 
ot_found` | None |
| Last owner | Owner leaves, is removed, or is suspended | 409 `owner_protected` | Transfer ownership first |
| Invalid transition | Action not legal from the current status | 409 `invalid_transition` | Reload |
| Role in use | Members hold the role | 409 `role_in_use` | Remove the role from members |
| Duplicate | Role name or live invitation exists | 409 `role_name_taken`, `invitation_exists` | Choose another |
| Reapply blocked | Status `active`, `pending`, `suspended`, `removed` | 409 `already_member`, `application_pending`, `membership_suspended`, `membership_removed` | None |
| Invalid invitation | Unknown, expired, revoked, used, wrong account | 404 
ot_found` | Ask for a new invitation |
| Email not confirmed | Caller accepts before confirming | 403 `email_not_verified` | Confirm the email |
| Bad input | Unknown field, unknown code, bad email | 422 | Fix the request |
| Rate limit | Too many writes | 429 with `Retry-After` | Wait |
| Backstop trigger fires | `23514` from a guard trigger | 409, logged as a defect signal | Report |

Concurrency conflicts do not need a retry. The membership lock queues the second request, which then sees committed state and fails with the matching 4xx. No deadlock is possible because every function takes the same lock first and every other lock after it.

## Testing Strategy

All backend database tests use `JORO_TEST_DATABASE_URL`, local only, through `tests/db_guard.py` and `tests/db_support.py`. The suite never touches the hosted Supabase project (`docs/TEST_DATABASE.md`). New helpers extend `tests/support_org.py` (`Api.role`, `Api.grant`, `Api.invite`, `Api.persona`). They do not replace anything.

### Test files

| File | Kind | Covers |
|---|---|---|
| `tests/unit/test_rbac_route_table.py` | unit | Every route in the three new routers has exactly one direct access kind, the right permission attribute, takes the organization ID from the path only, and appears in the RBAC matrix route list. A missing route fails the test |
| `tests/property/test_rbac_pure_properties.py` | Hypothesis | Property 2 (catalog equals doc), Property 3 and Property 4 (oracle), Property 9 (state table versus doc), Property 13 (templates versus doc), Property 14 (model fields), request model strictness |
| `tests/integration/test_rbac_migration_db.py` | DB | Constraints, triggers, RLS forced on all six new tables, no privileges for `anon` and `authenticated`, no write privilege for `app_authenticated`, `token_hash` not selectable, function privileges, seeding and backfill, `memberships_transition_guard`, owner row refused each of five statuses, `membership_roles_guard`, no secret in audit, existing helper functions unchanged |
| `tests/integration/test_rbac_matrix_db.py` | HTTP and DB | The full RBAC matrix |
| `tests/integration/test_rbac_isolation_db.py` | HTTP and DB | Cross-organization attempts for every new endpoint |
| `tests/integration/test_rbac_escalation_db.py` | HTTP and DB | Privilege escalation and mass assignment |
| `tests/integration/test_rbac_owner_db.py` | HTTP and DB | Last-owner protection, including concurrency |
| `tests/integration/test_rbac_invitations_db.py` | HTTP and DB | Expiry, reuse, wrong account, inviter demoted, token secrecy |
| `tests/integration/test_rbac_membership_db.py` | HTTP and DB | Apply, reapply, decisions, leave, directory privacy, audit and history |
| `tests/integration/test_rbac_stateful_db.py` | Hypothesis state machine | Random sequences keep Property 5, Property 8, Property 11 |

### Full RBAC matrix

The matrix is generated from one table, so a new route cannot be skipped. Personas:

| Persona | Setup |
|---|---|
| anonymous | no token |
| non-member | signed in, no row |
| pending, rejected, left, removed, suspended | a membership with that status |
| owner | `is_owner` |
| administrator, treasurer, event manager, member | the template roles |
| only-X | a custom role holding exactly the endpoint's required code (allow test) |
| all-but-X | a custom role holding every other code, not the required one (deny test) |

The expected result is computed from the catalog and `TEMPLATES`, not typed by hand: anonymous 401, non-member and any non-active status 404, a persona holding the required code 2xx, an active member without it 403. Each of the four enforced permissions has one allow row and one deny row, as `RBAC_MATRIX.md` section 7 requires. Every non-permission route (`GET /permissions`, apply, accept, leave, directory, roles list, access) gets its own expected-by-persona row. Each route is also run against `pending`, `rejected`, and `suspended` organizations. Members get 403 `organization_not_operational` and non-members 404, and the body of each equals the spec-04 body byte for byte (the 
ormalize()` helper of `support_org.py`).

### Cross-organization attempts

For every endpoint that takes an ID, a member of organization A with every permission (an owner) calls organization B's membership, role, and invitation IDs on A's path, and organization B's own path. The result must be the same 404 as a random UUID, with 
ormalize()` equal across all three, and the `Api.snapshot()` of both organizations unchanged. Also: a role of B in A's `role_ids` for role assignment and for invitation creation, a membership of B in a decision, an invitation of B in revoke, and acceptance of B's token by a user who is a member of A.

### Privilege escalation

| Attempt | Expected |
|---|---|
| Administrator assigns a role to themselves | 403 `self_change_not_allowed` |
| Member with `roles.manage` only assigns Administrator to another member | 403 `escalation_not_allowed` |
| Same actor creates a role with a code they lack | 403 `escalation_not_allowed` |
| Same actor edits, renames, or deletes a role holding a code they lack | 403 `escalation_not_allowed` |
| Actor adds a code they lack to a role they can edit | 403 |
| Actor removes a role holding codes they lack from someone | 403 |
| `members.manage` holder suspends an Administrator | 403 `escalation_not_allowed` |
| Anyone but the owner calls `ownership-transfer` | 403 `forbidden` |
| Administrator assigns the Owner role, edits it, deletes it | 403 `role_locked` |
| Any role is assigned to the owner membership | 409 `owner_cannot_hold_roles` |
| Body carries `is_owner`, `status`, `user_id`, `organization_id`, `assigned_by`, `permission_ids`, `token_hash`, or an unknown field | 422, database unchanged |
| JWT carries extra claims such as `roles`, `permissions`, `is_platform_admin` | Ignored. The result equals the same call without them |
| Permission revoked from the actor's role while a request is queued behind the lock | The queued request fails with 403 |
| A suspended actor with a still-valid token | 404 (non-active members do not resolve) |

### Last-owner protection

Single requests: the owner cannot leave (409), be removed or suspended through `decision` (403 `self_change_not_allowed` for self, 409 `owner_protected` when targeted by a delegate holding `members.manage` and every code), have a role assigned, or be demoted by any route. Direct SQL as the migration owner cannot move the owner row to any of the five other statuses, delete it, or flip `is_owner` (`23514` or `42501`). Concurrent requests, using `asyncio.gather` on separate connections:

| Race | Expected end state |
|---|---|
| Owner `leave` twice at once | Both 409. One active owner |
| Owner transfers to B while an administrator removes B | Exactly one request wins. If the transfer wins, the removal gets 409 `owner_protected`. If the removal wins, the transfer gets 409 `invalid_transfer_target`. One active owner either way |
| Owner transfers to B and B simultaneously transfers to C | One succeeds. The other gets 403 or 409. One active owner |
| Owner transfers to B while the owner leaves | The transfer wins and then `leave` is by a non-owner (succeeds), or `leave` fails first. One active owner |
| N parallel suspends and removes of the owner by delegates | All refuse. One active owner |
| Property test over random interleavings of five operation types | Property 5 holds after each committed step |

### Invitations

Expiry (advance by updating `expires_at` as the migration owner, since the clock cannot be mocked in the database): a 6-day-old invitation works, a 7-day-old one returns 404 and is not consumed. Reuse: a second acceptance returns 404 and no second membership or role row appears. Wrong account: another confirmed account returns 404 and the invitation stays `pending`. Email case difference is accepted (`citext`). An unconfirmed matching account gets 403 `email_not_verified`. Revoked returns 404. Inviter demoted or removed after creating returns 404. A role deleted after invitation is dropped from the grant. Two simultaneous acceptances: exactly one 200. A second pending invitation for the same email returns 409, and a new one is allowed after expiry or revocation. The audit rows hold no email, token, or hash. No response after creation contains the token. The access log and application logs captured during the test do not contain it.

### Frontend tests

Vitest and React Testing Library, with `vitest-axe` for accessibility checks, in `frontend/src/test/membership-ui.test.tsx` and `frontend/src/components/__tests__/rbac-components.test.tsx`:

- `MemberList`, `FilterChips`, `SectionTabs`, `PermissionChecklist`, `ConfirmDialog`, `CopyOnceField`, `PermissionGate`, and `MembershipStatusBadge` in each variant, with axe checks.
- The members screen for each state in the table above, and for a caller without `members.view` (directory only, no email).
- Navigation: tabs and the "Members" link hidden without the permission, shown with it. After a 403 `forbidden` the access query refetches and the item disappears.
- Forms: role form and invitation form validation. Disabled checkboxes for codes the caller lacks. Server errors (`role_in_use`, `escalation_not_allowed`, `role_name_taken`) shown in plain text.
- The invitation link appears once and not after the dialog closes. It carries the "development simulation" label.
- Accept page: token read from the fragment, removed from the address bar, one message for every 404.
- A layout test at 320 px width checks that no element overflows (`scrollWidth <= clientWidth`) and that each action target is at least 40 px.
- 
o-product-routes.test.ts` gets the five new API files added to its exclusion list.

**Playwright** (`frontend/e2e/membership-rbac.spec.ts`, one flow, mocked auth boundary and a stateful API fake in the default mode, real FastAPI in `playwright.integration.config.ts` mode, as `organization-tenancy.spec.ts` does): a second user opens the join screen and applies. The owner opens Members, then Applications, and approves. The owner opens Roles, creates "Membership Viewer" with `members.view`, and assigns it to the new member. The member reloads and sees the Members list with emails and no Roles tab. The owner then tries to delete the role and sees the "Members still hold this role" message. The flow ends with a 320 px viewport pass over the same screens with the overflow assertion. Direct API calls in the real mode check that the second user gets 403 on `roles` writes.

### Existing tests that must keep passing

The full current suite (577 backend tests with the database, 193 frontend tests) is the regression gate. The planned edits to existing files are additive only: `KINDS` in `test_org_route_table.py` gains `"permission"`, the exclusion list in 
o-product-routes.test.ts` gains the new API files, and the `app-shell` test fixture gains the members link when the organization is approved. No assertion is removed or weakened. If any existing test fails for a reason other than those three edits, the change is wrong and is fixed, not the test.

### Quality gates

Frontend 
pm run check` (lint, typecheck, format check, tests, build). Backend `ruff check`, `ruff format --check`, `mypy` strict, `pytest -rs` with the test database (no database test may skip). `python scripts/check-migrations.py`. `setup_test_db.py --recreate` applies all three migrations on an empty database. Secret scan in CI. 
pm audit` and lockfile diff to confirm no dependency changed.

## Documents to Update

| Document | Change |
|---|---|
| `docs/RBAC_MATRIX.md` | Remove the Scanner template and add Member as a row. Add the "Enforced now" column. Record the hold-every-permission rule for edit and delete of roles, the self rule, the owner-cannot-hold-roles rule, and "roles are cleared on leave, remove, reject". Add the list of enforced codes and the resolution outcomes for the new error codes. Section 5 item 9 (archived roles) becomes "deleted roles" |
| `docs/API_PLAN.md` | Replace the section 2.3 rows with the routes in this design. Record: apply by slug (`POST /membership-applications`), `me/permissions`, `directory`, `DELETE` role instead of archive, `PUT` roles, invitation list and revoke, accept. Add a "Delivered by `05-membership-rbac`" section like 2.9 |
| `docs/DATABASE_SCHEMA.md` | Update 4.4 (six statuses, `joined_at`, no direct UPDATE), 4.5 (several roles per invitation, 7-day maximum, `organization_invitation_roles`), 4.6 (`area`, `is_enforced`), 4.7 (hard delete, `template_key`, no `archived_at`), 4.8 (Owner row carries display grants), 4.9 (rows deleted on revoke, history in audit), 4.21 (`subject_user_id`, `audit.append_internal`), section 6 (templates seeded on insert), and add a "Delivered by `05-membership-rbac`" section with the function list |
| `docs/ORGANIZATION_STATUS_ACCESS.md` | Add the new routes to the route-kinds table (`permission` runs after `active_only`). The matrix itself does not change |
| `docs/SECURITY_BASELINE.md` | Add the escalation rules, the last-owner layers, the invitation token handling, and the "development simulation" label rule |
| `docs/TEST_DATABASE.md` | Update the test counts and add the new files. The setup steps are unchanged |
| `docs/TRACEABILITY.md` | Map the requirements of this spec to the test files |
| `docs/reviews/05-membership-rbac-REVIEW.md` | New. Verdict **PASS** or **BLOCKED** (below) |

### Review document and verdict

The review follows the layout of `04-organization-tenancy-REVIEW.md`: verdict, a results table (command and result for every gate), new tests by file, requirement-to-test coverage, test environment, findings, and conditions.

The verdict is **PASS** only when all of these hold. Any one failing makes it **BLOCKED**, with the failing item named.

1. The full backend suite passes with `JORO_TEST_DATABASE_URL` set and zero skipped tests.
2. All existing tests pass, and the only edits to existing test files are the three additive ones listed above.
3. The RBAC matrix covers every new route, every persona, and every enforced permission with one allow and one deny row.
4. Cross-organization tests cover every new endpoint and every ID type, with identical 404 bodies.
5. The escalation, mass-assignment, last-owner (including both concurrency groups), and invitation tests pass.
6. Frontend 
pm run check` passes, including the 320 px overflow test and the axe checks.
7. The Playwright flow passes in the mocked mode, and in the real mode if the test database is available. If the real mode was not run, the review says so as a condition.
8. The migration applies on an empty database, `check-migrations.py` passes, and no applied migration file changed (checked by `git diff --stat` on `supabase/migrations`).
9. The documents listed above are updated and agree with the code, and the doc-versus-code property tests pass.
10. No dependency was added.

## Performance Considerations

Every mutation locks all membership rows of one organization. A demo organization has tens to hundreds of members, so the lock covers a few hundred rows and lasts one short transaction. Different organizations never contend. If an organization reaches thousands of members, the lock can be narrowed to an advisory lock per organization without changing any function contract, because every function already goes through `app.lock_membership_set`. Permission resolution is one indexed query per request (`membership_roles` by membership, then `role_permissions`). Lists are paged with a limit of 50. The new indexes are listed in Data Models.

## Security Considerations

- **Tenant boundary.** The organization ID comes from the path only. Every new table has `organization_id`, composite foreign keys, and forced RLS. Every function takes the organization ID and filters by it, so a foreign ID cannot match.
- **Defense in depth.** FastAPI checks the permission first. The `SECURITY DEFINER` function checks it again under the lock. Triggers and RLS back both up.
- **No authority in the token.** The RLS session carries only `sub`. Roles, permissions, `is_owner`, and `is_platform_admin` are read from the database on every request.
- **Function safety.** Fixed `search_path`, bound parameters only, `REVOKE ... FROM PUBLIC, anon, authenticated`, explicit `GRANT` to `app_authenticated`. The functions rely on the migration owner bypassing RLS, the same assumption as spec 04 (D-11).
- **Remaining DB-level exposure.** The existing `organization_memberships_select` policy lets an active member read all membership rows of their organization through SQL. No route does that. The API returns other members only through functions that check `members.view` or return display names. The policy is not changed here because spec 04's tests pin it.
- **Invitation token.** 256 bits from `secrets`, hashed with SHA-256 (a high-entropy random value, so no salt or slow hash is needed), single use under a row lock, never logged or audited, delivered once, in a URL fragment so it does not reach server logs or `Referer` headers. The `accept` route is rate limited.
- **Account enumeration.** Creating an invitation does not reveal whether the email has an account. Acceptance gives one 404 for every invalid case.
- **Personal data.** Emails appear only in `organization_invitations` and in `members.view` responses. They are never in audit metadata or logs.
- **Mass assignment.** `extra="forbid"` on every request model, and no function parameter accepts a status, owner flag, or user ID of another person from the client except the path-derived membership ID, which the function re-resolves inside the organization.
- **Audit.** Append-only, written in the same transaction, actor from the verified claims.
- **Payments.** Not touched. Nothing in this spec mentions a payment provider.

## Dependencies

No new package. Backend: existing FastAPI, Pydantic v2, SQLAlchemy 2 async with asyncpg, pytest, Hypothesis, HTTPX. Frontend: existing React, React Router, TanStack Query, React Hook Form, Zod, Tailwind, shadcn/ui on Radix, Vitest, React Testing Library, `vitest-axe`, Playwright. Email validation uses a pattern, not `email-validator`. The database needs the extensions already enabled (`citext`, `pgcrypto` through `gen_random_uuid`). Code, schema, and UI say "organization", never "society" or "club", and the invitation link is labelled "development simulation".

## Open questions

These are the only points still ambiguous after the approved decisions. Each has a default that the tasks will follow unless you say otherwise.

1. **Should `org.settings.manage` be enforced now?** Default: no. `PATCH /organizations/{id}` stays owner-only because spec 04's tests and `ORGANIZATION_STATUS_ACCESS.md` pin that. The effect is that an Administrator cannot edit the organization profile yet. Enforcing it means changing that route's kind and the matrix tests.
2. **Can a `removed` person apply again?** Default: no (409 `membership_removed`). Only a new invitation can bring them back. U-4 allows reapplication only after rejection or leaving.
3. **Is the Member template assigned automatically on approval?** Default: no. Every active member has the baseline rights, and the Member role is an assignable label with no permissions.
4. **Should the "target holds permissions the actor lacks" rule of `RBAC_MATRIX.md` section 5 item 5 also cover suspend, reinstate, and remove?** Default: yes. U-6 names only the two role rules, but item 5 is already in the matrix and the design applies it. Without it, a `members.manage` holder could suspend an Administrator.
