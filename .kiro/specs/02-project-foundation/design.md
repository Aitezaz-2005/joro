# Design Document

## Overview

This design implements the repository foundation described in `requirements.md`: a monorepo with an empty but runnable React frontend and FastAPI backend, a Supabase migration workspace, test tooling, linting, CI, and setup documentation. It adds no Product_Feature code, schema, route, or screen.

The design makes four kinds of decisions:

1. **Layout and tooling.** Where files go and which tool does what.
2. **Backend core.** Settings, request ID, error envelope, logging, CORS, health endpoints, and the async database layer. These are small, pure-leaning components that later specs build on.
3. **Frontend core.** Environment validation, the API client, and the router and query providers.
4. **Pipeline.** One check script per tier, reused by CI, so a local pass predicts a CI pass.

### Assumptions (open items confirmed by the user in task 1.1)

The user confirmed OI-1 to OI-5, OI-7 to OI-9, and the flagged design decisions in task 1.1. Each row is now a confirmed decision. If the user changes one later, only the listed files change.

| ID | Confirmed decision | Status | Files affected if changed |
|---|---|---|---|
| OI-1 | Python **3.12**. | Confirmed | `.python-version`, `backend/pyproject.toml` (`requires-python`, Ruff `target-version`, mypy `python_version`), `.github/workflows/ci.yml`, README, `docs/` pins | `.python-version`, `backend/pyproject.toml` (`requires-python`, Ruff `target-version`, mypy `python_version`), `.github/workflows/ci.yml`, README, `docs/` pins |
| OI-2 | Node **24** (Krypton, LTS on the `nodejs.org` release schedule). Local Node 26 is not used. | Confirmed | `.nvmrc`, `frontend/package.json` `engines`, CI, README |
| OI-3 | Health paths are `GET /health/live` and `GET /health/ready`, mounted at the application root, **outside** `/api/v1`. | Confirmed | `backend/app/api/health.py` mount, `ARCHITECTURE.md`, `API_PLAN.md`, API client health function |
| OI-4 | Spec name is `02-project-foundation`. JWT verification moves to `03-identity-tenancy`. | Confirmed | `IMPLEMENTATION_HANDOFF.md` table |
| OI-5 | Backend dependencies use **`pyproject.toml` with a lock file**. The tool is **uv** (`uv.lock`, `uv sync --frozen`). | Confirmed | `backend/pyproject.toml`, `backend/uv.lock`, CI install step, README |
| OI-7 | npm as the frontend package manager. | Confirmed | `frontend/package-lock.json`, CI, README |
| OI-8 | mypy for backend type checking. | Confirmed | `backend/pyproject.toml`, backend check script, CI |
| OI-9 | Playwright runs Chromium only. | Confirmed | `frontend/playwright.config.ts`, CI `e2e` job |

Confirmed design decisions: the `*` origin is rejected in every environment; any `pip-audit` finding fails the audit job unless documented in `docs/`; the Playwright `webServer` runs `vite preview` only in CI and in the user-run `npm run test:e2e`.

**uv** was confirmed with OI-5 as the lock-file tool.

### Pin table

| Item | Pin | Source |
|---|---|---|
| Python | 3.12 | OI-1 |
| Node | 24 (LTS) | OI-2, `nodejs.org/en/about/previous-releases` |
| Package manager (frontend) | npm | OI-7 |
| Package manager (backend) | uv with `uv.lock` | OI-5 |
| Type checker (backend) | mypy | OI-8 |
| E2E browser | Chromium only | OI-9 |

### Dependencies approved by the user

`ADR-013` and `DEVELOPMENT_PLAN.md` list the base dependencies. The following are **not** on that list. The user approved all four in task 1.1, as required by Requirement 2.7.

| Dependency | Tier | Purpose | Needed for | Status |
|---|---|---|---|---|
| `hypothesis` | backend dev | Property-based tests | Properties 1 to 11 | Approved |
| `fast-check` | frontend dev | Property-based tests | Properties 12 to 15 | Approved |
| `uv` | tooling | Backend lock file and installs | OI-5 | Approved |
| `actionlint` | CI tool | Workflow linting (Requirement 17.6) | CI | Approved |

The plan list also names `recharts`, `@supabase/supabase-js`, `pyjwt`, and `python-multipart`. This spec does not install them, because no placeholder route or test uses them. `@hookform/resolvers` and shadcn/ui with Radix are installed because Requirements 3.4 and 3.6 call for them.

### Design decisions and rationale

| Decision | Rationale |
|---|---|
| App factory `create_app(settings)` | Tests build the app with explicit settings and a fake database. No import-time side effects. Meets Requirement 6.1. |
| Settings as a frozen Pydantic v2 `BaseSettings` with `extra="forbid"` | Fails at startup with variable names (Requirement 7). `forbid` catches misspelled field names in code (7.10). |
| `DATABASE_URL` held as `SecretStr` | Masks the value in repr, logs, and validation errors (7.7). |
| Pure functions for parsing and redaction | Origins parsing, request ID validation, error mapping, and redaction are pure. They get property tests with Hypothesis. |
| Pure ASGI middleware for Request ID | Avoids `BaseHTTPMiddleware` issues with context variables and streaming. The ID is bound in a `contextvars` variable and in structlog contextvars. |
| Exception handlers registered on Starlette's `HTTPException` | Unknown paths and wrong methods raise Starlette's exception, not FastAPI's subclass. Handling the base class covers 404 and 405 (Requirement 9.1). |
| Readiness probe with `asyncio.timeout(2)` | Enforces the 2 second limit independent of driver settings (6.4). |
| Health routes mounted outside `/api/v1` | Hosts probe a fixed path with no auth and no API versioning (OI-3). |
| One root `scripts/check.ps1` and `scripts/check.sh` | Windows PowerShell and Linux runner both supported (15.5). Both call per-tier scripts. |
| CI calls the check scripts per tier | No CI-only commands for frontend, backend, supabase (16.3). |

