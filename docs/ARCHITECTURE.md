# Architecture

Status: design only. No application code exists. Terms follow `GLOSSARY.md`. Security rules follow `SECURITY_BASELINE.md`. Decisions follow `ARCHITECTURE_DECISIONS.md`. Decisions P-1 to P-9, D-01 to D-03, D-06, D-07, S-1, and S-2 are APPROVED. Approval records the decision only and installs nothing. Items still marked **PENDING** need approval before use.

Related: `DATABASE_SCHEMA.md`, `RBAC_MATRIX.md`, `API_PLAN.md`, `THREAT_MODEL.md`, `STORAGE_SECURITY.md`.

## 1. System context

```mermaid
graph LR
    U[Browser: React + Vite + TS] -->|Supabase Auth: sign-in, refresh| SA[Supabase Auth]
    U -->|HTTPS, Bearer JWT| API[FastAPI]
    API -->|SQLAlchemy async, limited role, RLS context| DB[(Supabase PostgreSQL)]
    API -->|service-role key: sign URLs, upload, Auth admin| ST[Supabase Storage]
    U -->|short-lived signed URL, GET only| ST
    SA --> DB
```

Rules that follow from this picture:
1. The browser talks to Supabase only for authentication (sign-up, sign-in, refresh, sign-out) and for downloading a file through a signed URL it received from FastAPI. All data reads and writes go through FastAPI.
2. The `anon` and `authenticated` database roles hold no table privileges. The browser cannot use PostgREST to read tenant data even though it holds the anon key.
3. The browser holds only `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_BASE_URL`. The frontend bundle contains no service-role key (checked by the bundle scan, NA-55). The frontend reads and writes tenant data only through FastAPI.
4. The service-role key exists only in backend environment variables and is used by a small `storage` and `auth_admin` adapter, never by request handlers that read tenant tables.

## 2. Request pipeline

```mermaid
sequenceDiagram
    participant B as Browser
    participant M as Middleware
    participant D as Dependencies
    participant H as Handler (service layer)
    participant DB as PostgreSQL
    B->>M: HTTPS request + Authorization: Bearer JWT
    M->>M: assign request_id, enforce body-size limit, CORS check
    M->>D: authenticate(token)
    D->>D: verify signature, exp, iss, aud, alg, sub
    D->>DB: load profile (status, is_platform_admin)
    D->>DB: resolve organization from URL, load active membership
    D->>D: require_permission(code)
    D->>H: AuthContext(user_id, org_id, permissions)
    H->>DB: BEGIN; SET LOCAL role + request.jwt.claims; business SQL scoped by organization_id
    H->>DB: INSERT audit_logs (same transaction)
    H->>DB: COMMIT
    H-->>B: response + X-Request-ID
```

Order matters. Authentication failures return 401 before any database work. A caller who is not an active member of the URL's organization gets 404, before any permission check. A caller who is an active member but lacks the permission gets 403.

## 3. Frontend-to-backend authentication

| Aspect | Design |
|---|---|
| Identity provider | Supabase Auth (email and password for the MVP). Other providers are not planned. |
| Browser session | `@supabase/supabase-js` stores the session and refreshes the access token. The API client reads the current access token and sends it as `Authorization: Bearer <jwt>`. |
| Cookies | FastAPI accepts authentication only through the `Authorization: Bearer` header and sets no authentication cookies. CSRF protection is not applicable (ADR-012). Re-evaluate if cookies are introduced. |
| 401 handling | The API client refreshes the session once and retries the request once. A second 401 signs the user out and redirects to sign-in. |
| Token storage risk | supabase-js default storage is browser storage, readable by script. Mitigation: strict CSP on Vercel, no `dangerouslySetInnerHTML`, sanitized Markdown only, no third-party scripts. State this limit in the report. |
| Route guards | React route guards only hide navigation. They are not authorization. |
| CORS | `ALLOWED_ORIGINS` is an exact list of origins configured per environment. No wildcard. Credentials mode is off. Allowed headers: `Authorization`, `Content-Type`, `X-Request-ID`. |
| Email verification | **APPROVED (P-7, Auth setting to configure in Stage 1).** Require confirmed email before creating an organization or accepting an invitation. The API checks the `email_confirmed_at`-derived claim exposed in the JWT. |

