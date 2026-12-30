# Database Schema (design)

Status: design, partly delivered. Migration `20250101000100_profiles_auth.sql` delivered `profiles`. Migration `20250101000200_organizations_tenancy.sql` delivered `organization_categories`, `organizations`, `organization_memberships`, `audit_logs`, the helpers, and the public view (section 7). Migration `20250101000400_events_registration_attendance.sql` delivered `events`, `event_ticket_types`, `event_registrations`, and `event_checkins` (section 9). Migrations are SQL files in `supabase/migrations` (ADR-003, APPROVED as P-1). Terms follow `GLOSSARY.md`.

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
| D-06 | Join request rejection sets membership status to `removed` with an audit entry. | `GLOSSARY.md` fixes four membership statuses. | SUPERSEDED by `05-membership-rbac` (section 8): six statuses, rejection sets `rejected`. |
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
- **Columns of note:** `status` (six values since `05-membership-rbac`: `pending`, `active`, `rejected`, `suspended`, `left`, `removed`; see section 8.2), `is_owner boolean default false`, `requested_at`, `decided_at`, `status_changed_at`, `joined_at` (section 8.3).
- **Constraints:** `UNIQUE (organization_id, user_id)` (a user has one row per organization, rejoining reuses the row). `UNIQUE (organization_id, id)`. Partial `UNIQUE (organization_id) WHERE is_owner`. `CHECK (NOT is_owner OR status = 'active')`. Trigger: `is_owner` can change only inside the ownership transfer function. Removal of the owner row is rejected.
- **Indexes:** `(user_id, status)`. `(organization_id, status)`. The unique keys above.
- **Deletion:** never. Status `removed`.
- **RLS intent:** a user selects own rows in any organization. Members with `members.view` select all rows of their organization. Insert: the user for self with status `pending` only. Update: `members.manage` in that organization.
- **Audit:** join request, approval, rejection, suspension, reinstatement, removal, leave, ownership transfer (with before and after status).

### 4.5 organization_invitations
- **Purpose:** Core-team invitation with a single-use hashed token and expiry.
- **PK:** `id`.
- **Organization ownership:** `organization_id`.
- **Delivered shape:** superseded by section 8.4. Roles are held in `organization_invitation_roles` (up to 5 per invitation), there is no `role_id` column here, and the expiry cap is 7 days.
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
- **Constraints:** `UNIQUE (code)`, code regex `^[a-z_]+(\.[a-z_]+)+$`, `description` not empty.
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
- **Delivered shape:** superseded by sections 8.5 and 8.6. Columns are `template_key`, `is_owner_role`, `created_by`, `created_at`, `updated_at`. There is no `archived_at` or `is_system`, and an unused role is hard-deleted.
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
- **Delivered shape:** superseded by section 8.5. The PK is `(organization_id, membership_id, role_id)`, there are no `revoked_at` or `revoked_by` columns, and a revoked assignment is deleted. History lives in `membership.role_assigned` and `membership.role_revoked` audit rows.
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

Migrations seed the `permissions` catalog and the `organization_categories` lookup. Role templates (`RBAC_MATRIX.md` section 3) are created for an organization when the `organizations` row is inserted (section 8.7), and the migration backfills existing organizations. Demo Seed Data (two organizations with an owner, an administrator, and a member each) is a separate command and the only place university wording may appear.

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

## 8. Delivered by `05-membership-rbac`

Migration `supabase/migrations/20250101000300_membership_rbac.sql`. Where this section differs from the design text in section 4, this section describes the delivered schema. Like the earlier migrations, it begins with manual ROLLBACK NOTE comment blocks.

### 8.1 Summary

New tables: `permissions`, `organization_roles`, `role_permissions`, `membership_roles`, `organization_invitations`, `organization_invitation_roles`. Changed tables: `organization_memberships` (statuses, `joined_at`) and `audit_logs` (`subject_user_id`). RLS is enabled and forced on all six new tables. `anon`, `authenticated`, and `PUBLIC` have no privileges on them. `app_authenticated` has SELECT only. There is no INSERT, UPDATE, or DELETE policy or grant. Every write goes through the functions in 8.9.

### 8.2 Membership statuses

`memberships_status_chk` allows six values. Joro uses these terms in code and UI.

| Status | Meaning |
|---|---|
| `pending` | A join request awaits a decision. |
| `active` | The user is a member. |
| `rejected` | A join request was declined. The user may apply again. |
| `suspended` | Membership is paused. Roles are kept. |
| `left` | The user left. The user may apply again. |
| `removed` | A member was removed. Only an invitation (`accept`) restores it. |

`app.next_membership_status(current_status, decision)` is the single state table. It returns NULL for an illegal pair.