## Architecture

### Repository layout

```
/
├─ .editorconfig  .gitignore  .nvmrc  .python-version
├─ README.md  CONTRIBUTING.md
├─ .github/
│  ├─ workflows/ci.yml
│  └─ dependabot.yml
├─ .kiro/
│  ├─ steering/   (existing four files; tech.md updated)
│  ├─ hooks/      block-staged-env.json
│  └─ specs/      (existing)
├─ docs/          (existing; four files updated; FOUNDATION_REPORT.md added at the end)
├─ design/        (existing, untouched)
├─ scripts/
│  ├─ check.ps1   check.sh                 root check
│  └─ check-migrations.py                  migration naming check
├─ supabase/
│  ├─ config.toml  seed.sql  migrations/.gitkeep
├─ backend/
│  ├─ pyproject.toml  uv.lock  .env.example
│  ├─ scripts/check.ps1  scripts/check.sh
│  ├─ app/
│  │  ├─ main.py             exposes `app = create_app(load_settings())`
│  │  ├─ factory.py          create_app(settings, *, session_factory=None)
│  │  ├─ core/
│  │  │  ├─ settings.py      Settings, load_settings, parse_origins
│  │  │  ├─ errors.py        AppError, ErrorEnvelope, status-to-code map, handlers
│  │  │  ├─ logging.py       configure_logging, redact processor
│  │  │  ├─ request_id.py    RequestIdMiddleware, resolve_request_id
│  │  │  └─ cors.py          add_cors
│  │  ├─ db/
│  │  │  ├─ engine.py        build_engine, build_session_factory
│  │  │  └─ session.py       get_session dependency
│  │  └─ api/
│  │     └─ health.py        live and ready routes
│  └─ tests/
│     ├─ conftest.py  unit/  property/  integration/
├─ frontend/
│  ├─ package.json  package-lock.json  .env.example
│  ├─ vite.config.ts  vitest.config.ts  playwright.config.ts
│  ├─ tsconfig*.json  eslint.config.js  .prettierrc  tailwind setup
│  ├─ components.json     (shadcn/ui)
│  ├─ e2e/smoke.spec.ts
│  └─ src/
│     ├─ main.tsx  App.tsx  router.tsx
│     ├─ lib/env.ts  lib/api/client.ts  lib/api/errors.ts  lib/api/health.ts
│     ├─ lib/query-client.ts  lib/utils.ts
│     ├─ components/ui/       (only components used by placeholder routes)
│     ├─ routes/home.tsx  routes/not-found.tsx
│     └─ test/                setup.ts  example-schema.ts (+ tests beside sources)
```

Note: `example-schema.ts` carries no Product_Feature fields (a generic "contact message" with `name` and `message`).

### Component and request flow

```mermaid
flowchart LR
    Browser -->|HTTP| CORS[CORS middleware]
    CORS --> RID[RequestIdMiddleware]
    RID --> LOGMW[Access log middleware]
    LOGMW --> Router[FastAPI router]
    Router --> Live[/health/live/]
    Router --> Ready[/health/ready/]
    Ready --> Sess[session factory]
    Sess --> DB[(PostgreSQL)]
    Router -. exception .-> EH[Error handlers]
    EH --> Env[Error_Envelope]
```

Middleware order, outermost first: CORS, RequestId, AccessLog. CORS is outermost so that preflight and error responses still get CORS headers. RequestId runs before the access log so each log line has the ID. Error handlers run inside the router, so the envelope reads the Request_ID from the context variable. The 500 handler for unhandled exceptions is registered for `Exception`; Starlette runs it in `ServerErrorMiddleware`, outside the user middleware stack, so the handler falls back to the ID stored on `request.state` (set by RequestIdMiddleware before calling the app) and the middleware also sets the response header on the way out where possible. See Error Handling for this detail.

### Application startup sequence

```mermaid
sequenceDiagram
    participant U as uvicorn
    participant M as app.main
    participant S as load_settings
    participant F as create_app
    participant L as lifespan
    U->>M: import app.main
    M->>S: read env and .env
    alt invalid
        S-->>M: SettingsError (variable names only)
        M-->>U: print message, exit code 1
    else valid
        S-->>M: Settings
        M->>F: create_app(settings)
        F-->>M: FastAPI app
        U->>L: startup
        L->>L: build engine and session factory
        U->>L: shutdown
        L->>L: dispose engine
    end
```

`app.main` catches `SettingsError`, writes one line per invalid variable to stderr, and calls `sys.exit(1)`. Uvicorn imports `app.main:app`, so the process exits before it accepts requests (Requirement 7.6).

### Pipeline architecture

```mermaid
flowchart TD
    Root[scripts/check.ps1 or check.sh] --> FE[frontend: npm run check]
    Root --> BE[backend/scripts/check]
    Root --> SB[scripts/check-migrations.py]
    CI[ci.yml jobs] --> FE
    CI --> BE
    CI --> SB
    CI --> E2E[e2e job: npm run test:e2e]
    CI --> SEC[gitleaks]
    CI --> AUD[npm audit, pip-audit]
    CI --> AL[actionlint]
```

## Components and Interfaces

### Backend

#### Settings (`app/core/settings.py`)

