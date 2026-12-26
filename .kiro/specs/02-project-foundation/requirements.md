# Requirements Document

## Introduction

This spec creates the repository foundation for Joro: the monorepo layout, an empty but runnable frontend and backend, a migration workspace, test tooling, linting, formatting, continuous integration, environment configuration, and setup documentation. It implements no product features. No organization, event, role, finance, payment, membership, ticket, document, or announcement code, schema, route, or screen is added.

Source decisions: `docs/ARCHITECTURE_DECISIONS.md` (ADR-003, ADR-004, ADR-005, ADR-011, ADR-012, ADR-013 and decision register items P-1, P-2, P-8 marked APPROVED), `docs/DEVELOPMENT_PLAN.md` Stage 0, `docs/TECH_STACK_AUDIT.md`, and the workspace rules (terminology, tech, security, product).

Repository state at spec time: `README.md` (one line), `docs/`, `design/`, `.kiro/specs/`, and `.kiro/steering/` (product, security, tech, terminology). `frontend/`, `backend/`, `supabase/`, `.kiro/hooks/`, `.gitignore`, CI, and `.env.example` files do not exist. Existing files are inspected and kept. Only the placeholder `README.md` content is replaced.

### Scope boundaries

- In scope: scaffolding, tooling, configuration, health endpoints, error envelope, logging, API client, CI, documentation.
- Out of scope: JWT verification, Supabase Auth integration, authorization dependencies, any database table or migration with business content, the screens in `design/`, deployment to Vercel or Render, and Docker-based local Supabase tests. These belong to later specs.

### Open items (recorded, not decided silently)

| ID | Item | Status | Handling in this spec |
|---|---|---|---|
| OI-1 | Exact Python minor version (register P-8: 3.12 or 3.13). Local machine has 3.15.2. | Needs user confirmation. Recommendation: 3.12. | Requirement 2.1 requires the pin to be recorded. The design phase asks for the value before any file is created. |
| OI-2 | Exact Node LTS major version (register P-8: current LTS). Local machine has Node 26.13.0, which is not LTS. | Needs user confirmation. | Requirement 2.2, same handling. |
| OI-3 | Health path names. `ARCHITECTURE.md` and `API_PLAN.md` say `GET /health` and `GET /ready`. This request says `/health/live` and `/health/ready`. | The request wins. Paths are `/health/live` and `/health/ready`, mounted outside `/api/v1`. | Requirement 6. Task list includes updating `ARCHITECTURE.md` and `API_PLAN.md`. Needs user confirmation that `/health/live` and `/health/ready` are not under `/api/v1`. |
| OI-4 | Spec name. `IMPLEMENTATION_HANDOFF.md` lists the placeholder `02-foundation-ci` with JWT verification skeleton in scope. This spec is `02-project-foundation` and excludes the JWT skeleton. | Needs user confirmation. | JWT verification moves to `03-identity-tenancy`. Task list updates the handoff table. |
| OI-5 | Python dependency manifest format (`pyproject.toml` with a lock file, or `requirements*.txt` as `TECH_STACK_AUDIT.md` shows). | Not in the approved stack documents. Needs user confirmation. | Requirement 2.4 requires a pinned, reproducible install without naming the tool. |
| OI-6 | Python host. Register P-8 approves Render. | APPROVED. | Documentation only. No deployment files are created in this spec. |
| OI-7 | Frontend package manager. `npm` is installed, `pnpm` is not. | Assumed `npm`. Needs user confirmation. | Requirement 2.3. |
| OI-8 | Static type checker for backend (mypy or pyright). `ADR-013` lists mypy. | Assumed mypy. | Requirement 12.2. |
| OI-9 | Playwright browser scope in CI (Chromium only, or more). | Assumed Chromium only. | Requirement 4.5. |

## Glossary

