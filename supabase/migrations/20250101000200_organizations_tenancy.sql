-- Spec 04-organization-tenancy, task 1.1.
-- Creates organization_categories, organizations, organization_memberships, and audit_logs,
-- the tenancy helper functions, integrity triggers, the public_organizations view, forced RLS,
-- and column-level privileges for app_authenticated.
--
-- Depends on 20250101000100_profiles_auth.sql (schema app, role app_authenticated,
-- app.current_user_id(), public.profiles). Those objects are reused, not recreated.
--
-- ROLLBACK NOTE (Supabase CLI migrations have no automatic down step). To revert, run in order:
--   DROP VIEW IF EXISTS public.public_organizations;
--   DROP TABLE IF EXISTS public.audit_logs;   -- audit_logs_immutable blocks DELETE and TRUNCATE, not DROP
--   DROP TABLE IF EXISTS public.organization_memberships;
--   DROP TABLE IF EXISTS public.organizations;
--   DROP TABLE IF EXISTS public.organization_categories;
--   DROP FUNCTION IF EXISTS audit.append(text, uuid, text, uuid, text, uuid, jsonb);
--   DROP FUNCTION IF EXISTS audit.has_forbidden_key(jsonb);
--   DROP FUNCTION IF EXISTS audit.reject_secret_keys();
--   DROP FUNCTION IF EXISTS audit.reject_change();
--   DROP FUNCTION IF EXISTS app.transfer_ownership(uuid, uuid);
--   DROP FUNCTION IF EXISTS app.organizations_status_transition();
--   DROP FUNCTION IF EXISTS app.organizations_immutable();
--   DROP FUNCTION IF EXISTS app.organizations_column_guard();
--   DROP FUNCTION IF EXISTS app.memberships_owner_guard();
--   DROP FUNCTION IF EXISTS app.organizations_has_owner();
--   DROP FUNCTION IF EXISTS app.memberships_has_owner();
--   DROP FUNCTION IF EXISTS app.is_pending_creator(uuid);
--   DROP FUNCTION IF EXISTS app.is_platform_admin();
--   DROP FUNCTION IF EXISTS app.is_active_owner(uuid);
--   DROP FUNCTION IF EXISTS app.is_active_member(uuid);
--   DROP FUNCTION IF EXISTS app.is_reserved_slug(text);
--   -- Optionally, only if no later migration uses them:
--   -- DROP SCHEMA IF EXISTS audit;
--   -- DROP EXTENSION IF EXISTS citext;

CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS citext WITH SCHEMA extensions;
CREATE SCHEMA IF NOT EXISTS audit;

GRANT USAGE ON SCHEMA audit TO app_authenticated;

-- ---------------------------------------------------------------------------
-- Slug helper (used by a CHECK constraint, so it must exist before organizations)
-- The list must equal RESERVED_SLUGS in backend/app/organizations/slug.py.
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.is_reserved_slug(s text) RETURNS boolean
  LANGUAGE sql IMMUTABLE SET search_path = pg_catalog
  AS $$
    SELECT lower(s) = ANY (ARRAY[
      'admin', 'api', 'app', 'assets', 'auth', 'dashboard', 'docs', 'events',
      'forgot-password', 'health', 'help', 'joro', 'login', 'logout', 'me', 'new',
      'null', 'organizations', 'platform', 'profile', 'public', 'reset-password',
      'root', 'settings', 'sign-in', 'sign-up', 'signin', 'signup', 'static',
      'support', 'undefined', 'verify-email', 'www'
    ])
  $$;

