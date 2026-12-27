# Design Document

## Overview

This design adds organization registration, platform approval, tenant resolution, the organization switcher, and the first tenant-scoped database tables to Joro. It builds on spec 03 (token verification, `authenticated`, `rate_limit`, `parsed_body`, the RLS session, the Error_Envelope, `/me` routes).

Core decisions:

- `organizations`, `organization_memberships`, `organization_categories`, and `audit_logs` are created by one new migration. All four have RLS enabled and forced.
- Creating an Organization_Application inserts the organization, the owner membership, and two audit rows in one transaction. A deferred constraint trigger guarantees no organization commits without exactly one active owner.
- The Tenant_Resolver reads the organization ID from the URL path only, loads the caller's membership and the organization in one query under RLS, and returns the same 404 for an invalid ID, an unknown organization, and a non-member.
- Access depends on one of six dependency kinds (`public`, `authenticated`, `member`, `operational_member`, `owner`, `platform_admin`). A route-table test enforces exactly one kind per route.
- Status rules live in three pure modules (`slug`, `transitions`, `access`). The database enforces the same rules with triggers and RLS, so a Backend defect cannot bypass them.
- Audit rows are written through `audit.append()` only. The function derives the actor from the RLS claims, not from its arguments.
- The Frontend adds an application form, an organization list, an organization switcher in the header, status screens, and a Platform Administrator review screen. The Current_Organization is a UI preference stored per user and sent only as a URL path segment.

### Status of open items

The requirements record OI-1 to OI-10 with recommendations. This design follows each recommendation as a working assumption. All ten are **assumed, pending user confirmation**.

| ID | Working assumption used in this design | Design sections affected |
|---|---|---|
| OI-1 | Spec stays `04-organization-tenancy`. Handoff items B1, B2, C2, C3, C5, D1 are updated in the task list. | Documentation deliverables |
| OI-2 | Approval creates no role templates. | Decision_Service |
| OI-3 | Members read the organization detail and `GET /me/organizations` in any status. Everything else needs `approved`. | Access rules, Tenant_Resolver |
| OI-4 | `GET /me/organizations` returns `is_platform_admin` as a navigation hint. | Routes, Frontend |
| OI-5 | Create the full `audit_logs` table and `audit.append()`. No read route. | Data Models, Audit |
| OI-6 | Cap of 3 `pending` applications per creator, enforced under an advisory lock. | Organization_Service |
| OI-7 | Form requires `currency`, prefilled `PKR` in the Frontend only. | Frontend |
| OI-8 | Ownership transfer function and route are delivered now. Tests insert the second membership through a fixture. | Ownership_Service |
| OI-9 | Slug is immutable. | Data Models |
| OI-10 | The Platform Administrator and the active owner can select audit rows of the owner's organization. | RLS |

### Deviations from `requirements.md` found during design

Each has a working assumption so the task list can proceed. The requirements need an amendment if the user accepts them.

| ID | Finding | Working assumption |
|---|---|---|
| D-1 | The application form needs a category list (Requirement 14.1), but no route returns categories. Category management is out of scope, a read route is not. | Add `GET /api/v1/organization-categories` (access kind `authenticated`, read limit). It returns `id`, `code`, and `label` of active rows. Requirement 16.5 and the route-table test include it. |
| D-2 | Requirement 16.2 applies the `rate_limit` dependency to every `GET`, but that dependency counts per user and the public routes have no user. | Public routes use no counter. The page size cap (50) and the platform edge limits bound abuse. The deviation is recorded in `docs/SECURITY_BASELINE.md`. |
| D-3 | Requirement 1.4 and 1.11 say "lowercase form". Unicode lowercasing maps `K` (Kelvin sign U+212A) to ASCII `k`, so a non-ASCII input would pass. | Normalization lowercases only the ASCII letters `A` to `Z`. Any other non-ASCII character fails the pattern. No trimming happens. The Frontend does the same. |
| D-4 | `slug` is `citext`, and PostgreSQL regex operators on `citext` are case-insensitive. A pattern check on the column would accept uppercase. | The CHECK constraints cast to `text` and add `slug::text = lower(slug::text)`. |
| D-5 | `INSERT ... RETURNING` on `organizations` needs the SELECT policy, and the creator is not a member yet. The owner membership INSERT policy also reads the new organization. | The Backend generates the organization UUID in Python and inserts without `RETURNING`. The membership INSERT policy calls `app.is_pending_creator(org)` (`SECURITY DEFINER`). The organization is read back after the membership exists. |
| D-6 | Deferred constraint triggers and the audit insert can fail at commit, which in FastAPI may happen after the response is sent. | Services run `SET CONSTRAINTS ALL IMMEDIATE` as the last statement of every write, so any failure raises inside the handler and becomes 500 or 409 before the response (Requirements 5.2, 12.4). |
| D-7 | Requirement 6.7 says "exactly one access dependency". `member` depends on `authenticated`, so a naive tree walk finds two. | Each kind dependency carries an `access_kind` attribute. The test counts kind-marked dependencies that are direct dependants of the route, and requires exactly one. |
| D-8 | `owner` routes (PATCH, transfer) must also return `organization_not_operational` (Requirements 7.5, 8.7, 9.3). | The `owner` kind includes the Operational_Guard. Order: member lookup, then guard, then owner check. A non-owner member of a pending organization gets 403 `organization_not_operational`. |
| D-9 | Requirement 8.3 says a target "with a membership in another Organization only" returns 404 and the caller as target returns 409. | Unknown user, foreign user, and non-active membership give 404. The caller gives 409 `invalid_transfer_target`. |
| D-10 | Public routes run without a user. The Backend needs a database role for them. | They run `SET LOCAL ROLE app_authenticated` with empty claims. `app_authenticated` has SELECT on `public.public_organizations` and, with no claims, RLS returns no rows from any table. This avoids a new login-role grant. A dedicated `app_public` role is the alternative if the user prefers it. |
| D-11 | The `SECURITY DEFINER` functions and the public view read tables with forced RLS. They work only if the function owner bypasses RLS. | Supabase's `postgres` role has `BYPASSRLS`. A migration test confirms the view and functions return rows under `app_authenticated`, and fails loudly when the owner does not bypass RLS. |
| D-12 | A Platform_Administrator who is not a member gets 404 on organization-scoped routes (`member` kind). | Platform_Administrators use `/platform` routes. Requirement 7.4's `decided_by` and `created_by` exposure applies to the platform list model. |

## Architecture

### Component diagram

```mermaid
flowchart LR
    subgraph Browser
        SW[Organization_Switcher + header]
        FORM[Application form]
        REV[Review screen]
        ORG[Org layout + status screen + settings]
        CUR[Current_Organization store]
        API[API_Client]
        SW --> CUR
        ORG --> API
        FORM --> API
        REV --> API
    end
    subgraph FastAPI
        RL[rate_limit]
        AU[authenticated]
        TR[Tenant_Resolver]
        OG[Operational_Guard]
        PA[platform_admin]
        OS[Organization_Service]
        DS[Decision_Service]
        WS[Ownership_Service]
        AS[Audit_Service]
        RS[RLS session]
        RL --> AU --> TR --> OG
        AU --> PA
        OS --> RS
        DS --> RS
        WS --> RS
        OS --> AS
        DS --> AS
        WS --> AS
    end
    subgraph PostgreSQL
        T[(organizations, memberships, categories, audit_logs)]
        F[app.is_active_member, app.is_platform_admin, audit.append, app.transfer_ownership]
        V[public.public_organizations view]
    end
    API -->|Bearer token, org ID in path| RL
    RS --> T
    RS --> F
    RS --> V
```

