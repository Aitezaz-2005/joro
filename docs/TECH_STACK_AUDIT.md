# Tech Stack Audit

Audit date: 2026-12-25. Status at that date: **repository is empty. No foundation exists.** Nothing has been initialized.

## 0. Repository state after `02-project-foundation`

The foundation now exists. Sections 1 to 7 below record the original audit and are kept for history.

| Item | Current state |
|---|---|
| Layout | `frontend/` (React, Vite, TypeScript), `backend/` (FastAPI), `supabase/` (migration workspace), `docs/`, `.kiro/steering/`, `.kiro/hooks/`, `.github/workflows/`, `scripts/` |
| Version pins | Python 3.12 in `.python-version`, Node 24 LTS in `.nvmrc` (P-8, OI-1, OI-2) |
| Package managers and locks | npm with `package-lock.json`. Backend `pyproject.toml` with `uv.lock` |
| Root files | `.gitignore`, `.editorconfig`, `README.md`, `CONTRIBUTING.md`. The `.env.example` files live in `frontend/` and `backend/` only, not at the root |
| Backend | App factory, `/health/live` and `/health/ready`, error envelope, structured logging, settings validation, async database layer. No product routes and no JWT verification (moves to `03-identity-tenancy`) |
| Tests and lint | Vitest, React Testing Library, Playwright, Pytest, HTTPX, Ruff, mypy, ESLint, Prettier. Run through `scripts/check.ps1` |
| CI and hooks | GitHub Actions workflows and a staged `.env` check in `.kiro/hooks/` |
| Steering | Four files in `.kiro/steering/`. `tech.md` marks P-1, P-2, P-8 resolved |
| Dependencies | Recorded in `DEPENDENCIES.md` |
| Resolved open points | Python version, Node LTS, component library (shadcn/ui), Python host (Render), monorepo layout, migrations (Supabase CLI SQL) |

## 1. Repository inspection

| Item | Finding |
|---|---|
| Tracked files | `README.md` only (content: "this is joro") |
| Git history | 2 commits on `main`, tracking `origin/main` |
| Frontend / backend code | None |
| Package files (`package.json`, `pyproject.toml`, `requirements*.txt`) | None |
| Lock files | None |
| Migrations | None |
| Tests | None |
| Environment examples (`.env.example`) | None |
| CI (`.github/workflows`) | None |
| Contribution guidance | None |
| Kiro steering (`.kiro/steering`) | None |
| `.gitignore` | None (must be added before any secrets or env files exist) |

## 2. Detected local toolchain

| Tool | Version | Note |
|---|---|---|
| Node.js | 26.13.0 | Not an LTS line. Pin an LTS version via `.nvmrc` / `engines`, and confirm with the user before choosing. |
| npm | 11.20.0 | Available |
| Python | 3.15.2 | Very new. Library wheels (pydantic-core, asyncpg, cryptography) may lag. Recommend pinning 3.12 or 3.13 for the backend and CI. Needs a decision. |
| pip | 26.2.2 | Available |
| Git | 2.56.0 | Available |
| pnpm | Not installed | Optional |
| Docker | Not installed | Needed only for a local Supabase stack (`supabase start`) |
| Supabase CLI | Not checked | Required for migrations and local RLS testing |

## 3. Structure, migrations, tests, environment handling

- **Frontend structure:** none.
- **Backend structure:** none.
- **Migration system:** none. Proposed: SQL migrations managed by the Supabase CLI (`supabase/migrations`), because RLS policies, grants, and storage policies are native SQL. See ADR-003 in `ARCHITECTURE_DECISIONS.md`. SQLAlchemy models would map to this schema, and Alembic would not be the source of truth.
- **Test tools:** none installed.
- **Environment variables:** no handling exists. Proposed: `.env.example` per app, real `.env` files git-ignored, backend settings loaded via Pydantic Settings, frontend exposes only `VITE_`-prefixed public values (Supabase URL and anon key). The service-role key is backend-only.

## 4. Conflicts with the approved stack

None. The repository is empty, so nothing conflicts. Open points that need a decision:

1. Python 3.15 is installed locally. Pin to a version with stable wheels for all dependencies.
2. Node 26 is non-LTS. Pin an LTS version.
3. "One consistent accessible component library" is not named. Proposed: shadcn/ui (Radix primitives + Tailwind). Needs approval.
4. "Managed Python host" is not named. Candidates: Render, Railway, Fly.io. Needs approval.
5. Repository layout (monorepo vs. split repos). Proposed: monorepo.

## 5. Missing foundation components

- `.gitignore`, `.editorconfig`, `.nvmrc`, `.python-version`
- `frontend/` (Vite + React + TS), `backend/` (FastAPI), `supabase/` (config, migrations, seed, RLS tests)
- Linters and formatters: ESLint, Prettier, Ruff, mypy (or pyright)
- Test setups: Vitest + RTL, Playwright, Pytest + HTTPX, RLS tests (pgTAP or Pytest against local Postgres)
- Secret scanning (gitleaks) and dependency review (`npm audit`, `pip-audit`, Dependabot)
- GitHub Actions CI workflow
- `.env.example` files
- `CONTRIBUTING.md`, `.kiro/steering/*` project rules
- A real README (setup instructions)

## 6. Proposed commands (not yet runnable)

Setup:
```
# frontend
cd frontend; npm ci
# backend
cd backend; python -m venv .venv; .venv\Scripts\Activate.ps1; pip install -r requirements-dev.txt
# database
supabase start; supabase db reset
```
Development (run manually in separate terminals):
```
cd frontend; npm run dev
cd backend; uvicorn app.main:app --reload
```
Testing and checks:
```
cd frontend; npm run lint; npm run typecheck; npm test -- --run; npx playwright test
cd backend; ruff check .; ruff format --check .; mypy app; pytest
supabase db lint; supabase test db
gitleaks detect; npm audit; pip-audit
```
Builds:
```
cd frontend; npm run build
cd backend; (host builds from Dockerfile or requirements)
```

## 7. Initialization plan (awaiting approval)

See `DEVELOPMENT_PLAN.md`, Stage 0. No project files are created until approved.
