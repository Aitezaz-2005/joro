# Requirements Document

## Introduction

This spec adds email-and-password authentication through Supabase Auth and global user profiles to Joro. The browser talks to Supabase Auth directly for sign-up, sign-in, sign-out, email verification, and password reset, using the anon key only. The FastAPI Backend verifies every Supabase access token, creates and serves the caller's profile, and never receives or stores a password. The Frontend adds sign-up, sign-in, password reset, email verification guidance, profile view and edit, and an account deactivation request, behind protected routes.

Source decisions: `docs/ARCHITECTURE.md` sections 3 and 4 (identity, JWT verification), `docs/SECURITY_BASELINE.md`, `docs/DATABASE_SCHEMA.md` section 4.1 (`profiles`), `docs/API_PLAN.md` section 2.1 (`GET /me`, `PATCH /me`), ADR-002, ADR-004, ADR-012, decisions P-2, P-3, P-4, P-7, D-01, and the workspace rules (terminology, tech, security, product).

Repository state at spec time: specs `00` to `02` exist. The Backend has the app factory, settings (`ENVIRONMENT`, `DATABASE_URL`, `ALLOWED_ORIGINS`, `LOG_LEVEL`), the Error_Envelope, request IDs, health routes, and `get_session`. The Frontend has a router with `home` and `not-found` routes, an API client directory, `env.ts`, and TanStack Query. `supabase/migrations/` holds only `.gitkeep`. `supabase/config.toml` has `enable_confirmations = false`. Neither `pyjwt` nor `@supabase/supabase-js` is installed.

### Scope boundaries

- In scope: Supabase Auth flows in the browser, JWT verification dependency, the `profiles` table and its RLS, `GET /api/v1/me`, `PATCH /api/v1/me`, `POST /api/v1/me/deactivation-request`, rate limiting of the `/me` routes, protected React routes, auth and profile screens, tests, and documentation.
- Out of scope: organizations, memberships, roles, permissions, tenant resolution, `GET /me/organizations`, `GET /me/registrations`, the audit log table, Platform Administrator routes (including `PATCH /platform/profiles/{id}/status`), social login, multi-factor authentication, phone numbers, avatars, and any other Product_Feature.
- The `profiles` table is delivered here as the first slice of Stage 1. The remaining Stage 1 tables stay with the later identity and tenancy spec.

### Open items (recorded, not decided silently)

| ID | Item | Status | Handling in this spec |
|---|---|---|---|
| OI-1 | Dependencies. `pyjwt[crypto]` is listed in ADR-013. `@supabase/supabase-js` is named in `ARCHITECTURE.md` section 3. Neither is installed. | Needs user confirmation. | Requirement 15.1 requires each added dependency to be documented with its purpose. Design phase asks before installing. |
| OI-2 | Spec name. `IMPLEMENTATION_HANDOFF.md` places JWT verification, profile lookup, and the platform flag under `03-identity-tenancy`. This spec is `03-authentication-profiles` and covers authentication and profiles only. | Needs user confirmation. | The task list updates the handoff table and items B1, C1, E3. Tenant resolution, roles, and audit stay with the later identity and tenancy spec. |
| OI-3 | Account deactivation. `DATABASE_SCHEMA.md` 4.1 allows `status` only as `active` or `disabled`, writable by a Platform Administrator only, and leaves the privacy procedure PENDING. A self-service request has no column. | Recommendation: add `profiles.deactivation_requested_at timestamptz NULL`. Needs user confirmation because the approved column list changes. | Requirement 9. The request records a timestamp only. The account stays `active` until a Platform Administrator acts in a later spec. |
| OI-4 | Error code for missing or invalid tokens. `ARCHITECTURE.md` and `API_PLAN.md` say `unauthenticated`. The Backend `STATUS_CODE_MAP` maps 401 to `unauthorized`. | Recommendation: use `unauthenticated` and update the map and its tests. Needs user confirmation. | Requirement 3. |
| OI-5 | Rate limiting. P-4 approves a database counter for check-in scans and signed URL issuance only. Sign-up, sign-in, and password reset do not pass through FastAPI, so Supabase Auth limits them. | Recommendation: extend the P-4 database counter to `/me` routes, and configure Supabase Auth rate limits in `config.toml`. Needs user confirmation. | Requirements 10 and 11. |
| OI-6 | Email confirmation setting. `config.toml` has `enable_confirmations = false`. P-7 requires confirmed email for later actions. | Recommendation: set `enable_confirmations = true` and document the hosted project setting. | Requirement 11.4. |
| OI-7 | Audit of `profile.updated`. `API_PLAN.md` lists it. `DATABASE_SCHEMA.md` 4.1 says display name changes are not audited. The `audit_logs` table does not exist yet. | Recommendation: write no audit row in this spec, and follow `DATABASE_SCHEMA.md`. | Requirement 8.6. |
| OI-8 | Profile creation trigger. Option A: backend upsert on first authenticated call (ARCHITECTURE s4). Option B: a database trigger on `auth.users`. | Option A is the documented design and is used. | Requirement 5. |