| Decision | From | To |
|---|---|---|
| `apply` | `rejected`, `left` | `pending` |
| `approve` | `pending` | `active` |
| `reject` | `pending` | `rejected` |
| `suspend` | `active` | `suspended` |
| `reinstate` | `suspended` | `active` |
| `remove` | `active`, `suspended` | `removed` |
| `leave` | `active` | `left` |
| `accept` (invitation) | `pending`, `rejected`, `left`, `removed` | `active` |

The trigger `memberships_transition_guard` (BEFORE UPDATE OF `status`, not `SECURITY DEFINER`) raises SQLSTATE `23514` when `OLD.status` to `NEW.status` is not produced by any decision. It runs after `memberships_owner_guard`. Index `memberships_org_status_changed_idx` on `(organization_id, status, status_changed_at DESC)` serves member lists.

### 8.3 `joined_at`

`organization_memberships.joined_at timestamptz NULL` records when the user became a member. Trigger `memberships_set_joined_at` (BEFORE INSERT OR UPDATE) sets it on an insert with status `active`, and on any change to `active` from `pending`, `rejected`, `left`, or `removed`. Reinstatement from `suspended` keeps the old value. The migration backfills active rows with `COALESCE(decided_at, created_at)`. `app_authenticated` has no UPDATE privilege on the column. It reads it through the existing table SELECT grant.

### 8.4 Invitations and invitation roles

`organization_invitations` (design 4.5, as delivered):

- Columns: `id`, `organization_id`, `email citext`, `token_hash char(64)`, `status`, `invited_by`, `created_at`, `expires_at`, `accepted_by`, `accepted_at`, `revoked_by`, `revoked_at`. No `role_id` column.
- Constraints: `UNIQUE (organization_id, id)`, `UNIQUE (token_hash)`, `token_hash ~ '^[0-9a-f]{64}$'`, email at most 254 characters and one `@`, `status IN ('pending', 'accepted', 'revoked', 'expired')`, `expires_at > created_at AND expires_at <= created_at + interval '7 days'`, and accepted and revoked column pairs that must agree with `status`.
- Indexes: partial unique `(organization_id, email) WHERE status = 'pending'`, and `(organization_id, status, created_at DESC)`.
- Column privilege: `app_authenticated` has column-level SELECT that omits `token_hash`. The hash is never readable through the API role.
- RLS: SELECT when `app.has_permission(organization_id, 'team.invite')`.

`organization_invitation_roles` links an invitation to the roles it grants:

- PK `(organization_id, invitation_id, role_id)`. Composite FKs to `organization_invitations (organization_id, id)` and `organization_roles (organization_id, id)`, both `ON DELETE CASCADE`. Index `(organization_id, role_id)`.
- Trigger `invitation_roles_guard` rejects the owner role.
- At most 5 roles per invitation, checked in `app.create_invitation`.
- RLS: SELECT when the caller holds `team.invite`.

### 8.5 Roles, permission columns, and assignments

`permissions` (global, 21 seeded rows):

| Column | Notes |
|---|---|
| `id uuid` | PK. |
| `code text` | Unique, `^[a-z_]+(\.[a-z_]+)+$`. |
| `description text` | Not empty. |
| `area text` | One of `organization`, `membership`, `team`, `roles`, `events`, `registrations`, `payments`, `attendance`, `finance`, `documents`, `announcements`, `audit`. |
| `is_enforced boolean` | `true` when a delivered function checks the code now. `true` for `members.view`, `members.manage`, `team.invite`, `roles.manage`. `false` for the other 17, which later specs enforce. |
| `sort_order smallint` | Unique. Gives the catalog a stable order. |

RLS: SELECT for any `app_authenticated` session.

`organization_roles`:

- Columns: `id`, `organization_id`, `name`, `description` (default `''`), `template_key`, `is_owner_role`, `created_by`, `created_at`, `updated_at`.
- Constraints: `UNIQUE (organization_id, id)`, name 2 to 50 characters after trimming, description at most 200, `template_key IN ('owner', 'administrator', 'treasurer', 'event_manager', 'member')` or NULL, and `is_owner_role = (template_key IS NOT DISTINCT FROM 'owner')`.
- Indexes: unique `(organization_id, lower(name))`, partial unique `(organization_id, template_key) WHERE template_key IS NOT NULL`, partial unique `(organization_id) WHERE is_owner_role`.
- Trigger `roles_owner_locked` rejects UPDATE and DELETE of the owner role.
- RLS: SELECT for active members.

`role_permissions`: PK `(organization_id, role_id, permission_id)`. Composite FK to `organization_roles` with `ON DELETE CASCADE`. FK to `permissions(id)`. Index `(permission_id)`. Trigger `role_permissions_owner_locked` rejects any change to the owner role's grants, except while `app.seed_role_templates` has set the transaction-local setting `app.role_seed` to `on`. The owner holds every catalog code implicitly. RLS: SELECT for active members.