## 4. JWT verification

Performed in one FastAPI dependency, `authenticate`. Every protected route depends on it, directly or through `require_permission`.

| Check | Rule |
|---|---|
| Algorithm | Allowlist only: the algorithm configured in `JWT_ALGORITHMS` (asymmetric `ES256` or `RS256` when the Supabase project uses JWT signing keys, `HS256` for a legacy shared secret). `none` and any algorithm outside the allowlist are rejected. The `alg` header never selects the key. |
| Key source | JWKS from `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`, cached in memory with a refresh on unknown `kid` (rate limited). For HS256, `SUPABASE_JWT_SECRET` from the environment. **APPROVED (P-3):** JWKS with an asymmetric algorithm is the design. Stage 0 confirms the signing mode of the Supabase project. |
| `iss` | Must equal `{SUPABASE_URL}/auth/v1`. |
| `aud` | Must equal `authenticated`. |
| `exp`, `nbf` | Required. Clock leeway 30 seconds. |
| `sub` | Required, must parse as a UUID. This is the user ID. |
| `role` claim | Must be `authenticated`. Service-role tokens sent by a client are rejected. |
| Claims never trusted | `user_metadata`, `app_metadata` role or admin fields, and any custom claim for authorization. Platform Administrator status is read from `profiles.is_platform_admin` in the database. |
| Identity | The dependency returns an `Identity` with `user_id`, `email`, and `email_verified` only. |
| Failure | 401 `unauthenticated` when the token is missing, malformed, expired, signed with a disallowed algorithm (including `none`), has a wrong issuer or audience, or is a service-role token. The response never says which check failed. The log records the failure category, not the token. The token is never written to any log. |
| Profile check | After verification the dependency loads the profile. A missing profile is created on first call (idempotent upsert keyed on `sub`). While a profile is `disabled`, every authenticated request of that user gets 403 `account_disabled`. |

## 5. Organization tenant resolution

The tenant is never read from a request body, query string, or header. A supplied `organization_id` header or query parameter is ignored. It is taken from the URL path segment `/organizations/{organization_id}/...` and validated against the database.

```pascal
PROCEDURE resolve_org_context(user, organization_id)
  IF organization_id IS NOT a valid UUID THEN RAISE NotFound   // 404
  org <- SELECT organization WHERE id = organization_id
  membership <- SELECT membership WHERE organization_id = organization_id
                AND user_id = user.id AND status = 'active'
  IF org IS NULL OR membership IS NULL THEN
    RAISE NotFound            // 404, identical body for "missing" and "not yours"
  END IF
  IF org.status <> 'approved' THEN
    IF membership.is_owner AND route IS owner-status-read THEN ALLOW
    ELSE RAISE Forbidden('organization_not_operational')   // 403
  END IF
  permissions <- resolve_permissions(membership)
  RETURN OrgContext(user.id, org.id, membership.id, membership.is_owner, permissions)
END PROCEDURE
```

Rules:
1. Non-member, unknown ID, invalid UUID, and foreign ID all return the same 404 body. Existence is not revealed. A non-member who asks to join a pending organization also gets 404.
1a. A user may hold memberships in many organizations. Roles and permissions are scoped per organization.
2. Every child object lookup includes `organization_id = ctx.organization_id` in its `WHERE` clause. A repository method that takes only an object ID does not exist (scoped repository pattern).
3. Platform Administrators reach organization data only through `/platform/...` routes. They do not get implicit membership in organizations. Every `/platform` route requires the `profiles.is_platform_admin` database flag. An Organization Owner without the flag gets 403 `forbidden`.
4. Public routes (`/public/...`) use the organization slug, return only approved organizations and published events, and expose a fixed set of fields.
5. A body field named `organization_id` is rejected by `extra="forbid"` (422).
6. Repositories take `organization_id` on every method. No method looks up a tenant object by object ID alone.

## 6. Backend authorization

