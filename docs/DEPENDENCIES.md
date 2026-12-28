# Dependencies

Approval record for dependencies and version pins of the `02-project-foundation` spec. Per-package entries are added as each dependency is installed.

## Approval record (task 1.1)

The user approved the following in task 1.1 of `02-project-foundation`.

| Dependency | Tier | Purpose | Approval |
|---|---|---|---|
| `hypothesis` | Backend dev | Property-based tests for settings, request ID, errors, redaction, and migration names. | Approved |
| `fast-check` | Frontend dev | Property-based tests for environment parsing and API error handling. | Approved |
| `uv` | Backend tooling | Creates `uv.lock` and installs backend dependencies with `uv sync --frozen`. | Approved |
| `actionlint` | CI tool | Lints GitHub Actions workflow files. | Approved |

## Confirmed open items

| ID | Decision |
|---|---|
| OI-1 | Python 3.12 |
| OI-2 | Node 24 (LTS, per the nodejs.org release schedule) |
| OI-3 | Health paths `/health/live` and `/health/ready`, outside `/api/v1` |
| OI-4 | Spec name `02-project-foundation`; JWT verification moves to `03-identity-tenancy` |
| OI-5 | `pyproject.toml` with `uv.lock` |
| OI-7 | npm |
| OI-8 | mypy |
| OI-9 | Playwright with Chromium only |

## Confirmed design decisions

- The `*` origin is rejected in every environment.
- Any `pip-audit` finding fails the audit job unless an exception is documented in `docs/`.
- The Playwright `webServer` runs `vite preview` only in CI and in the user-run `npm run test:e2e`.

## Approval sources

- **ADR-013**: `docs/ARCHITECTURE_DECISIONS.md`, ADR-013 (backend list). ADR-011 and P-8 (approved) cover the main frontend stack: React, Vite, TypeScript, React Router, TanStack Query, React Hook Form, Zod, Tailwind, and shadcn/ui on Radix.
- **Task 1.1**: the approval record above (`hypothesis`, `fast-check`, `uv`, `actionlint`).
- **Needs approval**: not named in ADR-013 or the task 1.1 record. See the section below.

## Backend dependencies (`backend/pyproject.toml`, locked in `backend/uv.lock`)

Direct dependencies only. Transitive packages are pinned by `uv.lock`.

### Runtime

| Package | Purpose | Approval |
|---|---|---|
| `fastapi` | HTTP API framework. | ADR-013 |
| `uvicorn` | ASGI server that runs the FastAPI application. | ADR-013 |
| `pydantic` (>=2) | Request, response, and settings validation. | ADR-013 |
| `pydantic-settings` | Loads and validates environment variables into the settings model. | ADR-013 |
| `sqlalchemy[asyncio]` (>=2) | Async database access layer. | ADR-013 |
| `asyncpg` | PostgreSQL driver for SQLAlchemy async. | ADR-013 |
| `structlog` | Structured JSON logging with request ID context. | ADR-013 |
| `pyjwt[crypto]` (>=2.15) | Verifies Supabase JWT signatures and claims (asymmetric keys need `cryptography`). | `03-authentication-profiles` task 1.1 |
| `httpx` (>=0.29) | Fetches the Supabase JWKS at runtime. Also used by API tests. Moved from the dev group. | `03-authentication-profiles` task 1.1 |

### Development

| Package | Purpose | Approval |
|---|---|---|
| `pytest` | Test runner. | ADR-013 |
| `pytest-asyncio` | Runs async tests. | ADR-013 |
| `ruff` | Linting and formatting. | ADR-013 |
| `mypy` | Static type checking (strict for `app`). | ADR-013 |
| `pip-audit` | Dependency vulnerability audit in CI. | ADR-013 |
| `hypothesis` | Property-based tests. | Task 1.1 record |

`httpx` is now a runtime dependency (see above); API tests keep using it with the ASGI transport.

ADR-013 also lists `python-multipart`. It is not installed; uploads come later.

### `03-authentication-profiles` approval record (task 1.1)

The user approved all proposed packages ("Approve all"). Rejected: none.