```python
class Environment(StrEnum):
    LOCAL = "local"; TEST = "test"; PRODUCTION = "production"

class LogLevel(StrEnum):
    DEBUG = "DEBUG"; INFO = "INFO"; WARNING = "WARNING"; ERROR = "ERROR"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="forbid", frozen=True, case_sensitive=True)
    ENVIRONMENT: Environment
    DATABASE_URL: SecretStr
    ALLOWED_ORIGINS: Annotated[tuple[str, ...], NoDecode]   # comma-separated in env
    LOG_LEVEL: LogLevel = LogLevel.INFO

class SettingsError(Exception):
    fields: tuple[str, ...]          # invalid variable names
    # message lists names and generic reasons only, never input values

def parse_origins(raw: str) -> tuple[str, ...]: ...
def validate_origin(origin: str) -> str: ...       # scheme and host, no path
def load_settings(env: Mapping[str, str] | None = None) -> Settings: ...
def masked_dump(settings: Settings) -> dict[str, str]: ...
def parse_masked(data: Mapping[str, str]) -> dict[str, object]: ...
```

Rules enforced by validators:

- `ENVIRONMENT` and `LOG_LEVEL` use enums. Invalid values fail.
- `ALLOWED_ORIGINS` is split on commas, whitespace stripped, empty segments dropped. Each origin must match scheme `http` or `https`, a host, optional port, and no path, query, or fragment. A trailing slash is rejected.
- Production rule (model validator): fail naming `ALLOWED_ORIGINS` if the list is empty, contains `*`, or contains an `http` origin whose host is not `localhost`.
- `DATABASE_URL` must start with `postgresql+asyncpg://`.
- `load_settings` catches Pydantic `ValidationError` and re-raises `SettingsError` built only from `loc` names and a fixed reason string per error type. It never copies `input` into the message. This is what keeps `DATABASE_URL` out of the message (7.7).
- `masked_dump` returns all fields as strings with `DATABASE_URL` replaced by `"**********"`. `parse_masked` reverses the origin join and enum conversion for non-secret fields and drops masked fields. Together they support the round-trip property (7.11).

`SUPABASE_SERVICE_ROLE_KEY` is not a field (13.6).

#### Request ID (`app/core/request_id.py`)

```python
REQUEST_ID_HEADER = "X-Request-ID"
request_id_var: ContextVar[str | None]

def resolve_request_id(incoming: str | None) -> str:
    """Return incoming if it parses as a UUID (canonical lowercase form), else a new uuid4 string."""

class RequestIdMiddleware:   # pure ASGI
    async def __call__(self, scope, receive, send): ...
```

The middleware sets `scope["state"]["request_id"]`, `request_id_var`, and `structlog.contextvars` binding. It adds the `X-Request-ID` header to the `http.response.start` message. For lifespan scopes it passes through.

#### Errors (`app/core/errors.py`)

```python
class ErrorDetail(BaseModel):          # extra="forbid"
    loc: list[str | int]
    msg: str

class ErrorBody(BaseModel):            # extra="forbid"
    code: str
    message: str
    request_id: str
    details: list[ErrorDetail] | None = None

class ErrorEnvelope(BaseModel):        # extra="forbid"
    error: ErrorBody

class AppError(Exception):
    def __init__(self, status: int, code: str, message: str,
                 details: list[ErrorDetail] | None = None): ...

STATUS_CODE_MAP: Mapping[int, str]
def code_for_status(status: int) -> str: ...
def build_envelope(status, code, message, request_id, details=None) -> ErrorEnvelope: ...
def register_error_handlers(app: FastAPI) -> None: ...
```

`STATUS_CODE_MAP`:

| Status | Code |
|---|---|
| 400 | `bad_request` |
| 401 | `unauthorized` |
| 403 | `forbidden` |
| 404 | `not_found` |
| 405 | `method_not_allowed` |
| 409 | `conflict` |
| 413 | `payload_too_large` |
| 415 | `unsupported_media_type` |
| 422 | `validation_error` |
| 429 | `rate_limited` |
| 500 | `internal_error` |
| 503 | `service_unavailable` |
| other 4xx | `client_error` |
| other 5xx | `server_error` |

Handlers:

| Exception | Status | Code | Notes |
|---|---|---|---|
| `AppError` | `exc.status` | `exc.code` | Message and details come from the exception. |
| `RequestValidationError` | 422 | `validation_error` | Details are built from `loc` and `msg` only. `input`, `ctx`, and `url` are dropped. |
| `StarletteHTTPException` | `exc.status_code` | `code_for_status` | Message is a fixed phrase per status, not `exc.detail`. Response headers from the exception (for example `Allow` on 405) are kept. |
| `Exception` | 500 | `internal_error` | Generic message. Logs the exception with the request ID. |

Messages for mapped statuses come from a fixed table so no exception text reaches the body.

#### Logging (`app/core/logging.py`)

```python
REDACTED_KEYS: frozenset[str]   # lowercase: authorization, password, token, secret, apikey, api_key, cookie, set-cookie, database_url, signed_url
REDACTED = "[REDACTED]"

def redact(value: object) -> object:
    """Recursively copy dicts, lists, and tuples. Replace values whose key matches REDACTED_KEYS (case-insensitive)."""

def redact_processor(logger, method, event_dict) -> dict: ...
def configure_logging(settings: Settings) -> None: ...
class AccessLogMiddleware:  # pure ASGI
    ...
```