1. Deny by default. Each route declares exactly one of: `public()`, `authenticated()`, `org_member()`, `require_permission("code")`, `platform_admin()`.
2. A startup test walks the route table and fails if a route has none of these dependencies or more than one (NFR-SEC-2). A caller who lacks the required permission gets 403 `forbidden`. The endpoints, permissions, errors, and audit actions are listed in `API_PLAN.md`. No update or delete route exists for `financial_transactions` or `audit_logs`.
3. Ownership checks (own profile, own registration, own payment attempt) are expressed in the query (`WHERE user_id = ctx.user_id`), not in a post-fetch `if`.
4. Status transitions (membership, registration, payment, expense approval, check-in) are guarded in SQL (`UPDATE ... WHERE status = <expected>` and a row-count check) and by database triggers.
5. Input schemas: one Pydantic v2 model per operation, `model_config = ConfigDict(extra="forbid")`. A write body that contains `organization_id`, `user_id`, `role`, `status`, `price`, `price_minor`, `payment_status`, or `is_platform_admin` gets 422 `validation_error`. Price, payment status, user ID, and organization ID are derived from the verified JWT, the URL, and the database. Decisions use dedicated field names (for example `decision`), not `status`. Response models are separate from input models. ORM models are never bound to request bodies.
6. Separation-of-duties checks are enforced in the service layer and again in database triggers: expense approver differs from expense creator, payment decider differs from payment submitter.

## 7. Role and permission resolution

Full tables are in `RBAC_MATRIX.md`.

```pascal
FUNCTION resolve_permissions(membership) -> Set<PermissionCode>
  IF membership.status <> 'active' THEN RETURN {}
  IF membership.is_owner THEN RETURN ALL catalog codes
  RETURN SELECT DISTINCT p.code
         FROM membership_roles mr
         JOIN organization_roles r ON r.organization_id = mr.organization_id AND r.id = mr.role_id
         JOIN role_permissions rp ON rp.organization_id = r.organization_id AND rp.role_id = r.id
         JOIN permissions p ON p.id = rp.permission_id
         WHERE mr.membership_id = membership.id AND mr.revoked_at IS NULL AND r.archived_at IS NULL
END FUNCTION
```

1. The permission set of an active member is the union of the permissions of the member's active, non-archived roles, resolved from the database on every request. There is no cross-request cache in the MVP, so a suspension or role change takes effect on the next request. A suspended or removed membership resolves no permissions. A code absent from the resolved set is denied. A code absent from the catalog is always denied.
2. The catalog is a code constant mirrored by the `permissions` table, which has a unique `code` per permission and is seeded by migration. A test fails if they differ.
3. When an organization is approved, FastAPI creates that organization's role templates from `RBAC_MATRIX.md` section 3.
4. Escalation rules (each violation returns 403 `forbidden`; `RBAC_MATRIX.md` has the full text):
   - A non-owner assigner may assign only a role whose permissions are a subset of the assigner's own permissions.
   - A non-owner who edits a role cannot add a permission the editor lacks.
   - A caller cannot assign a role to the caller's own membership.
   - Only the Organization Owner can assign the Owner role or remove the Organization Owner.
5. The database keeps exactly one active membership with `is_owner = true` in each approved organization at every commit (partial unique index on `is_owner`, a trigger that blocks removal of the owner row, and a change of `is_owner` only through the ownership transfer function; see `DATABASE_SCHEMA.md`).
6. Role assignment and revocation are kept as history rows in `membership_roles` (`revoked_at` marks revocation) and as audit entries.

## 8. RLS defense in depth (PostgreSQL)

**APPROVED (P-1, P-2; ADR-003, ADR-004).**