-- ---------------------------------------------------------------------------
-- Tables
-- ---------------------------------------------------------------------------
CREATE TABLE public.organization_categories (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE CHECK (code ~ '^[a-z_]{2,30}$'),
  label text NOT NULL CHECK (char_length(btrim(label)) > 0),
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO public.organization_categories (code, label) VALUES
  ('arts', 'Arts and culture'),
  ('sports', 'Sports and recreation'),
  ('volunteer', 'Volunteer and service'),
  ('professional', 'Professional and academic'),
  ('community', 'Community'),
  ('other', 'Other')
ON CONFLICT (code) DO NOTHING;

CREATE TABLE public.organizations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug extensions.citext NOT NULL,
  name text NOT NULL,
  description text NOT NULL DEFAULT '',
  category_id uuid NOT NULL REFERENCES public.organization_categories(id),
  currency char(3) NOT NULL,
  status text NOT NULL DEFAULT 'pending',
  status_reason text NULL,
  logo_path text NULL,
  created_by uuid NOT NULL REFERENCES public.profiles(id),
  decided_by uuid NULL REFERENCES public.profiles(id),
  decided_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT organizations_slug_key UNIQUE (slug),
  -- D-4: cast to text so the regex is case-sensitive, and require the slug to be lowercase.
  CONSTRAINT organizations_slug_format CHECK (
    slug::text ~ '^[a-z0-9][a-z0-9-]{2,48}$'
    AND slug::text = lower(slug::text)
    AND NOT app.is_reserved_slug(slug::text)
  ),
  CONSTRAINT organizations_name_len CHECK (char_length(name) BETWEEN 3 AND 100),
  CONSTRAINT organizations_description_len CHECK (char_length(description) <= 1000),
  CONSTRAINT organizations_currency_fmt CHECK (currency ~ '^[A-Z]{3}$'),
  CONSTRAINT organizations_status_chk CHECK (status IN ('pending', 'approved', 'rejected', 'suspended')),
  CONSTRAINT organizations_reason_len CHECK (status_reason IS NULL OR char_length(status_reason) BETWEEN 1 AND 500)
);

CREATE INDEX organizations_status_idx ON public.organizations (status);
CREATE INDEX organizations_category_idx ON public.organizations (category_id);
CREATE INDEX organizations_creator_status_idx ON public.organizations (created_by, status);

CREATE TABLE public.organization_memberships (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES public.organizations(id) ON DELETE RESTRICT,
  user_id uuid NOT NULL REFERENCES public.profiles(id),
  status text NOT NULL DEFAULT 'pending',
  is_owner boolean NOT NULL DEFAULT false,
  requested_at timestamptz NOT NULL DEFAULT now(),
  decided_by uuid NULL REFERENCES public.profiles(id),
  decided_at timestamptz NULL,
  status_changed_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT memberships_status_chk CHECK (status IN ('pending', 'active', 'suspended', 'removed')),
  CONSTRAINT memberships_owner_active CHECK (NOT is_owner OR status = 'active'),
  CONSTRAINT memberships_org_user_key UNIQUE (organization_id, user_id),
  CONSTRAINT memberships_org_id_key UNIQUE (organization_id, id)
);

CREATE UNIQUE INDEX memberships_one_owner_idx
  ON public.organization_memberships (organization_id) WHERE is_owner;
CREATE INDEX memberships_user_status_idx ON public.organization_memberships (user_id, status);
CREATE INDEX memberships_org_status_idx ON public.organization_memberships (organization_id, status);

CREATE TABLE public.audit_logs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
  organization_id uuid NULL REFERENCES public.organizations(id) ON DELETE RESTRICT,
  actor_user_id uuid NULL REFERENCES public.profiles(id),
  actor_type text NOT NULL CHECK (actor_type IN ('user', 'platform_admin', 'system')),
  action text NOT NULL CHECK (action ~ '^[a-z_]+\.[a-z_]+$'),
  target_type text NOT NULL,
  target_id uuid NULL,
  request_id uuid NULL,
  occurred_at timestamptz NOT NULL DEFAULT now(),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (pg_column_size(metadata) <= 8192),
  CONSTRAINT audit_org_id_key UNIQUE (organization_id, id)
);