- structlog processors: merge contextvars, add UTC ISO `timestamp`, add `level`, `redact_processor`, then JSON renderer. When `ENVIRONMENT == local`, the console renderer is permitted (10.2), selected through the same settings. Redaction runs before either renderer.
- `redact` matches keys exactly (case-insensitive), as required by 10.5. It does not use substring matching.
- `AccessLogMiddleware` logs one `request_completed` event with `method`, `route` (the matched route's path template, read from `scope["route"].path` after the app has run, or `"unmatched"` for 404), `status`, `duration_ms`. It never reads bodies, the query string, or the `Authorization` header.

#### CORS (`app/core/cors.py`)

`add_cors(app, settings)` adds Starlette `CORSMiddleware` with `allow_origins=list(settings.ALLOWED_ORIGINS)`, `allow_credentials=False`, `allow_methods=["GET","POST","PATCH","PUT","DELETE","OPTIONS"]`, `allow_headers=["Authorization","Content-Type","X-Request-ID"]`, `expose_headers=["X-Request-ID"]`. Because `*` is never accepted in production and `allow_credentials` is false, an allowed origin is echoed exactly. For `local` and `test`, the settings validator also rejects `*` so the header can never be `*` (8.7). This is stricter than requirement 7.8, which restricts `*` only in production. It is a deliberate choice to satisfy 8.7 in every environment and is recorded as a design decision.

#### Database (`app/db/engine.py`, `app/db/session.py`)

```python
def build_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.DATABASE_URL.get_secret_value(),
        pool_pre_ping=True,
        connect_args={"statement_cache_size": 0, "prepared_statement_cache_size": 0},
    )

def build_session_factory(engine) -> async_sessionmaker[AsyncSession]: ...

async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    async with factory() as session:
        async with session.begin():     # commit on success, rollback on exception
            yield session
```

`statement_cache_size=0` and `prepared_statement_cache_size=0` disable asyncpg and SQLAlchemy prepared statement caches for the Supabase transaction pooler (ADR-004). There is no `Base` with models. A bare `DeclarativeBase` is not added until Stage 1 (Requirement 11.5: no Product_Feature model).

The app lifespan builds the engine and factory, stores the factory on `app.state`, and disposes the engine on shutdown. `create_app(settings, session_factory=None)` accepts an injected factory for tests. When one is injected, the lifespan does not create or dispose an engine.

Engine creation does not connect. SQLAlchemy connects lazily, so the lifespan test needs no database (12.5, 12.6).

#### Health routes (`app/api/health.py`)

```python
router = APIRouter(prefix="/health", tags=["health"])

@router.get("/live")   -> {"status": "ok"}
@router.get("/ready")  -> {"status": "ready"} or AppError(503, "service_unavailable")
```

Readiness:

```python
async def ready(session: AsyncSession = Depends(get_session)):
    try:
        async with asyncio.timeout(2):
            await session.execute(text("SELECT 1"))
    except Exception:
        raise AppError(503, "service_unavailable", "Service is not ready.")
    return {"status": "ready"}
```

The original exception is logged at `warning` with the request ID but only the exception class name, not its text, since driver messages can contain the connection string. The route uses `response_model` classes with one `status` field each, so no extra fields can leak. The router is included at the root in `create_app`, not under `/api/v1`. No `/api/v1` router is created in this spec. The route-table test (12.7) keeps it that way.

The session dependency opens a transaction, so a `get_session` failure to connect also surfaces inside the `try` only if the dependency is resolved lazily. To keep every database failure mapped to 503, the readiness route resolves the factory from `request.app.state` and opens the session inside its own `try` block instead of using `Depends(get_session)`. The `get_session` dependency is still provided and unit-tested for commit and rollback, and is used by later specs.

#### App factory (`app/factory.py`)

```python
def create_app(settings: Settings, *, session_factory=None) -> FastAPI:
    configure_logging(settings)
    docs = None if settings.ENVIRONMENT is Environment.PRODUCTION else "/docs"
    app = FastAPI(title="Joro API", lifespan=..., docs_url=docs,
                  redoc_url=None if prod else "/redoc",
                  openapi_url=None if prod else "/openapi.json")
    app.state.settings = settings
    register_error_handlers(app)
    app.include_router(health_router)
    # add_middleware is last-in-first-out: add AccessLog, then RequestId, then CORS
    return app
```

The allowed framework routes are `/openapi.json`, `/docs`, `/docs/oauth2-redirect`, and `/redoc`. The route-table test allows exactly these plus the two health paths (12.7).

### Frontend

#### Environment (`src/lib/env.ts`)

```ts
const schema = z.object({
  VITE_API_BASE_URL: z.string().url(),
  VITE_SUPABASE_URL: z.string().url(),
  VITE_SUPABASE_ANON_KEY: z.string().min(1),
}).strict();

export class EnvError extends Error { variables: string[] }
export function parseEnv(raw: Record<string, unknown>): Env   // throws EnvError naming variables
export const env: Env = parseEnv(import.meta.env)
```

`parseEnv` throws `EnvError` whose message lists each invalid variable name and never the value. `parseEnv` picks only the three keys, so other Vite variables do not trigger `strict`. At module load `env` is evaluated, so a bad build or dev start fails with the variable name (3.8). A Vite plugin hook in `vite.config.ts` also validates the loaded env at build and server start, so the failure appears in the terminal rather than only in the browser. Placeholder values in CI and `.env.example` are valid URLs, for example `http://localhost:8000`.

#### API client (`src/lib/api/`)

```ts
// errors.ts
export type ErrorEnvelope = { error: { code: string; message: string; request_id: string; details?: ErrorDetail[] | null } };
export class ApiError extends Error {
  status: number; code: string; request_id: string | null; details: ErrorDetail[] | null;
}
export function parseErrorEnvelope(body: unknown): ErrorEnvelope | null   // Zod safeParse
export function apiErrorFromEnvelope(status: number, env: ErrorEnvelope): ApiError
export function envelopeFromApiError(err: ApiError): ErrorEnvelope        // inverse, for the round trip

// client.ts
export type RequestOptions = { method?: string; body?: unknown; token?: string; signal?: AbortSignal; timeoutMs?: number };
export function createApiClient(opts: { baseUrl: string; fetch?: typeof fetch; defaultTimeoutMs?: number }): { request<T>(path: string, o?: RequestOptions): Promise<T> };

// health.ts
export const healthLiveSchema = z.object({ status: z.literal("ok") });
export function checkLiveness(client): Promise<{ status: "ok" }>
```

Behavior:

- `credentials: "omit"`, `Content-Type: application/json` only when a body exists, `Authorization: Bearer <token>` only when `token` is supplied.
- Default timeout 10 seconds through `AbortController`. Timeout and fetch failure both throw `ApiError` with `status = 0` and `code = "network_error"`.
- Non-2xx with a valid envelope: `ApiError` with the envelope fields. Non-2xx with an invalid or non-JSON body: `ApiError` with the HTTP status and `code = "unexpected_response"`.
- A 2xx response that is not JSON: `ApiError` with `unexpected_response`.
- `checkLiveness` calls `/health/live` against the base URL. The base URL must be the server root, not `/api/v1`, which matches OI-3. The README states this.
- No function targets a Product_Feature route (5.9). A test greps exported function names and request paths in the `lib/api` directory.
- `docs/` and the frontend README state that OpenAPI type generation is deferred (5.10).

#### App shell

- `main.tsx` mounts `<QueryClientProvider><RouterProvider/></QueryClientProvider>`.
- `router.tsx` defines `/` (`HomeRoute`) and `*` (`NotFoundRoute`).
- `HomeRoute` renders the heading "Joro" and one sentence: "Community operations platform. Setup placeholder." No Product_Feature content.
- UI uses Tailwind and one shadcn/ui `Button` on the not-found route (link back home). Initialization with `components.json` happens once pending item P-8 for shadcn/ui is used as approved in the register. Only components that the two routes use are added.
- Strict TypeScript: `strict`, `noUncheckedIndexedAccess`, `noUnusedLocals`.

#### Example form schema

`src/lib/example-schema.ts` exports `exampleFormSchema = z.object({ name: z.string().trim().min(1).max(80), message: z.string().trim().min(1).max(500) })`. It is used only by tests (3.4) and is imported by no route.

### Tooling and scripts

| Script | Command |
|---|---|
| `npm run lint` | `eslint .` |
| `npm run typecheck` | `tsc -b --noEmit` |
| `npm run format` / `format:check` | `prettier --write .` / `prettier --check .` |
| `npm test` | `vitest run` |
| `npm run test:e2e` | `playwright test` (config starts `vite preview` of the built app through Playwright's `webServer`) |
| `npm run build` | `tsc -b && vite build` |
| `npm run check` | `npm run lint && npm run typecheck && npm run format:check && npm test && npm run build` |
| `backend/scripts/check.ps1` and `.sh` | `uv sync --frozen`, `ruff check .`, `ruff format --check .`, `mypy app`, `pytest`, stop on first failure |
| `scripts/check-migrations.py` | Checks `supabase/migrations/*.sql` against `^\d{14}_[a-z0-9_]+\.sql$`; passes when no migration exists. Uses only the Python standard library. |
| `scripts/check.ps1` / `.sh` | Runs frontend check, backend check, migration check, exits non-zero on first failure |

`webServer` in Playwright is started by the Playwright runner during `test:e2e`, which is run by CI and by the user. The agent does not run it in a long-lived way, and no dev server is started by any script (15.6). The Playwright `webServer` uses `vite preview`, which Playwright stops when the run ends. Whether this counts as a "long-running server" under the workspace rule is flagged: the e2e command is for CI and the user to run, and the agent does not run `test:e2e`.

Python lint config in `pyproject.toml`: Ruff rule sets `E, F, I, B, UP, S, ASYNC, SIM, RUF`, line length 100. mypy `strict = true` for `app`. Pytest `asyncio_mode = "auto"`, `testpaths = ["tests"]`.

### CI (`.github/workflows/ci.yml`)

Triggers: `pull_request` and `push` to `main`. Top-level `permissions: contents: read`. Each job sets `timeout-minutes`. Concurrency cancels superseded runs on the same ref.

| Job | Steps |
|---|---|
| `frontend` | checkout, setup-node (`.nvmrc`), `npm ci`, `npm run check` (in `frontend/`) |
| `e2e` | checkout, setup-node, `npm ci`, `npx playwright install --with-deps chromium`, `npm run build`, `npm run test:e2e`, upload `playwright-report/` on failure |
| `backend` | checkout, setup-uv with the Python pin, `backend/scripts/check.sh` |
| `supabase` | checkout, setup-python, `python scripts/check-migrations.py` |
| `secrets` | checkout with `fetch-depth: 0`, gitleaks |
| `audit` | `npm audit --audit-level=high` in `frontend/`, `uv export` then `pip-audit` on the export, fail on high or critical |
| `workflows` | actionlint |

Environment values in CI are placeholders only: `ENVIRONMENT=test`, `DATABASE_URL=postgresql+asyncpg://user:placeholder@localhost:5432/placeholder`, `ALLOWED_ORIGINS=http://localhost:5173`, and placeholder `VITE_` values. No `secrets.*` are referenced. Third-party actions are pinned to full commit SHAs. The implementer looks up the SHAs when writing the file and lists them with the version in `CONTRIBUTING.md`. `pip-audit` reports severity inconsistently; the audit job treats any reported vulnerability as a failure unless an exception is documented in `docs/`. This is stricter than requirement 16.7 and is flagged as a design decision.

`dependabot.yml` covers `npm` (`/frontend`), `pip` (`/backend`), and `github-actions` (`/`), weekly.

### Hook

`.kiro/hooks/block-staged-env.json`: a v1 hook with trigger `PreToolUse`, matcher on the shell tool, running a script that reads the staged file list (`git diff --cached --name-only`) when the command is a `git commit` and exits with code 2 if any staged file name matches `(^|/)\.env($|\.(?!example$))`. The pattern allows `.env.example` and blocks `.env`, `.env.local`, and `.env.production`.

### Documentation changes

| File | Change |
|---|---|
| `README.md` | Replaced with project description, layout, prerequisites and pins, first-time setup per tier, check commands, env files, dev server commands for the user |
| `CONTRIBUTING.md` | New: branch and commit conventions, quality gates, ask-before-adding-dependency rule, action pin table |
| `.kiro/steering/tech.md` | Mark P-1, P-2, P-8 items and the confirmed Python and Node pins as resolved |
| `docs/ARCHITECTURE.md`, `docs/API_PLAN.md` | `/health` and `/ready` become `/health/live` and `/health/ready` |
| `docs/IMPLEMENTATION_HANDOFF.md` | `02-foundation-ci` becomes `02-project-foundation`; JWT skeleton moves to `03-identity-tenancy` |
| `docs/TECH_STACK_AUDIT.md` | Record the new repository state and installed dependencies |
| `docs/DEPENDENCIES.md` | New: each dependency with a one-line purpose (2.6) |
| `docs/FOUNDATION_REPORT.md` | New, written last: commands run and results (17.7) |

## Data Models

This spec has no database tables and no business data. The only persisted structures are configuration and the wire format of errors.

### Settings (environment variables)

| Variable | Tier | Type | Rule |
|---|---|---|---|
| `ENVIRONMENT` | backend | enum | `local`, `test`, `production`. Required. |
| `DATABASE_URL` | backend | `SecretStr` | Starts with `postgresql+asyncpg://`. Required. |
| `ALLOWED_ORIGINS` | backend | comma list | Each `http(s)://host[:port]`, no path. Required. Never `*`. |
| `LOG_LEVEL` | backend | enum | `DEBUG`, `INFO`, `WARNING`, `ERROR`. Default `INFO`. |
| `VITE_API_BASE_URL` | frontend | URL | Required. Server root. |
| `VITE_SUPABASE_URL` | frontend | URL | Required. |
| `VITE_SUPABASE_ANON_KEY` | frontend | string | Required, non-empty. Anon key only. |

### Error_Envelope (wire format)

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "request_id": "0b9f6c1e-4a1d-4a7e-9b52-2c9f1a8f5d10",
    "details": [{ "loc": ["body", "name"], "msg": "Field required" }]
  }
}
```

`details` is `null` or omitted when absent. The TypeScript type and the Pydantic `ErrorEnvelope` model describe the same shape and are kept in step by a shared JSON fixture (see Testing Strategy).

### Health responses

```json
{ "status": "ok" }       // GET /health/live
{ "status": "ready" }    // GET /health/ready
```

### Log event (JSON line)

```json
{ "timestamp": "2025-01-01T12:00:00.000000Z", "level": "info", "event": "request_completed",
  "request_id": "…", "method": "GET", "route": "/health/live", "status": 200, "duration_ms": 1.4 }
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

