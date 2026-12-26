# Implementation Plan: 03-authentication-profiles

## Overview

This plan adds Supabase Auth flows to the React Frontend, access-token verification to the FastAPI Backend, a `profiles` table with RLS, and the routes `GET /api/v1/me`, `PATCH /api/v1/me`, and `POST /api/v1/me/deactivation-request`. The design uses Python 3.12 and TypeScript, so no language question is needed.

Working assumptions (not yet confirmed by the user): open items OI-1 to OI-8 and deviations D-1 to D-5 follow the working assumptions in `design.md`. Task 1.1 asks the user to confirm dependency installs before anything is installed.

Order: dependency confirmation, backend settings and error plumbing, migration, token verification, profile and rate-limit services, routes, frontend, documentation.

## Tasks

- [x] 1. Confirm dependencies before installing (OI-1)
  - [x] 1.1 Ask the user to confirm the dependency installs
    - Use the user_input tool to list each proposed dependency with a one-line purpose: `pyjwt[crypto]` (JWT verification), `httpx` moved from dev-only to runtime (JWKS fetch), `@supabase/supabase-js` (Auth_Client), shadcn/ui components `input`, `label`, `alert`, `alert-dialog`, `form` (screens), and optionally `vitest-axe` and `fast-check` (tests) if not already installed.
    - Check `backend/pyproject.toml`, `uv.lock`, and `frontend/package.json` first so already-installed packages are not proposed again.
    - WAIT for the answer. Install nothing before the user approves. Install only the approved packages with `uv add` and `npm install`, and record any rejected package so dependent tasks use the fallback stated in the design.
    - Add each approved package to `docs/DEPENDENCIES.md` with its purpose.
    - _Requirements: 15.1_

- [x] 2. Backend settings, errors, CORS, and logging
  - [x] 2.1 Extend Settings and the backend env example
    - In `backend/app/core/settings.py` add `SUPABASE_URL`, `JWT_ALGORITHMS`, optional `SUPABASE_JWT_SECRET` (`SecretStr`), `RATE_LIMIT_WRITE_PER_MINUTE=10`, `RATE_LIMIT_READ_PER_MINUTE=120`. Extend `_SETTING_NAMES` and `_REASONS`.
    - Require `SUPABASE_JWT_SECRET` only when `JWT_ALGORITHMS` is `HS256`. Accept only an all-asymmetric list (`ES256`, `RS256`) or exactly `HS256`. Startup failure names the variable only.
    - Update `backend/.env.example` with placeholders. Do not list `SUPABASE_SERVICE_ROLE_KEY`.
    - Update existing settings tests for the new required variables.
    - _Requirements: 3.2, 3.10, 3.11, 10.8, 15.2, 15.7_

  - [x] 2.2 Update error envelope, CORS, and log redaction
    - In `backend/app/core/errors.py` set `STATUS_CODE_MAP[401] = "unauthenticated"` (OI-4), give `AppError` an optional `headers` mapping, and pass it through `_app_error_handler` and `_respond`. Add 413 `payload_too_large` and 503 `service_unavailable` codes if missing.
    - In `backend/app/core/cors.py` add `Retry-After` to `EXPOSED_HEADERS`. Keep `allow_credentials` false and allow the `Authorization` header.
    - In `backend/app/core/logging.py` add `access_token`, `refresh_token`, and `jwt` to `REDACTED_KEYS`.
    - Update existing tests that assert `unauthorized` to `unauthenticated`.
    - _Requirements: 3.4, 4.6, 4.7, 10.2, 16.1, 16.4_

  - [x] 2.3 Write tests for settings, CORS, and redaction
    - **Property 13: Log redaction removes sensitive values at any depth**
    - **Validates: Requirements 16.1**
    - Example tests: missing `SUPABASE_URL`, missing `JWT_ALGORITHMS`, mixed algorithm list, HS256 without secret, CORS preflight allows `Authorization` with no credentials and exposes `Retry-After`.
    - _Requirements: 3.10, 4.6, 16.1_