CREATE INDEX audit_logs_org_time_idx ON public.audit_logs (organization_id, occurred_at DESC);
CREATE INDEX audit_logs_org_action_time_idx ON public.audit_logs (organization_id, action, occurred_at DESC);
CREATE INDEX audit_logs_target_idx ON public.audit_logs (target_type, target_id);
CREATE INDEX audit_logs_actor_time_idx ON public.audit_logs (actor_user_id, occurred_at DESC);

-- ---------------------------------------------------------------------------
-- Helper functions. SECURITY DEFINER with a fixed search_path. They read tables with
-- forced RLS, so the owner must bypass RLS (D-11; Supabase's postgres role does).
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.is_active_member(org uuid) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT EXISTS (
      SELECT 1 FROM public.organization_memberships m
       WHERE m.organization_id = org
         AND m.user_id = app.current_user_id()
         AND m.status = 'active'
    )
  $$;

CREATE FUNCTION app.is_active_owner(org uuid) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT EXISTS (
      SELECT 1 FROM public.organization_memberships m
       WHERE m.organization_id = org
         AND m.user_id = app.current_user_id()
         AND m.status = 'active'
         AND m.is_owner
    )
  $$;

CREATE FUNCTION app.is_platform_admin() RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT COALESCE(
      (SELECT p.is_platform_admin FROM public.profiles p WHERE p.id = app.current_user_id()),
      false
    )
  $$;

-- D-5: lets the owner-membership INSERT policy check the new organization without a SELECT policy exception.
CREATE FUNCTION app.is_pending_creator(org uuid) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT EXISTS (
      SELECT 1 FROM public.organizations o
       WHERE o.id = org
         AND o.created_by = app.current_user_id()
         AND o.status = 'pending'
    )
  $$;

-- ---------------------------------------------------------------------------
-- Audit: secret-key rejection, immutability, and the single insert path
-- ---------------------------------------------------------------------------
CREATE FUNCTION audit.has_forbidden_key(j jsonb) RETURNS boolean
  LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog
  AS $$
DECLARE
  k text;
  v jsonb;
BEGIN
  IF j IS NULL THEN
    RETURN false;
  END IF;
  IF jsonb_typeof(j) = 'object' THEN
    FOR k, v IN SELECT * FROM jsonb_each(j) LOOP
      IF lower(k) IN ('token', 'password', 'secret', 'signed_url', 'authorization')
         OR audit.has_forbidden_key(v) THEN
        RETURN true;
      END IF;
    END LOOP;
  ELSIF jsonb_typeof(j) = 'array' THEN
    FOR v IN SELECT * FROM jsonb_array_elements(j) LOOP
      IF audit.has_forbidden_key(v) THEN
        RETURN true;
      END IF;
    END LOOP;
  END IF;
  RETURN false;
END
$$;

CREATE FUNCTION audit.reject_secret_keys() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog, audit
  AS $$
BEGIN
  IF audit.has_forbidden_key(NEW.metadata) THEN
    RAISE EXCEPTION 'audit metadata contains a forbidden key' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE FUNCTION audit.reject_change() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  RAISE EXCEPTION 'audit_logs is append-only' USING ERRCODE = '42501';
END
$$;

CREATE TRIGGER audit_logs_no_secret_keys
  BEFORE INSERT ON public.audit_logs
  FOR EACH ROW EXECUTE FUNCTION audit.reject_secret_keys();

CREATE TRIGGER audit_logs_immutable_row
  BEFORE UPDATE OR DELETE ON public.audit_logs
  FOR EACH ROW EXECUTE FUNCTION audit.reject_change();

CREATE TRIGGER audit_logs_immutable_truncate
  BEFORE TRUNCATE ON public.audit_logs
  FOR EACH STATEMENT EXECUTE FUNCTION audit.reject_change();

-- The actor comes from the verified claims, never from an argument.
CREATE FUNCTION audit.append(
  action text,
  org uuid,
  target_type text,
  target_id uuid,
  actor_type text,
  request_id uuid,
  metadata jsonb
) RETURNS uuid
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  actor uuid := app.current_user_id();
  resolved_type text;
  new_id uuid;
BEGIN
  IF actor IS NULL THEN
    RAISE EXCEPTION 'audit.append requires an authenticated caller' USING ERRCODE = '42501';
  END IF;
  IF actor_type NOT IN ('user', 'platform_admin') THEN
    RAISE EXCEPTION 'invalid audit actor type' USING ERRCODE = '22023';
  END IF;
  IF org IS NOT NULL AND NOT (app.is_active_member(org) OR app.is_platform_admin()) THEN
    RAISE EXCEPTION 'caller cannot write audit rows for this organization' USING ERRCODE = '42501';
  END IF;
  resolved_type := CASE
    WHEN actor_type = 'platform_admin' AND app.is_platform_admin() THEN 'platform_admin'
    ELSE 'user'
  END;
  INSERT INTO public.audit_logs
    (organization_id, actor_user_id, actor_type, action, target_type, target_id, request_id, metadata)
  VALUES
    (org, actor, resolved_type, action, target_type, target_id, request_id, COALESCE(metadata, '{}'::jsonb))
  RETURNING id INTO new_id;
  RETURN new_id;
END
$$;

-- ---------------------------------------------------------------------------
-- organizations triggers
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.organizations_status_transition() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
       (OLD.status = 'pending' AND NEW.status IN ('approved', 'rejected'))
    OR (OLD.status = 'approved' AND NEW.status = 'suspended')
    OR (OLD.status = 'suspended' AND NEW.status = 'approved')
  ) THEN
    RAISE EXCEPTION 'status transition % to % is not permitted', OLD.status, NEW.status
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER organizations_status_transition
  BEFORE UPDATE OF status ON public.organizations
  FOR EACH ROW EXECUTE FUNCTION app.organizations_status_transition();

