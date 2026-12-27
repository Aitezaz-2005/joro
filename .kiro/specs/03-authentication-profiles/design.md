# Design Document

## Overview

This design adds Supabase Auth sign-in flows to the React Frontend, a JWT verification layer to the FastAPI Backend, and a global `profiles` table with three authenticated routes: `GET /api/v1/me`, `PATCH /api/v1/me`, and `POST /api/v1/me/deactivation-request`.

Core decisions:

- The browser talks to Supabase Auth directly with the anon key. The Backend never sees a password.
- The Backend verifies every Access_Token itself (signature, algorithm, issuer, audience, expiry, role, `sub`). It reads no authorization data from token metadata.
- Profile reads and writes run inside the RLS-aware transaction from ADR-004: `SET LOCAL ROLE app_authenticated` plus transaction-local `request.jwt.claims`. FastAPI checks ownership and PostgreSQL RLS checks it again.
- All authentication failures return one identical 401 body. Rate limiting uses a database counter keyed by user and route.

### Status of open items

The user asked to proceed without answering the open items. Each recommendation below is the working assumption. All eight are **assumed, pending user confirmation**. If the user rejects one, the listed design sections change.

| ID | Working assumption | Status | Design sections affected |
|---|---|---|---|
| OI-1 | Add `pyjwt[crypto]` and `@supabase/supabase-js` as dependencies. Move `httpx` from dev-only to runtime for JWKS fetching. Add `shadcn/ui` components the screens need. No install happens in this spec phase. | Assumed, pending user confirmation | Components (Token_Verifier, Auth_Client), Dependencies |
| OI-2 | Spec name stays `03-authentication-profiles`. Tenant resolution, roles, and audit stay with the later identity and tenancy spec. | Assumed, pending user confirmation | Architecture, Handoff documentation |
| OI-3 | Add `profiles.deactivation_requested_at timestamptz NULL`. | Assumed, pending user confirmation | Data Models, Profile_Service |
| OI-4 | 401 uses error code `unauthenticated`. `STATUS_CODE_MAP[401]` changes and its tests update. | Assumed, pending user confirmation | Error Handling |
| OI-5 | Extend the P-4 database counter to the `/me` routes. Configure Supabase Auth rate limits in `config.toml`. | Assumed, pending user confirmation | Rate_Limiter, Data Models |
| OI-6 | Set `enable_confirmations = true` locally and document the hosted setting. | Assumed, pending user confirmation | Supabase configuration |
| OI-7 | No audit row for `display_name` changes. | Assumed, pending user confirmation | Profile_Service |
| OI-8 | Backend creates the profile on first authenticated call (no `auth.users` trigger). | Assumed, pending user confirmation | Authenticate_Dependency, Profile_Service |

### Deviations from `requirements.md` found during design

These need a decision when the user reviews the design. Each has a working assumption so the task list can proceed.