`membership_roles`: PK `(organization_id, membership_id, role_id)`. Composite FK to `organization_memberships` and `organization_roles` (`ON DELETE RESTRICT`). Columns `assigned_by`, `assigned_at`. Index `(organization_id, role_id)`. Trigger `membership_roles_guard` rejects the owner role and rejects any role for the owner membership. RLS: SELECT through `app.can_see_membership_roles` (own active membership, `members.view`, or `roles.manage`).

### 8.6 Role deletion behavior

- A role is hard-deleted by `app.delete_role`. There is no archive.
- A role held by any membership is not deleted. The function raises `role_in_use`, and the foreign key from `membership_roles` (`ON DELETE RESTRICT`) backs it up.
- Deleting a role cascades to its `role_permissions` rows and to `organization_invitation_roles` rows. Pending invitations stay valid without that role. The `role.deleted` audit row records `pending_invitations_affected`.
- The owner role cannot be deleted (`role_locked`, and the `roles_owner_locked` trigger).
- Removing or rejecting a member, or a member leaving, deletes that membership's `membership_roles` rows. The audit metadata keeps `cleared_role_ids`.
- Limits: 25 roles per organization, 50 pending invitations per organization.

### 8.7 Seeding on organization insert

`app.seed_role_templates(org)` creates five template roles for one organization and grants their permissions. It is idempotent: an existing template is left untouched, including edits to its grants. It writes no audit row.

| `template_key` | Grants |
|---|---|
| `owner` | All 21 codes, written only during seeding. |
| `administrator` | All 21 codes. |
| `treasurer` | `payments.verify`, `finance.view`, `finance.record`, `finance.adjust`, `documents.upload`, `documents.view_restricted`. |
| `event_manager` | `members.view`, `events.manage`, `events.publish`, `registrations.view`, `attendance.scan`, `attendance.view`, `documents.upload`, `announcements.manage`. |
| `member` | None. |

The trigger `organizations_seed_roles` (AFTER INSERT on `organizations`, `SECURITY DEFINER`) calls the function, so templates exist from registration, before approval. The migration also runs the function for every organization that existed before it.

### 8.8 `subject_user_id` and `audit.append_internal`

`audit_logs.subject_user_id uuid NULL REFERENCES profiles(id)` names the user an action was done to (an applicant, a member, an invitee). `actor_user_id` stays the person who acted. Partial index `audit_logs_subject_idx` on `(organization_id, subject_user_id, seq DESC) WHERE subject_user_id IS NOT NULL`. The immutability triggers, the secret-key trigger, and the 8 KB cap apply unchanged.

`audit.append_internal(action, org, target_type, target_id, subject, request_id, metadata)` is the audit writer for the membership functions. It is `SECURITY DEFINER` with a fixed `search_path`. It takes the actor from `app.current_user_id()` (never from an argument), raises `42501` without a verified caller, and returns the new row id. Unlike `audit.append`, it does not require the caller to be an active member, because an applicant or invitee is not yet one. Execute is revoked from `PUBLIC`, `anon`, `authenticated`, and `app_authenticated`. Only the other `SECURITY DEFINER` functions call it.

Audit actions written: `membership.requested`, `membership.approved`, `membership.rejected`, `membership.suspended`, `membership.reinstated`, `membership.removed`, `membership.left`, `membership.role_assigned`, `membership.role_revoked`, `role.created`, `role.updated`, `role.deleted`, `invitation.created`, `invitation.revoked`, `invitation.accepted`. Metadata holds IDs, status values, and permission codes. It never holds an email address or token.

### 8.9 Function list

All functions are in schema `app` (plus `audit.append_internal`), with a fixed `search_path`. Mutating functions take the membership lock first (`app.lock_membership_set`), then check organization status and permission, then write the change and its audit row in one transaction.

**Callable by `app_authenticated` (API entry points)**