## Glossary

- **Backend**: The FastAPI application in `backend/`.
- **Frontend**: The React application in `frontend/`.
- **Supabase_Auth**: The Supabase service that stores credentials, sends email, and issues access tokens.
- **Auth_Client**: The Frontend module wrapping `@supabase/supabase-js`, configured with the anon key only.
- **Access_Token**: The JWT issued by Supabase_Auth and sent as `Authorization: Bearer <token>`.
- **Token_Verifier**: The Backend component that validates an Access_Token (signature, algorithm, issuer, audience, `exp`, `nbf`, `sub`, `role`).
- **Authenticate_Dependency**: The FastAPI dependency `authenticated()` that runs the Token_Verifier and loads the Profile. It returns an Identity.
- **Identity**: The value holding `user_id`, `email`, and `email_verified` taken from a verified Access_Token.
- **Profile**: The row in `profiles` for one Supabase_Auth user. `profiles.id` equals `auth.users.id`.
- **Profile_Service**: The Backend component that creates, reads, and updates a Profile.
- **Profile_Update_Schema**: The Pydantic input model for `PATCH /api/v1/me`, with `extra="forbid"`.
- **Display_Name**: The Profile text field, 1 to 80 characters after trimming.
- **Deactivation_Request**: A timestamp on the Profile recording that the user asked for account deactivation.
- **Rate_Limiter**: The Backend component that counts requests per key and route and returns 429 `rate_limited` above a limit (decision P-4 mechanism).
- **Auth_Screens**: The Frontend sign-up, sign-in, forgot-password, reset-password, and verify-email screens.
- **Route_Guard**: The Frontend component that redirects an unauthenticated user to sign-in. It hides navigation only and is not authorization.
- **Session_Store**: The Frontend state holding the current Supabase session, loading status, and verification state.
- **Error_Envelope**: The Backend JSON error body defined in `ARCHITECTURE.md` section 15.
- **Redaction_Filter**: The Backend logging processor that removes secrets and tokens from log events.
- **Generic_Auth_Error**: The single user-facing message for failed sign-in or password reset requests that does not reveal whether an account exists.
- **Service_Role_Key**: The Supabase key that bypasses RLS. It exists only in Backend environment variables.
- **Development_Simulation**: The required label for any simulated provider. A simulated email delivery path, if used locally, carries this label.

## Requirements

### Requirement 1: Sign-up with email and password

**User Story:** As a visitor, I want to create an account with my email and a password, so that I can use Joro.

#### Acceptance Criteria