| Layer | Control |
|---|---|
| Roles | `app_backend` (login role used by FastAPI, no `BYPASSRLS`) switches with `SET LOCAL ROLE app_authenticated` inside each transaction. `anon` and `authenticated` have no table grants. The migration owner role is used only for migrations. |
| Context | When FastAPI opens a transaction it runs `SET LOCAL ROLE app_authenticated` and `SELECT set_config('request.jwt.claims', :claims, true)` with the verified claims JSON. `SET LOCAL` and the transaction-local `set_config` end at commit or rollback, so no context leaks between pooled connections. Helper `app.current_user_id()` reads `sub` from the claims. Values are bound parameters. |
| Enablement | `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` on every tenant table. A migration test lists tables with `organization_id` and fails if any lacks both. |
| Helpers | Four functions in schema `app`: `app.current_user_id()`, `app.is_active_member(org uuid)`, `app.has_permission(org uuid, code text)`, and `app.is_platform_admin()`. The last three are `SECURITY DEFINER` with a fixed `search_path`. They read membership and role tables directly, which avoids recursive policy evaluation. |
| Grants | No privileges on tenant tables are granted to `anon` or `authenticated`. A PostgREST call with an anonymous or authenticated token to a tenant table is denied. Only `app_authenticated` holds the grants the policies need. |
| Policies | SELECT: member-level or permission-level per table (see `DATABASE_SCHEMA.md`). INSERT and UPDATE: `WITH CHECK` on `organization_id` and permission. DELETE: no policy on tables that forbid deletion. |
| Append-only | Triggers on `audit_logs`, `financial_transactions`, `expense_approvals` raise on UPDATE, DELETE, TRUNCATE (statement-level trigger for TRUNCATE). `UPDATE`, `DELETE`, and `TRUNCATE` privileges are revoked from `app_authenticated`, so the application role cannot run them. |
| Composite FKs | `(organization_id, id)` unique keys on every tenant table. Every child-to-parent relationship references `(organization_id, parent_id)`. Inserting a child whose `organization_id` differs from the parent's is rejected with a foreign key violation, and a database test checks this. |
| Isolation | A query run as a member, administrator, or owner of organization A returns zero rows of organization B. RLS tests run as each role against two seeded organizations. |
| Migration check | Migration validation fails if a tenant table lacks enabled and forced RLS. |
| Service key | The service-role key bypasses RLS. It is used only by the storage and Auth admin adapters. |

Why both layers: FastAPI is the primary control and gives precise 404 and 403 behavior. RLS catches a bug in a query (a missing `organization_id` filter) by returning zero rows instead of leaking data. RLS tests run as each role against two seeded organizations.

Known limits: a database superuser or the migration owner can bypass RLS. The service-role key bypasses RLS. Policies cannot produce 404 versus 403, only filter rows.

## 9. Private file access

Detailed in `STORAGE_SECURITY.md`. Summary: three buckets (`documents` private, `payment-proofs` private, `public-assets` public). Documents, payment proofs, and receipts are held in private buckets.

1. Upload only through FastAPI, which sends the file to Storage through the storage adapter. The adapter is the only component that holds the service-role key.
2. Only allowlisted MIME types are accepted, and magic bytes of the content are checked. A mismatch returns 415 `unsupported_media_type`. A file over the bucket's size cap returns 413 `payload_too_large`. The caps (10 MB documents, 5 MB proofs and receipts, 2 MB public images) are APPROVED decision S-1.
3. Object keys are `org/{organization_id}/{purpose}/{random}`. They contain no user-supplied file name.
4. Download uses a signed URL created after an authorization check. Default expiry is 60 seconds. Expiry is capped at 300 seconds, even if `SIGNED_URL_TTL_SECONDS` is set higher. Storage rejects the URL after it expires.
5. A caller who is not an active member of the document's organization, or lacks permission for its access level, gets 404 `not_found`. A payment proof URL is issued only to the submitter or a holder of `payments.verify`. Anyone else gets 404 `not_found`.
6. Each signed URL issuance writes an audit entry that does not contain the URL. The endpoint is rate limited (APPROVED P-4).
7. No storage policies grant `anon` or `authenticated` access to private buckets.

## 10. Audit logging

1. `audit_logs` is append-only. Triggers reject UPDATE, DELETE, and TRUNCATE, and those privileges are revoked from the application role.
2. When a sensitive action listed in `SECURITY_BASELINE.md` section 4 commits, exactly one audit row is inserted by the same transaction as the action it describes, through one function `audit.append(...)`. If the insert fails, the whole transaction rolls back (fail closed) and the API returns 500 `internal_error`. The action is never committed without its audit row.
3. Fields: `seq`, actor user ID, actor type (`user`, `platform_admin`, `system`), organization ID (null only for platform-level actions), action code, target type and ID, request ID, timestamp, sanitized metadata. `seq` is an identity column that gives stable ordering of entries.
4. Metadata allowlist per action. It holds status before and after, role IDs, amounts, and reasons. It never holds passwords, tokens, token hashes, signed URLs, provider secrets, proof file contents, or free-text profile data.
5. Actions audited are the list in `SECURITY_BASELINE.md` section 4. Membership, role, registration, check-in, and financial adjustment history rows are `audit_logs` entries with `before` and `after` status in metadata (see decision D-03 in `DATABASE_SCHEMA.md`, APPROVED).
6. Read access: only callers holding `audit.view` in the organization (Owner and Administrator templates) read that organization's rows, through `GET /organizations/{org}/audit-logs`. Platform Administrators read platform-level rows and any organization's rows through `/platform/audit-logs`.