CREATE FUNCTION app.organizations_immutable() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF NEW.slug IS DISTINCT FROM OLD.slug
     OR NEW.created_by IS DISTINCT FROM OLD.created_by
     OR NEW.currency IS DISTINCT FROM OLD.currency THEN
    RAISE EXCEPTION 'slug, created_by, and currency are immutable' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER organizations_immutable
  BEFORE UPDATE ON public.organizations
  FOR EACH ROW EXECUTE FUNCTION app.organizations_immutable();

-- Not SECURITY DEFINER: current_user must be the caller's role.
CREATE FUNCTION app.organizations_column_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF current_user = 'app_authenticated' THEN
    IF (NEW.status, NEW.status_reason, NEW.decided_by, NEW.decided_at)
       IS DISTINCT FROM (OLD.status, OLD.status_reason, OLD.decided_by, OLD.decided_at) THEN
      IF NOT app.is_platform_admin() THEN
        RAISE EXCEPTION 'only a platform administrator can change status fields' USING ERRCODE = '42501';
      END IF;
    END IF;
    IF (NEW.name, NEW.description, NEW.logo_path)
       IS DISTINCT FROM (OLD.name, OLD.description, OLD.logo_path) THEN
      IF NOT (OLD.status = 'approved' AND app.is_active_owner(OLD.id)) THEN
        RAISE EXCEPTION 'only the owner of an approved organization can change these fields'
          USING ERRCODE = '42501';
      END IF;
    END IF;
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER organizations_column_guard
  BEFORE UPDATE ON public.organizations
  FOR EACH ROW EXECUTE FUNCTION app.organizations_column_guard();

