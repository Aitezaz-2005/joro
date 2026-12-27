# Database Schema (design)

Status: design, partly delivered. Migration `20250101000100_profiles_auth.sql` delivered `profiles`. Migration `20250101000200_organizations_tenancy.sql` delivered `organization_categories`, `organizations`, `organization_memberships`, `audit_logs`, the helpers, and the public view (section 7). Migrations are SQL files in `supabase/migrations` (ADR-003, APPROVED as P-1). Terms follow `GLOSSARY.md`.

Scope: exactly 21 tables. Related: `ARCHITECTURE.md`, `RBAC_MATRIX.md`, `STORAGE_SECURITY.md`.

## 1. Conventions

1. Primary keys are `uuid` (`gen_random_uuid()`), except `permissions` (uuid with a unique `code`).
2. Timestamps are `timestamptz` in UTC. Tenant tables carry `created_at`, `created_by`. Mutable tables also carry `updated_at`, `updated_by`.
3. Money is `amount_minor bigint` with `currency char(3)` and `CHECK (currency ~ '^[A-Z]{3}$')`. No floats. One currency per organization (`organizations.currency`).
4. Every tenant-owned table has `organization_id uuid NOT NULL REFERENCES organizations(id)` and `UNIQUE (organization_id, id)`. Child references use composite foreign keys `(organization_id, parent_id) REFERENCES parent(organization_id, id)`, so a child cannot point at another organization's parent.
5. Status columns are `text` with `CHECK (status IN (...))`. Guarded transitions are enforced by triggers where stated.
6. Row Level Security is enabled and forced on every table that has `organization_id`. Global tables (`profiles`, `organization_categories`, `permissions`) have RLS enabled too.
7. `anon` and `authenticated` roles have no privileges. The backend role `app_authenticated` receives only the privileges listed per table.
8. Naming follows `GLOSSARY.md`: no "society", "club", or other university words in schema. Demo Seed Data only may use them.
9. Rows in `financial_transactions`, `expense_approvals`, `payment_intents`, `payment_attempts`, `event_checkins`, and `audit_logs` are never hard-deleted. `DELETE` and `TRUNCATE` privileges are revoked from `app_authenticated`, and a BEFORE DELETE OR TRUNCATE trigger raises on `financial_transactions`, `expense_approvals`, `event_checkins`, and `audit_logs`. Corrections are adjustments (4.15), reversals (4.13), or new status values. Foreign keys from these tables use `ON DELETE RESTRICT`.
10. Database sessions run with `timezone = 'UTC'`. `date` columns (`occurred_on`) are calendar dates chosen by the user and carry no time zone. Display conversion happens in the client.

## 2. Design decisions and flags

| ID | Decision | Reason | Status |
|---|---|---|---|
| D-01 | Platform Administrator is `profiles.is_platform_admin boolean NOT NULL DEFAULT false`. No `platform_admins` table. | The table list is fixed at 21 tables. `GLOSSARY.md` mentions a `platform_admins` table. The flag meets the security rule (database flag, never a JWT claim). Column-level privileges deny writes to `app_authenticated`. Set by an operator through SQL only. | APPROVED. The table list stays at 21. |
| D-02 | The ticket (QR credential) is stored on `event_registrations` (`ticket_token_hash`, `ticket_version`, `ticket_issued_at`). No `tickets` table. | Fixed table list. One registration has at most one current ticket. | APPROVED. The table list stays at 21. |
| D-03 | Membership, role, and registration history is stored as `audit_logs` entries with `before` and `after` status in metadata. `membership_roles` also keeps history through `revoked_at`. No separate `*_history` tables. | Fixed table list. `REQUIREMENTS.md` R-MEM-2 mentions a "membership history row". An audit entry written in the same transaction satisfies the intent. | APPROVED |
| D-04 | Expense approval state lives only in `expense_approvals`. | Financial transactions cannot be updated. | Proposed |
| D-05 | Capacity is per `event_ticket_types.capacity`. A free event has one ticket type with price 0. | Single place for price snapshot and capacity lock. | Proposed |
| D-06 | Join request rejection sets membership status to `removed` with an audit entry. | `GLOSSARY.md` fixes four membership statuses. | APPROVED |
| D-07 | Income entered by a user counts in the cashbook balance immediately. Only expenses need approval. | `SCOPE.md`: one-step expense approval. | APPROVED |
| D-08 | Payment proof metadata is stored on `payment_attempts`, not in `documents`. | Different bucket, access rule, and lifecycle. | Proposed |