1. WHEN a visitor submits the sign-up form with a valid email and a valid password, THE Auth_Client SHALL call Supabase_Auth sign-up with those values and the configured email redirect URL.
2. THE Frontend SHALL validate on the sign-up form that the email is a syntactically valid address of at most 254 characters, and that the password has at least 12 characters and at most 72 characters.
3. WHEN the sign-up form has an invalid field, THE Frontend SHALL display a message next to that field and SHALL NOT call Supabase_Auth.
4. WHEN Supabase_Auth accepts a sign-up, THE Frontend SHALL display the same "check your email" confirmation whether or not the email address was already registered.
5. IF Supabase_Auth rejects a sign-up for a reason other than a weak password or an invalid email, THEN THE Frontend SHALL display a Generic_Auth_Error for sign-up.
6. WHILE a sign-up request is pending, THE Frontend SHALL disable the submit button and show a loading indicator.
7. THE Backend SHALL NOT expose a route that accepts a password.

### Requirement 2: Sign-in, sign-out, and session restoration

**User Story:** As a registered user, I want to sign in, stay signed in across page reloads, and sign out, so that I can use Joro without repeated sign-ins and end my session when I choose.

#### Acceptance Criteria

1. WHEN a user submits the sign-in form with a valid email and a non-empty password, THE Auth_Client SHALL call Supabase_Auth sign-in with password.
2. IF Supabase_Auth rejects a sign-in for any reason other than a network failure, THEN THE Frontend SHALL display the same Generic_Auth_Error text for an unknown email, a wrong password, and an unconfirmed email.
3. IF a sign-in request fails because of a network error or a Supabase_Auth service error, THEN THE Frontend SHALL display a message that the service is unavailable and invite a retry.
4. WHILE a sign-in request is pending, THE Frontend SHALL disable the submit button and show a loading indicator.
5. WHEN the Frontend loads, THE Session_Store SHALL restore the stored Supabase session, and WHILE restoration is pending THE Route_Guard SHALL render a loading state and SHALL NOT redirect.
6. WHEN the stored session is expired and cannot be refreshed, THE Session_Store SHALL clear the session and THE Route_Guard SHALL redirect the user to sign-in.
7. WHEN a user selects sign-out, THE Auth_Client SHALL call Supabase_Auth sign-out, THE Session_Store SHALL clear the session, and THE Frontend SHALL clear the TanStack Query cache and redirect to sign-in.
8. WHEN Supabase_Auth refreshes the access token, THE API_Client SHALL use the refreshed Access_Token on the next request.
9. WHEN the Backend returns 401 for a request, THE API_Client SHALL refresh the session once and retry the request once, and IF the retry also returns 401, THEN THE Frontend SHALL sign the user out and redirect to sign-in.
10. THE Frontend SHALL store only the Supabase session in browser storage and SHALL NOT store the password.

### Requirement 3: Access token verification

**User Story:** As a platform operator, I want the Backend to verify every access token, so that only users authenticated by Supabase_Auth reach protected operations.

#### Acceptance Criteria

1. WHEN a request to a protected route carries a valid Access_Token, THE Authenticate_Dependency SHALL return an Identity with `user_id` from `sub`, `email`, and `email_verified`.
2. THE Token_Verifier SHALL accept only the algorithm configured in `JWT_ALGORITHMS`, and SHALL select the key from the configured key source and not from the token `alg` header.
3. THE Token_Verifier SHALL require `iss` equal to `{SUPABASE_URL}/auth/v1`, `aud` equal to `authenticated`, `role` equal to `authenticated`, `exp` and `nbf` present, and `sub` parsing as a UUID, with a clock leeway of 30 seconds.
4. IF the Authorization header is missing, malformed, or not a Bearer scheme, THEN THE Authenticate_Dependency SHALL respond with 401 and error code from open item OI-4.
5. IF the Access_Token is expired, has an invalid signature, uses a disallowed algorithm including `none`, has a wrong issuer or audience, has a non-`authenticated` role, or has a `sub` that is not a UUID, THEN THE Authenticate_Dependency SHALL respond with 401, the same error code, and the same message as for a missing header.
6. WHEN the Authenticate_Dependency rejects a token, THE Backend SHALL write one log entry holding a fixed failure category and the request ID, and SHALL NOT include the token or any part of the token.
7. WHERE the signing mode is asymmetric, THE Token_Verifier SHALL fetch the JWKS from `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`, cache the keys in memory, and refresh the cache at most once per 60 seconds when a `kid` is unknown.
8. IF the JWKS endpoint is unreachable and no cached key matches the `kid`, THEN THE Authenticate_Dependency SHALL respond with 401 and SHALL NOT treat the token as valid.
9. THE Authenticate_Dependency SHALL ignore `user_metadata`, `app_metadata`, and every custom claim for identity and authorization.
10. THE Backend SHALL read `SUPABASE_URL`, `JWT_ALGORITHMS`, and, for a legacy shared secret, `SUPABASE_JWT_SECRET` through Settings_Loader, and SHALL fail at startup with a message naming the variable when a required value is missing.
11. THE Backend SHALL NOT read `SUPABASE_SERVICE_ROLE_KEY` in any code path of this spec.