| Package | Where | Purpose |
|---|---|---|
| `pyjwt[crypto]` | Backend runtime | JWT verification. |
| `httpx` | Backend runtime (was dev) | JWKS fetch. |
| `@supabase/supabase-js` | Frontend runtime | Auth_Client for sign-in, sign-up, and session handling. |
| `radix-ui` | Frontend runtime | Radix primitives pulled in by the shadcn/ui `label` and `alert-dialog` components. Added by the shadcn CLI. |
| shadcn/ui `input`, `label`, `alert`, `alert-dialog`, `form` | `frontend/src/components/ui` | Auth and profile screens. Source files, not packages. |
| `vitest-axe` | Frontend dev | Accessibility checks in component tests. |

`fast-check` was already approved and installed (task 1.1 of `02-project-foundation`).

## Frontend dependencies (`frontend/package.json`, locked in `frontend/package-lock.json`)

Direct dependencies only. Installed with `npm ci`. Node 24 (`engines.node` is `>=24`).

### Runtime

| Package | Purpose | Approval |
|---|---|---|
| `react`, `react-dom` | UI library and DOM renderer. | ADR-011 |
| `react-router` | Client-side routing (home and not-found routes). | ADR-011 |
| `@tanstack/react-query` | Server state and caching for API calls. | ADR-011 |
| `react-hook-form` | Form state handling. | ADR-011 |
| `zod` | Schema validation for forms, environment variables, and API error bodies. | ADR-011 |
| `class-variance-authority` | Defines Button variants (shadcn/ui support). | P-8 (shadcn/ui); also listed under Needs approval |
| `clsx` | Joins conditional class names (shadcn/ui support). | P-8 (shadcn/ui); also listed under Needs approval |
| `tailwind-merge` | Resolves conflicting Tailwind classes in `cn()` (shadcn/ui support). | P-8 (shadcn/ui); also listed under Needs approval |
| `@radix-ui/react-slot` | `asChild` composition used by Button (shadcn/ui on Radix). | P-8 (shadcn/ui); also listed under Needs approval |
| `@hookform/resolvers` | Connects Zod schemas to React Hook Form. | Needs approval |
| `@supabase/supabase-js` | Auth_Client for sign-in, sign-up, and session handling against Supabase Auth. | `03-authentication-profiles` task 1.1 |
| `radix-ui` | Umbrella package of Radix primitives used by the shadcn/ui `label`, `alert-dialog`, and `form` components. | `03-authentication-profiles` task 1.1 |
| `cn` (0.5.2) | Provides the `cn` class-name helper imported by the shadcn/ui components in `src/components/ui`. Not in the task 1.1 record; see Needs approval. | Needs approval |

### Development

| Package | Purpose | Approval |
|---|---|---|
| `vite` | Dev server and production build. | ADR-011 |
| `typescript` | Strict type checking. | ADR-011 |
| `tailwindcss` | Utility CSS (v4). | ADR-011 |
| `vitest` | Unit and component test runner. | Workspace tech rules |
| `@testing-library/react` | Component testing. | Workspace tech rules |
| `@playwright/test` | End-to-end smoke test (Chromium only). | Workspace tech rules, OI-9 |
| `fast-check` | Property-based tests. | Task 1.1 record |
| `vitest-axe` | Accessibility checks in component tests. | `03-authentication-profiles` task 1.1 |
| `@testing-library/dom` | Required peer of `@testing-library/react`. | Needs approval |
| `@vitejs/plugin-react` | React transform for Vite. | Needs approval |
| `@tailwindcss/vite` | Tailwind v4 Vite plugin. | Needs approval |
| `jsdom` | Browser-like DOM for Vitest. | Needs approval |
| `eslint`, `@eslint/js`, `typescript-eslint`, `eslint-plugin-react`, `eslint-plugin-react-hooks`, `globals` | Linting for TypeScript and React (ESLint stays on 9 because `eslint-plugin-react` does not yet support 10). | Needs approval |
| `prettier`, `eslint-config-prettier` | Formatting, with conflicting ESLint rules turned off. | Needs approval |
| `@types/react`, `@types/react-dom`, `@types/node` (24) | Type definitions. | Needs approval |

## CI tools (not in a package manifest)