- [x] 3. Database migration and Supabase configuration
  - [x] 3.1 Create the profiles and rate-limit migration
    - Add one file in `supabase/migrations/` (timestamped) as written in the design: `app` schema, `app_authenticated` role, `app.current_user_id()`, `app.current_email_confirmed()` (SECURITY DEFINER, fixed search_path, revoked from PUBLIC), `profiles` with constraints and `deactivation_requested_at` (OI-3), `rate_limit_counters`.
    - Enable and force RLS on both tables, revoke from `anon`, `authenticated`, and PUBLIC, apply column-level grants that exclude `status` and `is_platform_admin` from UPDATE, and add the select, insert, update, and counter policies.
    - Do not create the `app_backend` login role. Add a rollback note in a comment.
    - _Requirements: 5.1, 5.2, 5.3, 5.7, 8.2, 8.3, 8.4, 10.1, 10.7_

  - [x] 3.2 Update `supabase/config.toml`
    - Set `[auth.email] enable_confirmations = true` (OI-6), set the `[auth.rate_limit]` values from the design, and add `site_url` and `additional_redirect_urls` for `/verify-email` and `/reset-password`.
    - _Requirements: 11.1, 11.4, 11.9_

  - [x] 3.3 Write database tests for RLS and constraints
    - Run SQL as `app_authenticated` with user A's claims: no row of user B on SELECT, zero rows updated for B, cannot update `status` or `is_platform_admin`, cannot insert with another `id`, `disabled` status, or the admin flag.
    - Check RLS is enabled and forced on both tables, `anon` and `authenticated` hold no privileges, and the constraint rejects 0 and 81 character names.
    - _Requirements: 5.1, 5.2, 5.3, 8.2, 8.3, 8.4, 8.5, 17.9_

- [x] 4. Token verification
  - [x] 4.1 Implement auth models and JwksCache
    - Create `backend/app/auth/__init__.py`, `auth/models.py` (`TokenClaims`, `Identity`, `AuthContext`), and the `JwksCache` in `auth/verifier.py` with injected fetch and clock, 60 second refetch throttle, a lock for concurrent lookups, and retention of old keys after a failed fetch.
    - Fetch with `httpx.AsyncClient`, 5 second timeout, fixed URL from `SUPABASE_URL`.
    - _Requirements: 3.7, 3.8_

  - [x] 4.2 Implement TokenVerifier
    - Add `TokenVerifier` and `TokenRejected` (fixed category set) to `auth/verifier.py`. Check the `alg` header against `JWT_ALGORITHMS`, pick the key by `kid` (asymmetric) or the secret (HS256), and decode with issuer, audience, 30 second leeway, and required `exp`, `iat`, `sub`, `iss`, `aud`. `nbf` is validated when present and not required (D-1).
    - Check `role == "authenticated"`, UUID `sub`, non-empty `email`, and `is_anonymous` not true. Discard `user_metadata`, `app_metadata`, and custom claims. Do not read the service-role key.
    - _Requirements: 3.1, 3.2, 3.3, 3.5, 3.9, 3.11_

  - [x] 4.3 Write property test for JWKS refresh throttling
    - **Property 4: JWKS refresh is throttled**
    - **Validates: Requirements 3.7, 3.8**

  - [x] 4.4 Write property test for token acceptance
    - **Property 1: Token acceptance matches the verification rules**
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.9**
    - Include `alg: none`, disallowed algorithm, service-role token, wrong issuer and audience, expired, future `nbf`, and non-UUID `sub` cases.