| Function | Permission | Purpose |
|---|---|---|
| `apply_for_membership(slug, request_id)` | Any user | Create or renew a `pending` application. |
| `decide_membership(org, membership, decision, request_id)` | `members.manage` | Approve, reject, suspend, reinstate, or remove. Not for self or the owner (suspend, remove). |
| `leave_organization(org, request_id)` | Active member, not owner | Set `left` and clear roles. |
| `set_membership_roles(org, membership, role_ids, request_id)` | `roles.manage` | Replace a member's roles. Not for self, an inactive member, or the owner. |
| `create_role(org, name, description, codes, request_id)` | `roles.manage` | Create a role with permissions. |
| `update_role(org, role_id, name, description, codes, request_id)` | `roles.manage` | Rename, edit, or change permissions. NULL arguments leave a part unchanged. |
| `delete_role(org, role_id, request_id)` | `roles.manage` | Delete an unused role. |
| `create_invitation(org, email, role_ids, token_hash, request_id)` | `team.invite` | Store a hashed token with up to 5 roles. |
| `revoke_invitation(org, invitation_id, request_id)` | `team.invite` | Revoke a pending invitation. |
| `accept_invitation(token_hash, request_id)` | Verified email matching the invitation | Activate the membership and grant the roles. |
| `list_members(org, status_filter, core_team, page_limit, page_offset)` | `members.view` | Paged member list. Page size at most 50. |
| `member_directory(org, page_limit, page_offset)` | Active member | Display names of active members. |
| `my_applications()` | Any user | The caller's `pending` and `rejected` applications. |
| `next_membership_status(current_status, decision)` | None | Pure state table (8.2). |
| `my_permission_codes(org)` | None | Codes of the caller's active membership. Owner gets all. |
| `has_permission(org, code)` | None | Used by RLS policies and the API. |
| `can_see_membership_roles(org, membership)` | None | Used by the `membership_roles` policy. |

**Internal (no grant to `app_authenticated`)**

`codes_of_membership`, `role_codes`, `caller_can_grant`, `org_is_approved`, `lock_membership_set`, `require_operational`, `require_permission`, `inviter_still_allowed`, `raise_membership_conflict`, `seed_role_templates`, `organizations_seed_roles`, and the guard trigger functions `memberships_transition_guard`, `memberships_set_joined_at`, `roles_owner_locked`, `role_permissions_owner_locked`, `membership_roles_guard`, `invitation_roles_guard`.

**Escalation rule.** Granting, revoking, creating, editing, or deleting roles, and acting on a member with `suspend`, `reinstate`, or `remove`, requires the caller to be the owner or to hold every permission involved (`app.caller_can_grant`). Otherwise the function raises `escalation_not_allowed`.

**Error vocabulary.** Functions raise SQLSTATE `P0001` with a stable message (`not_found`, `invalid_transition`, `self_change_not_allowed`, `owner_protected`, `role_locked`, `role_in_use`, `role_name_taken`, `role_limit_reached`, `invitation_exists`, `invitation_limit_reached`, `escalation_not_allowed`, `membership_not_active`, `owner_cannot_hold_roles`, `organization_not_operational`, `application_pending`, `already_member`, `membership_suspended`, `membership_removed`). Permission and identity failures use `42501` (`forbidden`, `email_not_verified`). The backend maps these messages to HTTP responses.

## 9. Delivered by `06-events-registration-attendance`

Migration `supabase/migrations/20250101000400_events_registration_attendance.sql`. Where this section differs from the design text in 4.10 to 4.13, this section describes the delivered schema. The file begins with a manual ROLLBACK NOTE block and does not edit earlier migrations.

### 9.1 Summary

New tables: `events`, `event_ticket_types`, `event_registrations`, `event_checkins`. RLS is enabled and forced on all four. `PUBLIC`, `anon`, `authenticated`, and `app_authenticated` have no INSERT, UPDATE, DELETE, or TRUNCATE privilege. `app_authenticated` has SELECT only. Every write goes through the functions in 9.6. The migration sets `permissions.is_enforced = true` for `events.manage`, `events.publish`, `registrations.view`, `attendance.scan`, `attendance.view`, and `attendance.reverse`. It inserts and deletes no permission row.

Every table carries `organization_id`. Child tables use composite foreign keys `(organization_id, parent_id)` with `ON DELETE RESTRICT`, so a child cannot point at another organization's parent. Each table has `UNIQUE (organization_id, id)` as the FK target.

### 9.2 Tables and constraints

**`events`**

- Columns: `title`, `description` (default empty), `format` (`physical`, `online`, `hybrid`), `visibility` (`public`, `members_only`, default `public`), `cost_designation` (`free`, `paid`), `starts_at`, `ends_at`, `registration_opens_at`, `registration_closes_at`, `location`, `online_url`, `status`, `published_at`, `cancelled_at`, `completed_at`, `archived_at`, `cancel_reason`, `created_by`, `created_at`, `updated_at`.
- Stored `status`: `draft`, `published`, `cancelled`, `completed`, `archived`. Derived states (registration open, ongoing, ended, sold out) are computed at read time from timestamps and counts. No column stores them.
- CHECKs: title 3 to 120 characters after trim, description at most 5000, `ends_at > starts_at`, `registration_closes_at > registration_opens_at` and `<= ends_at`, location at most 200, `online_url` at most 2048 and starting with `https://`, `cancel_reason` 3 to 500 characters after trim. `events_publish_fields_chk`: a published or later event has a location unless `online`, and an `online_url` unless `physical`. `events_status_ts_chk`: each non-draft status has its timestamp, and `cancelled` also has a reason.
- Indexes: `(organization_id, status, starts_at DESC, id)`. Partial `(starts_at) WHERE status = 'published' AND visibility = 'public'`.