## 11. Financial adjustment behavior

1. `financial_transactions` rows are immutable. Fields cannot be edited and rows cannot be deleted. Money is stored as `bigint` minor units with a currency code.
2. Expense approval state is not stored on the transaction. It is the existence and value of one `expense_approvals` row (decision `approved` or `rejected`). No row means pending.
3. A correction is a new `adjustment` row with `adjusts_transaction_id`, a positive `amount_minor`, an `effect` (`increase` or `decrease` on the cashbook balance), and a required non-empty reason. Creating it requires `finance.adjust`. The original row is left unchanged.
4. Rules: an adjustment targets an income or an approved expense, never another adjustment, a pending expense, or a rejected expense. Such a target returns 409 `conflict`. The net reversal against one original cannot exceed the original amount, otherwise 409 `conflict`. The check runs under a row lock on the original and is repeated in a trigger.
4a. An expense approver must differ from the expense creator. The service returns 403 `self_approval_not_allowed`, and a trigger on `expense_approvals` rejects the row as well.
5. Cashbook balance (integer minor units, one currency per organization):

```
balance = SUM(income)
        + SUM(adjustments with effect = increase)
        - SUM(expenses that have an approved decision)
        - SUM(adjustments with effect = decrease)
```

Income recorded by a user with `finance.record` counts immediately (decision D-07, APPROVED). Income created from a verified payment counts immediately. Pending and rejected expenses do not count. The UI label is "cashbook balance". The UI and API never use any other balance label.

## 12. QR token generation and verification

Decision references: ADR-008.

**Generation** (on `confirmed` free registration, and on payment verification):
1. `token = secrets.token_urlsafe(32)` (256 bits of entropy).
2. Store `sha256(token)` as lowercase hex in `event_registrations.ticket_token_hash` (unique; storage on `event_registrations` instead of a `tickets` table is decision D-02, APPROVED). Increment `ticket_version`. Set `ticket_issued_at`.
3. The QR encodes only the token string. No user ID, registration ID, event ID, or name.
4. The raw token is shown to the registrant once per issue call. Because only the hash is stored, the ticket page calls "show ticket", which rotates the token (new token, new hash, old token invalid; decision S-2, APPROVED). The client keeps the current token in memory for the session. Trade-off: two devices cannot show the same ticket at once. Alternative considered and rejected: store the token encrypted, which adds key management.

**Verification** (`POST /organizations/{org}/events/{event}/check-ins`):
1. Require `attendance.scan` in the URL's organization.
2. Validate token shape (43 URL-safe characters). A malformed token returns 404 `ticket_not_found` without a database lookup. Otherwise compute the hash.
3. Look up the registration by `ticket_token_hash`, `organization_id = ctx.org`, `event_id = path event`. Not found, or other organization, or other event: 404 `ticket_not_found`.
4. Registration must be `confirmed`, event `published` and not cancelled, and within the check-in window (event start minus 2 hours to event end plus 2 hours; decision P-6, APPROVED). Otherwise 409 `ticket_not_valid`.
5. Insert into `event_checkins`. The partial unique index on `registration_id` where `reversed_at IS NULL` makes the insert atomic and single-use. A unique violation returns 409 `ticket_already_used` with the first check-in time. No second row is created. When N scans of one token run in parallel, exactly one returns 201 and creates one row. A successful check-in writes one audit entry in the same transaction.
6. Compare with `hmac.compare_digest` where a hash is compared in application code. Rate limit the scan route and signed URL issuance per user, returning 429 `rate_limited` (decision P-4, APPROVED: mechanism, see section 16). A rejected scan writes a WARN log entry.

## 13. Manual payment verification