### Requirement 4: Protected FastAPI endpoints

**User Story:** As a platform operator, I want every non-public endpoint to require authentication, so that no protected data is reachable anonymously.

#### Acceptance Criteria

1. THE Backend SHALL mount `GET /api/v1/me`, `PATCH /api/v1/me`, and `POST /api/v1/me/deactivation-request` with the Authenticate_Dependency as their only access dependency.
2. WHEN a request reaches a protected route without a valid Access_Token, THE Backend SHALL respond with 401 before any database write and before parsing the request body for business logic.
3. THE Backend SHALL derive the acting user ID only from the verified Access_Token and SHALL NOT read a user ID from the request body, query string, path, or headers for these routes.
4. THE Backend SHALL leave `/health/live` and `/health/ready` public.
5. WHEN the application builds its route table, THE Backend SHALL pass a test that every route outside the public set depends on the Authenticate_Dependency.
6. THE Backend SHALL send CORS responses that allow the `Authorization` header and no credentials, using the existing exact-origin list.
7. THE Backend SHALL accept authentication only through the `Authorization: Bearer` header and SHALL set no authentication cookie.

### Requirement 5: Profile creation

**User Story:** As a new user, I want a profile created for my account, so that I have a place to hold my display name.

#### Acceptance Criteria

1. THE Supabase_Workspace SHALL contain one SQL migration that creates `profiles` with `id uuid` primary key referencing `auth.users(id)`, `display_name text`, `status text` with a check of `active` or `disabled`, `is_platform_admin boolean NOT NULL DEFAULT false`, `deactivation_requested_at timestamptz NULL` (subject to OI-3), `created_at timestamptz`, and `updated_at timestamptz`.
2. THE migration SHALL add a check constraint that `display_name`, when present, has a length from 1 to 80.
3. THE migration SHALL enable and force Row Level Security on `profiles`, grant `anon` and `authenticated` no privileges, and grant the application role column-level privileges that exclude `is_platform_admin` and `status` from `UPDATE`.
4. WHEN the Authenticate_Dependency verifies a token and no Profile exists for `sub`, THE Profile_Service SHALL create the Profile with `status` `active`, `is_platform_admin` false, and a default Display_Name derived from the local part of the email truncated to 80 characters.
5. WHEN two requests for the same new user arrive concurrently, THE Profile_Service SHALL create exactly one Profile and both requests SHALL succeed.
6. THE Profile_Service SHALL create a Profile only for the `sub` of the verified token.
7. THE Profile_Service SHALL keep the email out of `profiles` and SHALL read the email from the verified Access_Token.
8. WHILE a Profile has `status` `disabled`, THE Authenticate_Dependency SHALL respond to every request of that user with 403 and error code `account_disabled`.

### Requirement 6: Profile viewing

**User Story:** As a signed-in user, I want to view my profile, so that I can see my display name, email, and verification state.

#### Acceptance Criteria