The tests in this section target the pure logic in this spec: settings validation, request ID resolution, error mapping, redaction, CORS origin handling, the migration name check, and the frontend environment and API client logic. It does not apply to scaffolding, directory layout, CI, documentation, or tool configuration. Those use smoke checks and example tests.

Reflection: the prework produced about 25 testable criteria. They were merged as follows. Settings criteria 7.2 to 7.5, 7.8, and 7.9 became one accept/reject property. Error criteria 9.1, 9.3, 9.6, and 9.8 became one envelope property. Criteria 9.2, 9.4, 9.5, 6.4, and 6.6 became one no-leak property for error responses, and a separate readiness property covers 503 behavior. Redaction criteria 10.5 and 10.7 became one property. Criteria with one concrete outcome (6.2, 6.3, 6.9, 7.10, 12.5, 12.7) stay as example tests.

### Property 1: Settings accept valid input and reject invalid input by name

*For any* environment mapping, loading settings succeeds if and only if `ENVIRONMENT` is one of `local`, `test`, `production`, `DATABASE_URL` starts with `postgresql+asyncpg://`, `LOG_LEVEL` is absent or one of the four allowed levels, `ALLOWED_ORIGINS` is a non-empty comma-separated list of origins with scheme and host and no path and without `*`, and, when `ENVIRONMENT` is `production`, no origin uses `http` unless its host is `localhost`. When loading fails, the raised error names every invalid or missing variable and no valid one.