| ID | Finding | Working assumption |
|---|---|---|
| D-1 | Requirement 3.3 requires `nbf` to be present. Supabase documents its required access-token claims as `iss`, `aud`, `exp`, `iat`, `sub`, `role`, `aal`, `session_id`, `email`, `phone`, and `is_anonymous`. `nbf` is not in that list ([Supabase custom access token hook](https://supabase.com/docs/guides/auth/auth-hooks/custom-access-token-hook)). Requiring it would reject every real token. | `exp`, `iat`, `iss`, `aud`, `sub`, and `role` are required. `nbf` is validated with the 30 second leeway when present and is not required. The "`nbf` in the future" test in 17.2 still holds. Requirement 3.3 should be amended. |
| D-2 | Requirements 3.1 and 11.3 take `email_verified` from the token. The Supabase claim list has no confirmed-email claim. `user_metadata.email_verified` is user-editable through `updateUser`, and Requirement 3.9 forbids using metadata. | Identity holds `user_id` and `email` from the token. `email_verified` comes from a `SECURITY DEFINER` function `app.current_email_confirmed()` that reads `auth.users.email_confirmed_at` for the claims `sub`, called inside the profile query. This is authoritative and keeps 3.9 intact. |
| D-3 | Requirement 4.2 asks for 401 before body parsing. FastAPI decodes a JSON body before it resolves dependencies, so a malformed body would return 422 first. | The mutating routes declare no body parameter. A dependency `parsed_body(Model)` depends on `authenticated`, then reads and validates the body. OpenAPI uses `openapi_extra` to document the schema. |
| D-4 | Requirements count password length in characters (12 to 72). Supabase hashes with bcrypt, which limits input to 72 bytes. | Frontend schema follows the requirement (characters) and also rejects passwords over 72 UTF-8 bytes with the same message. Supabase remains the final authority. |
| D-5 | A rejected request must not roll back its own rate-limit increment. The request transaction rolls back on exception. | The Rate_Limiter increments in its own short transaction that commits before the handler runs. |

## Architecture

### Component diagram

```mermaid
flowchart LR
    subgraph Browser
        UI[Auth_Screens and Profile screen]
        SS[Session_Store]
        AC[Auth_Client supabase-js, anon key]
        API[API_Client]
        UI --> SS
        UI --> AC
        UI --> API
        AC --> SS
        API --> SS
    end
    subgraph Supabase
        SA[Supabase_Auth]
        PG[(PostgreSQL profiles, rate_limit_counters, RLS)]
    end
    subgraph FastAPI
        TV[Token_Verifier + JWKS cache]
        AD[Authenticate_Dependency]
        RL[Rate_Limiter]
        PS[Profile_Service]
        RS[RLS session]
        TV --> AD
        AD --> RS
        RL --> RS
        PS --> RS
    end
    AC -->|sign-up, sign-in, reset, resend| SA
    API -->|Bearer Access_Token| TV
    TV -->|JWKS fetch| SA
    RS --> PG
```

### Request flow for a protected route

```mermaid
sequenceDiagram
    participant C as API_Client
    participant R as Route
    participant I as get_identity
    participant L as rate_limit
    participant S as RLS session
    participant A as authenticated
    participant P as Profile_Service
    participant DB as PostgreSQL
    C->>R: PATCH /api/v1/me (Bearer token)
    R->>I: verify token
    I-->>R: 401 unauthenticated (uniform) or TokenClaims
    R->>L: increment counter (own transaction, commits)
    L->>DB: upsert rate_limit_counters
    L-->>R: 429 rate_limited + Retry-After, or continue
    R->>S: BEGIN, SET LOCAL ROLE, set_config claims
    R->>A: ensure profile, check status
    A->>DB: INSERT ... ON CONFLICT DO NOTHING, SELECT with email_confirmed
    A-->>R: 403 account_disabled, or AuthContext
    R->>P: parsed_body then update display_name
    P->>DB: UPDATE profiles WHERE id = sub
    R-->>C: 200 ProfileModel
```

Dependency order matters. Route-level `dependencies=[Depends(rate_limit(name))]` resolve before parameter dependencies, and `rate_limit` depends only on `get_identity`. A missing or invalid token therefore returns 401 before any counter is touched (Requirements 4.2 and 10.4). The body is read only after `authenticated` succeeds (D-3).

### Design decisions

| Decision | Rationale |
|---|---|
| Verify tokens locally with pyjwt and a small JWKS cache, not `PyJWKClient` | `PyJWKClient` has no "refresh at most once per 60 s on unknown `kid`" rule (Requirement 3.7). A 40-line cache with an injected clock and fetcher is testable as a property. |
| Key selection by `kid` among keys whose `kty` matches the configured algorithms | The `alg` header is never used to choose a key or algorithm (Requirement 3.2). This blocks algorithm confusion. |
| `JWT_ALGORITHMS` must be all asymmetric (`ES256`, `RS256`) or exactly `HS256` | Mixed lists enable HS/RS confusion. P-3 approves asymmetric JWKS. HS256 with `SUPABASE_JWT_SECRET` is the legacy fallback. |
| Profile created by a backend upsert (OI-8) | Matches `ARCHITECTURE.md` section 4 and avoids a trigger on the Supabase-owned `auth.users` table. |
| One RLS transaction per request holds profile creation, the handler's work, and the response read | Keeps all profile access under RLS with the same claims. |
| Rate limit uses a separate transaction (D-5) | The 429 response must keep the incremented count. |
| Reject tokens with `is_anonymous` true or no `email` | Anonymous sign-ins are not part of this product. Covered by the uniform 401. |
| PKCE flow in Auth_Client | Reset and confirmation links carry a one-time `code` the client exchanges. No token appears in the URL fragment. |

## Components and Interfaces

### Backend

New and changed files under `backend/app/`:

| File | Purpose |
|---|---|
| `core/settings.py` (changed) | Add `SUPABASE_URL`, `JWT_ALGORITHMS`, `SUPABASE_JWT_SECRET` (optional `SecretStr`), `RATE_LIMIT_WRITE_PER_MINUTE=10`, `RATE_LIMIT_READ_PER_MINUTE=120`. Extend `_SETTING_NAMES` and `_REASONS`. Fail at startup naming the variable only. |
| `core/errors.py` (changed) | `STATUS_CODE_MAP[401] = "unauthenticated"`. `AppError` gains an optional `headers` mapping so 401 can send `WWW-Authenticate: Bearer` and 429 can send `Retry-After`. `_app_error_handler` passes the headers to `_respond`. |
| `core/cors.py` (changed) | Add `Retry-After` to `EXPOSED_HEADERS` so the browser can read it. `allow_credentials` stays `False`. |
| `core/logging.py` (changed) | Add `access_token`, `refresh_token`, and `jwt` to `REDACTED_KEYS`. The current set matches `token` only as an exact key. |
| `auth/verifier.py` | `TokenVerifier`, `JwksCache`, `TokenRejected`. |
| `auth/dependencies.py` | `get_identity`, `authenticated`, `rate_limit`, `parsed_body`. |
| `auth/models.py` | `TokenClaims`, `Identity`, `AuthContext`. |
| `db/rls.py` | `get_rls_session(claims)`: opens a transaction, runs `SET LOCAL ROLE app_authenticated` and `SELECT set_config('request.jwt.claims', :claims, true)` with bound parameters. |
| `profiles/schemas.py` | `ProfileModel`, `ProfileUpdate`, `EmptyBody`. |
| `profiles/service.py` | `ProfileService`. |
| `profiles/repository.py` | SQL for profile operations. |
| `ratelimit/limiter.py` | `evaluate_window` (pure), `CounterStore` protocol, `PostgresCounterStore`. |
| `api/me.py` | The three routes. |
| `factory.py` (changed) | Build the `TokenVerifier` and attach it to `app.state`. Accept an injected verifier for tests. Include the `me` router. |

### Token_Verifier

```python
@dataclass(frozen=True)
class TokenClaims:
    user_id: UUID
    email: str          # lower-cased as issued

class TokenRejected(Exception):
    category: Literal["malformed", "algorithm", "signature", "expired", "claims", "key_unavailable"]

class TokenVerifier:
    def __init__(self, settings: Settings, keys: KeySource, clock: Callable[[], float] = time.time): ...
    async def verify(self, token: str) -> TokenClaims: ...
```

`verify` does the following, in order:

1. Parse the unverified header with `jwt.get_unverified_header`. Reject if parsing fails or `alg` is not in `JWT_ALGORITHMS` (rejects `none` and any other algorithm). The header is used only for this allow-list check and `kid` lookup.
2. Select the key. Asymmetric mode: `JwksCache.get(kid)`. HS256 mode: the configured secret.
3. `jwt.decode(token, key, algorithms=JWT_ALGORITHMS, audience="authenticated", issuer=f"{SUPABASE_URL}/auth/v1", leeway=30, options={"require": ["exp", "iat", "sub", "iss", "aud"]})`. pyjwt validates `nbf` when present (D-1).
4. Check `role == "authenticated"`, `sub` parses with `UUID(...)`, `email` is a non-empty string, and `is_anonymous` is not `True`.
5. Return `TokenClaims`. `user_metadata`, `app_metadata`, and every other claim are discarded.

`TokenRejected.category` goes to the log. It never reaches the response.

### JwksCache

```python
class JwksCache:
    def __init__(self, url: str, fetch: Callable[[str], Awaitable[dict]], clock: Callable[[], float]): ...
    async def get(self, kid: str) -> Key | None: ...
```

- Keys live in memory by `kid`.
- A known `kid` returns without a network call.
- An unknown `kid` triggers a refetch only if at least 60 seconds passed since the last fetch attempt (success or failure). Otherwise it returns `None`.
- A fetch error leaves the previous keys in place. If no cached key matches, the caller raises `TokenRejected("key_unavailable")`, which becomes the uniform 401 (Requirement 3.8).
- A lock makes concurrent unknown-`kid` lookups share one fetch.
- `fetch` uses `httpx.AsyncClient` with a 5 second timeout and a fixed URL built from `SUPABASE_URL`.

### Dependencies

```python
async def get_identity(request: Request, authorization: Annotated[str | None, Header()] = None) -> TokenClaims: ...
def rate_limit(route_name: str) -> Callable[..., Awaitable[None]]: ...      # depends on get_identity
async def get_rls_session(claims: TokenClaims = Depends(get_identity)) -> AsyncIterator[AsyncSession]: ...
async def authenticated(claims=Depends(get_identity), session=Depends(get_rls_session)) -> AuthContext: ...
def parsed_body(model: type[BaseModel]) -> Callable[..., Awaitable[BaseModel]]:  # depends on authenticated
```

- `get_identity` accepts only `Authorization: Bearer <token>` with a single space and a non-empty token. Every failure (header missing, wrong scheme, malformed, any `TokenRejected`) raises `AppError(401, "unauthenticated", "Authentication required.", headers={"WWW-Authenticate": "Bearer"})` and logs `auth_rejected` with `category` and `request_id` only.
- `authenticated` runs `ProfileService.ensure_and_load(session, claims)`. A `disabled` status raises `AppError(403, "account_disabled", "Account is disabled.")`. It returns `AuthContext(identity=Identity(user_id, email, email_verified), profile=ProfileRow)`.
- `rate_limit(name)` reads the limit for `name` from settings, calls `CounterStore.hit(user_id, name, now)` in its own transaction, and raises `AppError(429, "rate_limited", ..., headers={"Retry-After": str(seconds)})` over the limit. A store failure raises `AppError(503, "service_unavailable", ...)` for write routes. For the read route, the limit also fails closed (Requirement 10.6 names write routes only, so the read route's behavior is a design choice: fail closed with 503 for consistency).
- `parsed_body(Model)` reads `await request.body()` (cap 4 KiB, otherwise 413), decodes JSON, and runs `Model.model_validate`. A `ValidationError` becomes `RequestValidationError` so the existing handler produces the 422 envelope with `details` holding field paths and messages only.
- Route table test: every route not in `PUBLIC_ROUTES = {"/health/live", "/health/ready", "/docs", "/redoc", "/openapi.json"}` has `authenticated` in its dependency tree.

### Routes (`api/me.py`)

| Route | Dependencies | Body | Response |
|---|---|---|---|
| `GET /api/v1/me` | `rate_limit("me.get")`, `authenticated` | none | `ProfileModel` |
| `PATCH /api/v1/me` | `rate_limit("me.update")`, `authenticated`, `parsed_body(ProfileUpdate)` | `{ "display_name": str }` | `ProfileModel` |
| `POST /api/v1/me/deactivation-request` | `rate_limit("me.deactivate")`, `authenticated`, `parsed_body(EmptyBody)` | `{}` | `ProfileModel` |

No route takes a user ID in the path or query. No route sets a cookie.

### Schemas

```python
class ProfileModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    email: str
    email_verified: bool
    display_name: str
    deactivation_requested: bool
    created_at: datetime

class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=80)]
    # plus a validator rejecting any character whose unicodedata.category is "Cc"

class EmptyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
```

`display_name` rejects control characters defined as Unicode category `Cc` (this covers newline, tab, NUL, and DEL). `strict=True` rejects non-string input without coercion. The same predicate is mirrored in the Frontend (Requirement 7.8): trimmed length 1 to 80 and no `\p{Cc}` character. Length counts Unicode code points in both layers. The database check `char_length(display_name) BETWEEN 1 AND 80` matches.

`ProfileModel` is built by an explicit mapper from a row and an `Identity`, never by dumping a row. `is_platform_admin`, `status`, and `deactivation_requested_at` (only a boolean is exposed) never reach the response.

### Profile_Service

```python
class ProfileService:
    async def ensure_and_load(self, session, claims) -> ProfileRow
    async def update_display_name(self, session, user_id, display_name) -> ProfileRow
    async def request_deactivation(self, session, user_id) -> ProfileRow
    @staticmethod
    def default_display_name(email: str) -> str
```

SQL, all with bound parameters:

```sql
-- ensure
INSERT INTO profiles (id, display_name) VALUES (:sub, :default_name) ON CONFLICT (id) DO NOTHING;
SELECT id, display_name, status, deactivation_requested_at, created_at,
       app.current_email_confirmed() AS email_verified
  FROM profiles WHERE id = app.current_user_id();

-- update
UPDATE profiles SET display_name = :name, updated_at = now() WHERE id = app.current_user_id() RETURNING ...;

-- deactivation (idempotent)
UPDATE profiles SET deactivation_requested_at = COALESCE(deactivation_requested_at, now()),
       updated_at = CASE WHEN deactivation_requested_at IS NULL THEN now() ELSE updated_at END
 WHERE id = app.current_user_id() RETURNING ...;
```

- `ON CONFLICT DO NOTHING` makes concurrent first calls produce one row and let both succeed (Requirement 5.5).
- `default_display_name`: take the local part of the email, strip, replace control characters, truncate to 80 code points. If the result is empty, use `"Member"`.
- Statements use `app.current_user_id()` (from the RLS claims) and not the Python value, so RLS and the query agree. Zero rows returned from an update raises an internal error that maps to 500, because the profile was just ensured.
- No audit row is written (OI-7). Logs never include `display_name` or `email`.

### Rate_Limiter

```python
def evaluate_window(count: int, limit: int, window_start: datetime, now: datetime, window_s: int = 60) -> RateDecision:
    """Pure. count is the post-increment count for the window containing now."""

class CounterStore(Protocol):
    async def hit(self, user_id: UUID, route: str, now: datetime) -> tuple[int, datetime]: ...  # (count, window_start)
```

`PostgresCounterStore.hit` runs in its own transaction with the user's claims set:

```sql
INSERT INTO rate_limit_counters (user_id, route, window_start, count)
VALUES (:uid, :route, to_timestamp(floor(extract(epoch FROM now()) / 60) * 60), 1)
ON CONFLICT (user_id, route, window_start) DO UPDATE SET count = rate_limit_counters.count + 1
RETURNING count, window_start;
-- same transaction
DELETE FROM rate_limit_counters WHERE user_id = app.current_user_id() AND window_start < now() - interval '1 hour';
```

The database clock defines the window, so multiple backend instances agree. `Retry-After = ceil((window_start + 60s) - now)`, between 1 and 60. Counts include rejected requests in the same window, which is acceptable for abuse slowing. The table stores only `user_id`, `route`, `window_start`, and `count` (Requirement 10.7).

### Supabase configuration (`supabase/config.toml`)

- `[auth.email] enable_confirmations = true` (OI-6).
- `[auth.rate_limit]` values: `email_sent = 4`, `sign_in_sign_ups = 30`, `token_refresh = 150` per 5 minutes per IP, as an initial setting. The documentation lists the same numbers for the hosted project. The final numbers are checked against the local `config.toml` defaults during implementation.
- `[auth] site_url` and `additional_redirect_urls` include the Frontend `/verify-email` and `/reset-password` URLs.
- Local email lands in the Inbucket/Mailpit inbox. Documentation labels it "development simulation".
- PKCE is the client default flow type set in `Auth_Client`.

### Frontend

New files under `frontend/src/`:

| File | Purpose |
|---|---|
| `lib/auth/auth-client.ts` | Creates the supabase-js client from `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`, `flowType: 'pkce'`, `persistSession: true`, `autoRefreshToken: true`. Exposes `signUp`, `signIn`, `signOut`, `resendConfirmation`, `requestPasswordReset`, `updatePassword`, `refreshSession`, and `getSession`. Returns typed results with a normalized error kind. |
| `lib/auth/errors.ts` | `mapAuthError(kind, context) -> AuthMessage` mapping to a closed set of message keys: `generic_sign_in`, `generic_sign_up`, `weak_password`, `invalid_email`, `service_unavailable`, `rate_limited`, `link_invalid`. Never echoes the input error text. |
| `lib/auth/schemas.ts` | Zod schemas: `signUpSchema`, `signInSchema`, `forgotPasswordSchema`, `resetPasswordSchema`, `displayNameSchema`. |
| `lib/auth/return-path.ts` | `safeReturnPath(raw, fallback)`. |
| `lib/auth/session-store.tsx` | React context provider. State: `status: 'loading' \| 'authenticated' \| 'unauthenticated'`, `session`, `emailVerified`. Subscribes to `onAuthStateChange`. On sign-out and on `SIGNED_OUT`, clears the TanStack Query cache. |
| `lib/api/client.ts` (extended) | `apiFetch(path, init)`. See below. |
| `lib/api/me.ts` | `useMe`, `useUpdateDisplayName`, `useRequestDeactivation` (TanStack Query). |
| `components/route-guard.tsx` | `RequireAuth` and `PublicOnly` wrappers. |
| `components/password-field.tsx` | Password input with reveal toggle. |
| `components/app-header.tsx` | Display name and sign-out. |
| `components/email-verification-notice.tsx` | Persistent notice with resend action. |
| `routes/sign-in.tsx`, `sign-up.tsx`, `forgot-password.tsx`, `reset-password.tsx`, `verify-email.tsx`, `profile.tsx` | Screens. |

Screens use shadcn/ui components on Radix (already approved in P-8) and add only components that do not exist yet (expected: `input`, `label`, `alert`, `alert-dialog`, `form` helpers). React Hook Form with the Zod resolver drives every form.

`apiFetch` behavior:

1. Resolve the URL against `VITE_API_BASE_URL`. Attach `Authorization: Bearer <access_token>` only when the resolved URL's origin and path prefix match the API base `/api/v1` (Requirement 13.4). The token is read from the Session_Store at call time, so a refreshed token is used on the next request (Requirement 2.8).
2. On 401, call `refreshSession()` once through a shared in-flight promise, retry the request once, and on a second 401 sign out and navigate to sign-in (Requirement 2.9).
3. On 403 with `error.code === "account_disabled"`, sign out and navigate to sign-in with a "this account is disabled" message.
4. On 429, throw `RateLimitedError(retryAfterSeconds)`. Mutations disable the action until the timer ends.
5. Parse the Error_Envelope into `ApiError { status, code, message, details }`. `details` drives field messages on 422.

Route structure (extends `router.tsx`):

| Path | Wrapper | Notes |
|---|---|---|
| `/sign-in`, `/sign-up`, `/forgot-password` | `PublicOnly` | Redirect to `/profile` when authenticated. Default signed-in route is `/profile` until a dashboard exists. |
| `/reset-password` | none | Needs a recovery session. Shows "link not valid" when none exists. |
| `/verify-email` | none | Refreshes the session on load, shows success or guidance. |
| `/profile` | `RequireAuth` | Profile view, edit form, deactivation request. |

`RequireAuth` renders a loading state while `status === 'loading'` and does not redirect then (Requirement 2.5). When unauthenticated it navigates to `/sign-in?next=<encoded path>`; sign-in applies `safeReturnPath`.

Behavior notes:

- Sign-up and forgot-password show one fixed confirmation text for any non-error result. Supabase returns an obfuscated success for an existing email when confirmations are on, so the client shows the same text either way.
- Sign-in maps every non-network, non-rate-limit failure to `generic_sign_in`.
- After the reset or confirmation link is consumed, the client removes `code` and related params with `history.replaceState` (Requirement 12.8). Passwords and tokens are never passed to `console` or routing state.
- Auth screens use a single-column layout with `max-w-sm`, `w-full`, no fixed widths, so 320 px works.
- Each field uses `aria-describedby` for its message and `aria-invalid`. On a failed submit, React Hook Form's `shouldFocusError` moves focus to the first invalid field.
- `autocomplete`: sign-up and reset use `new-password`. Sign-in uses `email` and `current-password`.

## Data Models

### Migration `supabase/migrations/<timestamp>_profiles_auth.sql`

This is one migration. It carries the minimum slice of the ADR-004 role setup that the profile needs, because `supabase/migrations/` is empty. The later identity and tenancy spec extends the `app` schema and must not recreate these objects.

```sql
-- Roles and helpers (minimum slice of ADR-004)
CREATE SCHEMA IF NOT EXISTS app;

DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_authenticated') THEN
    CREATE ROLE app_authenticated NOLOGIN NOBYPASSRLS;
  END IF;
END $$;

CREATE FUNCTION app.current_user_id() RETURNS uuid
  LANGUAGE sql STABLE
  AS $$ SELECT nullif(current_setting('request.jwt.claims', true)::jsonb ->> 'sub', '')::uuid $$;

CREATE FUNCTION app.current_email_confirmed() RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, auth
  AS $$ SELECT u.email_confirmed_at IS NOT NULL FROM auth.users u WHERE u.id = app.current_user_id() $$;
REVOKE ALL ON FUNCTION app.current_email_confirmed() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.current_email_confirmed(), app.current_user_id() TO app_authenticated;
GRANT USAGE ON SCHEMA app TO app_authenticated;

-- profiles
CREATE TABLE public.profiles (
  id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  display_name text NOT NULL CONSTRAINT profiles_display_name_len CHECK (char_length(display_name) BETWEEN 1 AND 80),
  status text NOT NULL DEFAULT 'active' CONSTRAINT profiles_status_chk CHECK (status IN ('active','disabled')),
  is_platform_admin boolean NOT NULL DEFAULT false,
  deactivation_requested_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profiles FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.profiles FROM anon, authenticated, PUBLIC;
GRANT SELECT ON public.profiles TO app_authenticated;
GRANT INSERT (id, display_name) ON public.profiles TO app_authenticated;
GRANT UPDATE (display_name, deactivation_requested_at, updated_at) ON public.profiles TO app_authenticated;

CREATE POLICY profiles_select_own ON public.profiles FOR SELECT TO app_authenticated USING (id = app.current_user_id());
CREATE POLICY profiles_insert_own ON public.profiles FOR INSERT TO app_authenticated
  WITH CHECK (id = app.current_user_id() AND status = 'active' AND is_platform_admin = false);
CREATE POLICY profiles_update_own ON public.profiles FOR UPDATE TO app_authenticated
  USING (id = app.current_user_id()) WITH CHECK (id = app.current_user_id());

-- rate limit counters (decision P-4, extended by OI-5)
CREATE TABLE public.rate_limit_counters (
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  route text NOT NULL CONSTRAINT rate_limit_route_len CHECK (char_length(route) BETWEEN 1 AND 64),
  window_start timestamptz NOT NULL,
  count integer NOT NULL CHECK (count >= 1),
  PRIMARY KEY (user_id, route, window_start)
);
ALTER TABLE ... ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY;
REVOKE ALL FROM anon, authenticated, PUBLIC;
GRANT SELECT, INSERT, DELETE ON public.rate_limit_counters TO app_authenticated;
GRANT UPDATE (count) ON public.rate_limit_counters TO app_authenticated;
-- policies: USING / WITH CHECK (user_id = app.current_user_id()) for select, insert, update, delete
```

Notes:

- The login role `app_backend` is environment provisioning, because it carries a password that must not be committed. The migration does not create it. A documented, secret-free SQL snippet in `docs/` grants `app_authenticated` to it. Tests create it locally.
- `ON DELETE CASCADE` on `profiles.id` supports Supabase's user deletion. Financial and audit tables added later must not cascade from profiles.
- `email` is not stored in `profiles` (Requirement 5.7).
- Data minimization: `rate_limit_counters` has no IP, token, or email.
- Rollback: a down note in the migration comment drops the two tables and the three functions. Supabase CLI migrations have no automatic down step.

### Python models

`TokenClaims(user_id, email)`, `Identity(user_id, email, email_verified)`, `ProfileRow(id, display_name, status, deactivation_requested_at, created_at, email_verified)`, `AuthContext(identity, profile)`. All are frozen dataclasses. `RateDecision(allowed: bool, retry_after_s: int | None)`.

### TypeScript models

```ts
type Me = { id: string; email: string; email_verified: boolean; display_name: string; deactivation_requested: boolean; created_at: string };
type ApiErrorBody = { error: { code: string; message: string; request_id: string; details?: { loc: (string|number)[]; msg: string }[] } };
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Prework produced about 18 candidate properties. Reflection merged them: the identity-claims, algorithm, claim-rule, and metadata-ignorance checks became one acceptance property (Property 1). The uniform-401, header-malformation, and no-leak checks became one property (Property 2). Trim, length, control-character, and frontend-mirror checks became one display-name rule (Property 5). The three "extra field" rules (7.2, 7.6, 9.3) became Property 7. Rate-limit window and `Retry-After` checks became Property 10.

### Property 1: Token acceptance matches the verification rules

For any claims set, signing key, algorithm header, and clock offset, the Token_Verifier accepts the token if and only if the token is signed with the configured key and one of the configured algorithms, `iss` equals `{SUPABASE_URL}/auth/v1`, `aud` equals `authenticated`, `role` equals `authenticated`, `exp` is not more than 30 seconds in the past, `nbf` (when present) is not more than 30 seconds in the future, `sub` parses as a UUID, `email` is present, and `is_anonymous` is not true. When accepted, the returned `user_id` equals `sub` and `email` equals the claim, and the result is identical when `user_metadata`, `app_metadata`, and any custom claims are added, removed, or changed.

**Validates: Requirements 3.1, 3.2, 3.3, 3.9**

### Property 2: Every authentication failure produces one identical 401

For any request whose Authorization header is missing, not a single-space `Bearer <token>` form, or carries a token that Property 1 rejects (including `alg: none`, a disallowed algorithm, a service-role token, an unknown `kid` with an unreachable JWKS), the response has status 401, the same error code, the same message, and a body containing no token text, key ID, failing check, or exception text.

**Validates: Requirements 3.4, 3.5, 3.8, 16.4, 17.2, 17.3**

### Property 3: Logs never contain credentials or personal profile data

For any token, password-like string, display name, and email processed by a protected request, success or failure, the captured log output contains none of them as a substring, and the rejection log entry holds only a category from the fixed set and the request ID.

**Validates: Requirements 3.6, 8.7, 16.2, 16.3**

### Property 4: JWKS refresh is throttled

For any sequence of key lookups with arbitrary timestamps and `kid` values, the JwksCache performs at most one fetch in any 60 second interval, never fetches for a `kid` already cached, and returns a cached key after a failed fetch.

**Validates: Requirements 3.7, 3.8**

### Property 5: Display_Name validation is one rule shared by both layers

For any string `s`, the Backend Profile_Update_Schema and the Frontend `displayNameSchema` both accept `s` if and only if `s` is a string whose trimmed form has 1 to 80 code points and contains no Unicode `Cc` character. When accepted, the stored value is the trimmed form. For any non-string JSON value the Backend rejects it with 422.

**Validates: Requirements 7.3, 7.4, 7.8**

### Property 6: Display_Name round trip

For any valid Display_Name `s`, updating the profile to `s` and then reading the profile returns `trim(s)`.

**Validates: Requirements 7.11**

### Property 7: Forbidden fields are rejected

For any JSON object body sent to `PATCH /api/v1/me` that contains any key other than `display_name` (including `id`, `email`, `status`, `is_platform_admin`, `organization_id`, `deactivation_requested_at`, or another user's UUID value), and for any non-empty JSON object sent to `POST /api/v1/me/deactivation-request`, the response is 422 with the Error_Envelope and no stored profile changes.

**Validates: Requirements 7.2, 7.6, 9.3**

### Property 8: Profile response exposes only the allowed fields

For any stored profile row (any `status`, any `is_platform_admin`, any `deactivation_requested_at`), the serialized ProfileModel has exactly the keys `id`, `email`, `email_verified`, `display_name`, `deactivation_requested`, `created_at`, and `deactivation_requested` is true if and only if the timestamp is set.

**Validates: Requirements 6.1, 6.2**

### Property 9: Deactivation requests are idempotent

For any profile and any number n of deactivation requests (n at least 1), the stored `deactivation_requested_at` after all n calls equals the value set by the first call, every response equals the first response, and `status` remains `active`.

**Validates: Requirements 9.1, 9.2, 9.4**

### Property 10: Fixed-window rate limiting

For any sequence of request timestamps for one user and route, any limit L, and a 60 second fixed window, the k-th request inside a window is allowed if and only if k is at most L. A rejected request carries `Retry-After` equal to the whole seconds remaining to the window end, between 1 and 60. The first request in a new window is allowed. Requests with an invalid token never change any counter.

**Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5**

### Property 11: Acting identity comes only from the token

For any user ID value placed in the request body, query string, path-like headers, or custom headers of a request to the `/me` routes, the profile read or changed is the profile of the token's `sub`.

**Validates: Requirements 4.3, 5.6, 7.5, 6.3**

### Property 12: Default display name is always valid

For any email string, `default_display_name(email)` returns a string that satisfies the Property 5 rule.

**Validates: Requirements 5.4**

### Property 13: Log redaction removes sensitive values at any depth

For any nested structure of dicts, lists, and tuples containing the keys `Authorization`, `access_token`, `refresh_token`, `password`, `apikey`, or `token` (any casing) at any depth, `redact` returns a structure in which every value under those keys is `[REDACTED]` and every other value is unchanged.

**Validates: Requirements 16.1**

### Property 14: Return path is always local

For any string `p`, `safeReturnPath(p, fallback)` returns either `p` (when it starts with a single `/`, is not `//`-prefixed, contains no backslash, no control character, and resolves to the application origin) or `fallback`. The result never resolves to a different origin.

**Validates: Requirements 13.2**

### Property 15: The bearer token goes only to the API base

For any request URL, `apiFetch` adds an `Authorization` header if and only if the URL's origin equals the API base origin and its path starts with `/api/v1`.

**Validates: Requirements 13.4**

### Property 16: Frontend credential schemas match the stated rules

For any email and password strings, `signUpSchema` accepts if and only if the email is syntactically valid with at most 254 characters and the password has 12 to 72 characters (and at most 72 UTF-8 bytes, D-4). For any password and confirmation strings, `resetPasswordSchema` accepts if and only if the password satisfies the same rule and the confirmation is equal.

**Validates: Requirements 1.2, 12.4, 12.7**

### Property 17: Authentication error mapping is closed and non-revealing

For any Supabase Auth error (any code, status, and message text), `mapAuthError` returns a message key from the fixed set, the same sign-in message for every non-network, non-rate-limit error, and a result that does not contain the input message text.

**Validates: Requirements 1.5, 2.2, 11.2**

## Error Handling

| Condition | Status | Code | Notes |
|---|---|---|---|
| Missing, malformed, or invalid token | 401 | `unauthenticated` (OI-4) | One message: "Authentication required." Header `WWW-Authenticate: Bearer`. |
| Profile `status = disabled` | 403 | `account_disabled` | Message "Account is disabled." Raised after token verification, so it reveals nothing to unauthenticated callers. |
| Body validation failure | 422 | `validation_error` | `details` carry `loc` and `msg` only, per existing handler. No input echo. |
| Body over 4 KiB | 413 | `payload_too_large` | Checked before JSON decode. |
| Rate limit exceeded | 429 | `rate_limited` | `Retry-After` header, exposed through CORS. |
| Counter store unavailable | 503 | `service_unavailable` | Fails closed. |
| Database error | 500 | `internal_error` | Existing handler. No SQL text in response. |
| Settings missing or invalid | process exit | n/a | Message names variable only. Requires `SUPABASE_URL` and `JWT_ALGORITHMS`. Requires `SUPABASE_JWT_SECRET` only when `JWT_ALGORITHMS` is `HS256`. |
| JWKS unreachable, no cached key | 401 | `unauthenticated` | Logged as category `key_unavailable`. |

Existing tests that assert `unauthorized` for 401 change to `unauthenticated` with the `STATUS_CODE_MAP` update (OI-4).

Frontend handling:

| Condition | Behavior |
|---|---|
| Network error or Supabase 5xx | "Service unavailable, try again" with a retry. |
| Supabase rate limit | "Please wait before trying again." No account existence is revealed. |
| Sign-in rejection (any other) | One generic message. |
| API 401 | Refresh once, retry once, then sign out. |
| API 403 `account_disabled` | Sign out, show disabled-account message on sign-in. |
| API 403 other | Permission-denied state. |
| API 422 | Field message from `details`. |
| API 429 | "Too many requests" message, action disabled until `Retry-After` passes. |
| Query failure on profile | Error state with retry. |
| Expired or used reset link | "Link not valid" with link to request a new one. |

## Testing Strategy

### Approach

Property-based testing applies to the token rules, display-name validation, redaction, window arithmetic, JWKS cache, and the pure frontend functions. It does not apply to UI rendering, the migration, RLS, or Supabase wiring. Those use example tests, integration tests against PostgreSQL, and Playwright.

Libraries: Hypothesis (backend, already in the repository per `.hypothesis` directories) and fast-check (frontend). Each property is one property-based test with at least 100 iterations. Each test carries the comment tag `Feature: 03-authentication-profiles, Property {n}: {title}`. No property-testing code is written from scratch.

### Property tests

| Property | Layer | Approach |
|---|---|---|
| 1, 2 | Backend | Generate claim sets and mutations. Sign with a test ES256 key (and an HS256 fixture). Call `TokenVerifier.verify` for Property 1 and the HTTP route for Property 2, with `httpx.AsyncClient` against the app and an injected verifier and JWKS fetcher. |
| 3 | Backend | Capture structlog output while running success and failure requests with generated secrets. |
| 4 | Backend | Fake clock and fetcher. Generate lookup sequences. Count fetches. |
| 5, 12 | Backend and frontend | Hypothesis and fast-check generate strings including whitespace, control characters, emoji, and 80/81 code point boundaries. Compare both layers to one reference predicate stored in a shared fixture file of cases. |
| 6, 9 | Backend integration | Real PostgreSQL (the Supabase local database or a CI service container) with RLS session. Lower iteration cost by reusing one connection. |
| 7 | Backend | Generate extra keys and values. Use an in-memory fake `ProfileService` to isolate the schema layer. |
| 8 | Backend | Generate profile rows. Call the mapper. |
| 10 | Backend | Pure `evaluate_window` with an in-memory `CounterStore` for sequences. One integration example checks the SQL upsert gives the same decisions. |
| 11 | Backend | Fake service records the user ID used. Generate user IDs in request parts. |
| 13 | Backend | Generate nested structures. |
| 14, 15, 16, 17 | Frontend | fast-check generators, including `//evil.test`, `/\evil`, `javascript:`, encoded slashes, long strings, and URLs with userinfo. |

### Example and integration tests

Backend:

- Valid token for user A returns A's profile (Requirement 17.1).
- One test per rejection case listed in Requirement 17.2.
- Every non-public route returns 401 without a token. A route-table test asserts `authenticated` is a dependency of each non-public route (Requirements 4.5, 17.4).
- A malformed JSON body with a bad token returns 401, not 422 (D-3).
- No route schema in OpenAPI has a `password` field (Requirement 1.7). No source file reads `SUPABASE_SERVICE_ROLE_KEY` (Requirement 3.11).
- Cross-user tests: A cannot read or edit B through any `/me` route or body (Requirement 17.5).
- Concurrent first calls create one profile and both return 200 (Requirement 17.8).
- Database tests as `app_authenticated` with A's claims: cannot select or update B's row, cannot update `status` or `is_platform_admin`, cannot insert with a different `id`, `disabled` status, or the admin flag (Requirements 8.2 to 8.5, 17.9).
- Migration checks: RLS enabled and forced on both tables, `anon` and `authenticated` hold no privileges, constraint rejects 0 and 81 character names.
- Disabled profile returns 403 `account_disabled`.
- Settings tests for missing `SUPABASE_URL`, `JWT_ALGORITHMS`, and mixed algorithm lists.
- CORS preflight allows `Authorization` with no credentials and exposes `Retry-After`.
- Rate-limit 429 with `Retry-After`, and 503 when the store fails.

Frontend (Vitest and React Testing Library, mocked `auth-client`):

- Sign-up, sign-in, and forgot-password validation messages, pending state, and generic message text.
- Route guard loading, redirect with return path, and redirect away from auth pages.
- `apiFetch`: token attachment, refresh-and-retry once, sign-out after second 401, 429 handling with fake timers.
- Sign-out clears the Query cache and session.
- Verification notice and resend, verify-email result screen, invalid reset link.
- Deactivation dialog text and pending indicator.
- Accessibility: labels, `aria-describedby`, `aria-invalid`, focus on first invalid field (with `jest-axe` or `vitest-axe` if approved under OI-1; otherwise manual assertions).
- Console spy: no token, password, email, or session object is logged.

End to end (Playwright): one flow with a mocked Supabase Auth boundary: sign up, see the verification notice, sign in, edit the Display_Name, sign out. A second check at a 320 px viewport confirms no horizontal scroll on the auth screens. No real credentials appear.

### Quality gates

Frontend lint, TypeScript check, tests. Backend lint (ruff), type check (mypy), tests. Migration validation. Secret scanning. Dependency review for `pyjwt[crypto]`, `@supabase/supabase-js`, `httpx` (runtime), and any new shadcn/Radix packages, each recorded in `docs/DEPENDENCIES.md` with a one-line purpose (Requirement 15.1).

### Documentation deliverables

`docs/` pages for the sign-up, sign-in, reset, and verification flows, the three profile endpoints, rate limits, the local mail inbox (development simulation), and `app_backend` provisioning. Update `docs/API_PLAN.md` (new route, `unauthenticated` code), `docs/IMPLEMENTATION_HANDOFF.md` (items B1, C1, E3 and the OI-2 split), `backend/.env.example`, and `frontend/.env.example` with placeholders only.