1. WHEN an authenticated user sends `GET /api/v1/me`, THE Backend SHALL respond with 200 and a response model holding `id`, `email`, `email_verified`, `display_name`, `deactivation_requested`, and `created_at`.
2. THE response model SHALL exclude `is_platform_admin`, `status`, and every internal column.
3. THE Backend SHALL return only the Profile whose `id` equals the Identity `user_id`.
4. WHEN the Frontend profile screen loads, THE Frontend SHALL show a loading state until the response arrives, an error state with a retry action when the request fails, and the profile data on success.
5. THE Frontend SHALL render the Display_Name as plain text.

### Requirement 7: Profile editing

**User Story:** As a signed-in user, I want to edit my display name, so that other people see the name I choose.

#### Acceptance Criteria

1. WHEN an authenticated user sends `PATCH /api/v1/me` with a valid Display_Name, THE Profile_Service SHALL update the Display_Name of the caller's Profile, set `updated_at`, and respond with 200 and the updated profile model.
2. THE Profile_Update_Schema SHALL accept only `display_name` and SHALL reject any other field, including `id`, `email`, `status`, `is_platform_admin`, `organization_id`, and `deactivation_requested_at`, with 422 and the Error_Envelope.
3. THE Profile_Update_Schema SHALL trim leading and trailing whitespace from `display_name` before validation.
4. IF `display_name` is empty after trimming, longer than 80 characters, or contains a control character, THEN THE Backend SHALL respond with 422 and field paths only in `details`.
5. THE Profile_Service SHALL update only the Profile whose `id` equals the Identity `user_id`.
6. IF a request body names another user's ID in any field, THEN THE Backend SHALL respond with 422 and SHALL leave every Profile unchanged.
7. THE Backend SHALL expose no route that edits a Profile by a path or query ID in this spec.
8. WHEN the edit form has an invalid value, THE Frontend SHALL display a message next to the field, SHALL NOT send the request, and SHALL mirror the 1 to 80 character rule from the backend.
9. WHILE an edit request is pending, THE Frontend SHALL disable the submit button and show a loading indicator.
10. WHEN the Backend responds with 422 to an edit, THE Frontend SHALL display the field message returned in `details`.
11. FOR ALL valid Display_Name values, saving then reading the profile SHALL return the trimmed value (round-trip property).

### Requirement 8: Row Level Security and database access for profiles

**User Story:** As a platform operator, I want the database to enforce profile ownership too, so that a Backend defect cannot expose or change another user's profile.

#### Acceptance Criteria

1. THE Backend SHALL read and write `profiles` through the RLS-aware session of ADR-004, with the per-transaction role and `request.jwt.claims` set from the verified Access_Token.
2. THE RLS policy on `profiles` SHALL allow `SELECT` only where `id` equals the claims `sub`.
3. THE RLS policy on `profiles` SHALL allow `UPDATE` only where `id` equals the claims `sub`, and only on the `display_name` and `deactivation_requested_at` columns.
4. THE RLS policy on `profiles` SHALL allow `INSERT` only where `id` equals the claims `sub`, `status` is `active`, and `is_platform_admin` is false.
5. WHEN a test runs SQL as the application role with the claims of user A, THE database SHALL return no row of user B for `SELECT` and SHALL update zero rows of user B.
6. THE Backend SHALL write no audit row for a Display_Name change in this spec, as `DATABASE_SCHEMA.md` 4.1 states, and the task list SHALL record the difference from `API_PLAN.md` (open item OI-7).
7. THE Backend SHALL NOT log the Display_Name or the email.

### Requirement 9: Account deactivation request

**User Story:** As a signed-in user, I want to ask for my account to be deactivated, so that I can leave the platform.

#### Acceptance Criteria

