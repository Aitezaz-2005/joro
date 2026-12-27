# Authentication and Profiles

Status: implemented by spec `03-authentication-profiles`. Follows `SECURITY_BASELINE.md`. Terms follow `GLOSSARY.md`.

Related: `API_PLAN.md`, `ARCHITECTURE_DECISIONS.md` (ADR-004), `DATABASE_SCHEMA.md`, `DEPENDENCIES.md`.

## 1. Overview

- The browser talks to Supabase Auth directly with the anon key. The FastAPI backend never receives a password.
- The browser sends the Supabase access token to FastAPI as `Authorization: Bearer <token>`. FastAPI verifies it on every protected route (signature, algorithm allow-list, issuer, audience, expiry, role, `sub`). Token metadata never grants authorization.
- A Platform Administrator is a database flag (`profiles.is_platform_admin`), never a token claim.
- The service-role key is never used by this feature and never reaches the frontend.

## 2. Flows

All flows run in the browser through `supabase-js` with PKCE. Screens never reveal whether an email address is registered.

### 2.1 Sign-up (`/sign-up`)

1. The user enters email and password (12 to 72 characters, and at most 72 UTF-8 bytes) and submits.
2. Supabase creates the account. With email confirmation enabled, no session exists until the email is confirmed.
3. The screen shows one fixed confirmation text for every non-error result, including an already registered email.
4. The profile row is not created here. The backend creates it on the first authenticated call (section 3).

### 2.2 Email verification (`/verify-email`)

1. The user opens the confirmation link from the email. The link returns to `/verify-email` with a one-time `code`.
2. The client exchanges the code, removes it from the address bar with `history.replaceState`, and refreshes the session.
3. The screen shows success, or a "link not valid or expired" message with a resend action.
4. Until the email is confirmed, the app shows a persistent verification notice with a resend action and a note to check the spam folder. `email_verified` in the profile response comes from `auth.users.email_confirmed_at`, read by `app.current_email_confirmed()`, never from user-editable metadata.

### 2.3 Sign-in (`/sign-in`)

1. The user enters email and password.
2. Every credential failure shows one generic message. Network and rate-limit failures show their own messages.
3. On success the user goes to the validated `next` path, else `/profile`. `next` must be a local path.
4. A disabled profile gets 403 `account_disabled` from the backend. The client signs out and shows "this account is disabled".

### 2.4 Password reset (`/forgot-password`, `/reset-password`)

1. The user submits an email at `/forgot-password`. The screen shows one fixed confirmation text whether or not the account exists.
2. The email link returns to `/reset-password` with a one-time `code`. The client exchanges it, removes it from the address bar, and shows the new-password form.
3. Without a valid recovery session, `/reset-password` shows "link not valid".

### 2.5 Sign-out

Sign-out clears the TanStack Query cache and the stored session.

## 3. Profile endpoints

All three routes require a valid access token, take no user ID in the path or query, and set no cookies. Identity comes only from the verified token. Responses use `ProfileModel`:

```json
{
  "id": "uuid",
  "email": "string",
  "email_verified": true,
  "display_name": "string",
  "deactivation_requested": false,
  "created_at": "2025-01-01T00:00:00Z"
}
```

`status` and `is_platform_admin` are never returned. On the first authenticated call the backend creates the profile (`INSERT ... ON CONFLICT DO NOTHING`), with a default display name from the email local part. Concurrent first calls create one row.

| Route | Body | Result |
|---|---|---|
| `GET /api/v1/me` | none | 200 `ProfileModel` |
| `PATCH /api/v1/me` | `{ "display_name": "..." }` | 200 `ProfileModel` |
| `POST /api/v1/me/deactivation-request` | `{}` | 200 `ProfileModel` |

Rules:
- `PATCH` accepts only `display_name`: a string, trimmed, 1 to 80 characters, no Unicode `Cc` control characters. Any other field returns 422 (`extra="forbid"`). The frontend applies the same rule.
- `POST .../deactivation-request` is idempotent. It records `deactivation_requested_at` once and keeps the first timestamp on repeated calls. It does not disable the account. A Platform Administrator acts on it later.
- Request bodies are capped at 4 KiB (413 `payload_too_large`). The body is read only after authentication succeeds, so a bad token with a malformed body returns 401, not 422.
- No audit row is written for these actions.

Error responses use the standard error envelope:

| Status | `code` | Cause |
|---|---|---|
| 401 | `unauthenticated` | Missing, malformed, expired, or otherwise invalid token. One identical body for every cause, with `WWW-Authenticate: Bearer`. |
| 403 | `account_disabled` | The profile status is `disabled`. |
| 413 | `payload_too_large` | Body over 4 KiB. |
| 422 | `validation_error` | Invalid body. `details` holds field paths and messages only. |
| 429 | `rate_limited` | Over the limit. `Retry-After` gives seconds. |
| 503 | `service_unavailable` | The rate-limit counter store failed. The request is refused, not allowed. |