### Organization status lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: POST /organizations
    pending --> approved: approve
    pending --> rejected: reject (reason)
    approved --> suspended: suspend (reason)
    suspended --> approved: reinstate
    rejected --> [*]
```

### Request flow for an organization-scoped write

```mermaid
sequenceDiagram
    participant C as API_Client
    participant L as rate_limit
    participant A as authenticated
    participant T as Tenant_Resolver
    participant G as Operational_Guard
    participant B as parsed_body
    participant S as Service
    participant DB as PostgreSQL
    C->>L: PATCH /organizations/{id}
    L-->>C: 401 or 429
    L->>A: profile ensured, disabled check
    A->>T: SELECT org + caller membership (RLS)
    T-->>C: 404 uniform (invalid id, unknown, non-member)
    T->>G: Organization_Context
    G-->>C: 403 organization_not_operational
    G->>G: owner check, 403 forbidden
    G->>B: read and validate body
    B-->>C: 422
    B->>S: update name, description
    S->>DB: UPDATE ... WHERE id = :id (RLS + guard trigger)
    S->>DB: audit.append (if audited), SET CONSTRAINTS ALL IMMEDIATE
    S-->>C: 200 organization model
```

`parsed_body` gains an optional `after` argument naming the dependency it must follow (`parsed_body(Model, after=owner)`). The default stays `authenticated`, so `/me` routes do not change. A foreign organization therefore returns 404 for any body, including a malformed one.

### Design decisions

| Decision | Rationale |
|---|---|
| One migration with all four tables, helpers, and the public view | The tables reference each other. A single timestamped file keeps the rollback note in one place. |
| Organization UUID generated in Python (D-5) | Avoids a SELECT-policy exception for creators and keeps Requirement 10.3 exact. |
| SECURITY DEFINER helpers for policy checks | Policies on `organization_memberships` that query `organization_memberships` recurse. A definer helper with a fixed `search_path` breaks the recursion. |
| Ownership change only through `app.transfer_ownership()` | The Application_Role has no UPDATE privilege on `is_owner`. The function validates caller, status, and target itself. |
| `audit.append()` takes no actor argument | The actor is `app.current_user_id()`. The function accepts `actor_type = 'platform_admin'` only when `app.is_platform_admin()` is true. A Backend defect cannot forge another actor. |
| Decision uses `UPDATE ... WHERE id = :id AND status = :expected` | One statement is atomic. Zero rows means the state moved or the ID is unknown, and a follow-up SELECT chooses 409 or 404. |
| Advisory lock per creator for the pending cap | Two concurrent applications cannot both read count 2. The lock key is `hashtextextended(user_id::text, 0)`. |
| Pure `access.evaluate_access` | One table drives the guard, the docs table test, and the property test, so the three cannot drift. |
| Public routes read a view | Column set is fixed in SQL. A new column on `organizations` never leaks. |

## Components and Interfaces

### Backend

New and changed files under `backend/app/`:

| File | Purpose |
|---|---|
| `organizations/slug.py` | `normalize_slug`, `validate_slug`, `RESERVED_SLUGS`. Pure. |
| `organizations/transitions.py` | `Decision`, `TRANSITIONS`, `apply_decision(status, decision)`. Pure. |
| `organizations/access.py` | `evaluate_access(org_status, relation, kind)`. Pure. |
| `organizations/schemas.py` | Request and response models. |
| `organizations/repository.py` | SQL. Every method takes `organization_id` (Requirement 6.6). |
| `organizations/service.py` | `OrganizationService` (create, update, list mine, detail, categories), `DecisionService`, `OwnershipService`, `PublicService`. |
| `audit/service.py` | `AuditService.append(session, action, *, organization_id, target_type, target_id, actor_type, metadata)`. Calls `audit.append()`. |
| `auth/tenancy.py` | `member`, `operational_member`, `owner`, `platform_admin`, and `OrganizationContext`. |
| `auth/dependencies.py` (changed) | `parsed_body(model, after=authenticated)`. `access_kind` markers. |
| `api/organizations.py` | `/organizations` and `/me/organizations` routes. |
| `api/platform.py` | `/platform/organizations` routes. |
| `api/public.py` | `/public/organizations` routes. |
| `factory.py` (changed) | Include the new routers. |
| `core/errors.py` | No change. New codes are passed to `AppError`. |

No new Backend dependency.

### Slug module

```python
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9\-]{2,48}")           # used with fullmatch
RESERVED_SLUGS: frozenset[str]                              # same list as the migration

def normalize_slug(raw: str) -> str:
    return raw.translate(_ASCII_LOWER)                       # A-Z only (D-3)

def validate_slug(raw: str) -> str:                          # returns normalized slug
    s = normalize_slug(raw)
    if not SLUG_RE.fullmatch(s) or s in RESERVED_SLUGS: raise ValueError("invalid slug")
    return s
```

`fullmatch` is used because `$` in Python accepts a trailing newline. The reserved list is: `admin`, `api`, `app`, `assets`, `auth`, `dashboard`, `docs`, `events`, `forgot-password`, `health`, `help`, `joro`, `login`, `logout`, `me`, `new`, `null`, `organizations`, `platform`, `profile`, `public`, `reset-password`, `root`, `settings`, `sign-in`, `sign-up`, `signin`, `signup`, `static`, `support`, `undefined`, `verify-email`, `www`. A test parses the migration function body and asserts the Python set equals the SQL set.

### Transitions module

```python
Decision = Literal["approve", "reject", "suspend", "reinstate"]
TRANSITIONS: Mapping[Decision, tuple[Status, Status]] = {
    "approve": ("pending", "approved"), "reject": ("pending", "rejected"),
    "suspend": ("approved", "suspended"), "reinstate": ("suspended", "approved"),
}
REASON_REQUIRED = frozenset({"reject", "suspend"})
def apply_decision(current: Status, decision: Decision) -> Status | None: ...   # None = not permitted
```

### Access module and Operational_Guard

```python
Relation = Literal["owner", "member", "pending_member", "non_member", "platform_admin_non_member", "anonymous"]
Kind = Literal["status_readable", "active_only", "owner_active_only", "platform", "public"]

@dataclass(frozen=True)
class AccessResult:
    status: int                  # 200, 403, 404
    code: str | None             # None, "organization_not_operational", "forbidden"

def evaluate_access(org_status: Status, relation: Relation, kind: Kind) -> AccessResult
```

Rules (these are also the table in `docs/ORGANIZATION_STATUS_ACCESS.md`, Requirement 9.8):

| Relation | `status_readable` | `active_only` / `owner_active_only` |
|---|---|---|
| `anonymous` | 401 | 401 |
| `non_member`, `pending_member`, `platform_admin_non_member` | 404 | 404 |
| `member` or `owner`, status `approved` | 200 | 200 (`owner_active_only` for a non-owner: 403 `forbidden`) |
| `member` or `owner`, status `pending`, `rejected`, `suspended` | 200 | 403 `organization_not_operational` |
| Public routes | 200 for `approved`, 404 for any other status |

The guard dependencies call `evaluate_access` and raise the matching `AppError`. They never re-implement the rules.

### Tenant_Resolver (`auth/tenancy.py`)

```python
@dataclass(frozen=True)
class OrganizationContext:
    organization_id: UUID
    status: Status
    status_reason: str | None
    is_owner: bool
    membership_status: Literal["active"]