1. WHEN an authenticated user sends `POST /api/v1/me/deactivation-request` with an empty JSON object, THE Profile_Service SHALL set `deactivation_requested_at` to the current UTC time on the caller's Profile and respond with 200 and the profile model.
2. WHEN the caller's Profile already has a `deactivation_requested_at` value, THE Profile_Service SHALL leave the stored value unchanged and respond with 200 and the same profile model (idempotent).
3. IF the request body contains any field, THEN THE Backend SHALL respond with 422.
4. THE Backend SHALL leave the Profile `status` as `active` and SHALL leave the Supabase_Auth user enabled after a Deactivation_Request.
5. THE Frontend SHALL require the user to confirm the request in a dialog that states the request is recorded for review and that the account stays usable until a Platform Administrator acts.
6. WHEN a Deactivation_Request exists, THE Frontend profile screen SHALL show that a request is pending and SHALL hide the request action.
7. THE Backend SHALL apply the Rate_Limiter to this route.

### Requirement 10: Rate limiting of sensitive operations

**User Story:** As a platform operator, I want sensitive operations rate limited, so that automated abuse is slowed.

#### Acceptance Criteria

1. THE Rate_Limiter SHALL count requests per authenticated `user_id` and route in a database counter with a fixed window, and SHALL create no new external service (subject to OI-5).
2. WHEN a user exceeds 10 requests in 60 seconds on `PATCH /api/v1/me` or `POST /api/v1/me/deactivation-request`, THE Backend SHALL respond with 429, error code `rate_limited`, and a `Retry-After` header with the remaining seconds.
3. WHEN a user exceeds 120 requests in 60 seconds on `GET /api/v1/me`, THE Backend SHALL respond with 429, error code `rate_limited`, and a `Retry-After` header.
4. WHEN a request carries no valid Access_Token, THE Backend SHALL respond with 401 and SHALL NOT consume a counter owned by any user.
5. WHEN a window ends, THE Rate_Limiter SHALL start a new count for that user and route.
6. IF the counter store is unavailable, THEN THE Backend SHALL respond with 503 `service_unavailable` for the limited write routes and SHALL NOT skip the limit.
7. THE Rate_Limiter SHALL key counters on the user ID and route name only and SHALL NOT store the token, email, or IP address in the counter table.
8. THE Rate_Limiter limits SHALL be set in Backend settings with the defaults stated in criteria 2 and 3.

### Requirement 11: Supabase Auth rate limits, email delivery, and verification state

**User Story:** As a platform operator, I want Supabase_Auth endpoints throttled and email verification visible, so that sign-up and reset abuse is limited and users know when to verify.

#### Acceptance Criteria

1. THE Supabase_Workspace SHALL set the `config.toml` `[auth.rate_limit]` values for email sent, sign-in and sign-up, and token refresh, and the documentation SHALL list the same values for the hosted project.
2. WHEN Supabase_Auth returns a rate-limit error to the Auth_Client, THE Frontend SHALL display a message asking the user to wait before retrying, and SHALL NOT reveal whether the account exists.
3. THE Backend SHALL expose `email_verified` from the verified Access_Token in the Identity and in the profile model.
4. THE Supabase_Workspace SHALL set `enable_confirmations = true` for the `auth.email` section (subject to OI-6).
5. WHILE the signed-in user has `email_verified` false, THE Frontend SHALL show a persistent notice with guidance to open the confirmation email, a resend action, and a note to check the spam folder.
6. WHEN a user selects resend, THE Auth_Client SHALL call the Supabase_Auth resend operation, and THE Frontend SHALL display one confirmation message whether or not the call succeeded, except for a rate-limit error under criterion 2.
7. WHEN a user opens the confirmation link, THE Frontend SHALL route to a verify-email result screen that shows success when the session reports a confirmed email and shows guidance to request a new link otherwise.
8. THE Frontend SHALL refresh the session when the verify-email screen loads so that `email_verified` reflects the confirmed state.
9. WHERE a local Supabase instance is used, THE documentation SHALL state that sent email is captured by the local mail inbox, labeled Development_Simulation.

### Requirement 12: Password reset

**User Story:** As a user who forgot a password, I want to request a reset link and set a new password, so that I can regain access.

#### Acceptance Criteria