## 4. Rate limits

### 4.1 Backend (per user and route, fixed 60 second window)

| Class | Routes | Limit |
|---|---|---|
| Write | `PATCH /api/v1/me`, `POST /api/v1/me/deactivation-request` | 10 per minute |
| Read | `GET /api/v1/me` | 120 per minute |

- Settings: `RATE_LIMIT_WRITE_PER_MINUTE` and `RATE_LIMIT_READ_PER_MINUTE` in `backend/.env.example`.
- Counters live in `rate_limit_counters` (`user_id`, `route`, `window_start`, `count`). No IP, token, or email is stored. The database clock defines the window, so several backend instances agree.
- A request without a valid token returns 401 before any counter changes.
- The counter increments in its own committed transaction, so a rejected request keeps its count.
- The 429 response carries `Retry-After` (1 to 60 seconds). CORS exposes this header to the browser.

### 4.2 Supabase Auth (per IP)

Values in `supabase/config.toml` under `[auth.rate_limit]`:

| Setting | Local value | Meaning |
|---|---|---|
| `email_sent` | 4 | Emails sent by Auth (confirmation, reset, resend). |
| `sign_in_sign_ups` | 30 | Sign-in and sign-up requests per 5 minutes per IP. |
| `token_refresh` | 150 | Token refresh requests per 5 minutes per IP. |

**Verify before relying on these numbers.**
- The `email_sent` unit is not confirmed. The comment in `config.toml` says "per 5 minutes", but Supabase documentation describes `email_sent` as emails per hour, and the built-in hosted email provider allows 2 emails per hour. Check the unit against the installed Supabase CLI (`supabase --version`, the CLI config reference) and the hosted dashboard before quoting a value, and correct the `config.toml` comment if it is wrong.
- Hosted limits are set in the Supabase dashboard (Authentication, Rate Limits), not by `config.toml`. Record the hosted values here after the hosted project is configured. Until then, treat the hosted values as unknown.
- A hosted project that uses the built-in email provider is limited to a very low email quota. Use a custom SMTP provider for demonstrations with many sign-ups.

References: [Supabase Auth rate limits](https://supabase.com/docs/guides/auth/rate-limits), [Supabase CLI config](https://supabase.com/docs/guides/local-development/cli/config). Content was rephrased for compliance with licensing restrictions.

## 5. Local mail inbox (development simulation)

The local Supabase stack does not send real email. Confirmation and reset messages go to Inbucket, a local test inbox. This is a **development simulation**: no message leaves the machine.

- Enabled in `supabase/config.toml` (`[inbucket] enabled = true`, port `54324`).
- Open `http://127.0.0.1:54324`, pick the mailbox named after the address used (the part before `@`), and open the message to follow the link.
- Link targets must be in `additional_redirect_urls`: `http://localhost:5173/verify-email` and `http://localhost:5173/reset-password`.
- Local confirmation is on (`[auth.email] enable_confirmations = true`). Hosted projects need the same setting enabled in the dashboard, plus site URL, redirect URLs, and SMTP configured for the real frontend origin.

The user starts and resets the local stack. Agents and CI do not.

## 6. `app_backend` provisioning (secret-free)

The migration creates the `app_authenticated` role (`NOLOGIN`, `NOBYPASSRLS`) but not a login role, because a login role needs a password that must not be committed. Create the login role once per environment, outside version control, and grant it `app_authenticated`:

```sql
-- Run once per environment as a database administrator.
-- Do not put the password in this file, in the repository, or in shell history.
CREATE ROLE app_backend LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
GRANT app_authenticated TO app_backend;

-- Set the password out of band, for example with the psql prompt:
--   \password app_backend
```

Then put the password in the host secret store (Render environment, local untracked `.env`) as part of `DATABASE_URL`. The backend connects as `app_backend` and runs each request with `SET LOCAL ROLE app_authenticated` plus transaction-local `request.jwt.claims`, as in ADR-004. `app_backend` must not be a superuser and must not own the tables.

## 7. Supabase and backend settings

| Variable | Where | Notes |
|---|---|---|
| `SUPABASE_URL` | backend | Project URL. Issuer is `<SUPABASE_URL>/auth/v1`. |
| `JWT_ALGORITHMS` | backend | `ES256,RS256` (JWKS) or exactly `HS256`. Mixed lists are refused at startup. |
| `SUPABASE_JWT_SECRET` | backend | Only when `JWT_ALGORITHMS=HS256`. Secret store only. |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `VITE_API_BASE_URL` | frontend | Public values only. |

Startup fails naming the variable (never its value) when a required setting is missing or invalid.