## 3. Minimal ERD

```mermaid
erDiagram
    profiles ||--o{ organization_memberships : "user_id"
    organization_categories ||--o{ organizations : "category_id"
    organizations ||--o{ organization_memberships : "organization_id"
    organizations ||--o{ organization_invitations : ""
    organizations ||--o{ organization_roles : ""
    organization_roles ||--o{ role_permissions : ""
    permissions ||--o{ role_permissions : ""
    organization_memberships ||--o{ membership_roles : ""
    organization_roles ||--o{ membership_roles : ""
    organization_roles ||--o{ organization_invitations : "role_id"
    organizations ||--o{ events : ""
    events ||--o{ event_ticket_types : ""
    event_ticket_types ||--o{ event_registrations : ""
    events ||--o{ event_registrations : ""
    profiles ||--o{ event_registrations : "user_id"
    event_registrations ||--o{ event_checkins : ""
    event_registrations ||--o| payment_intents : ""
    payment_intents ||--o{ payment_attempts : ""
    organizations ||--o{ financial_categories : ""
    financial_categories ||--o{ financial_transactions : ""
    financial_transactions ||--o{ financial_transactions : "adjusts_transaction_id"
    financial_transactions ||--o| expense_approvals : "expense_id"
    payment_intents ||--o| financial_transactions : "source_payment_intent_id"
    organizations ||--o{ documents : ""
    organizations ||--o{ announcements : ""
    organizations ||--o{ audit_logs : "organization_id nullable"
    profiles ||--o{ audit_logs : "actor_user_id"
```

Every table below `organizations` in the diagram also carries `organization_id` with a composite foreign key. The lines show the logical parent only.

## 4. Tables

Format per table: Purpose. PK. Organization ownership. Foreign keys. Constraints. Indexes. Deletion policy. RLS intent. Audit.

Each of the 21 subsections below states all nine attributes required by Requirement 16.2 (purpose, primary key, organization ownership, foreign keys, constraints, indexes, deletion policy, RLS intent, audit). A table with nothing to record for an attribute says so (for example "none" or "PK only"). Composite `organization_id` foreign keys that the conventions in section 1 require apply to every tenant-owned table, even where a subsection lists only the parent-specific keys.

Common RLS helper names: `app.current_user_id()`, `app.is_active_member(org)`, `app.has_permission(org, code)`, `app.is_platform_admin()`.

### 4.1 profiles
- **Purpose:** Global user profile for a Supabase Auth user. Holds display data and the Platform Administrator flag.
- **PK:** `id uuid` equal to `auth.users.id`.
- **Organization ownership:** none (global, owned by the user).
- **FKs:** `id` references `auth.users(id)`.
- **Columns of note:** `display_name text`, `status` (`active`, `disabled`), `is_platform_admin boolean default false`. Email stays in Auth and is read from the verified JWT. No phone, no ID documents.
- **Constraints:** `display_name` length 1 to 80. `status` check.
- **Indexes:** PK only. `(is_platform_admin) WHERE is_platform_admin` partial.
- **Deletion:** never hard-deleted while referenced. Account removal is `status = 'disabled'` plus display-name anonymization (**PENDING** privacy procedure).
- **RLS intent:** a user selects own row. A user selects `id, display_name` of users who share an active organization with them, through a view. Update: own row, `display_name` only. Column privileges revoke writes to `is_platform_admin` and `status`. Platform Administrator reads all.
- **Audit:** profile disabled or re-enabled (platform admin action). Display name changes are not audited.