1. WHEN a visitor submits the forgot-password form with a valid email, THE Auth_Client SHALL call Supabase_Auth password reset for email with the configured reset redirect URL.
2. WHEN the forgot-password request finishes without a network or rate-limit error, THE Frontend SHALL display the same confirmation text whether or not the email belongs to an account.
3. WHILE a reset request is pending, THE Frontend SHALL disable the submit button and show a loading indicator.
4. WHEN a user opens a valid reset link, THE Frontend SHALL show the reset-password form and SHALL require a new password of 12 to 72 characters and a matching confirmation field.
5. WHEN the user submits a valid new password, THE Auth_Client SHALL call Supabase_Auth update user with the new password, and THE Frontend SHALL then redirect to the sign-in screen with a success message.
6. IF the reset link is expired, already used, or missing a recovery session, THEN THE Frontend SHALL show a message that the link is not valid and a link to request a new one.
7. WHEN the new password does not meet the rule or the confirmation differs, THE Frontend SHALL display a message next to the field and SHALL NOT call Supabase_Auth.
8. THE Frontend SHALL NOT log, store outside the Supabase session, or place in a URL the new password or the recovery token after the Supabase client has consumed the link.

### Requirement 13: Protected frontend routes and API client

**User Story:** As a signed-in user, I want private screens guarded and API calls authenticated automatically, so that I only see my own data and need not manage tokens.

#### Acceptance Criteria

1. WHEN an unauthenticated visitor opens a protected route, THE Route_Guard SHALL redirect to sign-in and SHALL keep the original path so that sign-in returns the user to it.
2. THE Frontend SHALL accept a return path only when the path starts with a single `/` and stays within the application, and SHALL otherwise redirect to the default signed-in route.
3. WHEN an authenticated user opens sign-in, sign-up, or forgot-password, THE Route_Guard SHALL redirect to the default signed-in route.
4. THE API_Client SHALL attach `Authorization: Bearer <Access_Token>` from the current session to every request to the Backend `/api/v1` base path, and SHALL send no token to any other origin.
5. WHEN the Backend responds 403 with code `account_disabled`, THE Frontend SHALL sign the user out and show a message that the account is disabled.
6. WHEN the Backend responds 429, THE Frontend SHALL show a message that too many requests were made and SHALL honor the `Retry-After` value before enabling the action again.
7. THE Frontend SHALL provide Route_Guard states for loading, unauthenticated, and error, and a permission-denied state for 403 responses.
8. THE Frontend SHALL read only `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, and `VITE_API_BASE_URL`, and SHALL contain no Service_Role_Key.

### Requirement 14: Frontend user interface

**User Story:** As a user on a phone or a desktop, I want simple, clear, accessible forms, so that I can sign up, sign in, and manage my profile without confusion.

#### Acceptance Criteria

1. THE Auth_Screens and the profile screen SHALL use the approved component library and Tailwind, with one primary action per screen and visible labels on every field.
2. THE Auth_Screens SHALL render without horizontal scrolling at a viewport width of 320 CSS pixels.
3. THE Auth_Screens SHALL give every input an associated label, an accessible name for each error message through `aria-describedby`, and set `aria-invalid` on an invalid input.
4. WHEN a form submission fails validation, THE Frontend SHALL move focus to the first invalid field.
5. THE sign-up and reset-password forms SHALL use `autocomplete="new-password"`, and THE sign-in form SHALL use `autocomplete="current-password"` and `autocomplete="email"`.
6. THE Frontend SHALL show a button to reveal or hide the typed password on every password field.
7. THE Frontend SHALL show a header with the signed-in user's Display_Name and a sign-out action on protected screens.
8. THE Frontend SHALL use only the Joro terminology in user-facing text and code, and SHALL contain no university-specific wording.

### Requirement 15: Dependencies, configuration, and documentation

**User Story:** As a developer, I want the new dependencies, settings, and docs recorded, so that the setup is reproducible and reviewable.

#### Acceptance Criteria

1. THE `docs/DEPENDENCIES.md` file SHALL list each added dependency with a one-line purpose, including `pyjwt[crypto]` and `@supabase/supabase-js` once confirmed under OI-1.
2. THE Backend `.env.example` SHALL list `SUPABASE_URL`, `JWT_ALGORITHMS`, and `SUPABASE_JWT_SECRET` (legacy mode only) with placeholder values, and SHALL NOT list `SUPABASE_SERVICE_ROLE_KEY` for this spec.
3. THE Frontend `.env.example` SHALL list `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, and `VITE_API_BASE_URL` with placeholder values.
4. THE `docs/` directory SHALL document the sign-up, sign-in, reset, and verification flows, the profile endpoints, the rate limits, and the local mail inbox setup.
5. THE `docs/IMPLEMENTATION_HANDOFF.md` file SHALL mark the covered parts of items C1 and E3 as done and record the split from open item OI-2.
6. THE `docs/API_PLAN.md` file SHALL list `POST /me/deactivation-request` and record the final 401 error code.
7. THE Repository SHALL contain no real key, token, or password in any committed file.