async def member(request, organization_id: str, ctx=Depends(authenticated), session=Depends(get_rls_session)) -> OrganizationContext
async def operational_member(ctx=Depends(member)) -> OrganizationContext
async def owner(ctx=Depends(member)) -> OrganizationContext        # guard first, then owner check
async def platform_admin(ctx=Depends(authenticated), session=Depends(get_rls_session)) -> AuthContext
```

- `organization_id` is a `str` path parameter. A non-UUID returns the same 404 as an unknown one (Requirement 6.3). It would otherwise return 422 from FastAPI.
- One query, run under RLS:

```sql
SELECT o.id, o.status, o.status_reason, m.is_owner
  FROM organizations o
  JOIN organization_memberships m
    ON m.organization_id = o.id AND m.user_id = app.current_user_id() AND m.status = 'active'
 WHERE o.id = :organization_id
```

- Zero rows raises `AppError(404, "not_found", "Resource not found.")`. All three failure cases and the non-active membership case share that exact call, so bodies differ only in `request_id`.
- Header, query, and body values named `organization_id` are never read by the resolver.
- `platform_admin` calls `SELECT app.is_platform_admin()` on every request and ignores token claims (Requirement 4.2). A false result raises `AppError(403, "forbidden", "Access denied.")`.
- Each of `authenticated`, `member`, `operational_member`, `owner`, `platform_admin` has `__access_kind__` set to its kind name. Public route functions are marked `public` by a no-op marker dependency `public_route`.

### Organization_Service

```python
async def create(session, user_id, body: OrganizationCreate, request_id) -> OrganizationRow
```

Steps, all in the one RLS transaction:

1. `SELECT pg_advisory_xact_lock(hashtextextended(:uid, 0))`.
2. `SELECT count(*) FROM organizations WHERE created_by = app.current_user_id() AND status = 'pending'`. Three or more raises `AppError(409, "pending_limit_reached", ...)`.
3. Load the category by `id` where `is_active`. Missing raises `RequestValidationError` with `loc = ("body", "category_id")`.
4. `INSERT INTO organizations (id, ...)` with a Python `uuid4()`, no `RETURNING`. A `UniqueViolation` on `organizations_slug_key` raises `AppError(409, "slug_taken", ...)`. The error message never includes the existing owner.
5. `INSERT INTO organization_memberships (organization_id, user_id, status, is_owner)` with `user_id = app.current_user_id()`.
6. `audit.append('organization.registered', ...)` and `audit.append('organization.owner_assigned', ...)`.
7. `SET CONSTRAINTS ALL IMMEDIATE` (D-6).
8. SELECT the organization joined to its category and return the model with `is_owner = true`.

An exception at any step rolls back the whole transaction because the RLS session is one `session.begin()` block (Requirement 5.2). A test hook (`OrganizationService(fail_after=...)`) injects failures after each step.

`update(session, ctx, body)` runs `UPDATE organizations SET name = COALESCE(:name, name), description = COALESCE(:description, description), updated_at = now() WHERE id = :organization_id`. The schema requires at least one field. No audit row is written for a settings change (Requirement 12 lists none); `DATABASE_SCHEMA.md` 4.2 lists "settings change" as an audit item, so this is recorded as a gap in the handoff notes.

### Decision_Service

```python
async def decide(session, admin_id, organization_id, body: DecisionRequest, request_id) -> OrganizationAdminRow
```

1. `apply_decision` is not used for a pre-check on its own. The service reads the current status with `SELECT status FROM organizations WHERE id = :id FOR UPDATE`. Missing returns 404.
2. `apply_decision(current, decision)` returning `None` raises `AppError(409, "invalid_transition", ...)`.
3. `UPDATE organizations SET status = :new, status_reason = :reason_or_null, decided_by = app.current_user_id(), decided_at = now(), updated_at = now() WHERE id = :id AND status = :current RETURNING ...`. Zero rows (a concurrent change) raises 409 `invalid_transition`. The `FOR UPDATE` makes the second admin wait and then see the new status. The guarded UPDATE remains as defense.
4. `audit.append('organization.<past tense>', actor_type 'platform_admin', metadata {previous_status, new_status, reason_length})`.
5. `SET CONSTRAINTS ALL IMMEDIATE`.

`reinstate` clears `status_reason`. `approve` stores `status_reason = NULL`; an optional `reason` for `approve` and `reinstate` contributes only to `reason_length` in the audit row and is not stored (the requirements store reasons only for `reject` and `suspend`).

### Ownership_Service

```python
async def transfer(session, ctx: OrganizationContext, body: TransferRequest, request_id) -> OrganizationRow
```

1. `body.new_owner_user_id == caller` raises 409 `invalid_transfer_target`.
2. `SELECT 1 FROM organization_memberships WHERE organization_id = :org AND user_id = :new AND status = 'active'`. No row raises 404.
3. `SELECT app.transfer_ownership(:org, :new)`.
4. `SET CONSTRAINTS ALL IMMEDIATE`.

`app.transfer_ownership(org uuid, new_owner uuid)` is `SECURITY DEFINER` with a fixed `search_path`. It:

- locks the organization's membership rows (`SELECT ... FOR UPDATE`),
- raises `forbidden` (SQLSTATE `42501`) unless the caller (`app.current_user_id()`) holds the active `is_owner` row, which covers the concurrent-transfer case (Requirement 8.6),
- raises unless the organization status is `approved`,
- raises unless the target holds an active membership,
- sets `app.ownership_change = 'on'` with `set_config(..., true)`, sets `is_owner = false` on the old row and `true` on the new row, in that order (the partial unique index is immediate), and
- calls `audit.append('organization.ownership_transferred', ...)` with `previous_owner_user_id` and `new_owner_user_id`.

The Backend maps `42501` to 403 `forbidden`.

### Public_Service

Reads `public.public_organizations` only. `GET /public/organizations?limit=&offset=` returns `limit` of at most 50 (default 50) ordered by `name, slug`. `GET /public/organizations/{slug}` normalizes the slug with `normalize_slug` and returns the row or the same 404 body as every other missing resource.

### Routes

| Route | Access kind | Limit | Body | Response |
|---|---|---|---|---|
| `POST /api/v1/organizations` | `authenticated` | write | `OrganizationCreate` | 201 `OrganizationModel` (`is_owner`, no `status_reason`) |
| `GET /api/v1/organization-categories` (D-1) | `authenticated` | read | none | list of `{id, code, label}` |
| `GET /api/v1/me/organizations` | `authenticated` | read | none | `{items: [{id, slug, name, status, is_owner}], is_platform_admin}` |
| `GET /api/v1/organizations/{organization_id}` | `member` | read | none | `OrganizationModel` or `OrganizationOwnerModel` |
| `PATCH /api/v1/organizations/{organization_id}` | `owner` | write | `OrganizationUpdate` | `OrganizationOwnerModel` |
| `POST /api/v1/organizations/{organization_id}/ownership-transfer` | `owner` | write | `OwnershipTransfer` | `OrganizationOwnerModel` |
| `GET /api/v1/platform/organizations?status=&limit=&offset=` | `platform_admin` | read | none | `{items: [OrganizationAdminModel]}` ordered by `created_at, id` |
| `POST /api/v1/platform/organizations/{organization_id}/decision` | `platform_admin` | write | `DecisionRequest` | `OrganizationAdminModel` |
| `GET /api/v1/public/organizations` | `public` | none (D-2) | none | `{items: [PublicOrganization]}` |
| `GET /api/v1/public/organizations/{slug}` | `public` | none (D-2) | none | `PublicOrganization` |

Rate limit names (at most 64 characters): `orgs.create`, `orgs.categories`, `orgs.mine`, `orgs.get`, `orgs.update`, `orgs.transfer`, `platform.orgs.list`, `platform.orgs.decide`.

The limiter dependency is declared at route level, so it still resolves before the tenant lookup and before the body is read.

### Schemas

```python
class OrganizationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=3, max_length=100)]
    slug: Annotated[str, AfterValidator(validate_slug)]                 # strict str, returns normalized
    category_id: UUID
    description: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, max_length=1000)]
    currency: Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Z]{3}\Z")]