- **Repository**: The Git repository at the workspace root.
- **Frontend**: The React application in `frontend/`.
- **Backend**: The FastAPI application in `backend/`.
- **Supabase_Workspace**: The `supabase/` directory holding Supabase CLI configuration, SQL migrations, and seed files.
- **Settings_Loader**: The Backend component that reads environment variables into a validated Pydantic v2 settings object.
- **Error_Handler**: The Backend component that converts every unhandled exception, HTTP exception, and validation failure into the Error_Envelope.
- **Error_Envelope**: The JSON error body defined in `ARCHITECTURE.md` section 15: `{"error": {"code", "message", "request_id", "details"}}`.
- **Request_ID**: A UUID assigned to each Backend request and returned in the `X-Request-ID` response header.
- **Liveness_Endpoint**: The Backend route `GET /health/live`.
- **Readiness_Endpoint**: The Backend route `GET /health/ready`.
- **API_Client**: The Frontend module that sends HTTP requests to the Backend.
- **CI_Pipeline**: The GitHub Actions workflow in `.github/workflows/`.
- **Quality_Gates**: The checks listed in the tech rule: frontend lint, TypeScript check, tests; backend lint, tests; migration validation; secret scanning; dependency vulnerability review.
- **Check_Script**: A single command per tier (and one at the repository root) that runs the same Quality_Gates commands as the CI_Pipeline.
- **Environment**: One of `local`, `test`, `production`, set by the `ENVIRONMENT` variable.
- **Allowed_Origins**: The exact list of Frontend origins permitted by CORS, set by `ALLOWED_ORIGINS`.
- **Env_Example_File**: A `.env.example` file containing variable names and placeholder values only.
- **Secret**: Any password, token, API key, database connection string with credentials, or service-role key.
- **Product_Feature**: Any organization, event, role, permission, finance, payment, membership, ticket, attendance, document, or announcement code, schema, route, or screen.
- **Logger**: The Backend structured logging component.
- **Development_Simulation**: The required label for any simulated payment provider. Not implemented in this spec.

## Requirements

### Requirement 1: Repository layout

**User Story:** As a developer, I want a fixed monorepo layout, so that every later spec places files in a known location.

#### Acceptance Criteria

1. THE Repository SHALL contain the directories `frontend/`, `backend/`, `supabase/`, `docs/`, `.kiro/steering/`, `.kiro/hooks/`, and `.github/workflows/`.
2. THE Repository SHALL contain a `.gitignore` file that excludes `.env` files (but not `.env.example`), `node_modules/`, Python virtual environments, Python and tool caches, build output, test reports, and Playwright artifacts.
3. THE Repository SHALL contain an `.editorconfig` file that sets UTF-8 encoding, LF line endings, final newline, and indent style per file type.
4. THE Repository SHALL keep the existing files in `docs/`, `design/`, `.kiro/specs/`, and `.kiro/steering/` unchanged, except for the documentation updates listed in Requirement 14.
5. WHEN a directory would otherwise be empty, THE Repository SHALL hold a placeholder file in that directory so that Git tracks the directory.
6. THE Repository SHALL contain no Product_Feature code, schema, route, or screen.

### Requirement 2: Version pins and dependency reproducibility

**User Story:** As a developer, I want pinned runtime versions and locked dependencies, so that every machine and CI run builds the same way.

#### Acceptance Criteria

1. THE Repository SHALL record the Python version pin confirmed under open item OI-1 in `.python-version`, in the Backend tooling configuration, and in the CI_Pipeline.
2. THE Repository SHALL record the Node LTS version pin confirmed under open item OI-2 in `.nvmrc`, in the Frontend `engines` field, and in the CI_Pipeline.
3. THE Frontend SHALL install from a committed lock file using `npm ci`.
4. THE Backend SHALL install from committed dependency manifests with exact or lock-file-resolved versions, as chosen under open item OI-5.
5. THE Repository SHALL separate runtime dependencies from development dependencies in both the Frontend and the Backend.
6. THE `docs/` directory SHALL list every added dependency with a one-line purpose, as required by ADR-013.
7. IF a dependency is needed that is not on the approved stack or in the ADR-013 list, THEN the implementer SHALL stop and request approval before adding the dependency.

### Requirement 3: Frontend application skeleton

**User Story:** As a developer, I want an empty React application with the approved libraries wired together, so that later specs add screens without re-doing setup.

#### Acceptance Criteria