State machine for `payment_intents.status`:

```mermaid
stateDiagram-v2
    [*] --> awaiting_proof
    awaiting_proof --> under_review: proof submitted
    under_review --> verified: approved by payments.verify
    under_review --> rejected: rejected by payments.verify
    rejected --> awaiting_proof: member may resubmit
    awaiting_proof --> cancelled: registration cancelled
    under_review --> cancelled: registration cancelled
    verified --> [*]
    cancelled --> [*]
```

0. Registration (`POST .../events/{event}/registrations`): the server takes the ticket type row `FOR UPDATE`, counts `pending_payment` plus `confirmed` registrations, and inserts only below capacity. A full ticket type returns 409 `event_full`. A user who already holds an active registration for the event gets 409 `already_registered` (partial unique index). With 50 parallel requests for capacity 10, exactly 10 active registrations exist.
1. At registration for a paid ticket type the server copies `price_minor` and `currency` from `event_ticket_types` into `event_registrations.price_minor_snapshot` and `payment_intents.amount_minor`. Any price in the request body is rejected or ignored (422 under `extra="forbid"`). The client never sends a price.
2. The member submits proof (`payment_attempts` row with storage path). One open attempt per intent (partial unique index).
3. A user with `payments.verify` in the path organization posts a decision for an attempt inside that organization (otherwise 404). If the verifier is the submitter, the service returns 403 `self_approval_not_allowed` (also enforced by trigger). The service runs `UPDATE payment_attempts SET decision = :d, decided_by = :u, decided_at = now() WHERE id = :id AND decision IS NULL`.
   - Row count 1: continue. On approval, in the same transaction: intent to `verified`, registration to `confirmed`, ticket issued, income transaction inserted (linked by unique `source_payment_intent_id`), audit entry written.
   - Row count 0: read the existing decision. Same decision: return the stored result with 200 (idempotent replay). Different decision: 409 `payment_already_decided`. No second income row can exist because of the unique link. With 10 parallel approvals of one attempt, one income row and one confirmed registration result. On rejection, the intent moves to `rejected`.
4. Concurrent double clicks serialize on the attempt row. The intent row is locked `FOR UPDATE` before the registration changes.
5. A provider flagged `development_simulation` may mark an intent verified only when `ENABLE_DEVELOPMENT_SIMULATION=true` and `ENVIRONMENT != production`. The UI shows a "development simulation" label wherever it appears. No Easypaisa or other provider integration is claimed.

## 14. Environment separation

| Environment | Purpose | Supabase project | Data | Notes |
|---|---|---|---|---|
| `local` | Development | Local stack (needs Docker, not installed yet) or a personal dev project | Demo Seed Data | Only environment where `ENABLE_DEVELOPMENT_SIMULATION` defaults to true |
| `test` / CI | Automated tests | Ephemeral local Postgres in GitHub Actions | Generated fixtures | Migration validation against a clean database |
| `staging` | **APPROVED (P-9):** optional, skipped unless time allows. Pre-release check | Separate Supabase project | Demo Seed Data | Skip if time is short. If used: its own Supabase project, keys, `DATABASE_URL`, and `ALLOWED_ORIGINS` (HTTPS staging origin only), `ENVIRONMENT=staging`, interactive docs off, `ENABLE_DEVELOPMENT_SIMULATION` false unless explicitly set. No setting is copied from development or production. |
| `production` (demo) | The FYP demonstration | Separate Supabase project | Seeded demo organizations only | Service-role key, database URL, JWT settings differ per environment |

Rules:
1. One Supabase project per environment. Keys are never shared across environments.
2. Settings are loaded by Pydantic Settings. The backend refuses to start when a required value is missing or when `ENVIRONMENT=production` and `ALLOWED_ORIGINS` contains `*`, a localhost origin (`localhost`, `127.0.0.1`, `[::1]`), or a non-HTTPS origin. Invalid values (for example a malformed URL or a disallowed algorithm in `JWT_ALGORITHMS`) also stop startup with an error that names the setting, never its value.
3. Required backend settings: `ENVIRONMENT`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `JWT_ALGORITHMS`, `SUPABASE_JWT_SECRET` (HS256 only), `ALLOWED_ORIGINS`, `SIGNED_URL_TTL_SECONDS`, `ENABLE_DEVELOPMENT_SIMULATION`.
4. `.env.example` files carry placeholders. Real values live in Vercel, the Python host, and GitHub secret stores. gitleaks runs in CI.
5. Interactive API docs (`/docs`, `/openapi.json`) are on in `local` and `test`, off in `production`. The OpenAPI file is generated in CI for client type generation.
6. Demo seed data runs only through an explicit command and refuses to run when `ENVIRONMENT=production` unless a confirmation flag is given.

