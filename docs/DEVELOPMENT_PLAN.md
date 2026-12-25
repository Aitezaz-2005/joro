# Development Plan

Each stage follows the feature process: requirements, authorization and isolation rules, constraints and migrations, backend, frontend (loading, empty, error, permission-denied states), positive and negative tests, docs, validation. Each stage ends with all quality gates green and a stop for review.

## Stage 0. Foundation (needs approval of open decisions)
- Resolve the open decisions in `ARCHITECTURE_DECISIONS.md`.
- Create `.gitignore`, `.editorconfig`, version pins, real README, `CONTRIBUTING.md`, `.kiro/steering` project rules.
- `frontend/`: Vite React TS, Tailwind, React Router, TanStack Query, RHF, Zod, component library, Vitest + RTL, ESLint, Playwright skeleton.
- `backend/`: FastAPI app factory, settings, structured logging with redaction, health endpoint, JWT verification dependency, Pytest + HTTPX, Ruff, mypy.
- `supabase/`: config, migration folder, local stack, seed.
- GitHub Actions CI with all gates, gitleaks, dependency audits.
- Exit: empty app builds, CI green, one health test per tier.

## Stage 1. Identity and tenancy core
Profiles, organizations, Organization Membership, platform admins, permission catalog, roles, role assignment, history tables, audit log (append-only), RLS on all of them, authorization dependency, isolation test harness with two organizations.
Exit: isolation and authorization tests pass at API and RLS levels.

## Stage 2. Organization registration and approval
Register organization (creator becomes Organization Owner, status `pending`), Platform Administrator approve, reject, suspend, audited. Public organization page for approved organizations. Platform admin dashboard (basic).

## Stage 3. Members and core team
Join and approve membership, core-team invitations (single-use hashed tokens, expiry, revoke), role management UI, membership and role history views. Member dashboard (basic).

## Stage 4. Events and registration
Event CRUD, draft and publish, capacity, public event pages, free registration, cancellation, registration history. Mobile-first event discovery.

## Stage 5. Paid registration and tickets
Server-side price snapshot, payment proof upload (private storage), verification workflow, idempotency, QR ticket issuance after confirmation, ticket view on mobile.

## Stage 6. Attendance
Scan endpoint, atomic single check-in, check-in history and reversal (audited), attendance list and counts. Mobile scanning page.

## Stage 7. Cashbook
Income and expense records in minor units, categories, receipts, one-step expense approval, adjustments instead of edits or deletes, cashbook summary labeled as a cashbook balance. Recharts summary. Event payments verified in Stage 5 can link to income entries.

## Stage 8. Documents and announcements
Document upload and metadata, per-document access level, signed URL issuance, announcements with plain-text or sanitized rendering and audience control.

## Stage 9. Hardening and delivery
Dashboards polish, accessibility pass, Playwright critical flows (register organization, approve, create event, register, pay, ticket, check-in, expense approval, cross-organization denial), full security review against `SECURITY_BASELINE.md`, deployment to Vercel, the Python host, and Supabase, final documentation.

## Dependency plan (to be approved in Stage 0)
Backend: fastapi (API), uvicorn (server), pydantic and pydantic-settings (validation, config), sqlalchemy and asyncpg (async PostgreSQL), pyjwt (JWT verification), httpx (HTTP client and tests), structlog (structured logging), python-multipart (uploads), pytest and pytest-asyncio (tests), ruff (lint), mypy (types), pip-audit (vulnerabilities).
Frontend: react, react-router, @tanstack/react-query, react-hook-form, zod, @hookform/resolvers (RHF-Zod bridge), tailwindcss, a component library (proposed shadcn/ui with Radix), recharts, @supabase/supabase-js (auth in the browser, anon key only), vitest, @testing-library/react, playwright, eslint.

## Risks
- Python 3.15 and Node 26 compatibility, mitigated by pinning.
- RLS plus pooled connections: user context must be set per transaction (ADR-004). Prototype in Stage 0 or 1 before building on it.
- Scope creep: anything outside `SCOPE.md` is deferred.

## Approval requested
Please confirm or change the seven open decisions in `ARCHITECTURE_DECISIONS.md`. Nothing is initialized until you approve Stage 0.