### 4.2 organizations
- **Purpose:** The tenant. Registration, approval status, public identity.
- **PK:** `id`.
- **Organization ownership:** is the tenant (`id` is the `organization_id` used by all children).
- **FKs:** `category_id` to `organization_categories(id)`. `created_by` to `profiles(id)`. `decided_by` to `profiles(id)`.
- **Columns of note:** `slug citext`, `name`, `description`, `status` (`pending`, `approved`, `rejected`, `suspended`), `status_reason`, `currency char(3) NOT NULL`, `decided_at`, `logo_path` (public bucket key).
- **Constraints:** `UNIQUE (slug)`, slug regex `^[a-z0-9][a-z0-9-]{2,48}$`, name length 3 to 100, currency check. Status transition trigger: `pending` to `approved` or `rejected`, `approved` to `suspended`, `suspended` to `approved`. `rejected` is terminal.
- **Indexes:** unique on `slug`. `(status)`. `(category_id)`.
- **Deletion:** never. Status only.
- **RLS intent:** members select own organization. Owner updates `name`, `description`, `logo_path` only through the API (`org.settings.manage`). Status and currency changes by Platform Administrator only. Public view exposes approved rows with a fixed column set.
- **Audit:** registration, approval, rejection, suspension, reinstatement. **Gap:** a settings change (`PATCH /organizations/{id}`) writes no audit row yet, because the tenancy requirements list none. Tracked in `IMPLEMENTATION_HANDOFF.md`.

### 4.3 organization_categories
- **Purpose:** Global lookup of organization types (for example arts, sports, volunteer, professional, community, other). Managed by the platform.
- **PK:** `id`.
- **Organization ownership:** none (global lookup).
- **FKs:** none.
- **Columns of note:** `is_active boolean NOT NULL DEFAULT true`, `created_at`. `GET /organization-categories` and the application form use active rows only.
- **Constraints:** `UNIQUE (code)`, `code` regex `^[a-z_]{2,30}$`, `label` not empty.
- **Indexes:** unique on `code`.
- **Seeding:** initial rows are inserted by a migration (section 6). Demo Seed Data does not create or change categories.
- **Deletion:** never. `is_active = false` retires a category.
- **RLS intent:** select for any authenticated user and through a public view. Insert and update by Platform Administrator only.
- **Audit:** create and update by Platform Administrator.

### 4.4 organization_memberships
- **Purpose:** An Organization Membership: a user belongs to an organization, with a status and an owner marker.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id)` to `organizations`. `user_id` to `profiles(id)`. `decided_by` to `profiles(id)`.
- **Columns of note:** `status` (`pending`, `active`, `suspended`, `removed`), `is_owner boolean default false`, `requested_at`, `decided_at`, `status_changed_at`.
- **Constraints:** `UNIQUE (organization_id, user_id)` (a user has one row per organization, rejoining reuses the row). `UNIQUE (organization_id, id)`. Partial `UNIQUE (organization_id) WHERE is_owner`. `CHECK (NOT is_owner OR status = 'active')`. Trigger: `is_owner` can change only inside the ownership transfer function. Removal of the owner row is rejected.
- **Indexes:** `(user_id, status)`. `(organization_id, status)`. The unique keys above.
- **Deletion:** never. Status `removed`.
- **RLS intent:** a user selects own rows in any organization. Members with `members.view` select all rows of their organization. Insert: the user for self with status `pending` only. Update: `members.manage` in that organization.
- **Audit:** join request, approval, rejection, suspension, reinstatement, removal, leave, ownership transfer (with before and after status).

### 4.5 organization_invitations
- **Purpose:** Core-team invitation with a single-use hashed token and expiry.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, role_id)` to `organization_roles`. `invited_by` to `profiles(id)`. `accepted_by` to `profiles(id)`.
- **Columns of note:** `email citext`, `token_hash char(64)`, `status` (`pending`, `accepted`, `revoked`, `expired`), `expires_at`, `accepted_at`, `revoked_at`.
- **Constraints:** The token is 32 random bytes from `secrets`, shown once in the invitation link and stored only as `token_hash` (SHA-256 hex). `UNIQUE (token_hash)`. Single use: a second acceptance finds no `pending` row and fails. Partial `UNIQUE (organization_id, email) WHERE status = 'pending'`. `expires_at > created_at` and `expires_at <= created_at + interval '14 days'`. The role cannot be the Owner role (trigger). Acceptance is a guarded update `WHERE status = 'pending' AND expires_at > now()`.
- **Indexes:** unique on `token_hash`. `(organization_id, status)`.
- **Deletion:** never. Status values. Expiry is evaluated at read time and may be materialized by a job.
- **RLS intent:** select and insert by `team.invite` in the organization. Acceptance goes through a `SECURITY DEFINER` function that matches the hash.
- **Audit:** sent, accepted, revoked. Metadata holds invitation ID and role ID, not the email or token.

