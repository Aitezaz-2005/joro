-- Test-only bootstrap for a PLAIN PostgreSQL server (not a Supabase stack).
--
-- A local Supabase stack (`supabase start`, then `supabase db reset`) already provides everything
-- below, so do NOT run this file against it. Use this file only to prepare a scratch database on a
-- stock PostgreSQL 15+ server. It creates the minimum the Joro migrations expect from Supabase:
--   * roles `anon` and `authenticated` (the migrations revoke privileges from them)
--   * schema `auth` with a minimal `auth.users` (profiles reference it)
--   * schema `extensions` (citext lives there)
--
-- `backend/scripts/setup_test_db.py` runs this file and then every migration in order.

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
    CREATE ROLE anon NOLOGIN NOINHERIT;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
    CREATE ROLE authenticated NOLOGIN NOINHERIT;
  END IF;
END
$$;

CREATE SCHEMA IF NOT EXISTS auth;
CREATE SCHEMA IF NOT EXISTS extensions;

CREATE TABLE IF NOT EXISTS auth.users (
  id uuid PRIMARY KEY,
  email text,
  email_confirmed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