- [x] 5. Profiles, rate limiting, dependencies, and routes
  - [x] 5.1 Implement the RLS session
    - Create `backend/app/db/rls.py` with `get_rls_session(claims)`: open a transaction, run `SET LOCAL ROLE app_authenticated`, and `SELECT set_config('request.jwt.claims', :claims, true)` with bound parameters. Follow the existing `db/session.py` and `db/engine.py` patterns.
    - _Requirements: 8.1_

  - [x] 5.2 Implement profile schemas
    - Create `backend/app/profiles/__init__.py` and `profiles/schemas.py`: `ProfileModel`, `ProfileUpdate` (strict string, strip, 1 to 80 code points, reject Unicode `Cc`), `EmptyBody`, all with `extra="forbid"`, plus an explicit row-to-model mapper that never exposes `is_platform_admin`, `status`, or the timestamp.
    - _Requirements: 6.1, 6.2, 7.2, 7.3, 7.4, 9.3_

  - [x] 5.3 Implement ProfileRepository and ProfileService
    - Create `profiles/repository.py` and `profiles/service.py` with the SQL from the design (ensure with `ON CONFLICT DO NOTHING`, update, idempotent deactivation using `COALESCE`), `app.current_user_id()` for ownership, and `default_display_name`. Write no audit row (OI-7). Never log display name or email.
    - _Requirements: 5.4, 5.5, 5.6, 5.7, 7.1, 7.5, 8.6, 8.7, 9.1, 9.2, 9.4_

  - [x] 5.4 Implement the Rate_Limiter
    - Create `backend/app/ratelimit/__init__.py` and `ratelimit/limiter.py`: pure `evaluate_window`, `CounterStore` protocol, `PostgresCounterStore` using the upsert in its own committed transaction (D-5), the old-row delete, and `Retry-After` computed from the database clock. Counter key is user ID and route name only.
    - _Requirements: 10.1, 10.2, 10.3, 10.5, 10.6, 10.7, 10.8_

  - [x] 5.5 Implement the authentication dependencies
    - Create `backend/app/auth/dependencies.py`: `get_identity` (single-space Bearer only, uniform 401 with `WWW-Authenticate: Bearer`, log category and request ID only), `rate_limit(name)` (429 with `Retry-After`, 503 on store failure for all limited routes), `authenticated` (ensure profile, 403 `account_disabled`, `email_verified` from `app.current_email_confirmed()` per D-2), and `parsed_body(Model)` (4 KiB cap, runs after `authenticated` per D-3, validation errors become the 422 envelope).
    - _Requirements: 3.4, 3.5, 3.6, 3.8, 4.2, 4.3, 5.8, 10.4, 10.6, 11.3, 16.2, 16.3_

  - [x] 5.6 Add the `/me` routes and wire the app
    - Create `backend/app/api/me.py` with the three routes and their dependency order from the design (`rate_limit` before `authenticated` before `parsed_body`). No user ID in path or query, no cookies. Document body schemas with `openapi_extra`.
    - In `backend/app/factory.py` build the `TokenVerifier`, attach it to `app.state`, accept an injected verifier for tests, and include the router. Keep health routes public.
    - _Requirements: 1.7, 4.1, 4.4, 4.7, 6.3, 7.7, 9.7_

  - [x] 5.7 Write property tests for display name rules
    - **Property 5: Display_Name validation is one rule shared by both layers** (backend half, with a shared case fixture file)
    - **Validates: Requirements 7.3, 7.4, 7.8**
    - **Property 12: Default display name is always valid**
    - **Validates: Requirements 5.4**

  - [x] 5.8 Write property tests for schemas and response model
    - **Property 7: Forbidden fields are rejected**
    - **Validates: Requirements 7.2, 7.6, 9.3**
    - **Property 8: Profile response exposes only the allowed fields**
    - **Validates: Requirements 6.1, 6.2**

  - [x] 5.9 Write property test for rate limiting
    - **Property 10: Fixed-window rate limiting**
    - **Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5**
    - Use `evaluate_window` and an in-memory `CounterStore`.

  - [x] 5.10 Write HTTP property tests for failures, logs, and identity
    - **Property 2: Every authentication failure produces one identical 401**
    - **Validates: Requirements 3.4, 3.5, 3.8, 16.4, 17.2, 17.3**
    - **Property 3: Logs never contain credentials or personal profile data**
    - **Validates: Requirements 3.6, 8.7, 16.2, 16.3**
    - **Property 11: Acting identity comes only from the token**
    - **Validates: Requirements 4.3, 5.6, 6.3, 7.5**

  - [x] 5.11 Write integration tests against PostgreSQL
    - **Property 6: Display_Name round trip**
    - **Validates: Requirements 7.11**
    - **Property 9: Deactivation requests are idempotent**
    - **Validates: Requirements 9.1, 9.2, 9.4**
    - Example tests: valid token returns A's profile, one test per rejection case in 17.2, every non-public route returns 401 and depends on `authenticated`, malformed body with bad token returns 401 not 422, no `password` field in OpenAPI, no source reads `SUPABASE_SERVICE_ROLE_KEY`, cross-user read and edit, concurrent first calls create one profile, disabled profile gets 403 `account_disabled`, 429 with `Retry-After`, 503 on store failure.
    - _Requirements: 1.7, 3.11, 4.5, 5.5, 5.8, 10.2, 10.6, 17.1, 17.2, 17.4, 17.5, 17.6, 17.7, 17.8_