**`event_ticket_types`**

- Columns: `name`, `price_minor bigint`, `currency char(3)`, `capacity integer`, `sales_open_at`, `sales_close_at`, `is_active`, timestamps.
- CHECKs: name 2 to 60 characters, `price_minor >= 0`, currency `^[A-Z]{3}$`, `capacity >= 1`, `sales_close_at > sales_open_at`.
- Indexes: unique `(event_id, lower(btrim(name)))`. `(organization_id, event_id)`.

**`event_registrations`** (an Event Registration)

- Columns: `ticket_type_id`, `user_id` (to `profiles`), `status`, `price_minor_snapshot`, `currency`, `ticket_token_hash char(64)`, `ticket_version`, `ticket_issued_at`, `created_at`, `updated_at`, `cancelled_at`, `cancelled_by`.
- Status: `pending_payment`, `confirmed`, `cancelled`, `rejected`.
- CHECKs: price snapshot `>= 0`, hash is 64 lowercase hex characters, `ticket_version >= 0`, a hash exists only when `status = 'confirmed'`, `cancelled_at` and `cancelled_by` are both set or both null, and set exactly when `status = 'cancelled'`.
- Indexes: partial unique `(event_id, user_id) WHERE status IN ('pending_payment','confirmed')`. Partial unique `(ticket_token_hash) WHERE ticket_token_hash IS NOT NULL`. `(organization_id, event_id, status, created_at, id)`. `(user_id, created_at DESC, id)`. Partial `(ticket_type_id)` on active statuses.

**`event_checkins`**

- Columns: `registration_id`, `method` (`qr`, `manual`), `checked_in_by`, `checked_in_at`, `reversed_at`, `reversed_by`, `reversal_reason`.
- CHECKs: the three reversal columns are all set or all null. The reason is 3 to 500 characters after trim.
- Indexes: partial unique `(registration_id) WHERE reversed_at IS NULL` (one active check-in per registration). `(organization_id, event_id, checked_in_at DESC)`.
- A reversed row stays. A later check-in inserts a new row.

### 9.3 Triggers

All trigger functions are in schema `app`, have no grant to an API role, and raise SQLSTATE `23514` unless noted. The message is the error code. Functions that read other tables are `SECURITY DEFINER` so forced RLS does not hide rows from them.

| Table | Trigger | Rule |
|---|---|---|
| `events` | `events_transition_guard` | Allowed pairs: `draft` to `published` or `cancelled`. `published` to `cancelled` or `completed`. `completed` or `cancelled` to `archived`. Else `invalid_event_transition`. |
| `events` | `events_lock_guard` | `organization_id` and `created_by` never change. Content is frozen in `completed`, `cancelled`, `archived` (`event_locked`). `format`, `visibility`, `cost_designation` are frozen while `published` (`event_field_locked`). |
| `events` | `events_publish_guard` | Publishing needs at least one active ticket type (`no_ticket_type`). |
| `events` | `events_no_delete`, `events_no_truncate` | Raise `delete_not_permitted`. Shared function `app.events_no_delete()`. |
| `event_ticket_types` | `ticket_types_currency` | Currency is copied from the organization on insert. The client value is ignored. |
| `event_ticket_types` | `ticket_types_price_guard` | Free event requires price 0 and paid event requires price above 0 (`ticket_price_invalid`). `sales_close_at <= events.ends_at` (`ticket_sales_window_invalid`). |
| `event_ticket_types` | `ticket_types_registration_guard` | `organization_id` and `event_id` never change. After any registration exists in any status, `price_minor` and `currency` are fixed. `capacity` cannot drop below the active count. Error `ticket_type_locked`. |
| `event_ticket_types` | `ticket_types_no_delete`, `ticket_types_no_truncate` | As above. |
| `event_registrations` | `registrations_status_guard` | A paid registration (price snapshot above 0) is never `confirmed`, on insert or update, until a later stage replaces the trigger (`paid_registration_not_confirmable`). Allowed pairs: `pending_payment` to `confirmed`, `rejected`, `cancelled`. `confirmed` to `cancelled`. Else `invalid_registration_transition`. `organization_id`, `event_id`, `user_id` never change (`registration_field_locked`). |
| `event_registrations` | `registrations_ticket_guard` | `ticket_token_hash`, `ticket_version`, and `ticket_issued_at` change only while the transaction-local setting `app.ticket_write` is `on`. Else SQLSTATE `42501`, `ticket_write_not_permitted`. |
| `event_registrations` | `registrations_capacity_check` | Deferred constraint trigger. Locks the ticket type row, counts `pending_payment` plus `confirmed`, and raises `event_full` when the count exceeds capacity. A direct insert cannot oversell. |
| `event_registrations` | `registrations_no_delete`, `registrations_no_truncate` | As above. |
| `event_checkins` | `checkins_event_match` | The registration belongs to the stated event (`checkin_event_mismatch`) and is `confirmed` (`registration_not_confirmed`). |
| `event_checkins` | `checkins_update_guard` | An UPDATE may set only the reversal columns, once (`checkin_already_reversed`, `checkin_field_locked`). |
| `event_checkins` | `checkins_no_delete`, `checkins_no_truncate` | As above. |