### 4.6 permissions
- **Purpose:** The fixed Permission Catalog (global).
- **PK:** `id`.
- **Organization ownership:** none (global catalog).
- **FKs:** none.
- **Constraints:** `UNIQUE (code)`, code regex `^[a-z_]+\.[a-z_]+$`, `description` not empty.
- **Indexes:** unique on `code`.
- **Seeding:** the full catalog is inserted by a migration (section 6). Demo Seed Data does not create or change permissions.
- **Deletion:** never from the application. Changes only through migrations.
- **RLS intent:** select for authenticated. No insert, update, or delete for `app_authenticated`.
- **Audit:** none at runtime (changes are migrations in git).

### 4.7 organization_roles
- **Purpose:** A named role configured by one organization from the catalog.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `organization_id` to `organizations`.
- **Columns of note:** `name`, `description`, `is_owner_role boolean`, `is_system boolean`, `archived_at`.
- **Constraints:** `UNIQUE (organization_id, id)`. Partial `UNIQUE (organization_id, lower(name)) WHERE archived_at IS NULL`. Partial `UNIQUE (organization_id) WHERE is_owner_role`. The owner role cannot be archived or edited (trigger).
- **Indexes:** the unique keys above.
- **Deletion:** archive only (`archived_at`). Hard delete is blocked because `membership_roles` references it.
- **RLS intent:** select for active members of the organization. Insert and update by `roles.manage`.
- **Audit:** create, rename, archive, permission change (see 4.8).

### 4.8 role_permissions
- **Purpose:** Grants a catalog permission to a role.
- **PK:** `(organization_id, role_id, permission_id)`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, role_id)` to `organization_roles`. `permission_id` to `permissions(id)`.
- **Constraints:** the owner role has no rows (owner holds all permissions implicitly). Trigger rejects rows for the owner role.
- **Indexes:** PK. `(permission_id)`.
- **Deletion:** a grant row may be deleted when the role is edited. The change is audited with before and after sets. `DELETE` privilege is granted on this table only inside the role update function.
- **RLS intent:** select for active members. Write by `roles.manage`, plus the subset rule in `RBAC_MATRIX.md` enforced by the API.
- **Audit:** role permission set changed (before, after).

### 4.9 membership_roles
- **Purpose:** Assigns a role to a membership, with history.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, membership_id)` to `organization_memberships`. `(organization_id, role_id)` to `organization_roles`. `assigned_by`, `revoked_by` to `profiles(id)`.
- **Constraints:** partial `UNIQUE (membership_id, role_id) WHERE revoked_at IS NULL`. `CHECK ((revoked_at IS NULL) = (revoked_by IS NULL))`. Trigger: the Owner role is never assigned here. Update allowed only to set `revoked_at` and `revoked_by` once.
- **Indexes:** `(membership_id) WHERE revoked_at IS NULL`. `(role_id)`.
- **Deletion:** never. Revocation sets `revoked_at`.
- **RLS intent:** a member selects own rows. `members.view` or `roles.manage` selects all in the organization. Write by `roles.manage`.
- **Audit:** assigned, revoked.

### 4.10 events
- **Purpose:** An organization's event.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `organization_id` to `organizations`. `created_by` to `profiles(id)`.
- **Columns of note:** `title`, `description`, `location`, `starts_at`, `ends_at`, `status` (`draft`, `published`, `cancelled`), `published_at`, `cancelled_at`, `cancel_reason`, `cover_path` (public bucket key).
- **Constraints:** `UNIQUE (organization_id, id)`. `ends_at > starts_at`. `status = 'published'` requires `published_at`. Transitions: `draft` to `published` or `cancelled`, `published` to `cancelled`. Publish requires at least one active ticket type (trigger).
- **Indexes:** `(organization_id, status, starts_at)`. Partial `(starts_at) WHERE status = 'published'` for public discovery.
- **Deletion:** never. Cancel instead.
- **RLS intent:** active members select all events of their organization (drafts only with `events.manage`). Write by `events.manage`. Publish by `events.publish`. Public view exposes published events of approved organizations.
- **Audit:** publish and cancel (mandatory). Create is also logged. Draft edits are not audited.