**Validates: Requirements 7.2, 7.3, 7.4, 7.5, 7.6, 7.8, 7.9**

### Property 2: Settings errors never contain secret values

*For any* environment mapping that fails validation and any `DATABASE_URL` value in it, the rendered error message does not contain the `DATABASE_URL` value as a substring.

**Validates: Requirements 7.7**

### Property 3: Masked settings round trip

*For any* valid settings, parsing the masked dump (`parse_masked(masked_dump(s))`) yields non-secret fields equal to those of `s`, and the masked dump contains no `DATABASE_URL` value.

**Validates: Requirements 7.11**

### Property 4: Request ID resolution

*For any* string used as the inbound `X-Request-ID` value, `resolve_request_id` returns the same UUID (canonical form) when the string parses as a UUID, and a new valid UUID otherwise. For any request through the application, the `X-Request-ID` response header is a valid UUID.

**Validates: Requirements 6.10**

### Property 5: CORS origin echo

*For any* configured Allowed_Origins list and any request `Origin`, the response `Access-Control-Allow-Origin` equals the request origin when the origin is in the list, is absent otherwise, and is never `*`.

**Validates: Requirements 8.1, 8.3, 8.4, 8.7**

### Property 6: Every error response is a valid envelope with the request ID

*For any* status in {400, 401, 403, 404, 405, 409, 413, 415, 422, 429, 500, 503} raised through `AppError`, and for any unknown path or wrong method request, the response body validates against the Error_Envelope schema, its `code` is lowercase snake_case, and its `request_id` equals the `X-Request-ID` response header. Unknown paths map to `not_found` and wrong methods map to `method_not_allowed`.

