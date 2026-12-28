# Security Baseline

Applies to every stage. A stage is not complete until its relevant items pass.

## 1. Non-negotiable rules
1. `organization_id` is the tenant boundary on every tenant-owned record.
2. FastAPI authorizes every protected operation. UI checks are not authorization.
3. RLS is enabled and forced on all tenant tables. The anon role has no table access except explicit public views.
4. The Supabase service-role key exists only in backend environment variables. Never in frontend code, bundles, logs, or git.
5. Never trust client-supplied `organization_id`, role, price, payment status, or user ID. Derive them server-side from the JWT, URL, and database.
6. Payment status changes happen server-side only, idempotently.
7. QR tokens are random, opaque, hashed at rest, and carry no personal data.
8. Confidential files live in private buckets and are served through short-lived signed URLs after authorization.
9. Financial records and audit logs are never hard-deleted.
10. No secrets, tokens, passwords, or unnecessary personal data in logs.

## 2. Threat checklist and planned controls

| Risk | Control | Verification |
|---|---|---|
| Broken authentication | Supabase Auth, server-side JWT verification (signature, expiry, audience, issuer), rate limiting on auth-adjacent endpoints | Tests with expired, forged, and missing tokens |
| Broken object-level authorization | Every object lookup is scoped by `organization_id` plus permission check. Return 404 for foreign objects | Cross-organization tests per endpoint |
| Cross-organization data access | Composite FKs, RLS, scoped repository methods | Two-organization isolation test suite, RLS tests as each role |
| Mass assignment | Explicit Pydantic input schemas per operation with `extra="forbid"`. Never bind request bodies to ORM models | Tests that send `role`, `organization_id`, `status` fields and expect rejection |
| Unsafe file upload | Size cap, MIME allowlist, magic-byte check, random object keys, no execution, filename sanitized, stored original name as metadata only | Upload tests with spoofed types and oversize files |
| Insecure direct object references | UUIDs plus authorization (UUIDs are not secrets) | Per-endpoint foreign-ID tests |
| SQL injection | SQLAlchemy parameterized queries only, no string-built SQL | Lint rule review, code review |
| XSS | React escaping, no `dangerouslySetInnerHTML`, announcement text rendered as plain text or sanitized Markdown, strict CSP on Vercel | Tests with script payloads |
| CSRF | Bearer tokens in the Authorization header, no auth cookies. Revisit if cookies are introduced | Documented in ADR-012 |
| Leaked secrets | `.gitignore`, `.env.example` only, gitleaks in CI, pre-commit hook | CI job |
| Open storage buckets | Private by default, bucket policies reviewed, listing disabled | Storage policy tests |
| Unsafe signed URLs | Short expiry (minutes), generated after authorization, never stored | Tests for expiry and denied users |
| Duplicate payment processing | Unique idempotency keys, guarded state transitions, row locks in transactions | Concurrent and replay tests |
| QR token prediction | `secrets.token_urlsafe(32)`, hashed storage, constant-time compare, rate-limited scan endpoint | Unit tests, uniqueness test |
| Sensitive data in logs | Structured logging with a redaction filter, no request bodies or Authorization headers logged | Log capture tests |
| Unrestricted administrative endpoints | Platform Administrator is a server-verified flag stored in the database, not a JWT claim the user can edit (no `user_metadata`). All admin routes use a dedicated dependency | Tests that normal users and organization owners get 403 |

## 3. Authorization model
- Platform level: `platform_admins` table, checked server-side.
- Organization level: Organization Membership (status `active`) plus role permissions from the fixed catalog.
- Organization Owner holds all permissions and cannot be removed by others. Ownership transfer is an audited action.
- Deny by default. Routes declare required permission explicitly, and a test fails if a route has no authorization dependency.
- Suspended or unapproved organizations cannot operate, and their public pages are hidden.

## 3.1 Public routes and the per-user rate limit (D-2)
Every authenticated route uses the per-user `rate_limit` dependency. The `/api/v1/public` routes have no user, so they use no counter. Abuse is bounded by a page size of at most 50, read-only access to the `public_organizations` view, and platform edge limits. This deviates from the rule that every GET is rate limited per user, and it is accepted for the demonstration. Revisit with an IP-based limiter before real exposure.