### 9.4 RLS policies

All four policies are SELECT policies `TO app_authenticated`. There is no INSERT, UPDATE, or DELETE policy.

| Table | Policy | Rows visible |
|---|---|---|
| `events` | `events_select` | Active members of the organization. Drafts only with `events.manage`. |
| `event_ticket_types` | `event_ticket_types_select` | Ticket types of events visible under `events_select`. |
| `event_registrations` | `event_registrations_select` | The registrant's own rows, or any row of the organization with `registrations.view`. |
| `event_checkins` | `event_checkins_select` | Any row with `attendance.view` or `attendance.scan`, or the check-in of the caller's own registration. |

A request without claims reads zero rows. Foreign-organization objects return 404 through the functions (9.6).

### 9.5 Ticket credential

The QR token is generated by the API (`secrets.token_urlsafe(32)`). Only its SHA-256 hex is stored in `event_registrations.ticket_token_hash`. The plain token is returned once and never stored, logged, or audited. A free registration is `confirmed` at once with `ticket_version = 1`. A paid registration is `pending_payment` with no hash and `ticket_version = 0`. Rotation replaces the hash and adds 1 to `ticket_version`. Cancellation clears the hash.

### 9.6 Functions (`app.*`)

All are `SECURITY DEFINER` with `SET search_path = ''`, EXECUTE granted to `app_authenticated` only. Lock order is event, ticket type, registration, check-in. Write functions read `clock_timestamp()` after their locks are held and write the audit row through `audit.append` in the same transaction. Writes check `app.require_operational(org)` first.

| Function | Permission | Purpose |
|---|---|---|
| `create_event(org, patch, request_id)` | `events.manage` | Insert a `draft`. The registration window defaults to creation time through the event start. Unknown keys raise `invalid_input`. |
| `update_event(org, event, patch, request_id)` | `events.manage` | Partial update. Rejects locked states, locked fields while published, a cost change that conflicts with ticket prices (`cost_designation_conflict`), and narrowing the time window while an active registration exists (`event_field_locked`). |
| `transition_event(org, event, action, reason, request_id)` | `events.publish` for `publish`, else `events.manage` | `publish`, `cancel` (reason 3 to 500 characters), `complete` (only after `ends_at`, else `event_not_ended`), `archive`. Returns the new status. |
| `create_ticket_type(org, event, patch, request_id)` | `events.manage` | Insert a ticket type. Name clash raises `ticket_type_name_taken`. |
| `update_ticket_type(org, event, ticket_type, patch, request_id)` | `events.manage` | Partial update. |
| `register_for_event(org, event, ticket_type, token_hash, request_id)` | Active member | Check order: event exists and is visible, event not `cancelled` (`event_cancelled`), event `published` (`event_not_open`), registration window (`registration_closed`), ticket type active and in its sales window (`ticket_type_unavailable`), no active registration (`already_registered`), capacity (`event_full`). Free: `confirmed` with hash. Paid: `pending_payment`, hash ignored. |
| `cancel_registration(org, registration, request_id)` | Registrant, or `events.manage` | Sets `cancelled`, `cancelled_at`, `cancelled_by`, clears the hash. Rejects a registration with an active check-in (`registration_checked_in`). Other callers get `not_found`. |
| `issue_ticket(org, registration, token_hash, request_id)` | Registrant | Rotate the ticket of a `confirmed` registration on a `published` event. Returns the new version. |
| `record_check_in(org, event, token_hash, request_id)` | `attendance.scan` | QR check-in on a `published`, not ended event (`event_not_open_for_check_in`). Every unusable token gives `ticket_not_found`. A used token gives `ticket_already_used`. |
| `record_manual_check_in(org, event, registration, request_id)` | `attendance.scan` | Manual check-in by registration ID. |
| `reverse_check_in(org, checkin, reason, request_id)` | `attendance.reverse` | Set the reversal columns (reason 3 to 500 characters). |
| `event_ticket_availability(org, event_ids)` | Active member | `is_full` flag per ticket type, no counts. |
| `event_registration_counts(org, event_ids)` | `registrations.view` or `events.manage` | `confirmed` and `pending_payment` counts per ticket type. |
| `list_event_registrations(org, event, status_filter, page_limit, cursor_ts, cursor_id)` | `registrations.view` | Display name, ticket type name, status. Existence is checked before the permission. No email, hash, or version. |
| `event_attendance(org, event, page_limit, cursor_ts, cursor_id)` | `attendance.view` | Counts plus a page of `confirmed` registrations with check-in state. |
| `my_registrations(page_limit, cursor_ts, cursor_id)` | Any user | The caller's registrations in `approved` organizations, newest first. |
| `public_list_events(slug, page_limit, cursor_ts, cursor_id)` | None (empty claims allowed) | `published`, `public` events of an `approved` organization. |
| `public_get_event(slug, event_ref)` | None | One such event. Every miss returns zero rows. |