**Validates: Requirements 9.1, 9.3, 9.6, 9.8**

### Property 7: Error responses leak nothing

*For any* invalid request body string, any unhandled exception message, and any exception message raised by the database layer during readiness, the response body does not contain that string. Validation `details` entries contain only `loc` and `msg`, and the body contains no stack trace, file path, or SQL text. Unhandled exceptions return status 500 with code `internal_error`.

**Validates: Requirements 9.2, 9.4, 9.5, 6.6**

### Property 8: Readiness maps any database failure to 503

*For any* exception type raised by the session, and for a session that does not answer within 2 seconds, `GET /health/ready` returns status 503 with code `service_unavailable` and the Error_Envelope shape. For a session that accepts the query, it returns 200 with `{"status": "ready"}`.

**Validates: Requirements 6.3, 6.4**

### Property 9: Redaction removes secrets at any depth

*For any* nested structure of dicts, lists, and tuples that contains keys from the redacted set in any letter case at any depth, with arbitrary string values, the rendered log output contains `[REDACTED]` for each such key and does not contain any original value. Keys outside the redacted set keep their values.

**Validates: Requirements 10.5, 10.7**

### Property 10: Access logs exclude request content

*For any* request with an arbitrary query string, body, and `Authorization` header, the captured log output contains none of those values, and contains exactly one `request_completed` entry with method, route template, status, and `duration_ms`.

**Validates: Requirements 10.4, 10.6**

### Property 11: Migration filename check

*For any* filename, `check-migrations` accepts it if and only if it matches `<14 digit timestamp>_<lowercase name>.sql`. For any directory with no migration files, the check passes.

**Validates: Requirements 11.9**

### Property 12: Frontend environment validation names invalid variables

*For any* mapping of the three `VITE_` variables where a subset is missing or malformed, `parseEnv` throws an error that names exactly that subset and contains none of the supplied values. For any fully valid mapping it returns the parsed values.

**Validates: Requirements 3.8**

### Property 13: API client request shape

*For any* path, JSON body, and optional token, the request sent by the API client targets `VITE_API_BASE_URL` plus the path, uses `credentials: "omit"`, sets `Content-Type: application/json` when a body exists, and sets `Authorization: Bearer <token>` if and only if a token was supplied.

**Validates: Requirements 5.1, 5.2, 5.3**

### Property 14: API client error mapping

*For any* non-2xx status and any body, the client throws an `ApiError` with that status. When the body is a valid Error_Envelope, the error carries `code`, `message`, `request_id`, and `details` from it. Otherwise the code is `unexpected_response`.

**Validates: Requirements 5.4, 5.5**

### Property 15: Error envelope round trip

*For any* valid Error_Envelope body, converting it to an `ApiError` and back to an envelope produces an equivalent body.

**Validates: Requirements 5.8**

## Error Handling

### Backend

| Condition | Status | Code | Body message | Logged |
|---|---|---|---|---|
| `AppError(status, code, message)` | status | code | message from the exception | `warning` for 4xx, `error` for 5xx, with request ID |
| Request validation failure | 422 | `validation_error` | "Request validation failed." | `info`, field locations only |
| Unknown path | 404 | `not_found` | "Resource not found." | access log |
| Wrong method | 405 | `method_not_allowed` | "Method not allowed." | access log |
| Database unreachable, rejects query, or exceeds 2 seconds | 503 | `service_unavailable` | "Service is not ready." | `warning` with exception class name only |
| Unhandled exception | 500 | `internal_error` | "An unexpected error occurred." | `error` with exception and request ID |
| Invalid settings at startup | exit 1 | none | stderr lists invalid variable names and reasons | stderr only |

Details that matter:

- **Request ID for unhandled 500s.** Starlette handles `Exception` in `ServerErrorMiddleware`, outside the user middleware stack. The handler therefore reads the ID from `request.scope["state"]["request_id"]`, which `RequestIdMiddleware` sets before calling the app. The `X-Request-ID` header on that response is added by the 500 handler itself. Property 6 covers this case.
- **No echo of input.** FastAPI's default 422 body includes `input`. The custom handler discards it.
- **`Allow` header on 405.** Kept from the exception headers. It names methods, not secrets.
- **Startup failure.** `SettingsError` is caught in `app.main`. The message lists variable names and a fixed reason ("missing", "invalid value", "must use the asyncpg driver"). It never includes values.
- **Lifespan failure.** Engine creation errors propagate and stop startup. Engine disposal errors on shutdown are logged and swallowed.

