# Production Deployment

Backend on Render (free plan), database and Auth on hosted Supabase, frontend on Netlify. Nothing here asks you to put a secret in a file or in chat. Replace `<...>` placeholders yourself. `<netlify-url>` is your Netlify site URL, for example `https://my-joro.netlify.app` (no trailing slash, no path).

## 1. Backend on Render

Files: `render.yaml` (repository root), `backend/requirements.txt` (exported from `uv.lock`, Python 3.12).

Blueprint route: Render dashboard > New > Blueprint > pick this repository and branch. Render reads `render.yaml` and asks for the three `sync: false` values.

Manual route (New > Web Service), exact settings:

| Setting | Value |
|---|---|
| Runtime | Python 3 |
| Plan | Free |
| Root Directory | `backend` |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'` |
| Health Check Path | `/health/live` |
| `PYTHON_VERSION` | `3.12.8` |

- `/health/live` answers without touching the database, so Render does not restart the service during a database blip. `/health/ready` runs `SELECT 1` and returns 503 when the database is unreachable. Use it for the smoke test and external monitoring.
- `--proxy-headers --forwarded-allow-ips='*'` makes the per-IP rate limits see the real client address instead of Render's proxy.
- The free plan sleeps after 15 minutes idle. The first request afterwards takes about a minute.
- Refresh `requirements.txt` after changing dependencies: `uv export --frozen --no-dev --no-hashes --no-emit-project -o backend/requirements.txt`.

## 2. Environment variables

Backend (Render > Environment). Names and values:

| Name | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | secret, built in section 3, step 7 |
| `ALLOWED_ORIGINS` | `<netlify-url>` (comma-separated if you add more; production requires `https://`) |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `JWT_ALGORITHMS` | `ES256,RS256` (current Supabase projects sign with JWKS keys) |
| `LOG_LEVEL` | `INFO` (optional) |
| `RATE_LIMIT_WRITE_PER_MINUTE`, `RATE_LIMIT_READ_PER_MINUTE`, `RATE_LIMIT_SCAN_PER_MINUTE` | optional, defaults 10, 120, 120 |
| `SUPABASE_JWT_SECRET` | only if the project still uses the legacy shared secret, with `JWT_ALGORITHMS=HS256` |
| `PYTHON_VERSION` | `3.12.8` (Render setting, not read by the app) |

Netlify (Site configuration > Environment variables, then trigger a new deploy, because Vite bakes them in at build time):

| Name | Value |
|---|---|
| `VITE_API_BASE_URL` | `https://<service>.onrender.com` (no `/api/v1`) |
| `VITE_USE_DEMO_DATA` | `false` |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | unchanged (publishable key only) |

## 3. Apply migrations to hosted Supabase

Apply all five files, in this order, once:

1. `20250101000100_profiles_auth.sql`
2. `20250101000200_organizations_tenancy.sql`
3. `20250101000300_membership_rbac.sql`
4. `20250101000400_events_registration_attendance.sql`
5. `20250101000500_guest_registration_dashboard.sql`

Steps:

1. Open Supabase > your project > Connect. Copy the **Session pooler** connection string (port 5432, user `postgres.<project-ref>`). Keep it for steps 2 to 4. Do not paste it anywhere else.
2. Apply the migrations with the Supabase CLI from the repository root. The CLI prompts for the database password and never writes it to a file:
   ```powershell
   supabase login
   supabase link --project-ref <project-ref>
   supabase db push
   ```
   No CLI? Open Supabase > SQL Editor and run the five files above in order, one per query. Stop at the first error and fix it before continuing.
3. Create the login role without a password in any file. In the SQL Editor run:
   ```sql
   CREATE ROLE app_backend LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
   GRANT app_authenticated TO app_backend;
   ```
4. Set its password at a prompt. Generate the password into the clipboard (letters and digits only, so it needs no URL encoding), then use `psql` with the session pooler string from step 1:
   ```powershell
   python -c "import secrets;print(secrets.token_hex(24))" | Set-Clipboard
   psql "postgresql://postgres.<project-ref>@<pooler-host>:5432/postgres" -c "\password app_backend"
   ```
   Paste at the hidden prompt (it asks twice). psql asks for the `postgres` password first. If `psql` is not installed, run `ALTER ROLE app_backend PASSWORD '<paste>';` in the SQL Editor instead and then clear the editor history for that query.
