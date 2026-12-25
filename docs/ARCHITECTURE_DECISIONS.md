# Architecture Decisions

Status values: **Accepted** (from the approved brief), **Proposed** (needs user approval before use).

## ADR-001 Organization as tenant boundary. Accepted
`organization_id` is the tenant key. Every tenant-owned table has a non-null FK to `organizations`. Child tables carry `organization_id` too, with composite FKs (`(organization_id, id)`) so a child cannot point at a parent in another organization. Users are global. Organization Membership links users to organizations. Roles and permissions are per organization.

## ADR-002 Layered authorization. Accepted
1. Supabase Auth issues the JWT. FastAPI verifies it on every request.
2. FastAPI resolves the caller's active Organization Membership and role permissions from the database, never from request bodies or client claims. The organization comes from the URL path and is checked against membership.
3. Permissions come from a fixed catalog in code and a seeded table (e.g. `events.publish`, `finance.approve_expense`). Organizations configure roles as sets of catalog permissions only. They cannot invent permissions.
4. PostgreSQL RLS is defense in depth: RLS enabled and forced on all tenant tables, policies keyed on membership, anon role denied by default.
5. React visibility is cosmetic only.

## ADR-003 Migrations. Proposed
Supabase CLI SQL migrations in `supabase/migrations` are the single schema source of truth, because RLS, grants, triggers, and storage policies are SQL. SQLAlchemy 2 async models map to the schema, and Alembic is not used. Trade-off: no autogenerate, but one reviewable source. Alternative: Alembic with raw SQL for policies (two systems to keep in sync).

## ADR-004 Backend database access. Proposed
FastAPI connects to Supabase Postgres with SQLAlchemy 2 async + asyncpg through a limited-privilege application role, not the service-role key, for normal queries. Each request sets the authenticated user context (`SET LOCAL request.jwt.claims`) inside the transaction, so RLS applies to backend queries too. The service-role key is used only for narrow admin tasks (Auth admin API, Storage signing) and lives only in backend environment variables. Note: Supabase's transaction pooler disables prepared statements, so asyncpg must be configured accordingly.

## ADR-005 Monorepo layout. Proposed
```
frontend/   React + Vite + TS
backend/    FastAPI
supabase/   config, migrations, seed, RLS tests
docs/
.github/workflows/
```

## ADR-006 Data conventions. Accepted
- UUID primary keys for externally exposed entities.
- `timestamptz`, stored and handled in UTC. `created_at`, `updated_at`, `created_by`, `updated_by` metadata.
- Money: `amount_minor bigint` with `currency char(3)` and a CHECK constraint. No floats.
- Financial transactions and audit logs are never hard-deleted. Corrections are adjustment entries that reference the original. Enforced with triggers that reject UPDATE/DELETE on audit logs, and revoked DELETE privileges on finance tables.
- Membership, role, registration, and check-in changes write history rows.

## ADR-007 Payments. Accepted
Manual verification: the member uploads proof, a user with `payments.verify` approves it, the server sets payment status. Price is read from the event on the server at registration time and snapshotted. Status transitions are guarded by a state machine and a DB constraint. Verification is idempotent (unique key, repeat call returns the same result). Any simulated provider is flagged `development_simulation` and shown as such. Event Registration uniqueness is `(event_id, user_id)` with a partial index for active registrations.

## ADR-008 QR tickets. Accepted
Ticket token = 32 random bytes from `secrets`, URL-safe, stored as a SHA-256 hash only. The QR payload is the opaque token and nothing else. Check-in is a single transaction that atomically flips the ticket to used, with a unique constraint preventing double check-in, and requires the `attendance.scan` permission within that event's organization.

## ADR-009 Storage. Accepted
Private buckets for documents and payment proofs, with no public listing. Public bucket only for deliberately public assets (organization logo, event cover). Upload goes through FastAPI: authorization, size limit, MIME allowlist plus magic-byte check, randomized object keys of the form `org/{organization_id}/...`, and metadata row. Signed URLs are short-lived and created only after an authorization check.

## ADR-010 Audit log. Accepted
`audit_logs` is append-only (trigger blocks UPDATE and DELETE). It records actor, organization, action, target type and ID, timestamp, request ID, and a sanitized metadata JSON that excludes secrets, tokens, and unnecessary personal data. Sensitive actions are listed in `SECURITY_BASELINE.md`.

## ADR-011 Frontend. Accepted, with one proposal
React, Vite, TypeScript, React Router, TanStack Query, React Hook Form, Zod, Tailwind, Recharts. **Proposed** component library: shadcn/ui on Radix primitives, chosen for accessible behavior. Types and API client are generated from the FastAPI OpenAPI schema where practical, to avoid drift. Zod validates forms, and the backend remains the validator of record.

## ADR-012 Deployment. Accepted, with one proposal
Vercel (frontend), Supabase (DB/Auth/Storage), GitHub Actions (CI). **Proposed** Python host: Render, a candidate chosen for simple managed FastAPI deploys with a free or low-cost tier. Needs approval. CORS is restricted to the known frontend origins. The API uses Bearer JWTs from the Authorization header, not cookies, so CSRF is not applicable. If cookies are ever introduced, CSRF protection becomes required.

## ADR-013 Dependencies. Accepted
Every dependency added must be justified in the PR and in this repository's docs. Initial proposed backend set: fastapi, uvicorn, pydantic, pydantic-settings, sqlalchemy[asyncio], asyncpg, pyjwt (JWT verification), httpx, structlog, python-multipart (uploads), pytest, pytest-asyncio, ruff, mypy, pip-audit. Purposes are stated in the plan.

## Open decisions requiring approval
1. Python version pin (3.12 or 3.13 recommended over local 3.15).
2. Node LTS pin.
3. ADR-003 migration system.
4. ADR-004 RLS-aware backend DB access.
5. Component library (shadcn/ui).
6. Python host.
7. Monorepo layout.