1. THE Frontend SHALL be a React application built with Vite and TypeScript in strict mode.
2. THE Frontend SHALL configure React Router with one placeholder home route and one not-found route.
3. THE Frontend SHALL configure a TanStack Query client provider at the application root.
4. THE Frontend SHALL include React Hook Form and Zod, and one example form schema that is used only by a unit test and carries no Product_Feature fields.
5. THE Frontend SHALL configure Tailwind CSS.
6. THE Frontend SHALL initialize shadcn/ui on Radix primitives as the component library, as approved in register item P-8, and SHALL add only the components that the placeholder routes use.
7. THE Frontend SHALL read configuration only from `VITE_`-prefixed variables, limited to the Backend base URL, the Supabase URL, and the Supabase anon key.
8. IF a required `VITE_` variable is missing or malformed at build or start, THEN THE Frontend SHALL fail with a message that names the variable.
9. THE placeholder home route SHALL render the product name "Joro" and a short placeholder sentence, and SHALL contain no Product_Feature content.
10. THE Frontend SHALL NOT contain the Supabase service-role key or any Secret.

### Requirement 4: Frontend test tooling

**User Story:** As a developer, I want unit, component, and end-to-end test tooling ready, so that later specs add tests without setup work.

#### Acceptance Criteria

1. THE Frontend SHALL configure Vitest with the jsdom environment and React Testing Library.
2. THE Frontend SHALL include a component test that renders the application and asserts the placeholder home route content.
3. THE Frontend SHALL include a unit test that asserts the example Zod schema accepts valid input and rejects invalid input with field-level errors.
4. THE Frontend SHALL configure Playwright with a smoke test that loads the built application preview and asserts the placeholder home route renders.
5. THE Playwright configuration SHALL run the Chromium browser project only, unless open item OI-9 is changed.
6. THE Frontend SHALL provide scripts `test` (single run, no watch), `test:e2e`, `lint`, `typecheck`, `format:check`, `format`, and `build`.
7. WHEN `npm run build` runs on a clean install, THE Frontend SHALL produce a production build and exit with code 0.

### Requirement 5: Frontend API client

**User Story:** As a developer, I want one API client that handles the base URL and the error envelope, so that every later feature calls the Backend the same way.

#### Acceptance Criteria

1. THE API_Client SHALL send requests to the base URL from the `VITE_API_BASE_URL` variable.
2. THE API_Client SHALL send `Content-Type: application/json` for JSON bodies and SHALL NOT send cookies or credentials.
3. WHERE an access token is supplied by the caller, THE API_Client SHALL send it in the `Authorization: Bearer` header.
4. WHEN the Backend returns a non-2xx response whose body matches the Error_Envelope, THE API_Client SHALL throw a typed error that carries the HTTP status, `code`, `message`, `request_id`, and `details`.
5. IF the Backend returns a non-2xx response whose body does not match the Error_Envelope, THEN THE API_Client SHALL throw a typed error with the HTTP status and the code `unexpected_response`.
6. IF the network request fails or times out, THEN THE API_Client SHALL throw a typed error with the code `network_error`.
7. THE API_Client SHALL expose a health check function that calls the Liveness_Endpoint and returns the parsed response.
8. FOR ALL Error_Envelope bodies with valid fields, parsing the body into the typed error and serializing the typed error back to an Error_Envelope body SHALL produce an equivalent body (round-trip property).
9. THE API_Client SHALL contain no function that targets a Product_Feature route.
10. THE Frontend documentation SHALL state that generated OpenAPI types (ADR-011) are deferred until the first Product_Feature route exists.

### Requirement 6: Backend application skeleton and health endpoints

**User Story:** As a developer, I want a runnable FastAPI application with liveness and readiness endpoints, so that hosts and CI can check that the Backend is working.

#### Acceptance Criteria