-- ---------------------------------------------------------------------------
-- organization_memberships triggers
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.memberships_owner_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.is_owner THEN
      RAISE EXCEPTION 'the owner membership cannot be deleted' USING ERRCODE = '23514';
    END IF;
    RETURN OLD;
  END IF;
  IF NEW.is_owner IS DISTINCT FROM OLD.is_owner
     AND COALESCE(current_setting('app.ownership_change', true), '') <> 'on' THEN
    RAISE EXCEPTION 'is_owner can change only through app.transfer_ownership' USING ERRCODE = '42501';
  END IF;
  IF OLD.is_owner AND NEW.is_owner AND NEW.status <> 'active' THEN
    RAISE EXCEPTION 'the owner membership must stay active' USING ERRCODE = '23514';
  END IF;
  IF OLD.is_owner AND NEW.status <> 'active' THEN
    RAISE EXCEPTION 'the owner membership must stay active' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER memberships_owner_guard
  BEFORE UPDATE OR DELETE ON public.organization_memberships
  FOR EACH ROW EXECUTE FUNCTION app.memberships_owner_guard();

-- Deferred owner checks. SECURITY DEFINER so RLS does not hide the owner row at commit.
CREATE FUNCTION app.organizations_has_owner() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM public.organization_memberships m
     WHERE m.organization_id = NEW.id AND m.is_owner AND m.status = 'active'
  ) THEN
    RAISE EXCEPTION 'organization % has no active owner membership', NEW.id USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END
$$;

CREATE FUNCTION app.memberships_has_owner() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.organizations o WHERE o.id = OLD.organization_id)
     AND NOT EXISTS (
       SELECT 1 FROM public.organization_memberships m
        WHERE m.organization_id = OLD.organization_id AND m.is_owner AND m.status = 'active'
     ) THEN
    RAISE EXCEPTION 'organization % has no active owner membership', OLD.organization_id
      USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END
$$;

CREATE CONSTRAINT TRIGGER organizations_has_owner
  AFTER INSERT ON public.organizations
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.organizations_has_owner();

CREATE CONSTRAINT TRIGGER memberships_has_owner
  AFTER UPDATE OR DELETE ON public.organization_memberships
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.memberships_has_owner();

-- ---------------------------------------------------------------------------
-- Ownership transfer. The only path that may change is_owner.
-- Errors: 42501 = forbidden; P0001 with message organization_not_operational or invalid_transfer_target.
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.transfer_ownership(org uuid, new_owner uuid) RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  org_status text;
BEGIN
  IF caller IS NULL THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;

  PERFORM 1 FROM public.organization_memberships m
   WHERE m.organization_id = org
   ORDER BY m.id
     FOR UPDATE;

  IF NOT EXISTS (
    SELECT 1 FROM public.organization_memberships m
     WHERE m.organization_id = org AND m.user_id = caller AND m.status = 'active' AND m.is_owner
  ) THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;

  SELECT o.status INTO org_status FROM public.organizations o WHERE o.id = org;
  IF org_status IS DISTINCT FROM 'approved' THEN
    RAISE EXCEPTION 'organization_not_operational' USING ERRCODE = 'P0001';
  END IF;

  IF new_owner IS NULL OR new_owner = caller OR NOT EXISTS (
    SELECT 1 FROM public.organization_memberships m
     WHERE m.organization_id = org AND m.user_id = new_owner AND m.status = 'active'
  ) THEN
    RAISE EXCEPTION 'invalid_transfer_target' USING ERRCODE = 'P0001';
  END IF;

  PERFORM set_config('app.ownership_change', 'on', true);
  UPDATE public.organization_memberships SET is_owner = false
   WHERE organization_id = org AND user_id = caller;
  UPDATE public.organization_memberships SET is_owner = true
   WHERE organization_id = org AND user_id = new_owner;
  PERFORM set_config('app.ownership_change', 'off', true);

  PERFORM audit.append(
    'organization.ownership_transferred', org, 'organization', org, 'user', NULL,
    jsonb_build_object('previous_owner_user_id', caller, 'new_owner_user_id', new_owner)
  );
END
$$;