### 4.11 event_ticket_types
- **Purpose:** A registrable option of an event with price and capacity. Free events have one type with price 0.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, event_id)` to `events`.
- **Columns of note:** `name`, `price_minor bigint`, `currency`, `capacity integer`, `sales_open_at`, `sales_close_at`, `is_active`.
- **Constraints:** `UNIQUE (organization_id, id)`. `price_minor >= 0`. `capacity >= 1`. `currency` equals the organization currency (trigger). `UNIQUE (event_id, lower(name))`. Trigger: once any `event_registrations` row exists for the ticket type (any status), `price_minor` and `currency` cannot change, and `capacity` cannot be lowered below the count of `pending_payment` plus `confirmed` registrations. Raising capacity stays allowed. The trigger takes the same row lock on the ticket type as the registration service.
- **Indexes:** `(organization_id, event_id)`.
- **Deletion:** never. `is_active = false`.
- **RLS intent:** select follows the event. Write by `events.manage`.
- **Audit:** ticket type created, and price, capacity, or active-flag changes. Price and capacity changes are blocked once a registration exists, so audited changes occur only before the first registration.

### 4.12 event_registrations
- **Purpose:** An Event Registration. Also holds the current ticket credential hash.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, event_id)` to `events`. `(organization_id, ticket_type_id)` to `event_ticket_types`. `user_id` to `profiles(id)`.
- **Columns of note:** `status` (`pending_payment`, `confirmed`, `cancelled`, `rejected`), `price_minor_snapshot`, `currency`, `ticket_token_hash char(64)`, `ticket_version int`, `ticket_issued_at`, `cancelled_at`, `cancelled_by`.
- **Constraints:** `UNIQUE (organization_id, id)`. Partial `UNIQUE (event_id, user_id) WHERE status IN ('pending_payment', 'confirmed')`. `UNIQUE (ticket_token_hash)` where not null. `price_minor_snapshot >= 0`. Trigger: `confirmed` with price greater than 0 requires a `verified` payment intent. Transitions: `pending_payment` to `confirmed`, `rejected`, or `cancelled`. `confirmed` to `cancelled`. Others terminal. Ticket columns are set only by the ticket issue function.
- **Capacity:** the service takes `SELECT ... FOR UPDATE` on the ticket type row, counts `pending_payment` plus `confirmed`, and inserts only if below capacity. A deferred constraint trigger re-checks the count (NFR-CONC-1).
- **Indexes:** `(organization_id, event_id, status)`. `(user_id)`. The unique keys.
- **Deletion:** never. Status `cancelled`.
- **RLS intent:** a user selects own rows. `registrations.view` selects the organization's rows. Insert: the user for self, active member, event published. Update: the owner may cancel own. Other updates by guarded functions.
- **Audit:** registration created, confirmed, cancelled, rejected, ticket issued or rotated (metadata has version, never the token or hash).