1. THE Backend SHALL provide an application factory function that builds the FastAPI application from a validated settings object.
2. WHEN a client sends `GET /health/live`, THE Liveness_Endpoint SHALL respond with status 200 and a JSON body that contains `{"status": "ok"}`, without querying the database.
3. WHEN a client sends `GET /health/ready` and the database accepts a trivial query, THE Readiness_Endpoint SHALL respond with status 200 and a JSON body that contains `{"status": "ready"}`.
4. IF the database is unreachable, rejects the query, or does not answer within 2 seconds, THEN THE Readiness_Endpoint SHALL respond with status 503 and the Error_Envelope with code `service_unavailable`.
5. THE Liveness_Endpoint and THE Readiness_Endpoint SHALL require no authentication.
6. THE Liveness_Endpoint and THE Readiness_Endpoint SHALL return no Secret, no connection string, no exception text, and no version of the database.
7. THE Backend SHALL mount the health endpoints at `/health/...`, outside the `/api/v1` base path, as recorded under open item OI-3.
8. THE Backend SHALL expose no route other than the two health endpoints and the framework documentation routes.
9. WHILE `ENVIRONMENT` equals `production`, THE Backend SHALL disable the interactive documentation and OpenAPI routes.
10. THE Backend SHALL assign a Request_ID to each request, accept a valid UUID from the `X-Request-ID` request header, replace an invalid value with a new UUID, and return the Request_ID in the `X-Request-ID` response header.

### Requirement 7: Configuration validation

**User Story:** As a developer, I want the Backend to refuse to start with bad configuration, so that misconfiguration is found immediately and not at the first request.

#### Acceptance Criteria

1. THE Settings_Loader SHALL read configuration from environment variables and an optional local `.env` file into a Pydantic v2 settings model.
2. THE Settings_Loader SHALL require `ENVIRONMENT`, `DATABASE_URL`, and `ALLOWED_ORIGINS`.
3. THE Settings_Loader SHALL accept `ENVIRONMENT` values `local`, `test`, and `production` only.
4. THE Settings_Loader SHALL accept `LOG_LEVEL` values `DEBUG`, `INFO`, `WARNING`, and `ERROR`, with the default `INFO`.
5. THE Settings_Loader SHALL parse `ALLOWED_ORIGINS` as a comma-separated list of origins, each with a scheme and host and no path.
6. IF a required variable is missing or any variable fails validation, THEN THE Backend SHALL exit before accepting requests with a non-zero exit code and an error message that names each invalid variable.
7. THE error message produced under criterion 6 SHALL NOT contain the value of `DATABASE_URL` or of any other Secret.
8. IF `ENVIRONMENT` equals `production` and `ALLOWED_ORIGINS` contains `*`, an origin with scheme `http` (other than `localhost`), or an empty list, THEN THE Backend SHALL fail startup with a message that names `ALLOWED_ORIGINS`.
9. IF `DATABASE_URL` is not a PostgreSQL URL for the asyncpg driver, THEN THE Backend SHALL fail startup with a message that names `DATABASE_URL`.
10. THE Settings_Loader SHALL reject unknown settings fields in code so that a misspelled setting name in the settings model is caught by a test.
11. FOR ALL valid combinations of settings values, serializing the settings with Secret values masked and parsing the result with the same masks applied SHALL yield settings whose non-secret fields equal the original (round-trip property on non-secret fields).

### Requirement 8: CORS by environment

**User Story:** As a developer, I want CORS limited to known origins per environment, so that browsers from other origins cannot call the Backend.

#### Acceptance Criteria

1. THE Backend SHALL apply CORS middleware that permits only the origins in Allowed_Origins.
2. THE Backend SHALL set credentials mode off, allow the headers `Authorization`, `Content-Type`, and `X-Request-ID`, and allow only the methods `GET`, `POST`, `PATCH`, `PUT`, `DELETE`, and `OPTIONS`.
3. WHEN a request carries an `Origin` header listed in Allowed_Origins, THE Backend SHALL return `Access-Control-Allow-Origin` with that exact origin.
4. IF a request carries an `Origin` header not listed in Allowed_Origins, THEN THE Backend SHALL omit `Access-Control-Allow-Origin` from the response.
5. THE Backend SHALL expose `X-Request-ID` to browsers through `Access-Control-Expose-Headers`.
6. WHILE `ENVIRONMENT` equals `local`, THE Env_Example_File for the Backend SHALL list `http://localhost:5173` as the default origin.
7. THE Backend SHALL never emit the value `*` for `Access-Control-Allow-Origin`.

### Requirement 9: Centralized error responses

**User Story:** As a developer, I want every Backend error in one JSON shape, so that the Frontend handles errors in one place and responses leak nothing.