## 15. Error handling

One error envelope for every non-2xx response:

```json
{"error": {"code": "ticket_already_used", "message": "This ticket was already used.", "request_id": "uuid", "details": []}}
```

| Status | When | Example codes |
|---|---|---|
| 400 | Malformed request that is not a validation error | `bad_request` |
| 401 | Missing, invalid, or expired token | `unauthenticated` |
| 403 | Authenticated, active member, lacks permission. Also disabled account, non-operational organization, separation-of-duties violation | `forbidden`, `account_disabled`, `organization_not_operational`, `self_approval_not_allowed` |
| 404 | Object missing, or in another organization, or caller is not a member | `not_found`, `ticket_not_found` |
| 409 | State conflict or duplicate | `ticket_already_used`, `event_full`, `already_registered`, `payment_already_decided`, `invalid_transition` |
| 413 | File over size cap | `payload_too_large` |
| 415 | MIME or magic-byte mismatch | `unsupported_media_type` |
| 422 | Schema validation failure, including forbidden extra fields | `validation_error` with field paths only |
| 429 | Rate limit | `rate_limited` |
| 500 | Unhandled error | `internal_error` (generic message, details only in logs) |
| 503 | Database unavailable | `service_unavailable` |

Every envelope carries `request_id`, the same value as the `X-Request-ID` response header. A 429 response also sets a `Retry-After` header (seconds) and returns `details: [{"retry_after_seconds": n}]`. A 503 response uses `service_unavailable` when the database is unreachable and exposes no connection details.

Invitation links: an invalid, expired, used, revoked, or wrong-recipient token all return the same 404 `not_found` envelope with the same message and empty `details`. Only `request_id` differs.

Rules: no stack traces, SQL, table names, or internal IDs in responses. Validation details list field paths and rule names, not submitted values. Database integrity errors are mapped to 409 codes in one place. Frontend maps status to the four UI states: loading, empty, error, permission-denied (403 and 404 on organization routes).

## 16. Logging and monitoring

| Topic | Design |
|---|---|
| Format | `structlog` JSON to stdout. Fields: timestamp (UTC), level, event, request_id, user_id, organization_id, route template, method, status, duration_ms. |
| Request ID | Generated per request (UUID). An inbound `X-Request-ID` is accepted only if it is a valid UUID. Returned in the response header and in the error envelope. Stored in `audit_logs.request_id`. |
| Redaction | A processor drops or masks keys matching `authorization`, `token`, `token_hash`, `password`, `secret`, `provider_secret`, `key`, `cookie`, `jwt`, `signed_url`, `proof`. This covers JWTs, passwords, Authorization headers, token hashes, signed URLs, and provider secrets. The request ID is bound at request start and appears in every log line of that request. The same processor applies to events sent to an error-tracking service if P-5 is approved. Request and response bodies are never logged. Query strings of signed URLs are never logged. A log-capture test asserts no token, password, or Authorization header appears (NFR-SEC-5). |
| Personal data | Log IDs, not names or emails. |
| Security events logged at WARN | JWT failure category, 403 and 404 on organization routes, rejected scans, payment decision conflicts, upload rejections, rate limit hits. |
| Health | `GET /health/live` (process up, no secrets). `GET /health/ready` (database reachable). Both are outside `/api/v1`. |
| Monitoring | Host log viewer and Supabase logs. External uptime check on `/health/live`. Error tracking: none for the demo (APPROVED P-5). Structured stdout logs only. |
| Rate limiting | APPROVED (P-4): a database-backed counter, no new dependency. Required for the scan endpoint, sign-in adjacent endpoints, and signed URL issuance. Provisional rule: 30 scans per minute per user, 20 signed URLs per minute per user. |
| Retention | Application logs follow host defaults. `audit_logs` are kept for the life of the project. |