class OrganizationUpdate(BaseModel):          # extra="forbid", at least one of the two fields
    name: ... | None = None
    description: ... | None = None

class DecisionRequest(BaseModel):             # extra="forbid"
    decision: Decision
    reason: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=500)] | None = None
    # model validator: reason required for reject and suspend

class OwnershipTransfer(BaseModel):           # extra="forbid"
    new_owner_user_id: UUID
```

Response models:

| Model | Fields |
|---|---|
| `OrganizationModel` | `id`, `slug`, `name`, `description`, `category_code`, `category_label`, `logo_path`, `currency`, `status`, `is_owner`, `created_at`, `updated_at` |
| `OrganizationOwnerModel` | `OrganizationModel` plus `status_reason` |
| `OrganizationAdminModel` | `OrganizationModel` without `is_owner`, plus `status_reason`, `created_by`, `decided_by`, `decided_at` |
| `PublicOrganization` | exactly `slug`, `name`, `description`, `category_code`, `category_label`, `logo_path` |

Mappers choose the model from the caller kind. They build every model field by field and never dump a row (Requirement 7.4).

### Supabase functions

| Function | Security | Purpose |
|---|---|---|
| `app.is_active_member(org uuid) RETURNS boolean` | DEFINER, `search_path = pg_catalog, public` | True when the current user has an active membership. |
| `app.is_active_owner(org uuid) RETURNS boolean` | DEFINER | True when that membership has `is_owner`. |
| `app.is_platform_admin() RETURNS boolean` | DEFINER | Reads `profiles.is_platform_admin` for the current user. |
| `app.is_pending_creator(org uuid) RETURNS boolean` | DEFINER | True when the organization has `created_by = current user` and `status = 'pending'`. Used only by the owner-membership INSERT policy (D-5). |
| `app.is_reserved_slug(s text) RETURNS boolean` | IMMUTABLE | Reserved list, used in the slug CHECK. |
| `app.transfer_ownership(org uuid, new_owner uuid)` | DEFINER | Described above. |
| `audit.append(...)` | DEFINER | Insert path for `audit_logs`. |

All are `REVOKE ALL FROM PUBLIC` and granted to `app_authenticated` only.

## Data Models

### Migration `supabase/migrations/20250101000200_organizations_tenancy.sql`

One file. It starts with the manual ROLLBACK NOTE (Requirement 2.12), enables `citext`, then creates objects in this order. It reuses `app.current_user_id()` from `20250101000100_profiles_auth.sql` and does not recreate it.

```sql
CREATE EXTENSION IF NOT EXISTS citext WITH SCHEMA extensions;   -- Supabase installs extensions here
CREATE SCHEMA IF NOT EXISTS audit;

CREATE TABLE public.organization_categories (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE CHECK (code ~ '^[a-z_]{2,30}$'),
  label text NOT NULL CHECK (char_length(btrim(label)) > 0),
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO public.organization_categories (code, label) VALUES
  ('arts','Arts and culture'), ('sports','Sports and recreation'), ('volunteer','Volunteer and service'),
  ('professional','Professional and academic'), ('community','Community'), ('other','Other');

CREATE TABLE public.organizations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug extensions.citext NOT NULL,
  name text NOT NULL,
  description text NOT NULL DEFAULT '',
  category_id uuid NOT NULL REFERENCES public.organization_categories(id),
  currency char(3) NOT NULL,
  status text NOT NULL DEFAULT 'pending',
  status_reason text NULL,
  logo_path text NULL,
  created_by uuid NOT NULL REFERENCES public.profiles(id),
  decided_by uuid NULL REFERENCES public.profiles(id),
  decided_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT organizations_slug_key UNIQUE (slug),
  CONSTRAINT organizations_slug_format CHECK (slug::text ~ '^[a-z0-9][a-z0-9-]{2,48}$'
        AND slug::text = lower(slug::text) AND NOT app.is_reserved_slug(slug::text)),   -- D-4
  CONSTRAINT organizations_name_len CHECK (char_length(name) BETWEEN 3 AND 100),
  CONSTRAINT organizations_description_len CHECK (char_length(description) <= 1000),
  CONSTRAINT organizations_currency_fmt CHECK (currency ~ '^[A-Z]{3}$'),
  CONSTRAINT organizations_status_chk CHECK (status IN ('pending','approved','rejected','suspended')),
  CONSTRAINT organizations_reason_len CHECK (status_reason IS NULL OR char_length(status_reason) BETWEEN 1 AND 500)
);
CREATE INDEX organizations_status_idx ON public.organizations (status);
CREATE INDEX organizations_category_idx ON public.organizations (category_id);
CREATE INDEX organizations_creator_status_idx ON public.organizations (created_by, status);

CREATE TABLE public.organization_memberships (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES public.organizations(id) ON DELETE RESTRICT,
  user_id uuid NOT NULL REFERENCES public.profiles(id),
  status text NOT NULL DEFAULT 'pending',
  is_owner boolean NOT NULL DEFAULT false,
  requested_at timestamptz NOT NULL DEFAULT now(),
  decided_by uuid NULL REFERENCES public.profiles(id),
  decided_at timestamptz NULL,
  status_changed_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT memberships_status_chk CHECK (status IN ('pending','active','suspended','removed')),
  CONSTRAINT memberships_owner_active CHECK (NOT is_owner OR status = 'active'),
  CONSTRAINT memberships_org_user_key UNIQUE (organization_id, user_id),
  CONSTRAINT memberships_org_id_key UNIQUE (organization_id, id)
);
CREATE UNIQUE INDEX memberships_one_owner_idx ON public.organization_memberships (organization_id) WHERE is_owner;
CREATE INDEX memberships_user_status_idx ON public.organization_memberships (user_id, status);
CREATE INDEX memberships_org_status_idx ON public.organization_memberships (organization_id, status);