### Requirement 16: Logging and sensitive data

**User Story:** As a platform operator, I want authentication data kept out of logs, so that logs cannot be used to take over accounts.

#### Acceptance Criteria

1. THE Redaction_Filter SHALL remove the values of `Authorization`, `access_token`, `refresh_token`, `password`, `apikey`, and `token` keys from every log event at any nesting depth.
2. THE Backend SHALL NOT log request bodies for `/api/v1/me` routes.
3. WHEN a protected request completes, THE access log SHALL hold the method, route template, status, duration, request ID, and no `Authorization` header value.
4. THE Backend error responses for authentication failures SHALL NOT include the token, the failing check, the key ID, or exception text.
5. THE Frontend SHALL NOT write a token, password, email address, or session object to the console or to any analytics call.

### Requirement 17: Automated tests

**User Story:** As a developer, I want automated tests for the authentication and profile behavior, so that regressions in security rules are caught by CI.

#### Acceptance Criteria

1. THE Backend test suite SHALL include a test that a valid token for user A produces an Identity with A's `user_id` and a 200 response from `GET /api/v1/me`.
2. THE Backend test suite SHALL include one test per rejection case: missing header, non-Bearer scheme, malformed token, bad signature, expired token, `nbf` in the future, `alg` `none`, disallowed algorithm, wrong issuer, wrong audience, service-role token, and non-UUID `sub`, each expecting the same 401 status, code, and message.
3. THE Backend test suite SHALL include a property test that, FOR ALL token mutations drawn from the rejection cases, the response body is identical in code and message.
4. THE Backend test suite SHALL include a test that an unauthenticated request to each route of the route table (outside the public set) returns 401.
5. THE Backend test suite SHALL include a test that user A cannot read or edit user B's Profile through `GET /api/v1/me`, `PATCH /api/v1/me`, or a body containing B's ID, and that B's Profile is unchanged.
6. THE Backend test suite SHALL include profile validation tests for empty, whitespace-only, 81-character, control-character, and non-string Display_Name values, and for each forbidden extra field of Requirement 7.2.
7. THE Backend test suite SHALL include a log-capture test that no log event holds the token, a password, or an `Authorization` value across success and failure paths.
8. THE Backend test suite SHALL include tests for concurrent first-call profile creation, idempotent deactivation requests, and the 429 response with `Retry-After`.
9. THE Backend test suite SHALL include a database-level test that the application role with user A's claims cannot select or update user B's row and cannot update `status` or `is_platform_admin`.
10. THE Frontend test suite SHALL include tests for sign-up, sign-in, and forgot-password validation messages, loading states, Generic_Auth_Error text, route guard redirects (including return-path validation), token attachment by the API_Client, one refresh-and-retry on 401, and sign-out clearing cache.
11. THE Playwright suite SHALL include one critical flow: sign up, see the verification notice, sign in, edit the Display_Name, and sign out, using a mocked Supabase_Auth boundary and no real credentials.
12. THE spec SHALL pass the Quality_Gates of `02-project-foundation`, including migration validation, secret scanning, and dependency review.