#### Acceptance Criteria

1. THE Error_Handler SHALL return the Error_Envelope for every non-2xx response, including 404 for unknown paths and 405 for wrong methods.
2. WHEN request validation fails, THE Error_Handler SHALL respond with status 422, code `validation_error`, and `details` entries that each contain the field location and a message, without echoing submitted input values.
3. WHEN a route raises an HTTP exception, THE Error_Handler SHALL map the status to a stable lowercase snake_case code, with `not_found` for 404 and `method_not_allowed` for 405.
4. IF an unhandled exception occurs, THEN THE Error_Handler SHALL respond with status 500, code `internal_error`, a generic message, and the Request_ID, and SHALL log the exception with the Request_ID.
5. THE Error_Handler SHALL NOT include stack traces, exception text, SQL text, file paths, or settings values in any response body.
6. THE Error_Handler SHALL include the Request_ID of the current request in every Error_Envelope.
7. THE Backend SHALL provide an application exception base class that carries a status, a code, and a message, so that later specs add domain errors without changing the Error_Handler.
8. FOR ALL status codes in the set 400, 401, 403, 404, 405, 409, 413, 415, 422, 429, 500, and 503 raised through the base exception class, THE Error_Handler SHALL return a body that validates against the Error_Envelope schema and whose `request_id` equals the `X-Request-ID` response header.

### Requirement 10: Structured logging

**User Story:** As a developer, I want structured, redacted logs with request IDs, so that I can trace requests without leaking sensitive data.

#### Acceptance Criteria

1. THE Logger SHALL write one JSON object per line to standard output.
2. WHILE `ENVIRONMENT` equals `local`, THE Logger SHALL permit a human-readable console format.
3. THE Logger SHALL include `timestamp` in UTC, `level`, `event`, and, during a request, `request_id`.
4. WHEN a request completes, THE Logger SHALL write one entry with the method, the route path template, the status, and the duration in milliseconds.
5. THE Logger SHALL redact the values of the keys `authorization`, `password`, `token`, `secret`, `apikey`, `api_key`, `cookie`, `set-cookie`, `database_url`, and `signed_url`, matched case-insensitively at any nesting depth, replacing each value with `[REDACTED]`.
6. THE Logger SHALL NOT log request bodies, query strings, or the `Authorization` header.
7. FOR ALL nested log events that contain a redacted key at any depth, the rendered output SHALL contain `[REDACTED]` and SHALL NOT contain the original value (redaction property).

### Requirement 11: Database layer and migration workspace

**User Story:** As a developer, I want the database access layer and migration workspace in place, so that Stage 1 adds the schema without further setup.

#### Acceptance Criteria

1. THE Backend SHALL use SQLAlchemy 2 async with the asyncpg driver, as approved in register item P-2.
2. THE Backend SHALL create the async engine and session factory from validated settings during application startup and dispose of the engine during shutdown.
3. THE Backend SHALL configure asyncpg without prepared statement caching so that the Supabase transaction pooler works, as stated in ADR-004.
4. THE Backend SHALL provide a session dependency that opens one transaction per request, commits on success, and rolls back on exception.
5. THE Backend SHALL contain no SQLAlchemy model for a Product_Feature table.
6. THE Supabase_Workspace SHALL contain `config.toml`, an empty `migrations/` directory, and a `seed.sql` file with no business data, as approved in register item P-1.
7. THE Repository SHALL NOT contain Alembic configuration.
8. THE Supabase_Workspace SHALL NOT contain a migration that creates a Product_Feature table, role, policy, or storage bucket.
9. THE Check_Script for `supabase/` SHALL verify that every file in `supabase/migrations/` matches the Supabase CLI naming pattern `<timestamp>_<name>.sql`, and SHALL pass when the directory holds no migration.
10. WHERE a local Supabase stack is available, THE documentation SHALL describe how to run `supabase start` and `supabase db reset`, and SHALL state that the agent does not run them.

### Requirement 12: Backend test tooling and linting

**User Story:** As a developer, I want backend tests, linting, formatting, and type checking set up, so that later specs inherit the quality gates.

#### Acceptance Criteria