CREATE TABLE public.audit_logs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
  organization_id uuid NULL REFERENCES public.organizations(id) ON DELETE RESTRICT,
  actor_user_id uuid NULL REFERENCES public.profiles(id),
  actor_type text NOT NULL CHECK (actor_type IN ('user','platform_admin','system')),
  action text NOT NULL CHECK (action ~ '^[a-z_]+\.[a-z_]+$'),
  target_type text NOT NULL,
  target_id uuid NULL,
  request_id uuid NULL,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (pg_column_size(metadata) <= 8192),
  CONSTRAINT audit_org_id_key UNIQUE (organization_id, id)
);
-- indexes: (organization_id, occurred_at DESC), (organization_id, action, occurred_at DESC),
--          (target_type, target_id), (actor_user_id, occurred_at DESC)
```

`audit_logs.actor_user_id` references `profiles(id)`. Profile rows are never deleted by this product (profiles cascade only when Supabase deletes the auth user), and the organization-side foreign keys carry no cascade.

### Triggers

| Trigger | Table and event | Behavior |
|---|---|---|
| `organizations_status_transition` | BEFORE UPDATE OF status | Allows `pending`→`approved`, `pending`→`rejected`, `approved`→`suspended`, `suspended`→`approved`. Any other change of `status`, including out of `rejected`, raises. |
| `organizations_immutable` | BEFORE UPDATE | Raises when `slug`, `created_by`, or `currency` changes. |
| `organizations_column_guard` | BEFORE UPDATE | Applies when `current_user = 'app_authenticated'`. A change of `status`, `status_reason`, `decided_by`, or `decided_at` requires `app.is_platform_admin()`. A change of `name`, `description`, or `logo_path` requires the old `status = 'approved'` and `app.is_active_owner(id)` (Requirement 9.3). |
| `memberships_owner_guard` | BEFORE UPDATE OR DELETE | Raises on a change of `is_owner` unless `current_setting('app.ownership_change', true) = 'on'`. Raises on a status change of an owner row away from `active` and on DELETE of an owner row. |
| `organizations_has_owner` | CONSTRAINT TRIGGER AFTER INSERT on `organizations`, DEFERRABLE INITIALLY DEFERRED | Raises when no owner row exists for the new organization at commit. |
| `memberships_has_owner` | CONSTRAINT TRIGGER AFTER UPDATE OR DELETE on `organization_memberships`, DEFERRABLE INITIALLY DEFERRED | Raises when the affected organization has no owner row at commit. |
| `audit_logs_no_secret_keys` | BEFORE INSERT | Rejects metadata that has any key (at any depth, case-insensitive) in `token`, `password`, `secret`, `signed_url`, `authorization`. Uses `jsonb_path_query` over all keys. |
| `audit_logs_immutable` | BEFORE UPDATE OR DELETE (row) and BEFORE TRUNCATE (statement) | Raises for every role, including the table owner. |

Test isolation for tables that reject DELETE and TRUNCATE: tests use unique slugs and UUIDs per test and never clean up `audit_logs`. A dedicated test database is dropped between CI runs. A superuser fixture may set `session_replication_role = replica` for local resets only.

### View

```sql
CREATE VIEW public.public_organizations AS
  SELECT o.slug::text AS slug, o.name, o.description, c.code AS category_code,
         c.label AS category_label, o.logo_path
    FROM public.organizations o JOIN public.organization_categories c ON c.id = o.category_id
   WHERE o.status = 'approved';
REVOKE ALL ON public.public_organizations FROM anon, authenticated, PUBLIC;
GRANT SELECT ON public.public_organizations TO app_authenticated;
```

The view is owned by the migration owner and is not `security_invoker` (D-10, D-11). It lists exactly the Public_Fields.

### Privileges

```sql
ALTER TABLE ... ENABLE ROW LEVEL SECURITY; ALTER TABLE ... FORCE ROW LEVEL SECURITY;   -- all four tables
REVOKE ALL ON organizations, organization_memberships, organization_categories, audit_logs
  FROM anon, authenticated, PUBLIC;
GRANT SELECT ON organization_categories, organizations, organization_memberships, audit_logs TO app_authenticated;
GRANT INSERT (id, slug, name, description, category_id, currency, status, created_by)
  ON organizations TO app_authenticated;
GRANT UPDATE (name, description, status, status_reason, decided_by, decided_at, updated_at)
  ON organizations TO app_authenticated;
GRANT INSERT (id, organization_id, user_id, status, is_owner) ON organization_memberships TO app_authenticated;
-- No INSERT/UPDATE/DELETE on audit_logs. No DELETE or TRUNCATE on any of the four.
```

`logo_path` is not writable by the Application_Role in this spec (logo upload is out of scope).

### RLS policies

| Table | Operation | Policy |
|---|---|---|
| `organizations` | SELECT | `app.is_active_member(id) OR app.is_platform_admin()` |
| | INSERT | `WITH CHECK (created_by = app.current_user_id() AND status = 'pending')` |
| | UPDATE | `USING (app.is_platform_admin() OR app.is_active_owner(id))`, `WITH CHECK` the same. The column guard trigger splits admin and owner columns. |
| `organization_memberships` | SELECT | `user_id = app.current_user_id() OR app.is_active_member(organization_id)` |
| | INSERT | `WITH CHECK (user_id = app.current_user_id() AND is_owner AND status = 'active' AND app.is_pending_creator(organization_id))` |
| `organization_categories` | SELECT | `true` (is_active filtering is done by the Backend query) |
| `audit_logs` | SELECT | `app.is_platform_admin() OR (organization_id IS NOT NULL AND app.is_active_owner(organization_id))` |

No UPDATE or DELETE policy exists on `organization_memberships` or `organization_categories`, and no INSERT, UPDATE, or DELETE policy exists on `audit_logs`, so RLS denies those even if a privilege slipped through.

`audit.append(action text, org uuid, target_type text, target_id uuid, actor_type text, request_id uuid, metadata jsonb)` is `SECURITY DEFINER`. It:

- sets `actor_user_id = app.current_user_id()`,
- accepts `actor_type = 'platform_admin'` only when `app.is_platform_admin()` is true, otherwise forces `'user'`,
- requires `organization_id` to be null only for actions the Backend marks platform-level (none in this spec), and
- inserts the row.

### Python models

Frozen dataclasses, matching spec 03: `OrganizationContext`, `OrganizationRow`, `OrganizationAdminRow`, `AuditEntry`. `Status = Literal["pending","approved","rejected","suspended"]`.

### TypeScript models

```ts
type OrganizationStatus = "pending" | "approved" | "rejected" | "suspended";
type MyOrganization = { id: string; slug: string; name: string; status: OrganizationStatus; is_owner: boolean };
type MyOrganizations = { items: MyOrganization[]; is_platform_admin: boolean };
type Organization = { id: string; slug: string; name: string; description: string; category_code: string;
  category_label: string; logo_path: string | null; currency: string; status: OrganizationStatus;
  is_owner: boolean; status_reason?: string | null; created_at: string; updated_at: string };