5. Verify (SQL Editor). Expected: `app_backend` with `rolsuper = false`, `rolbypassrls = false`, `is_member = true`, and forced RLS on the tenant tables:
   ```sql
   SELECT c.relname, c.relrowsecurity AS rls, c.relforcerowsecurity AS forced_rls
     FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind = 'r' ORDER BY c.relname;
   SELECT rolname, rolsuper, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname IN ('app_backend', 'app_authenticated');
   SELECT pg_has_role('app_backend', 'app_authenticated', 'member') AS is_member;
   ```
   Every tenant table in `public` must show `rls = true` and `forced_rls = true`. Tables that are global by design (such as `organization_categories`, `permissions`, `profiles`) may differ. List any `false` row and compare it with `docs/DATABASE_SCHEMA.md` before going live.
6. Choose the pooler host: Supabase > Connect > **Transaction pooler** (port 6543). It looks like `aws-0-<region>.pooler.supabase.com`.
7. Build `DATABASE_URL`. The user is `app_backend.<project-ref>` (the pooler needs the project suffix). The scheme must be `postgresql+asyncpg://`:
   ```
   postgresql+asyncpg://app_backend.<project-ref>:<password>@<pooler-host>:6543/postgres
   ```
   Paste the clipboard password in place of `<password>` directly in the Render environment field. Prepared statements are already disabled in `app/db/engine.py`, as the transaction pooler requires.
8. Redeploy on Render, then run the smoke test (section 7 of this guide, `README.md` deployment section).

## 4. Supabase Auth production settings

Supabase > Authentication > URL Configuration:

| Setting | Value |
|---|---|
| Site URL | `<netlify-url>` |
| Redirect URLs | `<netlify-url>/**` and, for local work, `http://localhost:5173/**` |

The app returns to `/verify-email` after confirmation and to the reset-password screen after a reset. Both sit under the wildcard.

Email confirmation. The built-in Supabase mailer is for testing only. It sends a few emails per hour, so signup confirmation fails for most users. Choose one:

**(a) Custom SMTP (recommended).** Create a Resend or Brevo free account, verify a sender domain or address, and create an SMTP credential. In Supabase > Authentication > Emails > SMTP Settings, enable custom SMTP and enter host, port, user, password, and sender. Enter the credential only in the Supabase dashboard. Keep "Confirm email" on. Trade-off: real verification and a working password reset, but it needs a verified sender (Resend needs a domain you own for arbitrary recipients; Brevo can send from a verified single address) and free tiers cap daily volume.

**(b) Turn "Confirm email" off for the demo.** Supabase > Authentication > Sign In / Providers > Email > disable "Confirm email". Signup signs the user in immediately, so the demo needs no mailbox. Trade-off: anyone can sign up with an email address they do not own, the app's "verified email" signal is meaningless, and password reset still needs working email. Use it only for a short demo with synthetic data, and switch back before real users arrive.

Both options are recorded in `docs/KNOWN_LIMITATIONS.md`.

## 5. First Platform Administrator

Platform Administrator is the database flag `profiles.is_platform_admin`. It cannot be set through the API or a token claim.

1. Sign up in the deployed app with the administrator's email and confirm it (or use option (b) above).
2. Sign in once. The first authenticated call creates the `profiles` row.
3. In the Supabase SQL Editor (runs as the database owner), run, replacing the email:
   ```sql
   UPDATE public.profiles SET is_platform_admin = true
    WHERE id = (SELECT id FROM auth.users WHERE email = '<admin-email>')
   RETURNING id, is_platform_admin;
   ```
   It must return exactly one row. Zero rows means step 2 was skipped.
4. Sign out and in. The administrator screens now appear and the API authorizes the user from the database flag.
5. Use a dedicated email with a strong password and keep the number of administrators small. To remove access, set the flag back to `false`.

## 6. Seed synthetic data (optional)

`backend/scripts/seed_demo.py` adds two organizations and three published events. It uses the database-owner connection (session pooler, port 5432), not `app_backend`:

```powershell
cd backend
$env:SEED_DATABASE_URL = Read-Host "Owner database URL"   # typed at the prompt, not stored
$env:ENVIRONMENT = "local"
.venv\Scripts\python scripts/seed_demo.py
```

The script exits with an error when `ENVIRONMENT=production` unless `ALLOW_PRODUCTION_SEED=yes` is also set. Close the shell afterwards. Seed owners have no password and cannot sign in.

## 7. Smoke test

```powershell
python backend/scripts/smoke_test.py https://<service>.onrender.com
```