| Tool | Purpose | Approval |
|---|---|---|
| `uv` | Resolves and locks backend dependencies; `uv sync --frozen`. | Task 1.1 record |
| `actionlint` | Lints GitHub Actions workflow files (v1.7.12, see `docs/ACTION_PINS.md`). | Task 1.1 record |
| gitleaks (`gitleaks/gitleaks-action`) | Secret scanning in CI. | `docs/ARCHITECTURE.md` section 14 and 16 (listed as pending there); plan names it in `docs/DEVELOPMENT_PLAN.md` Stage 0. Confirm. |

## `04-organization-tenancy`: no dependency added

This spec added no Backend and no Frontend dependency (Requirement 16.3). `backend/pyproject.toml`, `backend/uv.lock`, `frontend/package.json`, and `frontend/package-lock.json` are unchanged by it. The new shadcn/ui source files `select.tsx` and `textarea.tsx` use the `radix-ui` package approved in `03-authentication-profiles`. The Frontend uses `vitest-axe` and `fast-check`, both already approved, only in tests that are still pending. The existing "Needs approval" items below are unchanged and still open.

## Needs approval

These direct dependencies are not named in ADR-013 or the task 1.1 record. Each was installed as part of the foundation scaffold. The user should confirm or reject them.

| Package | Why it is present |
|---|---|
| `@hookform/resolvers` | Required to use Zod with React Hook Form. |
| `class-variance-authority`, `clsx`, `tailwind-merge`, `@radix-ui/react-slot` | Support packages for the shadcn/ui Button. P-8 approves shadcn/ui on Radix, but not these packages by name. |
| `cn` | The shadcn/ui components import `cn` from this npm package instead of a local `@/lib/utils` helper. Verify it is the intended package, or replace it with a local helper built from `clsx` and `tailwind-merge`. |
| `@testing-library/dom` | Peer dependency of `@testing-library/react`. |
| `@vitejs/plugin-react`, `@tailwindcss/vite` | Vite plugins for React and Tailwind v4. |
| `jsdom` | DOM environment for Vitest and React Testing Library. |
| `eslint`, `@eslint/js`, `typescript-eslint`, `eslint-plugin-react`, `eslint-plugin-react-hooks`, `globals`, `eslint-config-prettier` | Frontend lint gate required by the workspace quality gates. |
| `prettier` | Format check in `npm run check`. |
| `@types/react`, `@types/react-dom`, `@types/node` | TypeScript definitions. |
| gitleaks | Named in the architecture and plan as a CI gate, but still marked pending. |

## `05b-ui-alignment`: theme fonts and icons

Listed before installation (Requirement 2.4 of that spec). All four are frontend **runtime** dependencies, because the browser loads them. None adds network calls, and none is used by the backend. Decision: ADR-014 and UI-1 in `ARCHITECTURE_DECISIONS.md`.

| Package | Version | License | Why it is needed | Notes |
|---|---|---|---|---|
| `@fontsource/wix-madefor-display` | ^6.0.0 | OFL-1.1 | Heading and display font of the Official Blue theme. | Only weights 600 and 700 are imported. Self-hosted woff2 files, so no request goes to Google Fonts. |
| `@fontsource/instrument-sans` | ^6.0.0 | OFL-1.1 | Body, label, and form font of the theme. | Weights 400, 500, 600, and 700. |
| `@fontsource/spline-sans-mono` | ^6.0.0 | OFL-1.1 | Monospace font for codes, slugs, and times in the theme. | Weight 500 only. |
| `lucide-react` | ^1.96.0 | ISC | The icon set. `components.json` already names `lucide` as the shadcn/ui icon library (P-8). It replaces the Material Symbols web font used by the Stitch exports. | Each icon is a tree-shaken React component. React 19 is a supported peer. |

Alternatives that were not chosen:

- Google Fonts `<link>` tags. They add no package, but every page view sends a request to a third party.
- The Material Symbols font. It is a single large icon font that also loads from Google.
- Hand-written SVGs. They would duplicate an approved library.

The existing `cn` package is now unused, because `src/lib/utils.ts` provides the helper. It is left installed: removing it is a separate change.