1. THE Backend SHALL configure Pytest with pytest-asyncio and HTTPX `AsyncClient` using ASGI transport, so that tests call the application without a network port.
2. THE Backend SHALL configure Ruff for linting and formatting and mypy for type checking, in strict mode for the `app` package.
3. THE Backend tests SHALL cover: the Liveness_Endpoint response, the Readiness_Endpoint 200 response using a fake database session, the Readiness_Endpoint 503 response when the fake session raises, the Request_ID header behavior, CORS for allowed and disallowed origins, the Error_Envelope for 404, 405, 422, and 500, and log redaction.
4. THE Backend tests SHALL cover invalid configuration with one test per case: missing `DATABASE_URL`, invalid `ENVIRONMENT`, invalid `LOG_LEVEL`, wildcard `ALLOWED_ORIGINS` in production, non-asyncpg `DATABASE_URL`, and a test that asserts the failure message contains the variable name and does not contain the supplied `DATABASE_URL` value.
5. THE Backend tests SHALL include a test that starts the Backend process with valid settings through the ASGI lifespan and asserts that startup and shutdown complete without error.
6. THE Backend tests SHALL need no network access and no running database.
7. THE Backend SHALL provide a route-table test that fails when a route exists other than the two health endpoints and the framework documentation routes, so that Product_Feature routes cannot enter this spec unnoticed.

### Requirement 13: Environment example files and secret hygiene

**User Story:** As a developer, I want example environment files with placeholders, so that I can configure a machine without risking committed secrets.

#### Acceptance Criteria

1. THE Repository SHALL contain `frontend/.env.example` and `backend/.env.example`.
2. THE Env_Example_File SHALL list every environment variable that the matching application reads, each with a one-line comment and a placeholder value.
3. THE Env_Example_File SHALL contain no Secret, no real project URL, and no real key.
4. THE Backend `.env.example` SHALL list `ENVIRONMENT`, `DATABASE_URL`, `ALLOWED_ORIGINS`, and `LOG_LEVEL`.
5. THE Frontend `.env.example` SHALL list `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_ANON_KEY`.
6. THE Backend SHALL NOT read `SUPABASE_SERVICE_ROLE_KEY` in this spec, and THE documentation SHALL state that the service-role key is backend-only and added by a later spec.
7. THE Repository tests SHALL include a check that every variable the Backend settings model declares appears in `backend/.env.example`, and every variable in the file is declared in the model.
8. THE CI_Pipeline SHALL run a secret scan with gitleaks and fail on any finding.
9. IF a file named `.env` (other than `.env.example`) is staged for commit, THEN the repository tooling SHALL block the commit through a hook in `.kiro/hooks/` that rejects staged `.env` files.

### Requirement 14: Documentation and steering

**User Story:** As a new developer, I want accurate setup instructions and updated planning documents, so that I can run the project in minutes and trust the docs.

#### Acceptance Criteria

1. THE `README.md` SHALL replace the one-line placeholder and SHALL describe the project, the repository layout, prerequisites with the pinned versions, first-time setup for the Frontend, the Backend, and the Supabase_Workspace, the Check_Script commands, and the environment variable files.
2. THE `README.md` SHALL list the development server commands as commands for the user to run in a separate terminal, and SHALL NOT start a server through any script that the CI_Pipeline or an agent runs.
3. THE `README.md` SHALL use the terms "organization", "cashbook balance", and "development simulation" consistently with the terminology rule.
4. THE Repository SHALL contain a `CONTRIBUTING.md` that states the branch and commit conventions, the Quality_Gates, and the rule to ask before adding a dependency.
5. THE Repository SHALL keep the four existing `.kiro/steering/` files and update `tech.md` so that the pending items resolved by register items P-1, P-2, P-8 and by the confirmed OI-1 and OI-2 values are marked resolved.
6. THE `docs/` directory SHALL be updated so that `ARCHITECTURE.md` and `API_PLAN.md` use `/health/live` and `/health/ready`, `IMPLEMENTATION_HANDOFF.md` lists `02-project-foundation` in place of `02-foundation-ci`, and `TECH_STACK_AUDIT.md` records the new repository state.
7. THE Repository SHALL contain a `.kiro/hooks/` directory with at least the staged `.env` check from Requirement 13.9.