Read functions cap `page_limit` at 101 so the API can request one extra row to detect a next page. Cursors are `(timestamp, id)`. Public reads return a fixed field set: location only for `physical` and `hybrid`, ticket types with an `is_available` flag, and no `online_url`, counts, or organization identifiers.

**Error vocabulary.** Functions raise SQLSTATE `P0001` with a stable message: `not_found`, `invalid_input`, `event_locked`, `event_field_locked`, `event_incomplete`, `no_ticket_type`, `invalid_event_transition`, `event_not_ended`, `cost_designation_conflict`, `ticket_sales_window_invalid`, `ticket_type_name_taken`, `event_cancelled`, `event_not_open`, `registration_closed`, `ticket_type_unavailable`, `already_registered`, `event_full`, `invalid_registration_transition`, `registration_checked_in`, `registration_not_confirmed`, `event_not_open_for_check_in`, `ticket_not_found`, `ticket_already_used`, `checkin_already_reversed`. Permission failures use `42501` (`forbidden`).

### 9.7 Audit actions

Metadata holds identifiers, `changed_fields`, `ticket_version`, `reason_length`, `from`, `to`, `status`, `method`, and `by_manager`. It never holds a token, hash, reason text, description, or email. A rejected request writes no row, because the transaction rolls back.

| Action | Written by | Metadata |
|---|---|---|
| `event.created` | `create_event` | `event_id` |
| `event.updated` | `update_event` | `event_id`, `changed_fields` |
| `event.published`, `event.cancelled`, `event.completed`, `event.archived` | `transition_event` | `event_id`, `from`, `to`. `event.cancelled` adds `reason_length`. |
| `ticket_type.created` | `create_ticket_type` | `event_id`, `ticket_type_id` |
| `ticket_type.updated` | `update_ticket_type` | `event_id`, `ticket_type_id`, `changed_fields` |
| `registration.created` | `register_for_event` | `registration_id`, `event_id`, `ticket_type_id`, `status` |
| `registration.cancelled` | `cancel_registration` | `registration_id`, `event_id`, `from` (the status before cancellation, `pending_payment` or `confirmed`), `by_manager` |
| `ticket.issued` | `register_for_event` (free, version 1), `issue_ticket` | `registration_id`, `event_id`, `ticket_version` |
| `checkin.recorded` | `record_check_in`, `record_manual_check_in` | `checkin_id`, `event_id`, `registration_id`, `method` (`qr` or `manual`) |
| `checkin.reversed` | `reverse_check_in` | `checkin_id`, `event_id`, `registration_id`, `reason_length` |

Registration confirmation, rejection, and payment actions are not written by this migration. A paid registration stays `pending_payment` until a later payments stage.

## 10. Guest registration, ticket link, search, dashboard (spec 09-core-flow-live)

Migration `20250101000500_guest_registration_dashboard.sql`. No earlier migration file is edited. Functions from earlier files that change are replaced with `CREATE OR REPLACE` and keep their signature and grants. The rollback note at the top of the file lists the reverse steps.

### 10.1 `event_registrations` changes

| Change | Detail |
|---|---|
| `user_id` | Now nullable. NULL marks a guest registration |
| `attendee_name text NULL` | 1 to 120 characters after trim |
| `attendee_email_lower text NULL` | Lowercase, up to 254 characters, basic `local@domain.tld` shape |
| `event_registrations_identity_chk` | Exactly one identity: `user_id` set with both attendee columns NULL (member), or `user_id` NULL with both attendee columns set (guest) |
| `event_registrations_cancelled_chk` (replaced) | `cancelled_by` needs `cancelled_at`. A member row needs both together. A guest row may have `cancelled_at` without `cancelled_by` (cancelled through the ticket link). `status = 'cancelled'` exactly when `cancelled_at` is set |
| `event_registrations_active_guest_email_key` | Partial unique `(event_id, attendee_email_lower) WHERE status IN ('pending_payment','confirmed') AND attendee_email_lower IS NOT NULL`. One active registration per email per event, case-insensitive because the value is stored lowercased |