### 4.13 event_checkins
- **Purpose:** Record of attendance. One active check-in per registration.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, event_id)` to `events`. `(organization_id, registration_id)` to `event_registrations`. `checked_in_by`, `reversed_by` to `profiles(id)`.
- **Constraints:** partial `UNIQUE (registration_id) WHERE reversed_at IS NULL` (single-use). `CHECK ((reversed_at IS NULL) = (reversed_by IS NULL))`. `reversed_at IS NOT NULL` requires `reversal_reason`. Trigger: the registration's event must equal `event_id`. UPDATE allowed only to set the reversal columns once. DELETE rejected.
- **Indexes:** `(organization_id, event_id)`. The partial unique index.
- **Deletion:** never. Reversal sets `reversed_at`. A later re-check-in inserts a new row.
- **RLS intent:** `attendance.view` or `attendance.scan` select organization rows. A registrant selects own check-in. Insert by `attendance.scan`. Reversal by `attendance.reverse`.
- **Audit:** check-in (success only, plus a WARN log for rejected scans), reversal.

### 4.14 financial_categories
- **Purpose:** Organization-defined income and expense categories.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `organization_id` to `organizations`.
- **Constraints:** `UNIQUE (organization_id, id)`. `UNIQUE (organization_id, kind, lower(name)) WHERE archived_at IS NULL`. `kind IN ('income','expense')`.
- **Indexes:** `(organization_id, kind)`.
- **Deletion:** archive only. Referenced by transactions.
- **RLS intent:** select by `finance.view` or `finance.record`. Write by `finance.record`.
- **Audit:** create and archive.

### 4.15 financial_transactions
- **Purpose:** Append-only cashbook entries: income, expense, and adjustment.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, category_id)` to `financial_categories` (nullable for adjustments). `(organization_id, adjusts_transaction_id)` to `financial_transactions`. `source_payment_intent_id` to `payment_intents(id)` (composite with organization). `created_by` to `profiles(id)`.
- **Columns of note:** `kind` (`income`, `expense`, `adjustment`), `amount_minor bigint`, `currency`, `effect` (`increase`, `decrease`, null unless adjustment), `occurred_on date`, `description`, `reason`, `receipt_path`, `receipt_mime`, `receipt_size_bytes`.
- **Constraints:** `UNIQUE (organization_id, id)`. `amount_minor > 0`. `(kind = 'adjustment') = (adjusts_transaction_id IS NOT NULL) = (effect IS NOT NULL)`. Adjustment requires `reason`. Trigger: target is an `income` or an `expense` with an approved decision, never an adjustment. Trigger: net adjustments against one original cannot exceed the original amount in the reversing direction. `UNIQUE (source_payment_intent_id)` where not null. `currency` equals the organization currency. Category kind matches transaction kind. **BEFORE UPDATE OR DELETE OR TRUNCATE trigger raises.** `UPDATE` and `DELETE` privileges are revoked.
- **Indexes:** `(organization_id, occurred_on)`. `(organization_id, kind)`. `(adjusts_transaction_id)`. Unique `source_payment_intent_id`.
- **Deletion:** never (database enforced).
- **RLS intent:** select by `finance.view`. Insert of `income` and `expense` by `finance.record`. Insert of `adjustment` by `finance.adjust`. Income from payment verification is inserted by the verification function with `payments.verify`.
- **Audit:** create (income, expense), adjustment, payment-linked income.

### 4.16 expense_approvals
- **Purpose:** One-step decision on an expense. Pending means no row.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, expense_id)` to `financial_transactions`. `decided_by` to `profiles(id)`.
- **Constraints:** `UNIQUE (expense_id)`. `decision IN ('approved','rejected')`. Trigger: the referenced transaction has `kind = 'expense'` and `decided_by <> created_by` of that transaction. Rejected requires `reason`. UPDATE, DELETE, TRUNCATE rejected.
- **Indexes:** unique on `expense_id`. `(organization_id, decided_at)`.
- **Deletion:** never.
- **RLS intent:** select by `finance.view`. Insert by `finance.approve_expense`.
- **Audit:** approved, rejected.

### 4.17 payment_intents
- **Purpose:** The payment obligation of one paid registration (price snapshot and state).
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, registration_id)` to `event_registrations`.
- **Columns of note:** `amount_minor`, `currency`, `provider` (`manual`, `development_simulation`), `status` (`awaiting_proof`, `under_review`, `verified`, `rejected`, `cancelled`), `verified_at`.
- **Constraints:** `UNIQUE (organization_id, id)`. `UNIQUE (registration_id)`. `amount_minor > 0` (free registrations have no intent). Amount equals the registration snapshot (trigger). Transition guard trigger implements the state machine in `ARCHITECTURE.md` section 13. `verified` is terminal.
- **Indexes:** `(organization_id, status)`.
- **Deletion:** never.
- **RLS intent:** the registrant selects own. `payments.verify` selects the organization's rows. Writes only through guarded functions.
- **Audit:** created, verified, rejected, cancelled.

### 4.18 payment_attempts
- **Purpose:** One proof submission and its verification decision.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `(organization_id, payment_intent_id)` to `payment_intents`. `submitted_by`, `decided_by` to `profiles(id)`.
- **Columns of note:** `reference_text` (optional), `proof_bucket`, `proof_path`, `proof_mime`, `proof_size_bytes`, `proof_sha256`, `submitted_at`, `decision` (`approved`, `rejected`, null), `decided_at`, `decision_reason`.
- **Constraints:** partial `UNIQUE (payment_intent_id) WHERE decision IS NULL` (one open attempt). `(decision IS NULL) = (decided_by IS NULL) = (decided_at IS NULL)`. `decided_by <> submitted_by`. `proof_path` starts with `org/{organization_id}/payment-proofs/` (check). UPDATE allowed only to set the decision columns once, from null. DELETE rejected.
- **Indexes:** `(organization_id, payment_intent_id)`. Partial `(organization_id, submitted_at) WHERE decision IS NULL` for the review queue.
- **Deletion:** never. Proof objects are retained.
- **RLS intent:** the submitter selects own. `payments.verify` selects the organization's rows. Insert by the submitter on own open intent. Decision by `payments.verify`.
- **Audit:** proof submitted, decision recorded.