Public routes run as `app_authenticated` with empty claims, so RLS returns no rows from tenant tables and only the view is readable (D-10). They return only the approved Public_Fields and return the same 404 for unknown and non-approved organizations. See `ORGANIZATION_STATUS_ACCESS.md`.

## 3.2 Permissions, escalation, and last-owner rules (spec `05-membership-rbac`)

**Permission checks.** Routes use `require_permission(code)` (access kind `permission`, see `ORGANIZATION_STATUS_ACCESS.md` section 6). Codes come from the fixed catalog of 21 codes. Permissions are read from the database on every request, never from JWT claims (`roles`, `permissions`, `is_owner`, `is_platform_admin` are ignored) and never cached. A failed read returns an error and never grants access. Database functions re-check the permission after taking the membership lock.

**No privilege escalation.** A non-owner can grant, revoke, or edit only what they hold. Creating a role, editing or deleting a role, assigning or removing a role on a member, and creating an invitation each require the actor to hold every permission code involved. Editing or deleting a role requires every current code of that role. The Owner role cannot be edited, deleted, assigned, or invited. A caller cannot change their own membership or roles (`self_change_not_allowed`), and the owner cannot hold assigned roles. A role in use cannot be deleted (`role_in_use`).

**Last owner.** Three layers keep exactly one active owner. (1) Functions refuse leave, suspend, remove, and role assignment on the owner (`owner_protected`). (2) Triggers `memberships_owner_guard` and the deferred `memberships_has_owner` reject any non-active owner row, owner deletion, and `is_owner` changes outside `app.transfer_ownership`. (3) `memberships_transition_guard` enforces the single membership state machine, and `membership_roles_guard` blocks roles on the owner. Every mutating function takes the same membership lock first, so concurrent requests serialize.

**Invitation tokens.** Tokens come from `secrets.token_urlsafe(32)` (43 characters), only the SHA-256 hash is stored, and `token_hash` is not selectable by `app_authenticated`. The token appears once, in the creation response, and never in later responses, logs, or audit metadata. Acceptance requires a confirmed email that matches the invited email (case-insensitive) and an inviter who still holds the granted permissions. Expired, revoked, used, wrong-account, and demoted-inviter cases all return the same 404 and consume nothing. Acceptance is single-use under a row lock. The frontend reads the token from the URL fragment and removes it from the address bar before the request.

**Development simulation.** No email is sent. The invitation link is shown once to the inviter and is labelled "development simulation" wherever it appears. No email delivery integration is claimed.

**Membership privacy.** Members without `members.view` see display names of active members only. Email addresses appear only for `members.view` holders.

## 4. Sensitive actions that must be audited
Organization registration, approval, rejection, suspension. Membership requested, approved, rejected, suspended, reinstated, removed, left. Core-team invitation created, accepted, revoked. Role create, update, delete, and assignment. Permission changes. Rows are written in the same transaction as the change through `audit.append_internal`, with IDs, statuses, role IDs, and permission codes only, never an email, token, hash, or reason text. Event publish, cancel. Payment proof submitted, verified, rejected. Check-in and check-in reversal. Income and expense creation, approval, rejection, adjustment. Document upload, access grant, deletion. Platform Administrator actions. Ownership transfer.

## 5. Secrets and environment
- Frontend env: `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_BASE_URL` only.
- Backend env: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `JWT` verification settings, `ALLOWED_ORIGINS`, `ENVIRONMENT`.
- Real values only in the Vercel, host, and GitHub secret stores. Rotate if ever committed.
- Backend fails at startup if required settings are missing.

## 6. Required CI gates
Frontend lint, TypeScript check, tests. Backend lint, type check, tests. Migration validation (apply to clean database, `supabase db lint`). Authorization and tenant-isolation tests. gitleaks. `npm audit` and `pip-audit` reviewed, with exceptions documented.

## 7. Known limits (be honest in the report)
- The cashbook figure is not a verified bank balance.
- Manual payment verification depends on administrator diligence.
- Development simulation is not a payment integration.