RLS on `event_registrations` is unchanged and still forced. A guest row has no `user_id`, so it is visible only to callers with `registrations.view` in its organization, and to the SECURITY DEFINER functions below. A public session (empty claims) reads zero rows.

### 10.2 `public_registration_rate_limits`

Rate-limit counters for public routes, where there is no user ID. Columns `rate_key` (`ip:<sha256 hex>` or `email:<sha256 hex>`, CHECK-enforced, so a raw IP or email cannot be stored), `route`, `window_start`, `count`. Primary key `(rate_key, route, window_start)`. RLS enabled and forced with no policy, and no table privilege for any API role. Only `app.hit_public_rate_limit` reads or writes it. Rows older than one hour are deleted on the next hit for the same key. This table holds no `organization_id` because it is not tenant data.

### 10.3 Role template

`organization_roles_template_chk` now also allows `check_in_staff`. `app.seed_role_templates` seeds "Check-in Staff" with `attendance.scan` and `attendance.view`, and the migration backfills it for every existing organization (idempotent, `ON CONFLICT DO NOTHING`, no audit rows, the same as the original seed).

### 10.4 Functions

| Function | Access | Purpose |
|---|---|---|
| `audit.append_system(action, org, target_type, target_id, request_id, metadata)` | No API role | Audit row with `actor_type = 'system'` and no actor, for actions with no signed-in user |
| `app.hit_public_rate_limit(key, route, window_s)` | `app_authenticated` | Count one hit in the current window and return `(hit_count, window_start, db_now)`. Rejects a key that is not a hash |
| `app.register_guest(org_slug, event, name, email, token_hash, request_id)` | `app_authenticated`, empty claims allowed | Organization `approved`, event `published` and `public` (else `not_found`), registration window (`registration_closed`), free only (`payment_arranged_with_organizer`), an active free ticket type in its sales window (`ticket_type_unavailable`), capacity under the ticket type row lock (`event_full`), email unique per event (`already_registered`, also for a concurrent duplicate). Inserts a `confirmed` row with the token hash, version 1. Audit `registration.created` and `ticket.issued` (metadata `guest: true`, no email) |
| `app.cancel_guest_registration(registration, token_hash, request_id)` | Same | The hash must match a `confirmed` guest row, else `not_found`. Same lock order as `cancel_registration`. Rejects an active check-in (`registration_checked_in`). Clears the hash. Audit `registration.cancelled` |
| `app.public_get_ticket(token_hash)` | Same | Event title, times, format, location (physical and hybrid only), organization name, holder name, status, for one `confirmed` registration (guest or member). Never the email or hash. A malformed hash returns no row |
| `app.public_search_events(q, category_filter, page_limit, cursor_ts, cursor_id)` | Same | `published`, `public` events of `approved` organizations. `q` matches title, description, or organization name (`ILIKE`). `category_filter` is an organization category code. Cursor `(starts_at, id)`. `page_limit` capped at 51. Uses `events_public_starts_idx` |
| `app.organization_dashboard(org)` | Active member | `upcoming_events`, `registrations_this_week`, and the confirmed and checked-in counts of events that have started, in one statement |
| `app.export_event_registrations(org, event, request_id)` | `registrations.view` (checked after the event is found) | Up to 10,001 rows with name, email (guest column or `auth.users`), ticket type, status, registered and checked-in times. Audit `registrations.exported` with `row_count` only |
| `app.list_event_registrations(org, event, status_filter, name_query, page_limit, cursor_ts, cursor_id)` | `registrations.view` | New seven-argument overload with a case-insensitive name search (LIKE wildcards escaped). The six-argument version stays |
| `app.list_event_registrations` (six arguments), `app.event_attendance`, `app.record_check_in`, `app.record_manual_check_in` (replaced) | Unchanged | The display name is `COALESCE(profile display name, attendee_name)`, so guests appear on the organizer screens and in check-in results |

### 10.5 Audit actions added

| Action | Actor | Metadata |
|---|---|---|
| `registration.created`, `ticket.issued` (guest) | `system` | As in 9.7, plus `guest: true` |
| `registration.cancelled` (guest, through the ticket link) | `system` | `registration_id`, `event_id`, `from`, `guest: true` |
| `registrations.exported` | `user` | `event_id`, `row_count` |
