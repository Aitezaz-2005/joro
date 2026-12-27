# Joro Tech Stack

Approved stack. Ask before deviating. Items marked "pending" were proposed in `docs/ARCHITECTURE_DECISIONS.md` and need confirmation before use.

## Frontend
React, Vite, TypeScript, React Router, TanStack Query, React Hook Form, Zod, Tailwind CSS, one consistent accessible component library (approved, P-8: shadcn/ui on Radix), Recharts, Vitest, React Testing Library, Playwright for critical end-to-end tests.

## Backend
Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 async (or another explicitly approved PostgreSQL layer), Pytest, HTTPX tests, structured logging.

## Platform
Supabase PostgreSQL, Auth, Storage, and Row Level Security.

## Deployment
Vercel (frontend), Render for FastAPI (approved, P-8), Supabase, GitHub Actions CI.

## Resolved decisions
- Python 3.12 (`.python-version`) and Node 24 LTS (`.nvmrc`) are pinned (P-8, OI-1, OI-2). Frontend package manager: npm. Backend manifest: `pyproject.toml` with `uv.lock`.
- Migration system: Supabase CLI SQL migrations in `supabase/migrations`, no Alembic (P-1, ADR-003).
- RLS-aware backend access: SQLAlchemy 2 async with asyncpg, limited-privilege role, per-transaction `SET LOCAL ROLE` and claims, no prepared statements behind the pooler (P-2, ADR-004).
- Component library shadcn/ui, Python host Render, monorepo layout `frontend/`, `backend/`, `supabase/`, `docs/` (P-8).

## Pending decisions
None recorded. Ask before deviating from the approved stack.

## Conventions
- UUIDs for externally exposed primary keys. Timestamps in UTC. Money as integer minor units plus currency code.
- Use database constraints and transactions for critical invariants.
- Quality gates for every stage: frontend lint, TypeScript check, tests; backend lint, tests; migration validation; authorization and tenant-isolation tests where applicable; secret scanning; dependency vulnerability review.
- Never run long-running dev servers from the agent shell. Give the user the command instead.
