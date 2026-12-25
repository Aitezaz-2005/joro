# Joro Tech Stack

Approved stack. Ask before deviating. Items marked "pending" were proposed in `docs/ARCHITECTURE_DECISIONS.md` and need confirmation before use.

## Frontend
React, Vite, TypeScript, React Router, TanStack Query, React Hook Form, Zod, Tailwind CSS, one consistent accessible component library (pending: shadcn/ui), Recharts, Vitest, React Testing Library, Playwright for critical end-to-end tests.

## Backend
Python, FastAPI, Pydantic v2, SQLAlchemy 2 async (or another explicitly approved PostgreSQL layer), Pytest, HTTPX tests, structured logging.

## Platform
Supabase PostgreSQL, Auth, Storage, and Row Level Security.

## Deployment
Vercel (frontend), a managed Python host for FastAPI (pending: host choice), Supabase, GitHub Actions CI.

## Pending decisions
Python and Node version pins, migration system (proposed: Supabase CLI SQL migrations), RLS-aware backend database access, component library, Python host, monorepo layout (`frontend/`, `backend/`, `supabase/`, `docs/`).

## Conventions
- UUIDs for externally exposed primary keys. Timestamps in UTC. Money as integer minor units plus currency code.
- Use database constraints and transactions for critical invariants.
- Quality gates for every stage: frontend lint, TypeScript check, tests; backend lint, tests; migration validation; authorization and tenant-isolation tests where applicable; secret scanning; dependency vulnerability review.
- Never run long-running dev servers from the agent shell. Give the user the command instead.