- [x] 6. Checkpoint - Backend complete
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. Frontend
  - [x] 7.1 Add frontend configuration and UI primitives
    - Extend `frontend/src/env.ts` to read only `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, and `VITE_API_BASE_URL`. Update `frontend/.env.example` with placeholders.
    - Add the approved shadcn/ui components from task 1.1 under the existing component directory.
    - _Requirements: 13.8, 14.1, 15.3_

  - [x] 7.2 Implement schemas, return-path, and error mapping
    - Create `frontend/src/lib/auth/schemas.ts` (`signUpSchema`, `signInSchema`, `forgotPasswordSchema`, `resetPasswordSchema`, `displayNameSchema`, including the 72 byte rule from D-4), `return-path.ts` (`safeReturnPath`), and `errors.ts` (`mapAuthError` with a closed message-key set that never echoes input text).
    - _Requirements: 1.2, 2.2, 7.8, 11.2, 12.4, 12.7, 13.2_

  - [x] 7.3 Implement Auth_Client and Session_Store
    - Create `lib/auth/auth-client.ts` (supabase-js with anon key, PKCE, persisted session, auto refresh; typed wrappers for sign-up, sign-in, sign-out, resend, reset request, update password, refresh, get session) and `lib/auth/session-store.tsx` (status, session, `emailVerified`, `onAuthStateChange`, clear TanStack Query cache on sign-out, remove `code` params with `history.replaceState`). Never log tokens, passwords, emails, or sessions.
    - _Requirements: 1.1, 2.1, 2.5, 2.6, 2.7, 2.10, 11.6, 12.1, 12.5, 12.8, 16.5_

  - [x] 7.4 Extend the API client and add profile hooks
    - Extend `lib/api/client.ts` with `apiFetch`: attach the bearer token only for the API base origin and `/api/v1` prefix, one shared refresh and one retry on 401 then sign-out, sign-out on 403 `account_disabled`, `RateLimitedError` with `Retry-After` on 429, and `ApiError` parsing of the Error_Envelope.
    - Create `lib/api/me.ts` with `useMe`, `useUpdateDisplayName`, and `useRequestDeactivation`.
    - _Requirements: 2.8, 2.9, 6.4, 7.10, 13.4, 13.5, 13.6_

  - [x] 7.5 Implement shared components and route guards
    - Create `components/password-field.tsx` (reveal toggle), `app-header.tsx` (display name and sign-out), `email-verification-notice.tsx` (persistent notice, resend, spam-folder note), and `route-guard.tsx` (`RequireAuth` with loading, unauthenticated, error, and permission-denied states; `PublicOnly`).
    - _Requirements: 2.5, 11.5, 13.1, 13.3, 13.7, 14.6, 14.7_

  - [x] 7.6 Implement the authentication screens
    - Create `routes/sign-in.tsx`, `sign-up.tsx`, `forgot-password.tsx`, `reset-password.tsx`, and `verify-email.tsx` with React Hook Form and Zod: field messages, pending state, fixed confirmation texts, generic errors, labels, `aria-describedby`, `aria-invalid`, focus on first invalid field, correct `autocomplete`, single-column layout that fits 320 px.
    - _Requirements: 1.3, 1.4, 1.5, 1.6, 2.2, 2.3, 2.4, 11.7, 11.8, 12.2, 12.3, 12.6, 14.1, 14.2, 14.3, 14.4, 14.5, 14.8_

  - [x] 7.7 Implement the profile screen
    - Create `routes/profile.tsx`: loading, error with retry, and data states; display name edit form with pending state and 422 field messages; deactivation dialog with the required text; pending-request state that hides the action; display name rendered as plain text.
    - _Requirements: 6.4, 6.5, 7.8, 7.9, 7.10, 9.5, 9.6, 14.1_

  - [x] 7.8 Wire routes into the router
    - Update `frontend/src/router.tsx`: `/sign-in`, `/sign-up`, `/forgot-password` under `PublicOnly`, `/reset-password` and `/verify-email` open, `/profile` under `RequireAuth` (default signed-in route), and the session provider at the app root.
    - _Requirements: 13.1, 13.3_

  - [x] 7.9 Write property tests for frontend validation
    - **Property 5: Display_Name validation is one rule shared by both layers** (frontend half, using the shared case fixture)
    - **Validates: Requirements 7.8**
    - **Property 16: Frontend credential schemas match the stated rules**
    - **Validates: Requirements 1.2, 12.4, 12.7**

  - [x] 7.10 Write property tests for return path, API client, and error mapping
    - **Property 14: Return path is always local**
    - **Validates: Requirements 13.2**
    - **Property 15: The bearer token goes only to the API base**
    - **Validates: Requirements 13.4**
    - **Property 17: Authentication error mapping is closed and non-revealing**
    - **Validates: Requirements 1.5, 2.2, 11.2**

  - [x] 7.11 Write component and integration tests
    - Vitest and React Testing Library with a mocked `auth-client`: form validation messages, pending states, generic error text, route guard redirects and return path, token attachment, one refresh-and-retry on 401, sign-out clears cache, 429 handling with fake timers, verification notice and resend, invalid reset link, deactivation dialog, accessibility attributes, and a console spy asserting no token, password, email, or session is logged.
    - _Requirements: 1.3, 1.6, 2.2, 2.4, 2.7, 2.9, 11.5, 11.6, 12.6, 13.1, 13.4, 13.6, 14.3, 14.4, 16.5, 17.10_

- [x] 8. Checkpoint - Frontend complete
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. End-to-end test
  - [x] 9.1 Write the Playwright critical flow
    - Mock the Supabase Auth boundary with no real credentials: sign up, see the verification notice, sign in, edit the display name, sign out. Add a 320 px viewport check that the auth screens have no horizontal scroll.
    - _Requirements: 14.2, 17.11_

- [x] 10. Documentation
  - [x] 10.1 Finalize `docs/DEPENDENCIES.md`
    - Confirm every package installed under task 1.1 is listed with a one-line purpose, including `pyjwt[crypto]`, `httpx` (runtime), and `@supabase/supabase-js`.
    - _Requirements: 15.1_

  - [x] 10.2 Write the authentication and profile docs
    - Add pages under `docs/` for the sign-up, sign-in, reset, and verification flows, the three profile endpoints, the rate limits (backend and Supabase Auth, including hosted values), the local mail inbox labeled "development simulation", and the secret-free `app_backend` provisioning snippet.
    - _Requirements: 11.1, 11.9, 15.4_

  - [x] 10.3 Update `docs/API_PLAN.md`
    - List `POST /me/deactivation-request` and record the final 401 code `unauthenticated`.
    - _Requirements: 15.6_

  - [x] 10.4 Update `docs/IMPLEMENTATION_HANDOFF.md`
    - Mark the covered parts of items B1, C1, and E3 as done. Record the split from `03-identity-tenancy` (OI-2), the no-audit-row decision against `API_PLAN.md` (OI-7), and the deviations D-1 to D-5 with their working assumptions.
    - _Requirements: 8.6, 15.5_

- [x] 11. Final checkpoint - Quality gates
  - Run the `02-project-foundation` gates: frontend lint, TypeScript check, tests; backend ruff, mypy, tests; migration validation; secret scanning; dependency review. Confirm no real key, token, or password is committed.
  - Ensure all tests pass, ask the user if questions arise.
  - _Requirements: 15.7, 17.12_

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP.
- Task 1.1 must finish before any dependency is installed. If the user rejects a package, adjust the dependent tasks as the design states.
- OI-1 to OI-8 and D-1 to D-5 are working assumptions pending user confirmation. Task 10.4 records them.
- Property tests validate universal correctness properties. Unit and integration tests cover examples and edge cases.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["2.1", "2.2", "3.1", "3.2", "7.1"] },
    { "id": 2, "tasks": ["2.3", "3.3", "4.1", "5.1", "5.2", "7.2"] },
    { "id": 3, "tasks": ["4.2", "4.3", "5.3", "5.4", "5.7", "5.8", "7.3", "7.9"] },
    { "id": 4, "tasks": ["4.4", "5.5", "5.9", "7.4", "7.5", "7.10"] },
    { "id": 5, "tasks": ["5.6", "7.6", "7.7", "10.1"] },
    { "id": 6, "tasks": ["5.10", "5.11", "7.8", "10.2", "10.3", "10.4"] },
    { "id": 7, "tasks": ["7.11", "9.1"] }
  ]
}
```