type PlatformOrganization = Omit<Organization, "is_owner"> & { created_by: string; decided_by: string | null; decided_at: string | null };
type Category = { id: string; code: string; label: string };
```

## Frontend design

New files under `frontend/src/`:

| File | Purpose |
|---|---|
| `lib/org/schemas.ts` | Zod: `organizationApplicationSchema` (mirrors 1.3 and 1.4), `settingsSchema`, `decisionSchema`. ASCII-only slug normalization (D-3). |
| `lib/org/reserved-slugs.ts` | Reserved list (mirror of the migration). |
| `lib/org/current-organization.ts` | `storageKey(userId)`, `resolveCurrentOrganization(storedId, items)`, `readStored`, `writeStored`. Pure except the storage calls. |
| `lib/org/paths.ts` | `orgPath(organizationId, suffix)` builds `/organizations/{id}/...`. The only helper that interpolates an ID. |
| `lib/api/organizations.ts` | TanStack Query hooks: `useMyOrganizations`, `useCategories`, `useOrganization`, `useCreateOrganization`, `useUpdateOrganization`. Keys start with `["organizations", organizationId, ...]`. |
| `lib/api/platform.ts` | `usePlatformOrganizations(status)`, `useDecideOrganization`. |
| `components/organization-switcher.tsx` | shadcn `Select` over `useMyOrganizations`. Shows name and status. |
| `components/organization-status-screen.tsx` | Status, reason (owner only), no operational navigation. |
| `components/ui/select.tsx`, `textarea.tsx` | shadcn components built on the installed `radix-ui` package. No new dependency. |
| `components/app-header.tsx` (changed) | Add the switcher, a link to `/organizations`, and the review link when `is_platform_admin`. |
| `routes/organizations.tsx` | List with loading, empty (call to action), error, and permission-denied states. |
| `routes/organization-new.tsx` | Application form. |
| `routes/organization-layout.tsx` | `/organizations/:organizationId`. Loads the detail, sets the Current_Organization, shows the status screen when status is not `approved`, otherwise renders `<Outlet />`. |
| `routes/organization-home.tsx` | Detail and, for the owner, the settings form. |
| `routes/platform-organizations.tsx` | Review screen. |
| `lib/auth/session-store.tsx` (changed) | Clear the Query cache and the Current_Organization when the user ID changes, not only on sign-out (Requirement 14.8). |

Routes added to `router.tsx` under `RequireAuth`: `/organizations`, `/organizations/new`, `/organizations/:organizationId` (layout) with a child index route, and `/platform/organizations`. The review route renders `PermissionDeniedState` when the API returns 403 `forbidden`. `is_platform_admin` only controls link visibility.

Behavior:

- **Form.** React Hook Form with `zodResolver`. `currency` defaults to `PKR`. Slug input lowercases ASCII as typed. A 409 `slug_taken` sets a field error on `slug` and keeps other values. A 409 `pending_limit_reached` shows an alert. A 201 shows the "pending review" confirmation and invalidates `["me","organizations"]`.
- **Switcher.** Lists `GET /me/organizations`. Selecting an item calls `writeStored`, removes cached queries for the previous organization (`queryClient.removeQueries({ queryKey: ["organizations", previousId] })`), and navigates to `orgPath(newId, "")`.
- **Current_Organization resolution.** `resolveCurrentOrganization(stored, items)` returns `stored` when it is in `items`, otherwise the first item's ID, otherwise `null`. Storage key: `joro.currentOrganization.<userId>`. Only the ID is stored.
- **Status screen.** The layout shows it when `status` is `pending`, `rejected`, or `suspended`, and also when any child request returns 403 `organization_not_operational` (the layout refetches the detail and re-renders). `status_reason` shows only when present in the response (owner).
- **Review screen.** Filter by status, table of `name`, `slug`, `category_label`, `created_at`, and buttons that match the allowed decisions for the row's status (derived from the same `TRANSITIONS` map copied into `lib/org/transitions.ts`). `reject` and `suspend` open an `AlertDialog` with a required reason textarea (1 to 500). Buttons disable while the mutation is pending. A 409 `invalid_transition` shows the Backend message and refetches the list.
- **Plain text.** Names, descriptions, and reasons render as React text nodes. No `dangerouslySetInnerHTML`.
- **Request shape.** `apiFetch` calls never set an organization header, query, or body field. The organization ID appears only inside the path built by `orgPath`.
- **Accessibility and layout.** Same pattern as spec 03: label per input, `aria-describedby` and `aria-invalid`, `shouldFocusError`, single column at 320 px, `min-w-0` and `truncate` in the switcher.
- **Terminology.** User-facing text says "organization", "Organization Owner", "Platform Administrator", and "cashbook" where relevant. No "society" or "club" outside demo seed data.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Prework found about 40 testable criteria. Reflection merged them: the slug rules (1.4, 1.11, 14.1) became Property 1. The forbidden-field checks (1.2, 6.9, 7.6, 8.5, 15.9) became Property 3. The status-access rules (6.5, 7.3, 9.1 to 9.4, 9.7, 11.3) split into the pure matrix (Property 5) and the uniform 404 (Property 6). The owner, transfer, and pending-cap checks (1.7, 2.5 to 2.7, 5.6, 8.1, 8.2) became the stateful Properties 8 and 9. The audit checks (12.1 to 12.3, 12.7, 12.8, 3.9) became Property 10.

### Property 1: Slug validation matches the reference rule

For any string `s`, the Backend `validate_slug` and the Frontend slug schema both accept `s` if and only if the ASCII-lowercased form of `s` fully matches `[a-z0-9][a-z0-9-]{2,48}` and is not a Reserved_Slug. When accepted, the result is the ASCII-lowercased form. Any string containing a non-ASCII character, whitespace, or a trailing newline is rejected.

**Validates: Requirements 1.4, 1.11, 14.1**

### Property 2: Application field validation

For any `name`, `description`, `currency`, and `category_id` values, the application schema accepts a body if and only if the trimmed `name` has 3 to 100 characters, the trimmed `description` has 0 to 1000 characters, `currency` is three uppercase ASCII letters, and each value has the expected type. The same name and description rule governs the settings update schema.

**Validates: Requirements 1.3, 7.8, 14.1**

### Property 3: Unknown and forbidden body fields are rejected

For any JSON object containing at least one key outside the allowed set of an endpoint (including `organization_id`, `status`, `is_owner`, `created_by`, `decided_by`, `slug` or `currency` on update), the Backend responds 422 with the Error_Envelope and changes no row. The allowed sets are the five application fields, `name` and `description` for update, `decision` and `reason` for decisions, and `new_owner_user_id` for transfers.

**Validates: Requirements 1.2, 3.6, 6.9, 7.6, 8.5, 15.9**

### Property 4: Decisions follow the transition table

For any organization status and any sequence of decisions from `approve`, `reject`, `suspend`, and `reinstate`, each decision is applied if and only if it is permitted from the current status (`approve` and `reject` from `pending`, `suspend` from `approved`, `reinstate` from `suspended`). An applied decision sets the new status and `decided_by` and `decided_at`, stores the reason for `reject` and `suspend`, and clears it for `reinstate`. A rejected decision returns 409 `invalid_transition` and leaves every column unchanged. Repeating an applied decision is always rejected. `reject` and `suspend` without a 1 to 500 character reason fail validation.

**Validates: Requirements 2.3, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.9**

### Property 5: Status access matrix

For any organization status, caller relation (`owner`, `member`, `pending_member`, `non_member`, `platform_admin_non_member`), and route kind (`status_readable`, `active_only`, `owner_active_only`), the HTTP result equals `evaluate_access(status, relation, kind)`, and extra claims in the token (`is_platform_admin`, `role`, owner flags) change nothing. The table in `docs/ORGANIZATION_STATUS_ACCESS.md` parses to the same function.

**Validates: Requirements 6.5, 7.3, 7.7, 8.4, 9.1, 9.2, 9.3, 9.7, 9.8, 4.2**

### Property 6: Missing and inaccessible resources look identical

For any path value (arbitrary strings, malformed UUIDs, unknown UUIDs, UUIDs of another organization, UUIDs where the caller's membership is `pending`, `suspended`, or `removed`) and any organization-scoped route, the status, the body (excluding `request_id`), and the response header names are identical. For any public slug that is unknown or not `approved`, the response equals the same 404.

**Validates: Requirements 6.3, 6.4, 9.7, 11.3**

### Property 7: Cross-organization isolation

For any two organizations A and B, any caller who is an active member of A only, any organization-scoped route, and any body, a request that names B returns 404, writes no row in any tenant table, and returns no field of B. The same caller running SQL as `app_authenticated` selects zero rows of B from `organizations`, `organization_memberships`, and `audit_logs`, updates zero rows, and cannot insert into B. A non-administrator's UPDATE of `organizations.status` changes zero rows, and an INSERT with `status = 'approved'` is rejected. The organization ID in a header, query string, or body field never changes which organization is resolved.

**Validates: Requirements 6.1, 6.8, 10.9, 10.10, 15.1**

### Property 8: Exactly one active owner at every committed state

For any sequence of operations (create application, approve, reject, suspend, reinstate, update settings, transfer ownership to any valid or invalid target, repeated and failing operations), after every committed operation each organization has exactly one membership with `is_owner` true, that membership is `active`, and that user is the creator until a successful transfer. A successful transfer changes the owner to the target and the previous owner's `is_owner` to false. A transfer to the caller, an unknown user, or a user without an active membership is rejected and changes no row.

**Validates: Requirements 2.5, 2.6, 2.7, 5.4, 5.6, 8.1, 8.2, 8.3**

### Property 9: Pending applications per creator never exceed three

For any sequence of application and decision operations by any set of users, the number of organizations in `pending` created by one user never exceeds 3. A creation that would make it 4 returns 409 `pending_limit_reached` and creates nothing.

**Validates: Requirements 1.7**

### Property 10: Audit rows match committed changes

For any operation sequence, the number of `audit_logs` rows with a given action and organization equals the number of committed occurrences of that change (`organization.registered` and `organization.owner_assigned` per created organization, one decision action per applied decision, one `organization.ownership_transferred` per applied transfer). Requests rejected with 401, 403, 404, 409, or 422 add no row. Every row carries the actor from the verified identity.

**Validates: Requirements 3.9, 12.1, 12.2, 12.3, 12.7, 12.8**

### Property 11: Audit metadata is free of secrets and personal data

For any reason text, email, token-like string, and display name used in an audited operation, the stored `metadata` JSON text contains none of them, contains `reason_length` instead of the reason, and for any metadata with a key named `token`, `password`, `secret`, `signed_url`, or `authorization` (any case, any depth) the insert is rejected.

**Validates: Requirements 2.10, 12.2, 12.6**

### Property 12: Creation is atomic

For any injected failure point in the creation steps (after the lock, the organization insert, the membership insert, either audit row, or the final constraint check), no row remains in `organizations`, `organization_memberships`, or `audit_logs` for that attempt, and the response is the Error_Envelope.

**Validates: Requirements 5.1, 5.2, 12.4**

### Property 13: Suspend then reinstate preserves data

For any approved organization, suspending and then reinstating it leaves every organization, membership, and existing audit row equal to its prior value, except `status`, `status_reason`, `decided_by`, `decided_at`, and `updated_at` on the organization row, and Active_Only_Operations succeed again.

**Validates: Requirements 9.5, 9.6**

### Property 14: Public view exposes only approved Public_Fields

For any set of organizations in any statuses, `GET /public/organizations` returns exactly the approved ones ordered by `name`, at most 50 per page, and every returned object (and `GET /public/organizations/{slug}` for any ASCII case variant of the slug) has exactly the keys `slug`, `name`, `description`, `category_code`, `category_label`, and `logo_path`.

**Validates: Requirements 9.4, 11.1, 11.2, 11.5, 11.7**

### Property 15: Organization models expose fields by caller kind

For any organization row and caller kind, the owner model has `status_reason` and not `decided_by` or `created_by`, the member model has none of the three, and the admin model has all three. No model contains a column outside its field list.

**Validates: Requirements 7.4**

### Property 16: My organizations returns the caller's active memberships

For any set of users, organizations, and memberships in any statuses, `GET /me/organizations` returns exactly the organizations where the caller's membership is `active`, with the caller's `is_owner` value, in every organization status, and an empty list when there is none. `is_platform_admin` equals the profile flag.

**Validates: Requirements 7.1, 7.2**

### Property 17: Platform list filters and orders

For any set of organizations and any optional `status` filter, `GET /platform/organizations` returns exactly the organizations in that status (all when absent), ordered by `created_at` ascending.

**Validates: Requirements 3.1**

### Property 18: Non-administrators cannot use platform routes

For any caller who is not a Platform_Administrator (including an Organization_Owner and a caller whose token claims or metadata say otherwise) and any `/platform` route, the response is 403 `forbidden`, no organization column changes, and no audit row is added. A request without a valid token returns 401 before any write.

**Validates: Requirements 4.2, 4.3, 4.4, 4.6**

### Property 19: Settings update changes only name and description

For any organization and any valid `name` or `description` subset, a PATCH by the owner of an approved organization returns the trimmed values, leaves every other column unchanged, and a subsequent GET returns the same values.

**Validates: Requirements 7.5**

### Property 20: Logs exclude personal and secret data

For any display name, email, token, slug, reason text, and password-like string used across the organization routes (success and failure), captured logs contain none of the display name, email, token, or reason text.

**Validates: Requirements 16.8**

### Property 21: Current organization resolution

For any user ID, stored organization ID (or none), and list of organizations, `resolveCurrentOrganization` returns the stored ID when it appears in the list, otherwise the first listed ID, otherwise `null`. The storage key differs for any two different user IDs.

**Validates: Requirements 14.5**

### Property 22: Organization ID appears only in the path

For any organization ID string and suffix, the request built by the organization API helpers has the ID inside the URL path only, with no header, query parameter, or body field carrying it.

**Validates: Requirements 14.16**

## Error Handling

| Condition | Status | Code | Notes |
|---|---|---|---|
| No or invalid token | 401 | `unauthenticated` | Uniform, from spec 03. |
| Profile disabled | 403 | `account_disabled` | From `authenticated`. |
| Not a Platform_Administrator on `/platform` | 403 | `forbidden` | |
| Non-owner member on `owner` route (active organization) | 403 | `forbidden` | |
| Organization not `approved` on an Active_Only_Operation | 403 | `organization_not_operational` | Message does not name the status. The status screen reads it from the detail route. |
| Invalid UUID, unknown, foreign, or non-active membership | 404 | `not_found` | One call site, one body. |
| Unknown or non-approved public slug | 404 | `not_found` | Same body. |
| Schema failure, extra field, missing category | 422 | `validation_error` | `details` hold `loc` and `msg` only. |
| Slug already used (any status, any case) | 409 | `slug_taken` | From `UniqueViolation` on `organizations_slug_key`. |
| Fourth pending application | 409 | `pending_limit_reached` | |
| Decision not permitted or lost a race | 409 | `invalid_transition` | |
| Transfer target is the caller | 409 | `invalid_transfer_target` | |
| Transfer function raised `42501` | 403 | `forbidden` | Former owner after a concurrent transfer. |
| Audit append or deferred constraint fails | 500 | `internal_error` | Whole transaction rolled back. |
| Rate limit | 429 | `rate_limited` | `Retry-After`. |

`UniqueViolation` mapping reads `exc.orig.constraint_name` (asyncpg) and maps only `organizations_slug_key`. Any other integrity error becomes 500 and is logged without parameters. The new codes are added to `docs/API_PLAN.md` where absent (Requirement 16.1). `forbidden` exists in `STATUS_CODE_MAP` already.

Frontend handling:

| Condition | Behavior |
|---|---|
| 409 `slug_taken` | Field error on `slug`, other values kept. |
| 409 `pending_limit_reached` | Alert with the message. |
| 409 `invalid_transition` | Show the Backend message and refetch the list. |
| 403 `organization_not_operational` | Status screen for the organization. |
| 403 `forbidden` on review screen | Permission-denied state. |
| 404 on an organization route | "Organization not found" state with a link to the list. Also clears a stored ID that is no longer in the list. |
| 429 | Disable the action until `Retry-After` passes (spec 03 behavior). |
| Query failure | Error state with retry. |

## Testing Strategy

### Approach

Property-based testing applies to the pure modules (`slug`, `transitions`, `access`, mappers, Frontend schemas and helpers), and to the stateful invariants (one owner, pending cap, audit counts, isolation) run against a real PostgreSQL database with a bounded example count. It does not apply to the migration, RLS policy layout, route table, or UI rendering. Those use example, integration, and RTL tests.

Libraries: Hypothesis (Backend, including `RuleBasedStateMachine` for Properties 8, 9, 10, 13) and fast-check (Frontend). Each property is implemented by one property-based test with at least 100 iterations (stateful database tests use at least 100 examples with a smaller step count, and may use a lower count only when run time exceeds the CI budget, recorded in the test). Each test carries the tag `Feature: 04-organization-tenancy, Property {n}: {title}`. No property-testing code is written from scratch.

### Property tests

| Property | Layer | Approach |
|---|---|---|
| 1 | Backend and Frontend | Strings from a mix of ASCII, Kelvin sign, Turkish dotted I, newline, spaces, and reserved words. Reference predicate shared through a JSON fixture of cases (`frontend/src/test/fixtures/slug-cases.json`) that the Backend test also reads. |
| 2, 3 | Backend | Pure schema layer for 2. HTTP with a fake service for 3, plus a row-count check on the database for the rejected body. |
| 4 | Backend | Pure `apply_decision` property, then a database-backed run through the HTTP route with generated decision lists. |
| 5 | Backend | Pure `evaluate_access` over the full product of inputs, then HTTP over generated (status, relation, kind) with token extra claims. A test parses the docs table and compares it to the function. |
| 6, 7 | Backend integration | Isolation_Fixture with two approved organizations. Generated path values and route list. DB snapshot before and after. SQL-level checks run as `app_authenticated` with each persona's claims. |
| 8, 9, 10, 13 | Backend integration | `RuleBasedStateMachine` with rules for each operation and invariants checked after each step. |
| 11 | Backend integration | Generated reasons and metadata keys. Insert through `audit.append` and directly as the migration owner. |
| 12 | Backend integration | Failure-injection hook after each creation step. |
| 14, 16, 17 | Backend integration | Generate organizations and memberships in the database, compare responses to an in-Python reference filter. |
| 15 | Backend | Pure mappers over generated rows. |
| 18 | Backend integration | Generated callers and token claims. Row and audit counts compared before and after. |
| 19 | Backend integration | Generated valid name and description values. |
| 20 | Backend | Capture structlog output while running generated values through the routes. |
| 21, 22 | Frontend | fast-check over IDs, lists, and path builders. |

### Example and integration tests

Backend:

- Application: 201 shape, `status` forced to `pending`, `created_by` equals token `sub`, owner row created, returns `is_owner` true (Requirements 1.1, 1.9, 5.7).
- Duplicate slug in each status, case variants, and the concurrent creation of one slug with `asyncio.gather` (Requirements 1.5, 1.8, 15.4).
- Concurrent conflicting decisions and concurrent ownership transfers (Requirements 3.8, 8.6).
- Pending organization, suspended organization: 403 `organization_not_operational` on Active_Only_Operations, settings update, and transfer, with no row changed (Requirements 15.2, 15.5).
- Owner who is not a Platform_Administrator sends a decision: 403 and no status change (Requirement 15.3).
- Forced failure after the organization insert leaves no organization or membership (Requirement 15.6).
- Database tests: all 16 status transition pairs, immutable columns, owner guard, deferred owner trigger, audit immutability (UPDATE, DELETE, TRUNCATE as `app_authenticated` and as the migration owner), the persona-by-operation table for each policy of Requirement 10, missing-organization membership insert, and category seed (Requirements 2.x, 10.x, 12.5, 13.3).
- Catalog checks: RLS enabled and forced on every table with an `organization_id` column, privileges revoked for `anon`, `authenticated`, and `PUBLIC`, indexes exist, the migration contains a ROLLBACK NOTE, and the reserved-slug list in the migration equals `RESERVED_SLUGS`.
- Route-table tests: every non-public route has exactly one direct kind dependency from the six kinds (D-7), `/api/v1/public` is listed as `public`, no route edits `slug` or `is_platform_admin`, and every repository method takes `organization_id`.
- Source test: no `service_role` key and no `BYPASSRLS` role used by these routes (Requirement 10.11).
- Rate limit examples for create, decision, and transfer.

Frontend (Vitest and React Testing Library, mocked `apiFetch`):

- Application form validation, `slug_taken` field error with kept values, confirmation after 201.
- Switcher selection, stored-ID fallback, cache invalidation of the previous organization, sign-out and user-change clearing.
- Status screens for each status, owner sees the reason, no operational navigation.
- Organization list and review screen: loading, empty, error, and permission-denied states, required reason before `reject` and `suspend`, buttons disabled while pending, 409 message.
- Plain text rendering of names containing markup.
- Axe checks (`vitest-axe`, already a dev dependency) on the form and review screen.
- Terminology grep test over `frontend/src` for "society" and "club".

End to end (Playwright, critical flow only): sign in as a user, submit an application, see "pending review"; sign in as a Platform_Administrator against a mocked API boundary, approve; the owner sees the workspace. A 320 px viewport check confirms no horizontal scroll on the form and switcher.

### Quality gates

Frontend lint, TypeScript check, tests. Backend ruff, mypy, tests. `supabase db reset` on an empty database and on one that already holds the `profiles` migration. Tenant-isolation tests. Secret scanning and dependency review (no new dependencies expected, Requirement 16.3).

### Documentation deliverables

- New `docs/ORGANIZATION_STATUS_ACCESS.md` with the matrix of Requirement 9.8.
- Update `docs/DATABASE_SCHEMA.md` (delivered tables, `audit_logs` and helpers created here, `organization_categories.is_active`, the public view, the settings-change audit gap).
- Update `docs/API_PLAN.md` (delivered routes, `organization-categories`, new error codes).
- Update `docs/SECURITY_BASELINE.md` (public routes without a per-user limiter, D-2).
- Update `docs/IMPLEMENTATION_HANDOFF.md` (items B1, B2, C2, C3, C5, D1 and OI-1 to OI-10).
- Update `docs/TRACEABILITY.md` (requirement to test mapping).
- Update `docs/AUTHENTICATION.md` or the provisioning note if the public-route role choice (D-10) changes.
