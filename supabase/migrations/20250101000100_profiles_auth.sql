-- Spec 03-authentication-profiles, task 3.1.
-- Creates the app schema slice needed for profiles (ADR-004 minimum), the global
-- profiles table, and rate_limit_counters.
--
-- The login role app_backend is NOT created here. It carries a password and is
-- provisioned per environment, then granted app_authenticated (see docs/).
--
-- ROLLBACK NOTE (Supabase CLI migrations have no automatic down step). To revert, run:
--   DROP TABLE IF EXISTS public.rate_limit_counters;
--   DROP TABLE IF EXISTS public.profiles;
--   DROP FUNCTION IF EXISTS app.current_email_confirmed();
--   DROP FUNCTION IF EXISTS app.current_user_id();
--   -- Optionally, only if no later migration uses them:
--   -- REVOKE USAGE ON SCHEMA app FROM app_authenticated;
--   -- DROP ROLE IF EXISTS app_authenticated;
--   -- DROP SCHEMA IF EXISTS app;

-- Roles and helpers
CREATE SCHEMA IF NOT EXISTS app;

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_authenticated') THEN
    CREATE ROLE app_authenticated NOLOGIN NOBYPASSRLS;
  END IF;
END
$$;

CREATE FUNCTION app.current_user_id() RETURNS uuid
  LANGUAGE sql STABLE
  AS $$ SELECT nullif(current_setting('request.jwt.claims', true)::jsonb ->> 'sub', '')::uuid $$;

CREATE FUNCTION app.current_email_confirmed() RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, auth
  AS $$ SELECT u.email_confirmed_at IS NOT NULL FROM auth.users u WHERE u.id = app.current_user_id() $$;

REVOKE ALL ON FUNCTION app.current_email_confirmed() FROM PUBLIC;
GRANT USAGE ON SCHEMA app TO app_authenticated;
GRANT EXECUTE ON FUNCTION app.current_email_confirmed(), app.current_user_id() TO app_authenticated;

-- profiles
CREATE TABLE public.profiles (
  id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  display_name text NOT NULL
    CONSTRAINT profiles_display_name_len CHECK (char_length(display_name) BETWEEN 1 AND 80),
  status text NOT NULL DEFAULT 'active'
    CONSTRAINT profiles_status_chk CHECK (status IN ('active', 'disabled')),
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
-- status and is_platform_admin are deliberately excluded from UPDATE.
GRANT UPDATE (display_name, deactivation_requested_at, updated_at) ON public.profiles TO app_authenticated;

CREATE POLICY profiles_select_own ON public.profiles
  FOR SELECT TO app_authenticated
  USING (id = app.current_user_id());

CREATE POLICY profiles_insert_own ON public.profiles
  FOR INSERT TO app_authenticated
  WITH CHECK (id = app.current_user_id() AND status = 'active' AND is_platform_admin = false);

CREATE POLICY profiles_update_own ON public.profiles
  FOR UPDATE TO app_authenticated
  USING (id = app.current_user_id())
  WITH CHECK (id = app.current_user_id());

-- rate_limit_counters (decision P-4). Stores only user_id, route, window_start, count.
CREATE TABLE public.rate_limit_counters (
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  route text NOT NULL
    CONSTRAINT rate_limit_route_len CHECK (char_length(route) BETWEEN 1 AND 64),
  window_start timestamptz NOT NULL,
  count integer NOT NULL CHECK (count >= 1),
  PRIMARY KEY (user_id, route, window_start)
);

ALTER TABLE public.rate_limit_counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rate_limit_counters FORCE ROW LEVEL SECURITY;

REVOKE ALL ON public.rate_limit_counters FROM anon, authenticated, PUBLIC;
GRANT SELECT, INSERT, DELETE ON public.rate_limit_counters TO app_authenticated;
GRANT UPDATE (count) ON public.rate_limit_counters TO app_authenticated;

CREATE POLICY rate_limit_counters_select_own ON public.rate_limit_counters
  FOR SELECT TO app_authenticated
  USING (user_id = app.current_user_id());

CREATE POLICY rate_limit_counters_insert_own ON public.rate_limit_counters
  FOR INSERT TO app_authenticated
  WITH CHECK (user_id = app.current_user_id());

CREATE POLICY rate_limit_counters_update_own ON public.rate_limit_counters
  FOR UPDATE TO app_authenticated
  USING (user_id = app.current_user_id())
  WITH CHECK (user_id = app.current_user_id());

CREATE POLICY rate_limit_counters_delete_own ON public.rate_limit_counters
  FOR DELETE TO app_authenticated
  USING (user_id = app.current_user_id());