### Requirement 15: Development scripts, linting, and formatting

**User Story:** As a developer, I want the same commands locally and in CI, so that a local pass predicts a CI pass.

#### Acceptance Criteria

1. THE Frontend SHALL configure ESLint for TypeScript and React and Prettier for formatting, with Prettier rules that do not conflict with ESLint.
2. THE Frontend SHALL provide the scripts listed in Requirement 4.6 and a `check` script that runs `lint`, `typecheck`, `format:check`, `test`, and `build` in order, stopping at the first failure.
3. THE Backend SHALL provide documented commands for `ruff check`, `ruff format --check`, `mypy`, and `pytest`, and a Check_Script that runs them in order and stops at the first failure.
4. THE Repository SHALL provide a root-level Check_Script that runs the Frontend check, the Backend check, and the Supabase_Workspace migration naming check, and exits non-zero when any step fails.
5. THE Check_Script SHALL run on Windows PowerShell and on the Linux runner used by the CI_Pipeline, using commands that exist on both systems.
6. THE development scripts SHALL start no long-running server. The commands for the Frontend development server and the Backend development server SHALL appear only in the `README.md`.
7. THE Repository SHALL provide a Dependabot configuration for npm, pip, and GitHub Actions.

### Requirement 16: Continuous integration

**User Story:** As a maintainer, I want CI to run every quality gate on each pull request, so that broken code does not reach `main`.

#### Acceptance Criteria

1. WHEN a pull request is opened or updated, or a commit is pushed to `main`, THE CI_Pipeline SHALL run.
2. THE CI_Pipeline SHALL run these jobs: frontend (install with `npm ci`, lint, typecheck, format check, unit and component tests, build), frontend end-to-end (Playwright smoke test against the built preview), backend (install, Ruff check, Ruff format check, mypy, pytest), supabase (migration naming check), secrets (gitleaks), and dependency audit (`npm audit` and `pip-audit`).
3. THE CI_Pipeline SHALL call the same commands as the Check_Script for the frontend, backend, and supabase jobs, with no command that exists only in CI for those jobs.
4. THE CI_Pipeline SHALL use the version pins from Requirement 2.
5. THE CI_Pipeline SHALL set the workflow permission to `contents: read` and SHALL pin each third-party action to a full commit SHA or a major version tag documented in `CONTRIBUTING.md`.
6. THE CI_Pipeline SHALL provide only placeholder, non-secret values for `ENVIRONMENT`, `DATABASE_URL`, `ALLOWED_ORIGINS`, and the `VITE_` variables, and SHALL NOT read repository secrets in pull requests from forks.
7. IF the dependency audit reports a vulnerability of high or critical severity, THEN THE CI_Pipeline SHALL fail the audit job.
8. THE CI_Pipeline SHALL upload the Playwright report as an artifact when the end-to-end job fails.
9. THE CI_Pipeline SHALL run no migration against a hosted Supabase project and SHALL deploy nothing.

### Requirement 17: Foundation acceptance evidence

**User Story:** As a reviewer, I want one place that shows the foundation works, so that I can approve this stage with evidence.

#### Acceptance Criteria

1. WHEN the root Check_Script runs on a clean checkout after documented setup, THE Check_Script SHALL exit with code 0.
2. THE Frontend build test SHALL be the `npm run build` step in the frontend check, and THE CI_Pipeline SHALL fail when this step fails.
3. THE Backend start test SHALL be the ASGI lifespan test from Requirement 12.5.
4. THE health endpoint tests SHALL be the tests listed in Requirement 12.3.
5. THE invalid configuration tests SHALL be the tests listed in Requirement 12.4.
6. THE CI_Pipeline definition SHALL be validated by a workflow linter step (actionlint) in the CI_Pipeline, so that the CI commands are checked for syntax and for references to existing scripts.
7. WHEN all checks pass, THE implementer SHALL record the commands run and their results in a `docs/FOUNDATION_REPORT.md` file and then stop for review.
8. THE foundation SHALL leave all Quality_Gates that apply to Stage 0 passing: frontend lint, TypeScript check, tests; backend lint, tests; migration validation; secret scanning; dependency vulnerability review.