### Frontend

| Condition | Result |
|---|---|
| Missing or malformed `VITE_` variable | `EnvError` naming variables, at build, dev start, and module load |
| Network failure or timeout | `ApiError` with `status 0` and `code network_error` |
| Non-2xx with valid envelope | `ApiError` with envelope fields |
| Non-2xx with other body | `ApiError` with HTTP status and `unexpected_response` |
| 2xx with non-JSON body | `ApiError` with `unexpected_response` |
| Unknown route | `NotFoundRoute` renders with a link home |

## Testing Strategy

### Approach

Both unit and property tests are used. Property tests cover the 15 properties above. Example tests cover specific outcomes, integration points, and edge cases. No test needs network access or a running database (12.6).

PBT does not apply to scaffolding, directory layout, CI files, documentation, Tailwind and shadcn setup, or tool configuration. Those use smoke checks (the check scripts and `actionlint`) and a small number of example tests.

### Testing libraries for the properties

| Tier | Library | Configuration |
|---|---|---|
| Backend | Hypothesis (needs approval, see Dependencies that need approval) | `@settings(max_examples=100)` minimum per test. Profile `ci` may raise it. |
| Frontend | fast-check (needs approval) | `fc.assert(..., { numRuns: 100 })` minimum |

Each property is implemented by a single property-based test. Each test carries a tag comment in this format:

`# Feature: 02-project-foundation, Property N: <property text>` (Python) or `// Feature: 02-project-foundation, Property N: <property text>` (TypeScript).

Properties 1 to 11 are in `backend/tests/property/` and `scripts/tests/`. Properties 12 to 15 are in `frontend/src/**/*.property.test.ts`.

Generators to write:

- Settings: valid and invalid values for each variable, drawn from lists plus random text; origin generator that builds `scheme://host[:port]` and also produces forms with paths, trailing slashes, `*`, and non-http schemes.
- Request ID: arbitrary text, valid UUIDs in upper and lower case, and near-UUID strings.
- Redaction: recursive dict, list, and tuple trees, with keys drawn from the redacted set in random case mixed with unrelated keys.
- Error leak: random text with a distinctive marker prefix so substring checks are reliable (text must be at least 8 characters to avoid accidental matches with fixed phrases).
- API client: fake `fetch` returning generated status, headers, and bodies; generated envelopes.

### Example and integration tests

Backend (all use `httpx.AsyncClient` with `ASGITransport` and fake sessions):

- Liveness returns 200 and `{"status": "ok"}` and makes no database call.
- Readiness returns 200 with a fake session that accepts `SELECT 1`.
- Route table contains only `/health/live`, `/health/ready`, and the framework documentation routes (12.7). In `production`, the documentation routes return 404 with the envelope.
- ASGI lifespan test: startup builds the engine without connecting, shutdown disposes it (12.5).
- One test per invalid configuration case from 12.4, including the check that the message names the variable and omits the supplied `DATABASE_URL`.
- `extra="forbid"` test: building `Settings` with an unknown field raises (7.10).
- CORS header lists, methods, `expose_headers`, and preflight example (8.2, 8.5).
- `get_session` commits on success and rolls back on exception, using a fake session factory (11.4).
- Engine arguments include `statement_cache_size=0` (11.3).
- Every variable in `Settings` appears in `backend/.env.example` and the reverse (13.7).
- Log line fields: `timestamp` in UTC, `level`, `event`, `request_id` (10.3).
- Subprocess test: importing `app.main` with a missing `DATABASE_URL` exits non-zero before serving (7.6).
- Hook pattern test: `.env`, `.env.local`, and `frontend/.env.production` are blocked, `.env.example` is allowed (13.9).

Frontend (Vitest, jsdom, React Testing Library):

- App renders the "Joro" heading and placeholder sentence at `/` (4.2). Unknown path renders the not-found route.
- Example Zod schema accepts valid input and rejects invalid input with field-level errors (4.3).
- API client: network failure and timeout map to `network_error` (5.6). Health function calls `/health/live` and parses the body (5.7).
- A static test asserts that no source file under `lib/api` references a Product_Feature route.

End-to-end (Playwright, Chromium only): one smoke test loads the built preview and asserts the placeholder home content (4.4).

### Quality gates and traceability

| Gate | Where it runs |
|---|---|
| ESLint, TypeScript, Prettier, Vitest, build | `npm run check`, CI `frontend` job |
| Playwright smoke | CI `e2e` job |
| Ruff check and format, mypy, pytest | `backend/scripts/check`, CI `backend` job |
| Migration naming | `scripts/check-migrations.py`, CI `supabase` job |
| Secret scan | gitleaks, CI `secrets` job |
| Dependency audit | `npm audit`, `pip-audit`, CI `audit` job |
| Workflow lint | actionlint, CI `workflows` job |

Authorization and tenant-isolation tests do not apply in this spec because it adds no protected route and no tenant data. They begin in `03-identity-tenancy`.

### Items to confirm before implementation

1. OI-1 to OI-5 values above, in particular uv as the Python lock tool.
2. Approval for `hypothesis`, `fast-check`, and `actionlint`.
3. The stricter choices recorded in this design: `*` rejected in every environment (Requirement 7.8 only requires production), and any `pip-audit` finding fails the audit job unless documented (Requirement 16.7 requires high or critical only).
4. Whether Playwright's `webServer` running `vite preview` during `test:e2e` is acceptable under the workspace rule on long-running servers. The agent will not run `test:e2e`; CI and the user run it.
