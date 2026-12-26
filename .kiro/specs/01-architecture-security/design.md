# Design Document: Architecture and Security (01-architecture-security)

## Overview

This design defines how Joro authenticates users, resolves the organization tenant, authorizes every operation, isolates data with Row Level Security, protects files, records audit entries, handles money and tickets, separates environments, and reports errors. It covers 15 topics and a 21-table schema. It contains no application code and no migrations. Implementation stops after design approval.

The stack is fixed by the workspace rules: React, Vite, TypeScript, FastAPI, Supabase PostgreSQL, Auth, Storage, and RLS. FastAPI is the primary authorization layer. PostgreSQL RLS is defense in depth. The browser never reads or writes tenant data except through FastAPI. All 16 decisions are APPROVED and collected in the last section. Code blocks use Python-style signatures because FastAPI is named in the request. They are design contracts, not implementation.

The details live in six deliverable documents in `d:\fyp\docs`. This file summarizes them.

| Document | Content |
|---|---|
| `docs/ARCHITECTURE.md` | Topics 1 to 8 and 10 to 15: authentication, JWT, tenant resolution, authorization, RLS, roles, audit, adjustments, QR, payments, environments, errors, logging, backup |
| `docs/DATABASE_SCHEMA.md` | ERD and per-table specification for the 21 tables |
| `docs/RBAC_MATRIX.md` | Permission catalog, role templates, escalation rules |
| `docs/API_PLAN.md` | Endpoint list with permissions, errors, audit |
| `docs/THREAT_MODEL.md` | Threats, controls, 55 negative authorization cases |
| `docs/STORAGE_SECURITY.md` | Buckets, upload pipeline, signed URLs |

## Architecture

```mermaid
graph TD
    Browser[React + Vite + TS] -->|auth only| Auth[Supabase Auth]
    Browser -->|Bearer JWT| API[FastAPI]
    API --> Ctx[authenticate, resolve_org_context, require_permission]
    Ctx --> Svc[Service layer: scoped repositories]
    Svc -->|SET LOCAL role + claims| DB[(PostgreSQL + RLS)]
    Svc -->|audit.append, same transaction| DB
    API -->|service-role, narrow adapter| Storage[Storage private buckets]
    Browser -->|signed URL 60 s| Storage
```

| Topic | Decision (reference) |
|---|---|
| 1 Frontend-to-backend auth | supabase-js signs in and refreshes. API client sends Bearer JWT. No auth cookies. Exact CORS origins (ARCHITECTURE s3) |
| 2 JWT verification | Algorithm allowlist, JWKS or configured secret, `iss`, `aud=authenticated`, `exp`, `sub` UUID. Claims other than `sub` are not trusted for authorization (s4) |
| 3 Tenant resolution | Organization from URL path only. Non-member and foreign object both 404 (s5) |
| 4 Backend authorization | One dependency per route, deny by default, route-table test, scoped repositories, `extra="forbid"` (s6) |
| 5 RLS | Enabled and forced, helper functions, composite FKs, no grants to `anon` and `authenticated`, append-only triggers (s8) |
| 6 Role and permission resolution | Union of permissions of active, non-archived roles. Owner holds all. Resolved per request. Escalation rules (s7, RBAC_MATRIX) |
| 7 Private file access | Private buckets, upload via API, magic-byte check, signed URL at most 300 s, 404 on denial (STORAGE_SECURITY) |
| 8 Audit logging | Append-only, same transaction, fail closed, metadata allowlist (s10) |
| 9 Financial adjustment | Immutable transactions, adjustments reference the original, approvals in a separate append-only table, cashbook balance formula (s11) |
| 10 QR tokens | `secrets.token_urlsafe(32)`, SHA-256 at rest, opaque QR, atomic single-use check-in via partial unique index (s12) |
| 11 Manual payment verification | Server-side price snapshot, state machine, guarded idempotent decision, verifier differs from submitter (s13) |
| 12 Environment separation | One Supabase project per environment, startup validation, docs off in production (s14) |
| 13 Error handling | One envelope with request ID, 401/403/404/409/413/415/422/429/500/503, 429 retry hint, 404 for foreign objects and invitation failures (s15) |
| 14 Logging and monitoring | `structlog` JSON, request IDs, redaction, health and readiness endpoints (s16) |
| 15 Backup and recovery | Managed daily backups assumed, storage exported separately, restore drill (s17) |

