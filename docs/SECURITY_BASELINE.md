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

## 4. Sensitive actions that must be audited
Organization registration, approval, rejection, suspension. Membership approval and removal. Core-team invitation sent, accepted, revoked. Role create, update, delete, and assignment. Permission changes. Event publish, cancel. Payment proof submitted, verified, rejected. Check-in and check-in reversal. Income and expense creation, approval, rejection, adjustment. Document upload, access grant, deletion. Platform Administrator actions. Ownership transfer.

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