-- ---------------------------------------------------------------------------
-- Public view. Owned by the migration owner, not security_invoker (D-10, D-11).
-- ---------------------------------------------------------------------------
CREATE VIEW public.public_organizations AS
  SELECT o.slug::text AS slug,
         o.name,
         o.description,
         c.code AS category_code,
         c.label AS category_label,
         o.logo_path
    FROM public.organizations o
    JOIN public.organization_categories c ON c.id = o.category_id
   WHERE o.status = 'approved';

-- ---------------------------------------------------------------------------
-- RLS
-- ---------------------------------------------------------------------------
ALTER TABLE public.organization_categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_categories FORCE ROW LEVEL SECURITY;
ALTER TABLE public.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organizations FORCE ROW LEVEL SECURITY;
ALTER TABLE public.organization_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_memberships FORCE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs FORCE ROW LEVEL SECURITY;

CREATE POLICY organization_categories_select ON public.organization_categories
  FOR SELECT TO app_authenticated
  USING (true);

CREATE POLICY organizations_select ON public.organizations
  FOR SELECT TO app_authenticated
  USING (app.is_active_member(id) OR app.is_platform_admin());

CREATE POLICY organizations_insert ON public.organizations
  FOR INSERT TO app_authenticated
  WITH CHECK (created_by = app.current_user_id() AND status = 'pending');

-- The column guard trigger separates administrator columns from owner columns.
CREATE POLICY organizations_update ON public.organizations
  FOR UPDATE TO app_authenticated
  USING (app.is_platform_admin() OR app.is_active_owner(id))
  WITH CHECK (app.is_platform_admin() OR app.is_active_owner(id));

CREATE POLICY organization_memberships_select ON public.organization_memberships
  FOR SELECT TO app_authenticated
  USING (user_id = app.current_user_id() OR app.is_active_member(organization_id));

CREATE POLICY organization_memberships_insert_owner ON public.organization_memberships
  FOR INSERT TO app_authenticated
  WITH CHECK (
    user_id = app.current_user_id()
    AND is_owner
    AND status = 'active'
    AND app.is_pending_creator(organization_id)
  );

CREATE POLICY audit_logs_select ON public.audit_logs
  FOR SELECT TO app_authenticated
  USING (
    app.is_platform_admin()
    OR (organization_id IS NOT NULL AND app.is_active_owner(organization_id))
  );

-- ---------------------------------------------------------------------------
-- Privileges
-- ---------------------------------------------------------------------------
REVOKE ALL ON public.organization_categories, public.organizations,
  public.organization_memberships, public.audit_logs, public.public_organizations
  FROM anon, authenticated, PUBLIC;

GRANT SELECT ON public.organization_categories, public.organizations,
  public.organization_memberships, public.audit_logs TO app_authenticated;
GRANT SELECT ON public.public_organizations TO app_authenticated;

GRANT INSERT (id, slug, name, description, category_id, currency, status, created_by)
  ON public.organizations TO app_authenticated;
GRANT UPDATE (name, description, status, status_reason, decided_by, decided_at, updated_at)
  ON public.organizations TO app_authenticated;
GRANT INSERT (id, organization_id, user_id, status, is_owner)
  ON public.organization_memberships TO app_authenticated;
-- No INSERT, UPDATE, or DELETE on audit_logs, and no DELETE or TRUNCATE on any table above.

REVOKE ALL ON FUNCTION
  app.is_reserved_slug(text),
  app.is_active_member(uuid),
  app.is_active_owner(uuid),
  app.is_platform_admin(),
  app.is_pending_creator(uuid),
  app.transfer_ownership(uuid, uuid),
  audit.append(text, uuid, text, uuid, text, uuid, jsonb)
  FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION
  app.is_reserved_slug(text),
  app.is_active_member(uuid),
  app.is_active_owner(uuid),
  app.is_platform_admin(),
  app.is_pending_creator(uuid),
  app.transfer_ownership(uuid, uuid),
  audit.append(text, uuid, text, uuid, text, uuid, jsonb)
  TO app_authenticated;