## Sequence Diagrams

### Organization-scoped request with permission

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant D as PostgreSQL
    B->>A: POST /organizations/{org}/events (Bearer JWT)
    A->>A: verify JWT (alg, iss, aud, exp, sub)
    A->>D: load profile; load active membership for (user, org)
    alt no active membership or unknown org
        A-->>B: 404 not_found
    else membership without events.manage
        A-->>B: 403 forbidden
    else allowed
        A->>D: BEGIN; SET LOCAL role; set_config(claims)
        A->>D: INSERT event (organization_id from URL)
        A->>D: audit.append(...)
        A->>D: COMMIT
        A-->>B: 201
    end
```

### Check-in

```mermaid
sequenceDiagram
    participant S as Scanner
    participant A as FastAPI
    participant D as PostgreSQL
    S->>A: POST /organizations/{org}/events/{event}/check-ins {token}
    A->>A: require attendance.scan in org
    A->>D: find registration by sha256(token), org, event
    alt not found
        A-->>S: 404 ticket_not_found
    else found
        A->>D: INSERT event_checkins (partial unique on registration_id)
        alt unique violation
            A-->>S: 409 ticket_already_used
        else inserted
            A->>D: audit.append; COMMIT
            A-->>S: 201 checked in
        end
    end
```

### Payment decision

```mermaid
sequenceDiagram
    participant V as Verifier
    participant A as FastAPI
    participant D as PostgreSQL
    V->>A: POST /payment-attempts/{id}/decision {approved}
    A->>D: BEGIN; UPDATE attempt SET decision WHERE id AND decision IS NULL
    alt 0 rows
        A->>D: read stored decision
        A-->>V: 200 same decision, or 409 payment_already_decided
    else 1 row
        A->>D: lock intent; set verified; confirm registration; issue ticket
        A->>D: INSERT income (source_payment_intent_id unique); audit; COMMIT
        A-->>V: 200
    end