### 4.19 documents
- **Purpose:** Metadata of an organization document stored in the private `documents` bucket.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `organization_id` to `organizations`. `uploaded_by`, `archived_by` to `profiles(id)`.
- **Columns of note:** `title`, `description`, `access_level` (`members`, `restricted`), `storage_bucket`, `storage_path`, `original_filename` (sanitized, display only), `mime_type`, `size_bytes`, `sha256`, `archived_at`.
- **Constraints:** `UNIQUE (organization_id, id)`. `UNIQUE (storage_path)`. `storage_path` starts with `org/{organization_id}/documents/` (check). `size_bytes` between 1 and the cap (10 MB). MIME in the allowlist (check).
- **Indexes:** `(organization_id, access_level) WHERE archived_at IS NULL`.
- **Deletion:** logical only (`archived_at`). Object purge is a manual, audited operation.
- **RLS intent:** `members` level: active members select. `restricted` level: `documents.view_restricted` or `documents.manage`. Insert by `documents.upload`. Archive by `documents.manage`. Signed URLs are issued by the backend, which re-checks.
- **Audit:** upload, access URL issued (document ID and requester, no URL), archive.

### 4.20 announcements
- **Purpose:** Organization announcement (Could priority).
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **FKs:** `organization_id` to `organizations`. `created_by` to `profiles(id)`.
- **Columns of note:** `title`, `body`, `body_format` (`plain`, `markdown`), `audience` (`members`, `core_team`), `published_at`, `archived_at`.
- **Constraints:** `UNIQUE (organization_id, id)`. Title length 1 to 150. Body length at most 10000. Content is stored as submitted and sanitized on render.
- **Indexes:** `(organization_id, published_at DESC) WHERE archived_at IS NULL`.
- **Deletion:** archive only.
- **RLS intent:** active members select audience `members`. Audience `core_team` needs `announcements.manage`. Write by `announcements.manage`.
- **Audit:** create and archive (low priority).

### 4.21 audit_logs
- **Purpose:** Append-only record of sensitive actions.
- **PK:** `id`. A `seq bigint generated always as identity` column with a `UNIQUE` index gives stable ordering. Readers order by `seq`, not `occurred_at`, and `seq` is never supplied by the caller.
- **Organization ownership:** `organization_id` (nullable only for platform-level actions such as category changes or profile disabling).
- **FKs:** `organization_id` to `organizations`. `actor_user_id` to `profiles(id)` (null for `system`).
- **Columns of note:** `actor_type` (`user`, `platform_admin`, `system`), `action text`, `target_type`, `target_id uuid`, `request_id uuid`, `occurred_at`, `metadata jsonb`.
- **Constraints:** `UNIQUE (organization_id, id)` where org not null. Action regex `^[a-z_]+\.[a-z_]+$`. Metadata size cap (8 KB) and a trigger that rejects keys named `token`, `password`, `secret`, `signed_url`, `authorization`. BEFORE UPDATE OR DELETE OR TRUNCATE trigger raises. Privileges revoked. Insert only through `audit.append()`.
- **Indexes:** `(organization_id, occurred_at DESC)`. `(organization_id, action, occurred_at DESC)`. `(target_type, target_id)`. `(actor_user_id, occurred_at DESC)`.
- **Deletion:** never.
- **RLS intent:** select by `audit.view` in the organization. Rows with null organization: Platform Administrator only. No insert policy for direct DML.
- **Audit:** this table is the audit.

## 5. Cross-table rules summary