## 17. Backup and recovery assumptions

These are assumptions to verify against the chosen Supabase plan. The FYP demonstration does not claim production recovery guarantees.

| Item | Assumption |
|---|---|
| Database backups | Supabase managed daily backups. Point-in-time recovery depends on plan and is **not assumed**. |
| RPO / RTO targets | RPO up to 24 hours. RTO best effort, within one working day. Demo-scale targets only. |
| Storage objects | Database backups do not include Storage object contents. A weekly manual export of the `documents` and `payment-proofs` buckets to private storage outside Supabase is a documented procedure. |
| Schema | Rebuilt from `supabase/migrations` in git. |
| Demo data | Rebuilt from the seed command. |
| Secrets | Held in host and GitHub secret stores. Rotation procedure documented in the setup guide. |
| Restore drill | Restore the latest database backup and the latest storage export into a scratch project. Rehearse once before Stage 9, once within 7 days before the demonstration, and after any change to the backup or export procedure. Record date, duration, and result in the repository docs. |
| Restored together | Database rows and Storage objects. Database rows that reference files (`documents`, payment attempts with proofs, receipts) must be restored with the matching `documents` and `payment-proofs` bucket objects from the same period. A restore of one without the other leaves dangling references or orphaned files, and the drill checks for both. |
| Demo recovery limits | Up to 24 hours of database changes and up to 7 days of Storage uploads can be lost. No point-in-time recovery, no automatic failover, no recovery guarantee. Demo data is rebuilt from the seed command. |
| Append-only data | Audit logs and financial transactions exist in backups. Restoring an older backup loses newer audit entries. State this limit. |

## 18. Decisions touched by this design (approved)

| # | Decision | Needed before | Status |
|---|---|---|---|
| P-1 | ADR-003 Supabase CLI SQL migrations | Stage 0 | APPROVED |
| P-2 | ADR-004 RLS-aware backend access with `SET LOCAL` | Stage 1 | APPROVED |
| P-3 | Supabase JWT signing mode (JWKS or shared secret) | Stage 0 | APPROVED |
| P-4 | Rate limiting mechanism | Stage 5 | APPROVED |
| P-5 | Error tracking service | Stage 9 | APPROVED |
| P-6 | Check-in time window | Stage 6 | APPROVED |
| P-7 | Email confirmation required for organization creation and invitation acceptance | Stage 1 | APPROVED |
| P-8 | Python and Node pins, component library, Python host, monorepo layout | Stage 0 | APPROVED |
| P-9 | Staging environment | Stage 9 | APPROVED |

## 19. Dependencies and tooling named in this design

This design creates no dependency. The items below are named in the documents and are not in the approved stack of the tech rules. The decisions behind P-2, P-3, P-4, and P-5 are APPROVED, but approval installs nothing. Each dependency is still added only in the Stage 0 or later step that needs it, with its purpose stated (`DEVELOPMENT_PLAN.md`, "Dependency plan"; `ARCHITECTURE_DECISIONS.md`, ADR-013).

| Item | Purpose | Where named | Approval status |
|---|---|---|---|
| `asyncpg` | Async PostgreSQL driver under SQLAlchemy 2 | Section 8, `DATABASE_SCHEMA.md` | APPROVED (P-2), not installed |
| `pyjwt` (with cryptography for ES256 and RS256) | JWT verification with an algorithm allowlist | Section 4 | APPROVED (P-3), not installed |
| `structlog` | JSON logging with the redaction processor | Section 16 | **PENDING** (Stage 0) |
| `python-multipart` | Multipart file upload parsing | `STORAGE_SECURITY.md` | **PENDING** (Stage 0) |
| gitleaks | Secret scanning in CI | Sections 14 and 16, T-15 | **PENDING** (Stage 0) |
| `pip-audit`, `npm audit` | Dependency vulnerability review in CI | Quality gates | **PENDING** (Stage 0) |
| Rate limiting library or database counter | Scan and signed URL limits | Section 16 | APPROVED (P-4: database counter, no dependency) |
| Error tracking service (for example Sentry) | Production error reports | Section 16 | APPROVED (P-5): none for the demo |