```

## Components and Interfaces

| Component | Responsibility | Boundary |
|---|---|---|
| `auth.jwt` | Verify token, return `Identity(user_id, email, email_verified)` | No database access |
| `auth.context` | Load profile, resolve organization, membership, permissions | Read-only queries |
| `authz.deps` | `public`, `authenticated`, `org_member`, `require_permission`, `platform_admin` dependencies | The only way routes declare access |
| `db.session` | Transaction per request, `SET LOCAL ROLE`, `set_config` of claims | Uses `app_backend` login role |
| `repos.*` | Scoped queries. Every method takes `organization_id` | No method accepts only an object ID |
| `services.*` | Business rules, status transitions, audit calls | One transaction per use case |
| `audit.append` | Insert audit row (SQL function) | Same transaction as the action |
| `storage.adapter` | Upload, signed URL, public URL | Only user of the service-role key |
| `tickets` | Token create, hash, rotate | Pure functions plus one SQL call |
| `errors` | Exception types and the envelope | Single mapping place for integrity errors |
| `logging` | `structlog` config and redaction | Applied at startup |

## Data Models

The 21 tables and the ERD are in `docs/DATABASE_SCHEMA.md`. Overview:

```mermaid
erDiagram
    profiles ||--o{ organization_memberships : user_id
    organization_categories ||--o{ organizations : category_id
    organizations ||--o{ organization_memberships : ""
    organizations ||--o{ organization_invitations : ""
    organizations ||--o{ organization_roles : ""
    organization_roles ||--o{ role_permissions : ""
    permissions ||--o{ role_permissions : ""
    organization_memberships ||--o{ membership_roles : ""
    organization_roles ||--o{ membership_roles : ""
    organizations ||--o{ events : ""
    events ||--o{ event_ticket_types : ""
    event_ticket_types ||--o{ event_registrations : ""
    event_registrations ||--o{ event_checkins : ""
    event_registrations ||--o| payment_intents : ""
    payment_intents ||--o{ payment_attempts : ""
    organizations ||--o{ financial_categories : ""
    financial_categories ||--o{ financial_transactions : ""
    financial_transactions ||--o| expense_approvals : ""
    organizations ||--o{ documents : ""
    organizations ||--o{ announcements : ""
    organizations ||--o{ audit_logs : ""
```

Key invariants (all in `DATABASE_SCHEMA.md` section 5): composite foreign keys keep children inside the parent's organization. One owner per organization. One active check-in per registration. One active registration per user and event. Capacity enforced under a row lock. Financial transactions, expense approvals, and audit logs reject UPDATE, DELETE, TRUNCATE. Money is `bigint` minor units plus a currency code.

Flags for approval: D-01 (Platform Administrator flag on `profiles` instead of a `platform_admins` table), D-02 (ticket hash on `event_registrations`), D-03 (history through `audit_logs`), D-06 (join rejection maps to `removed`).

## Core Interfaces and Key Functions

```python
@dataclass(frozen=True)
class Identity:            # from a verified JWT
    user_id: UUID
    email: str | None
    email_verified: bool

@dataclass(frozen=True)
class OrgContext:
    user_id: UUID
    organization_id: UUID
    membership_id: UUID
    is_owner: bool
    permissions: frozenset[str]

def verify_jwt(token: str, settings: AuthSettings) -> Identity: ...
async def resolve_org_context(db: Tx, identity: Identity, organization_id: UUID) -> OrgContext: ...
def require_permission(code: str) -> Callable[..., OrgContext]: ...
async def append_audit(db: Tx, *, ctx: OrgContext | None, action: str,
                       target_type: str, target_id: UUID, metadata: Mapping[str, Any]) -> None: ...
def new_ticket_token() -> tuple[str, str]: ...            # (raw_token, sha256_hex)
async def check_in(db: Tx, ctx: OrgContext, event_id: UUID, raw_token: str) -> CheckinResult: ...
async def decide_payment_attempt(db: Tx, ctx: OrgContext, attempt_id: UUID, decision: Decision) -> DecisionResult: ...
async def create_adjustment(db: Tx, ctx: OrgContext, original_id: UUID, effect: Effect,
                            amount_minor: int, reason: str) -> UUID: ...
async def issue_access_url(db: Tx, ctx: OrgContext, document_id: UUID) -> SignedUrl: ...
```

### verify_jwt
**Preconditions:** `token` is a string. Settings contain issuer, audience, algorithm allowlist, and key source.
**Postconditions:** Returns an `Identity` only if signature, `iss`, `aud`, `exp`, `nbf`, and `sub` (UUID) are valid and the algorithm is on the allowlist. Otherwise raises `Unauthenticated`. Never reads `user_metadata` or `app_metadata` for authorization. Never logs the token.

### resolve_org_context
**Preconditions:** `identity` verified. `organization_id` parsed from the URL.
**Postconditions:** Returns `OrgContext` only if an active membership exists for `(identity.user_id, organization_id)` and the organization is `approved` (except owner status reads). Raises `NotFound` for unknown organization or no active membership. Raises `Forbidden("organization_not_operational")` for a member of a non-approved organization. `permissions` is computed from the database in this call.

### check_in
**Preconditions:** `ctx.permissions` contains `attendance.scan`. `raw_token` matches the token shape.
**Postconditions:** Creates at most one non-reversed `event_checkins` row for the registration. Raises `NotFound` when no registration has `sha256(raw_token)` inside `ctx.organization_id` and `event_id`. Raises `Conflict("ticket_already_used")` on a second scan. Registration must be `confirmed` and the event `published`. Writes one audit row on success. Side effects are all-or-nothing.

### decide_payment_attempt
**Preconditions:** `payments.verify` held. Attempt belongs to `ctx.organization_id`. `ctx.user_id` differs from `submitted_by`.
**Postconditions:** The attempt gets one decision, once. Repeating the same decision returns the same result with no new rows. A different later decision raises `Conflict("payment_already_decided")`. On approval, exactly one income transaction exists for the intent and the registration is `confirmed` with a ticket issued.

### create_adjustment
**Preconditions:** `finance.adjust` held. Original is an income or an approved expense in `ctx.organization_id`. `amount_minor > 0`. Reason non-empty.
**Postconditions:** Inserts one `adjustment` row. The original is unchanged. Net reversal against the original never exceeds its amount. Raises `Conflict` when the target is an adjustment, pending, rejected, or the limit would be exceeded.

### issue_access_url
**Preconditions:** Document row found by `id` and `organization_id`, not archived.
**Postconditions:** Returns a URL with TTL at most 300 seconds only when the access rule passes. Raises `NotFound` otherwise. Writes an audit row without the URL.

## Algorithmic Pseudocode

```pascal
ALGORITHM authorize(request, required)
INPUT: request, required: one of public | authenticated | org_member | permission(code) | platform_admin
OUTPUT: context, or an HTTP error

BEGIN
  IF required = public THEN RETURN anonymous END IF
  identity <- verify_jwt(request.bearer)                 // 401 on failure
  profile <- load_profile(identity.user_id)
  IF profile.status = 'disabled' THEN RAISE Forbidden('account_disabled') END IF
  IF required = authenticated THEN RETURN identity END IF
  IF required = platform_admin THEN
    IF NOT profile.is_platform_admin THEN RAISE Forbidden END IF
    RETURN identity
  END IF
  org_id <- parse_uuid(request.path.organization_id)     // 404 on bad format
  ctx <- resolve_org_context(identity, org_id)           // 404 or 403 as defined
  IF required = permission(code) AND code NOT IN ctx.permissions THEN RAISE Forbidden END IF
  RETURN ctx
END
```

**Loop invariants:** none (no loops).

```pascal
ALGORITHM check_in(ctx, event_id, raw_token)
BEGIN
  ASSERT 'attendance.scan' IN ctx.permissions
  IF NOT matches_token_shape(raw_token) THEN RAISE NotFound('ticket_not_found') END IF
  h <- sha256_hex(raw_token)
  reg <- SELECT registration WHERE ticket_token_hash = h
         AND organization_id = ctx.organization_id AND event_id = event_id
  IF reg IS NULL THEN RAISE NotFound('ticket_not_found') END IF
  IF reg.status <> 'confirmed' OR event_not_open_for_checkin(event_id) THEN RAISE Conflict('ticket_not_valid') END IF
  TRY
    INSERT event_checkins(organization_id, event_id, registration_id, checked_in_by)
  CATCH unique_violation ON (registration_id WHERE reversed_at IS NULL)
    RAISE Conflict('ticket_already_used')
  END TRY
  append_audit('attendance.checked_in', reg.id)
  RETURN CheckinResult(reg.id)
END
```

```pascal
ALGORITHM decide_payment_attempt(ctx, attempt_id, decision)
BEGIN
  ASSERT 'payments.verify' IN ctx.permissions
  attempt <- SELECT attempt WHERE id = attempt_id AND organization_id = ctx.organization_id
  IF attempt IS NULL THEN RAISE NotFound END IF
  IF attempt.submitted_by = ctx.user_id THEN RAISE Forbidden('self_approval_not_allowed') END IF
  rows <- UPDATE attempt SET decision, decided_by, decided_at WHERE id = attempt_id AND decision IS NULL
  IF rows = 0 THEN
    current <- SELECT decision FROM attempt
    IF current = decision THEN RETURN stored_result(attempt_id) END IF
    RAISE Conflict('payment_already_decided')
  END IF
  intent <- SELECT intent FOR UPDATE
  IF decision = approved THEN
    set intent verified; set registration confirmed; issue ticket
    INSERT income(source_payment_intent_id = intent.id)   // unique, second insert impossible
  ELSE
    set intent rejected
  END IF
  append_audit('payment.decided', attempt_id)
  RETURN result
END
```

```pascal
ALGORITHM create_adjustment(ctx, original_id, effect, amount, reason)
BEGIN
  ASSERT 'finance.adjust' IN ctx.permissions AND amount > 0 AND reason <> ''
  orig <- SELECT tx WHERE id = original_id AND organization_id = ctx.organization_id FOR UPDATE
  IF orig IS NULL THEN RAISE NotFound END IF
  IF orig.kind = 'adjustment' THEN RAISE Conflict END IF
  IF orig.kind = 'expense' AND NOT approved(orig) THEN RAISE Conflict END IF
  net <- SUM(signed adjustments against orig)
  IF reversal_direction(orig, effect) AND |net| + amount > orig.amount THEN RAISE Conflict END IF
  INSERT adjustment(adjusts_transaction_id = orig.id, effect, amount, reason)
  append_audit('finance.adjusted', orig.id)
END
```

## Example Usage

```python
# Route declaration (design intent): permission is explicit, tenant comes from the path.
@router.post("/organizations/{organization_id}/events/{event_id}/check-ins", status_code=201)
async def post_check_in(body: CheckinIn,                      # extra="forbid", field: token only
                        ctx: OrgContext = Depends(require_permission("attendance.scan")),
                        event_id: UUID = Path(...), db: Tx = Depends(tx)):
    return await check_in(db, ctx, event_id, body.token)

# Expected results from the negative catalogue (docs/THREAT_MODEL.md section 5):
# member of A -> GET /organizations/{B}/events         => 404
# POST /organizations/{A}/events {organization_id: B}  => 422
# second scan of the same token                         => 409 ticket_already_used
# repeat approved decision                              => 200, one income row
# expired signed URL                                    => rejected by Storage
```

## Correctness Properties

### Property 1: Tenant isolation

For every organization-scoped endpoint E and every pair of organizations A and B, a caller who is not an active member of B receives 404 for E applied to any object of B, and the response body equals the body for a nonexistent ID.

**Validates: Requirements 3.4, 3.5**
### Property 2: Child containment

For every row in a tenant table with a parent, `child.organization_id = parent.organization_id`. An insert violating this fails with a foreign key error.

**Validates: Requirements 5.5, 5.6**
### Property 3: Deny by default

Every registered route declares exactly one access dependency. A route without one fails the route-table test.

**Validates: Requirements 4.1, 4.2**
### Property 4: No client trust

For every write schema S, adding a field named `organization_id`, `user_id`, `role`, `status`, `price`, or `payment_status` yields 422.

**Validates: Requirements 4.6, 4.7, 4.9**
### Property 5: Permission soundness

A caller can invoke an endpoint requiring permission P in organization O only if their active membership in O resolves P through an active role or ownership.

**Validates: Requirements 6.2, 6.3, 6.4**
### Property 6: No escalation

After any role assignment, the assignee's permissions are a subset of the union of the assigner's permissions, except when the assigner is the Owner.

**Validates: Requirements 6.6, 6.7, 6.8, 6.9**
### Property 7: Single owner

Each approved organization has exactly one active membership with `is_owner = true` at every commit.

**Validates: Requirements 6.10**
### Property 8: Single-use ticket

For every registration there is at most one `event_checkins` row with `reversed_at IS NULL`. N parallel scans of one token yield exactly one success.

**Validates: Requirements 10.9, 10.10, 10.11**
### Property 9: Opaque ticket

The QR payload equals the raw token. The database never stores the raw token. The payload contains no identifier of a user, registration, or event.

**Validates: Requirements 10.2, 10.3**
### Property 10: Capacity

For every ticket type, the count of `pending_payment` and `confirmed` registrations never exceeds `capacity`, under any interleaving.

**Validates: Requirements 11.3, 11.4, 11.5**
### Property 11: Payment idempotency

For every payment attempt, at most one decision exists. For every payment intent, at most one income transaction exists. Replaying the same decision changes no row.

**Validates: Requirements 11.9, 11.10, 11.11, 11.12, 11.13**
### Property 12: Server-side price

`event_registrations.price_minor_snapshot` equals the ticket type price at registration time regardless of the request body.

**Validates: Requirements 11.1, 11.2**
### Property 13: Immutable ledger

No UPDATE, DELETE, or TRUNCATE succeeds on `financial_transactions`, `expense_approvals`, `audit_logs` for the application role.

**Validates: Requirements 5.9, 8.3, 9.2**
### Property 14: Cashbook balance

For every organization, the balance equals income, plus increase adjustments, minus approved expenses, minus decrease adjustments, in integer minor units. No adjustment reverses more than its original amount.

**Validates: Requirements 9.3, 9.5, 9.6, 9.9**
### Property 15: Separation of duties

No expense is approved by its creator. No payment attempt is decided by its submitter.

**Validates: Requirements 9.8, 11.8**
### Property 16: Audit completeness

Every action in `SECURITY_BASELINE.md` section 4 that commits produces exactly one audit row in the same transaction. If the audit insert fails, the action does not commit.

**Validates: Requirements 8.1, 8.2**
### Property 17: File access

A signed URL is issued only after the access rule passes and expires within 300 seconds. Private objects have no policy for `anon` or `authenticated`.

**Validates: Requirements 7.1, 7.7, 7.10**
### Property 18: Log hygiene

Captured logs contain no JWT, password, Authorization header, token hash, or signed URL.

**Validates: Requirements 2.6, 14.3**

## Error Handling

| Scenario | Condition | Response | Recovery |
|---|---|---|---|
| Invalid or expired JWT | Verification fails | 401 `unauthenticated` | Client refreshes once, then signs out |
| Foreign or missing object, non-member | Scoped lookup returns nothing | 404 `not_found` | None. Same body in all cases |
| Missing permission | Member lacks code | 403 `forbidden` | Ask an Organization Administrator |
| Organization not approved | Status not `approved` | 403 `organization_not_operational` | Wait for Platform Administrator decision |
| Capacity reached | Count at capacity | 409 `event_full` | None |
| Replayed ticket | Partial unique violation | 409 `ticket_already_used` | None |
| Payment decided already | Guarded update returns 0 rows with a different decision | 409 `payment_already_decided` | Create a new attempt only if rejected |
| Upload invalid | Size, MIME, magic bytes | 413 or 415 | Correct file |
| Unknown request field | `extra="forbid"` | 422 `validation_error` | Fix the client |
| Audit insert fails | Database error | 500 `internal_error`, transaction rolled back | Retry. Alert in logs |
| Database down | Connection error | 503 | `/ready` fails, host restarts |

The full status table and envelope are in `ARCHITECTURE.md` section 15.

## Testing Strategy

**Unit:** JWT verification variants (expired, wrong audience, wrong issuer, bad algorithm, `none`), token hashing and shape, permission resolution, escalation rules, adjustment limits, error mapping, log redaction.

**Property-based (Hypothesis for Python, fast-check for frontend schemas):** permission resolution is the union of active roles. Adjustment sequences never exceed the original amount and balance matches the formula. Random role assignment sequences never escalate. Random interleavings of registrations never exceed capacity (with real database concurrency tests using `asyncio.gather`).

**Integration (Pytest, HTTPX, real PostgreSQL):** the 55 NA cases in `docs/THREAT_MODEL.md` section 5. Two-organization seed fixture. RLS tests run as each role against the database. Concurrency tests per NFR-CONC-1. Migration validation on a clean database plus a policy audit (every tenant table has RLS enabled and forced, no private bucket policy for `anon` or `authenticated`).

**Frontend:** component tests for loading, empty, error, and permission-denied states. A scan that never exposes the service-role key (bundle scan).

**CI gates:** `NFR-QUAL-1` list plus gitleaks, `npm audit`, `pip-audit`.

## Performance Considerations

Permission resolution is one indexed query per request, using `(membership_id) WHERE revoked_at IS NULL` and the primary keys of `role_permissions`. The demo scale (about 5 organizations, 300 members each) meets the 500 ms p95 target (NFR-PERF-1). The check-in path is one hash lookup and one insert, under the 2 second target (NFR-PERF-2). Pooler mode requires disabling prepared statements for asyncpg (APPROVED P-2). Cashbook summary uses an aggregate query over indexed `organization_id` and date, with no materialized view.

## Security Considerations

The threat list, controls, and residual risks are in `docs/THREAT_MODEL.md`. The highest-risk choices: (1) FastAPI as the single data gateway, with `anon` and `authenticated` roles holding no grants. (2) The service-role key confined to the storage adapter. (3) 404 versus 403 rules that avoid existence leaks. (4) Ledger and audit immutability enforced in the database. (5) Separation of duties for expenses and payments. Known limits to state in the report: browser token storage and XSS, signed URL lifetime, no malware scanning, manual verification diligence, and that superusers bypass RLS and triggers.

## Dependencies

Backend: those already listed in ADR-013 and `DEVELOPMENT_PLAN.md` (fastapi, pydantic, sqlalchemy, asyncpg, pyjwt, httpx, structlog, python-multipart, pytest, ruff, mypy, pip-audit). Possible additions that need approval and a stated purpose: a magic-byte detection library (purpose: file type check, alternative: hand-written signature table for the five allowed types), a rate-limiting library or database counter (P-4), `hypothesis` (property tests), a PyJWT crypto extra for ES256 or RS256. Frontend: those in the plan. No new frontend dependency is introduced by this design. No error-tracking service is added.

## Decisions (approved)

| # | Decision | Where used | Status |
|---|---|---|---|
| P-1 | ADR-003 Supabase CLI SQL migrations | All schema work | APPROVED |
| P-2 | ADR-004 `SET LOCAL` RLS context and asyncpg without prepared statements | `db.session`, RLS | APPROVED |
| P-3 | JWT signing mode: JWKS or shared secret | `auth.jwt` | APPROVED |
| P-4 | Rate-limiting mechanism | Scan, URL issuance | APPROVED |
| P-5 | Error tracking service | Monitoring | APPROVED |
| P-6 | Check-in time window (2 hours before start to 2 hours after end) | Attendance | APPROVED |
| P-7 | Require confirmed email for organization creation and invitation acceptance | Identity | APPROVED |
| P-8 | Python and Node pins, component library, Python host, monorepo layout | Stage 0 | APPROVED |
| P-9 | Staging environment | Environments | APPROVED |
| D-01 | Platform Administrator flag on `profiles` instead of a `platform_admins` table | Schema | APPROVED |
| D-02 | Ticket hash, version, and issue time on `event_registrations` instead of a `tickets` table | Schema, QR | APPROVED |
| D-03 | Membership, role, and registration history through `audit_logs` | Schema, R-MEM-2 wording | APPROVED |
| D-06 | Join rejection stored as `removed` | Membership | APPROVED |
| D-07 | Income counts without approval | Cashbook | APPROVED |
| S-1 | Upload size caps (10 MB documents, 5 MB proofs and receipts, 2 MB public images) | Storage | APPROVED |
| S-2 | Ticket rotation on every "show ticket" call | QR | APPROVED |

Approval records decisions only. No implementation, migration, or dependency is created.

Next workflow step (not started): derive requirements from this design, then tasks. No implementation is started.