| Rule | Mechanism |
|---|---|
| A child row cannot reference another organization's parent | Composite FKs on `(organization_id, id)` |
| One owner per organization, never removable by others | Partial unique index, trigger, ownership transfer function |
| No double check-in | Partial unique index on `event_checkins(registration_id) WHERE reversed_at IS NULL` |
| No double registration | Partial unique index on `(event_id, user_id)` for active statuses |
| Capacity not exceeded | Row lock on ticket type plus constraint trigger |
| Payment decided once | Guarded UPDATE plus `UNIQUE` link to income transaction |
| Financial and audit rows immutable | Triggers plus revoked privileges |
| Price and capacity locked after first registration | Trigger on `event_ticket_types` (4.11) |
| One payment intent produces one income entry | `UNIQUE (source_payment_intent_id)` on `financial_transactions` |
| Invitation token single use, stored hashed | `UNIQUE (token_hash)` plus guarded `pending` update |
| Audit order is stable | `audit_logs.seq` identity column |
| No hard delete of financial, payment, check-in, or audit rows | Revoked privileges, BEFORE DELETE OR TRUNCATE triggers, `ON DELETE RESTRICT` (section 1, item 9) |
| Creator cannot approve own expense | Trigger on `expense_approvals` |
| Submitter cannot verify own payment | Check on `payment_attempts` |

## 6. Seed requirements

Migrations seed the `permissions` catalog and the `organization_categories` lookup. Role templates (`RBAC_MATRIX.md` section 3) are created for an organization when Platform Administrator approves it. Demo Seed Data (two organizations with an owner, an administrator, and a member each) is a separate command and the only place university wording may appear.

## 7. Delivered by `04-organization-tenancy`

Migration `supabase/migrations/20250101000200_organizations_tenancy.sql`.

**Tables.** `organization_categories` (six seeded codes, `is_active`), `organizations`, `organization_memberships`, `audit_logs`. RLS is enabled and forced on all four. `anon`, `authenticated`, and `PUBLIC` have no privileges. `app_authenticated` has SELECT plus column-level INSERT and UPDATE grants only (for example no UPDATE on `slug`, `currency`, `category_id`, or `created_by`).

**Slug.** `slug` is `citext`. The CHECK casts to `text` and requires `slug::text = lower(slug::text)` and `NOT app.is_reserved_slug(slug::text)` (D-4). The Python `RESERVED_SLUGS` list equals the SQL list.

**`audit_logs`.** Columns as in 4.21 (`seq` identity, nullable `organization_id`, `actor_type`, `metadata` at most 8 KB). Indexes: `(organization_id, occurred_at DESC)`, `(organization_id, action, occurred_at DESC)`, `(target_type, target_id)`, `(actor_user_id, occurred_at DESC)`. Triggers reject secret-like metadata keys and reject UPDATE, DELETE, and TRUNCATE. Rows are written only through `audit.append()`.

**Helpers** (`SECURITY DEFINER`, fixed `search_path`, revoked from `PUBLIC`, executable by `app_authenticated`):

| Function | Purpose |
|---|---|
| `app.is_reserved_slug(text)` | Reserved slug list for the CHECK. |
| `app.is_active_member(org)` | Caller has an active membership. |
| `app.is_active_owner(org)` | Caller is the active owner. |
| `app.is_platform_admin()` | Reads `profiles.is_platform_admin` for the caller. |
| `app.is_pending_creator(org)` | Caller created a `pending` organization. Lets the owner membership INSERT pass RLS (D-5). |
| `app.transfer_ownership(org, new_owner)` | Atomic owner swap. Appends `organization.ownership_transferred`. |
| `audit.append(...)` | The only insert path into `audit_logs`. |

**Triggers.** Organization status transition table, immutable columns, column guard, owner guard on memberships, and deferred constraint triggers that require exactly one active owner per organization.

**Public view.** `public.public_organizations` returns `slug`, `name`, `description`, `category_code`, `category_label`, `logo_path` for `status = 'approved'`. It is owned by the migration owner and is not `security_invoker`, so it relies on the owner bypassing RLS (D-10, D-11). `app_authenticated` has SELECT on the view for public reads.

**Audit actions written.** `organization.registered`, `organization.owner_assigned`, `organization.approved`, `organization.rejected`, `organization.suspended`, `organization.reinstated`, `organization.ownership_transferred`. Metadata never holds reason text or email. Decisions store `reason_length`.

**Known gap.** Settings changes are not audited (see 4.2).

**Rollback.** The migration starts with a manual ROLLBACK NOTE comment block, because Supabase CLI migrations have no down step.

Access by organization status: `ORGANIZATION_STATUS_ACCESS.md`.
