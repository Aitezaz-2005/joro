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

## ADR-014 Visual theme. Accepted
The user chose the **Official Blue** Stitch theme in `design/stitch_remix_of_joro_community_operations_platform - Official Blue theme/` over Midnight Slate and Terracotta (decision UI-1, spec `05b-ui-alignment`). The exports (`screen.png`, `code.html`) are visual references only. The generated HTML is not copied into the app: the theme becomes Tailwind tokens in `frontend/src/index.css` and the screens are rebuilt from reusable React components.

- **Tokens.** The light palette (primary `#1D4ED8`, background `#F7F8FA`, on-surface `#0F1C3F`, outline-variant `#E2E6EE`, error `#BA1A1A`, success, warning, info, and their containers), radius (`sm` 8 px, default 10 px, `md` 12 px, `lg` 14 px), the spacing scale (4 to 64 px, as Tailwind's numeric scale on a 4 px unit), the type scale (display to label), and the motion durations. The dark palette is not adopted: no dark mode is in scope.
- **Fonts.** Wix Madefor Display (headings), Instrument Sans (body and labels), Spline Sans Mono (codes and times). They are self-hosted from `@fontsource` packages, not loaded from Google Fonts, so no third-party request is made at page load.
- **Icons.** `lucide-react`, the icon library that `frontend/components.json` already names for shadcn/ui (P-8), in place of the Material Symbols font in the exports.
- **Content.** Only screens and actions that exist are built. Design content that is out of scope (pricing, testimonials, contact form, statistics, events, finances, members) or that uses university wording ("society", "club") is left out.

## Open decisions requiring approval
1. Python version pin (3.12 or 3.13 recommended over local 3.15).
2. Node LTS pin.
3. ADR-003 migration system.
4. ADR-004 RLS-aware backend DB access.
5. Component library (shadcn/ui).
6. Python host.
7. Monorepo layout.

## Decision register

One table for every decision that needs user confirmation. All 16 items were approved as recommended by the user. Status is `APPROVED`. Approval records the decision only. No implementation, dependency, or migration is created by it. The table lists P-1 to P-9, then D-01 to D-03, D-06, D-07, S-1 to S-2, and UI-1 (added later, see ADR-014). Other D-rows (D-04, D-05, D-08) are marked "Proposed" in `DATABASE_SCHEMA.md` section 2 and are not tracked here. Details: `DATABASE_SCHEMA.md` section 2, `STORAGE_SECURITY.md`, `ARCHITECTURE.md` section 18, ADR-003, ADR-004, ADR-005, ADR-011, ADR-012.

| ID | Question | Recommended option | Alternatives | Effect if rejected | Status |
|---|---|---|---|---|---|
| P-1 | Which system owns schema migrations? (ADR-003) | Supabase CLI SQL migrations in `supabase/migrations` as the only schema source. SQLAlchemy models map to it. No Alembic. | Alembic with raw SQL for RLS, grants, triggers, and storage policies. | Two systems to keep in sync. Stage 0 repository layout, CI migration validation, and the seed command change. | APPROVED |
| P-2 | How does the backend apply RLS context, and how does asyncpg run behind the pooler? (ADR-004) | Limited-privilege application role. Per-transaction `SET LOCAL ROLE` and `SET LOCAL request.jwt.claims`. asyncpg configured without prepared statements for the Supabase transaction pooler. | Service-role connection with authorization only in FastAPI (RLS no longer defense in depth). Direct connection (non-pooled) with prepared statements. | RLS stops protecting backend queries, or connection limits change. `db.session`, RLS policies, and tenant-isolation tests change. Needed before Stage 1. | APPROVED |
| P-3 | Which JWT signing mode does the Supabase project use? | JWKS with an asymmetric algorithm (`ES256` or `RS256`), cached, refreshed on unknown `kid`. | Legacy shared secret (`HS256`, `SUPABASE_JWT_SECRET` in the environment). | `auth.jwt` key source and `JWT_ALGORITHMS` setting change. The Stage 0 check of the project signing mode decides. | APPROVED |
| P-4 | Which rate-limiting mechanism covers check-in scans and signed URL issuance? | A small database counter per user and route, returning 429 `rate_limited`. No new service. | A rate-limiting library (in-memory, single instance). A gateway or Redis limiter. | Mechanism and dependency list change. Needed before Stage 5, so ticket scans and signed URL routes stay unlimited until decided. | APPROVED |
| P-5 | Which error-tracking service, if any? | None for the demo. Structured stdout logs only. | Sentry or a similar service, with the same redaction processor applied to events. | A new dependency and external data processor are added, with a redaction test. Needed before Stage 9. | APPROVED |
| P-6 | What is the check-in time window? | 2 hours before event start to 2 hours after event end. | Event start to end only. A per-event configurable window. | `ticket_not_valid` rules, check-in tests, and event form change. Needed before Stage 6. | APPROVED |
| P-7 | Is a confirmed email required to create an organization or accept an invitation? | Required. The API checks the email-confirmed claim in the JWT. | No requirement. Required only for invitation acceptance. | `RBAC_MATRIX.md` conditions, negative tests, and Supabase Auth settings change. Weaker identity assurance for invitations. Needed before Stage 1. | APPROVED |
| P-8 | Version pins, component library, Python host, and monorepo layout? (ADR-005, ADR-011, ADR-012) | Python 3.12 or 3.13, Node current LTS, shadcn/ui on Radix, Render for FastAPI, monorepo with `frontend/`, `backend/`, `supabase/`, `docs/`. | Other Python or Node versions. Another accessible component library. Another Python host. Separate repositories. | Stage 0 scaffolding, CI, and deployment docs change. Nothing is created before approval. Needed before Stage 0. | APPROVED |
| P-9 | Is a staging environment used? | Skip unless time allows. Demo uses `local`, `test`, and `production`. | A separate staging Supabase project with its own keys, `DATABASE_URL`, and `ALLOWED_ORIGINS`. | If approved, extra project setup and per-environment secrets are added. If rejected, no pre-release environment exists. Needed before Stage 9. | APPROVED |
| D-01 | Where is the Platform Administrator status stored? (`DATABASE_SCHEMA.md` section 2) | Column `profiles.is_platform_admin boolean NOT NULL DEFAULT false`. No `platform_admins` table. Column privileges deny writes to `app_authenticated`. Set by an operator through SQL only. | A separate `platform_admins` table (as `GLOSSARY.md` mentions). | The table list changes from 21 to 22 tables. Schema, RLS, and the Platform Administrator dependency change. Needed before Stage 1. | APPROVED |
| D-02 | Where is the ticket (QR credential) stored? (Requirement 16.8) | Columns `ticket_token_hash`, `ticket_version`, and `ticket_issued_at` on `event_registrations`. No `tickets` table. | A separate `tickets` table. | The table list changes from 21 to 22 tables. Registration, ticket issue, and check-in schema and tests change. Needed before Stage 5. | APPROVED |
| D-03 | How are membership, role, and registration histories kept? | `audit_logs` entries with `before` and `after` status in metadata, written in the same transaction. `membership_roles` also keeps history through `revoked_at`. No `*_history` tables. | Separate history tables for memberships, roles, and registrations. | The table list grows. Each state change writes a second row, and `REQUIREMENTS.md` R-MEM-2 is met by a history table instead of an audit entry. | APPROVED |
| D-06 | What status does a rejected join request get? | Membership status `removed`, with an audit entry. | Add a fifth membership status such as `rejected`. | `GLOSSARY.md` fixes four statuses, so the glossary, schema check constraint, and membership tests change. | APPROVED |
| D-07 | Does income entered by a user need approval before it counts? | Income counts in the cashbook balance immediately. Only expenses need one-step approval. | Require approval for income as well. | Cashbook balance rules, approval schema, and finance tests change. `SCOPE.md` describes one-step expense approval only. | APPROVED |
| S-1 | What are the upload size caps? (`STORAGE_SECURITY.md`) | 10 MB for documents, 5 MB for payment proofs and receipts, 2 MB for public images (logo and cover). | Other caps per purpose. | The 413 `payload_too_large` limits, upload validation, and storage tests change. Needed before Stage 8. | APPROVED |
| S-2 | How is the QR token shown again, given only its hash is stored? | Rotate the ticket token on each "show ticket" call (new token and hash, old token invalid). Two devices cannot show the same ticket at once. | Store the token encrypted for repeat display, which adds key management. | Key management is added. Ticket schema, show-ticket endpoint, and check-in tests change. Needed before Stage 5. | APPROVED |
| UI-1 | Which Stitch theme does the frontend follow? (ADR-014) | Official Blue, with light tokens, self-hosted fonts, and `lucide-react` icons. | Midnight Slate or Terracotta from the same exports. | Tokens in `frontend/src/index.css`, fonts, and screen styling change. Behavior and tests stay the same. | APPROVED (chosen by the user for spec `05b-ui-alignment`) |
