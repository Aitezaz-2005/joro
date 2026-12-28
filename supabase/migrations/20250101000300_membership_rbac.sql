-- Spec 05-membership-rbac, task 1.1.
-- Extends organization_memberships (six statuses, joined_at, transition guard) and audit_logs
-- (subject_user_id, audit.append_internal). Later tasks append the RBAC tables, seeds, and functions.
--
-- Depends on 20250101000100_profiles_auth.sql and 20250101000200_organizations_tenancy.sql.
-- Neither applied migration is edited.
--
-- ROLLBACK NOTE (Supabase CLI migrations have no automatic down step). To revert this task's
-- objects, run in order (and revert any later section of this file first):
--   DROP FUNCTION IF EXISTS audit.append_internal(text, uuid, text, uuid, uuid, uuid, jsonb);
--   DROP INDEX IF EXISTS public.audit_logs_subject_idx;
--   ALTER TABLE public.audit_logs DROP COLUMN IF EXISTS subject_user_id;
--   DROP TRIGGER IF EXISTS memberships_transition_guard ON public.organization_memberships;
--   DROP TRIGGER IF EXISTS memberships_set_joined_at ON public.organization_memberships;
--   DROP FUNCTION IF EXISTS app.memberships_transition_guard();
--   DROP FUNCTION IF EXISTS app.memberships_set_joined_at();
--   DROP FUNCTION IF EXISTS app.next_membership_status(text, text);
--   DROP INDEX IF EXISTS public.memberships_org_status_changed_idx;
--   ALTER TABLE public.organization_memberships DROP COLUMN IF EXISTS joined_at;
--   -- Only if no row holds 'rejected' or 'left' (otherwise first move those rows to 'removed'):
--   ALTER TABLE public.organization_memberships DROP CONSTRAINT memberships_status_chk;
--   ALTER TABLE public.organization_memberships ADD CONSTRAINT memberships_status_chk
--     CHECK (status IN ('pending', 'active', 'suspended', 'removed'));

-- ---------------------------------------------------------------------------
-- Step 1. organization_memberships: six statuses and joined_at
-- ---------------------------------------------------------------------------
ALTER TABLE public.organization_memberships DROP CONSTRAINT memberships_status_chk;
ALTER TABLE public.organization_memberships ADD CONSTRAINT memberships_status_chk
  CHECK (status IN ('pending', 'active', 'rejected', 'suspended', 'left', 'removed'));

ALTER TABLE public.organization_memberships ADD COLUMN joined_at timestamptz NULL;

-- Backfill before the triggers below exist.
UPDATE public.organization_memberships
   SET joined_at = COALESCE(decided_at, created_at)
 WHERE status = 'active' AND joined_at IS NULL;

CREATE INDEX memberships_org_status_changed_idx
  ON public.organization_memberships (organization_id, status, status_changed_at DESC);

-- State table. Returns NULL when the (current status, decision) pair is illegal.
-- Decisions: apply (reapply), approve, reject, suspend, reinstate, remove, leave, accept.
CREATE FUNCTION app.next_membership_status(current_status text, decision text) RETURNS text
  LANGUAGE sql IMMUTABLE SET search_path = pg_catalog
  AS $$
    SELECT CASE
      WHEN decision = 'apply'     AND current_status IN ('rejected', 'left')   THEN 'pending'
      WHEN decision = 'approve'   AND current_status = 'pending'               THEN 'active'
      WHEN decision = 'reject'    AND current_status = 'pending'               THEN 'rejected'
      WHEN decision = 'suspend'   AND current_status = 'active'                THEN 'suspended'
      WHEN decision = 'reinstate' AND current_status = 'suspended'             THEN 'active'
      WHEN decision = 'remove'    AND current_status IN ('active', 'suspended') THEN 'removed'
      WHEN decision = 'leave'     AND current_status = 'active'                THEN 'left'
      WHEN decision = 'accept'    AND current_status IN ('pending', 'rejected', 'left', 'removed')
                                                                               THEN 'active'
      ELSE NULL
    END
  $$;

-- Backstop: only pairs of the state table may change a status. Not SECURITY DEFINER.
-- Fires after memberships_owner_guard (alphabetical), so an owner error is reported first.
CREATE FUNCTION app.memberships_transition_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog, app
  AS $$
BEGIN
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    IF NOT EXISTS (
      SELECT 1
        FROM unnest(ARRAY['apply', 'approve', 'reject', 'suspend', 'reinstate',
                          'remove', 'leave', 'accept']) AS d(decision)
       WHERE app.next_membership_status(OLD.status, d.decision) = NEW.status
    ) THEN
      RAISE EXCEPTION 'membership status transition % to % is not permitted', OLD.status, NEW.status
        USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER memberships_transition_guard
  BEFORE UPDATE OF status ON public.organization_memberships
  FOR EACH ROW EXECUTE FUNCTION app.memberships_transition_guard();

-- joined_at is set when a row becomes active from pending, rejected, left, or removed,
-- and on an active insert. Reinstatement (suspended to active) keeps the old value.
CREATE FUNCTION app.memberships_set_joined_at() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status = 'active' AND NEW.joined_at IS NULL THEN
      NEW.joined_at := now();
    END IF;
  ELSIF NEW.status = 'active'
        AND OLD.status IN ('pending', 'rejected', 'left', 'removed') THEN
    NEW.joined_at := now();
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER memberships_set_joined_at
  BEFORE INSERT OR UPDATE ON public.organization_memberships
  FOR EACH ROW EXECUTE FUNCTION app.memberships_set_joined_at();

-- No new privileges on organization_memberships: joined_at is read through the existing
-- table SELECT grant, and app_authenticated gets no new UPDATE column privilege.

-- ---------------------------------------------------------------------------
-- Step 2. audit_logs: subject_user_id and audit.append_internal
-- ---------------------------------------------------------------------------
ALTER TABLE public.audit_logs ADD COLUMN subject_user_id uuid NULL REFERENCES public.profiles(id);

CREATE INDEX audit_logs_subject_idx
  ON public.audit_logs (organization_id, subject_user_id, seq DESC)
  WHERE subject_user_id IS NOT NULL;

-- Internal audit writer for the SECURITY DEFINER membership functions. The actor is derived from
-- the verified claims, never from an argument. It skips the active-member check of audit.append
-- because an applicant or invitee is not yet a member. The immutability triggers, the secret-key
-- trigger, and the 8 KB cap on audit_logs apply unchanged. Not granted to any API role.
CREATE FUNCTION audit.append_internal(
  action text,
  org uuid,
  target_type text,
  target_id uuid,
  subject uuid,
  request_id uuid,
  metadata jsonb
) RETURNS uuid
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  actor uuid := app.current_user_id();
  new_id uuid;
BEGIN
  IF actor IS NULL THEN
    RAISE EXCEPTION 'audit.append_internal requires an authenticated caller' USING ERRCODE = '42501';
  END IF;
  INSERT INTO public.audit_logs
    (organization_id, actor_user_id, actor_type, action, target_type, target_id,
     subject_user_id, request_id, metadata)
  VALUES
    (org, actor, 'user', action, target_type, target_id,
     subject, request_id, COALESCE(metadata, '{}'::jsonb))
  RETURNING id INTO new_id;
  RETURN new_id;
END
$$;

REVOKE ALL ON FUNCTION audit.append_internal(text, uuid, text, uuid, uuid, uuid, jsonb)
  FROM PUBLIC, anon, authenticated, app_authenticated;

REVOKE ALL ON FUNCTION
  app.next_membership_status(text, text),
  app.memberships_transition_guard(),
  app.memberships_set_joined_at()
  FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION app.next_membership_status(text, text) TO app_authenticated;

-- ===========================================================================
-- Spec 05-membership-rbac, task 1.2.
-- New tables, guard triggers, RLS, grants, catalog and template seeds, backfill.
--
-- ROLLBACK NOTE for this section (run before the rollback steps at the top of the file):
--   DROP TRIGGER IF EXISTS organizations_seed_roles ON public.organizations;
--   DROP FUNCTION IF EXISTS app.organizations_seed_roles();
--   DROP FUNCTION IF EXISTS app.seed_role_templates(uuid);
--   DROP TABLE IF EXISTS public.organization_invitation_roles, public.organization_invitations,
--     public.membership_roles, public.role_permissions, public.organization_roles,
--     public.permissions;
--   DROP FUNCTION IF EXISTS app.can_see_membership_roles(uuid, uuid);
--   DROP FUNCTION IF EXISTS app.has_permission(uuid, text);
--   DROP FUNCTION IF EXISTS app.my_permission_codes(uuid);
--   DROP FUNCTION IF EXISTS app.roles_owner_locked(), app.role_permissions_owner_locked(),
--     app.membership_roles_guard(), app.invitation_roles_guard();
-- Dropping the tables discards every role, assignment, and invitation.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- Step 3. New tables
-- ---------------------------------------------------------------------------
CREATE TABLE public.permissions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL,
  description text NOT NULL,
  area text NOT NULL,
  is_enforced boolean NOT NULL,
  sort_order smallint NOT NULL,
  CONSTRAINT permissions_code_key UNIQUE (code),
  CONSTRAINT permissions_sort_order_key UNIQUE (sort_order),
  CONSTRAINT permissions_code_fmt CHECK (code ~ '^[a-z_]+(\.[a-z_]+)+$'),
  CONSTRAINT permissions_description_not_empty CHECK (char_length(btrim(description)) > 0),
  CONSTRAINT permissions_area_chk CHECK (area IN (
    'organization', 'membership', 'team', 'roles', 'events', 'registrations',
    'payments', 'attendance', 'finance', 'documents', 'announcements', 'audit'))
);

CREATE TABLE public.organization_roles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES public.organizations(id) ON DELETE RESTRICT,
  name text NOT NULL,
  description text NOT NULL DEFAULT '',
  template_key text NULL,
  is_owner_role boolean NOT NULL DEFAULT false,
  created_by uuid NULL REFERENCES public.profiles(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT organization_roles_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT organization_roles_name_len CHECK (char_length(btrim(name)) BETWEEN 2 AND 50),
  CONSTRAINT organization_roles_description_len CHECK (char_length(description) <= 200),
  CONSTRAINT organization_roles_template_chk CHECK (
    template_key IS NULL
    OR template_key IN ('owner', 'administrator', 'treasurer', 'event_manager', 'member')),
  CONSTRAINT organization_roles_owner_flag CHECK (is_owner_role = (template_key IS NOT DISTINCT FROM 'owner'))
);

CREATE UNIQUE INDEX organization_roles_name_key
  ON public.organization_roles (organization_id, lower(name));
CREATE UNIQUE INDEX organization_roles_template_key_idx
  ON public.organization_roles (organization_id, template_key) WHERE template_key IS NOT NULL;
CREATE UNIQUE INDEX organization_roles_one_owner_role_idx
  ON public.organization_roles (organization_id) WHERE is_owner_role;

CREATE TABLE public.role_permissions (
  organization_id uuid NOT NULL,
  role_id uuid NOT NULL,
  permission_id uuid NOT NULL REFERENCES public.permissions(id),
  PRIMARY KEY (organization_id, role_id, permission_id),
  CONSTRAINT role_permissions_role_fk FOREIGN KEY (organization_id, role_id)
    REFERENCES public.organization_roles (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX role_permissions_permission_idx ON public.role_permissions (permission_id);

CREATE TABLE public.membership_roles (
  organization_id uuid NOT NULL,
  membership_id uuid NOT NULL,
  role_id uuid NOT NULL,
  assigned_by uuid NOT NULL REFERENCES public.profiles(id),
  assigned_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, membership_id, role_id),
  CONSTRAINT membership_roles_membership_fk FOREIGN KEY (organization_id, membership_id)
    REFERENCES public.organization_memberships (organization_id, id),
  CONSTRAINT membership_roles_role_fk FOREIGN KEY (organization_id, role_id)
    REFERENCES public.organization_roles (organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX membership_roles_role_idx ON public.membership_roles (organization_id, role_id);

CREATE TABLE public.organization_invitations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES public.organizations(id) ON DELETE RESTRICT,
  email extensions.citext NOT NULL,
  token_hash char(64) NOT NULL,
  status text NOT NULL DEFAULT 'pending',
  invited_by uuid NOT NULL REFERENCES public.profiles(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  accepted_by uuid NULL REFERENCES public.profiles(id),
  accepted_at timestamptz NULL,
  revoked_by uuid NULL REFERENCES public.profiles(id),
  revoked_at timestamptz NULL,
  CONSTRAINT organization_invitations_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT organization_invitations_token_hash_key UNIQUE (token_hash),
  CONSTRAINT organization_invitations_token_hash_fmt CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  CONSTRAINT organization_invitations_email_chk CHECK (
    char_length(email::text) <= 254 AND email::text ~ '^[^@]+@[^@]+$'),
  CONSTRAINT organization_invitations_status_chk CHECK (status IN ('pending', 'accepted', 'revoked', 'expired')),
  CONSTRAINT organization_invitations_expiry_chk CHECK (
    expires_at > created_at AND expires_at <= created_at + interval '7 days'),
  CONSTRAINT organization_invitations_accepted_chk CHECK (
    (status = 'accepted') = (accepted_by IS NOT NULL AND accepted_at IS NOT NULL)
    AND ((accepted_by IS NULL) = (accepted_at IS NULL))),
  CONSTRAINT organization_invitations_revoked_chk CHECK (
    (status = 'revoked') = (revoked_by IS NOT NULL AND revoked_at IS NOT NULL)
    AND ((revoked_by IS NULL) = (revoked_at IS NULL)))
);
CREATE UNIQUE INDEX organization_invitations_pending_email_key
  ON public.organization_invitations (organization_id, email) WHERE status = 'pending';
CREATE INDEX organization_invitations_org_status_idx
  ON public.organization_invitations (organization_id, status, created_at DESC);

CREATE TABLE public.organization_invitation_roles (
  organization_id uuid NOT NULL,
  invitation_id uuid NOT NULL,
  role_id uuid NOT NULL,
  PRIMARY KEY (organization_id, invitation_id, role_id),
  CONSTRAINT invitation_roles_invitation_fk FOREIGN KEY (organization_id, invitation_id)
    REFERENCES public.organization_invitations (organization_id, id) ON DELETE CASCADE,
  CONSTRAINT invitation_roles_role_fk FOREIGN KEY (organization_id, role_id)
    REFERENCES public.organization_roles (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX invitation_roles_role_idx ON public.organization_invitation_roles (organization_id, role_id);

-- ---------------------------------------------------------------------------
-- Guard triggers (not SECURITY DEFINER)
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.roles_owner_locked() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF OLD.is_owner_role THEN
    RAISE EXCEPTION 'the owner role is locked' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER roles_owner_locked
  BEFORE UPDATE OR DELETE ON public.organization_roles
  FOR EACH ROW EXECUTE FUNCTION app.roles_owner_locked();

-- Only app.seed_role_templates sets app.role_seed to 'on' (transaction-local).
CREATE FUNCTION app.role_permissions_owner_locked() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog, public
  AS $$
DECLARE
  target_org uuid;
  target_role uuid;
BEGIN
  IF TG_OP = 'INSERT' THEN
    target_org := NEW.organization_id;
    target_role := NEW.role_id;
  ELSE
    target_org := OLD.organization_id;
    target_role := OLD.role_id;
  END IF;
  IF coalesce(current_setting('app.role_seed', true), 'off') <> 'on'
     AND EXISTS (SELECT 1 FROM public.organization_roles r
                  WHERE r.organization_id = target_org AND r.id = target_role AND r.is_owner_role) THEN
    RAISE EXCEPTION 'the owner role permissions are locked' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER role_permissions_owner_locked
  BEFORE INSERT OR UPDATE OR DELETE ON public.role_permissions
  FOR EACH ROW EXECUTE FUNCTION app.role_permissions_owner_locked();

CREATE FUNCTION app.membership_roles_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog, public
  AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.organization_roles r
              WHERE r.organization_id = NEW.organization_id AND r.id = NEW.role_id
                AND r.is_owner_role) THEN
    RAISE EXCEPTION 'the owner role cannot be assigned' USING ERRCODE = '23514';
  END IF;
  IF EXISTS (SELECT 1 FROM public.organization_memberships m
              WHERE m.organization_id = NEW.organization_id AND m.id = NEW.membership_id
                AND m.is_owner) THEN
    RAISE EXCEPTION 'the owner cannot hold roles' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER membership_roles_guard
  BEFORE INSERT ON public.membership_roles
  FOR EACH ROW EXECUTE FUNCTION app.membership_roles_guard();

CREATE FUNCTION app.invitation_roles_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog, public
  AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.organization_roles r
              WHERE r.organization_id = NEW.organization_id AND r.id = NEW.role_id
                AND r.is_owner_role) THEN
    RAISE EXCEPTION 'the owner role cannot be invited' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER invitation_roles_guard
  BEFORE INSERT ON public.organization_invitation_roles
  FOR EACH ROW EXECUTE FUNCTION app.invitation_roles_guard();

-- ---------------------------------------------------------------------------
-- RLS helpers. The two permission functions are needed by the policies below, so they are
-- created here (CREATE OR REPLACE keeps the later helper task idempotent).
-- Owner: every catalog code. Others: union of the codes of their roles. Empty unless active.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION app.my_permission_codes(org uuid) RETURNS text[]
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT COALESCE((
      SELECT CASE
        WHEN m.is_owner THEN
          (SELECT array_agg(p.code ORDER BY p.sort_order) FROM public.permissions p)
        ELSE
          (SELECT array_agg(DISTINCT p.code)
             FROM public.membership_roles mr
             JOIN public.role_permissions rp
               ON rp.organization_id = mr.organization_id AND rp.role_id = mr.role_id
             JOIN public.permissions p ON p.id = rp.permission_id
            WHERE mr.organization_id = m.organization_id AND mr.membership_id = m.id)
      END
        FROM public.organization_memberships m
       WHERE m.organization_id = org
         AND m.user_id = app.current_user_id()
         AND m.status = 'active'
    ), ARRAY[]::text[])
  $$;

CREATE OR REPLACE FUNCTION app.has_permission(org uuid, code text) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT code = ANY (app.my_permission_codes(org))
  $$;

-- Own active membership, or members.view, or roles.manage.
CREATE FUNCTION app.can_see_membership_roles(org uuid, membership uuid) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT EXISTS (
             SELECT 1 FROM public.organization_memberships m
              WHERE m.organization_id = org AND m.id = membership
                AND m.user_id = app.current_user_id() AND m.status = 'active')
        OR app.has_permission(org, 'members.view')
        OR app.has_permission(org, 'roles.manage')
  $$;

-- ---------------------------------------------------------------------------
-- RLS and privileges: SELECT only. No INSERT, UPDATE, or DELETE policy exists.
-- ---------------------------------------------------------------------------
ALTER TABLE public.permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.permissions FORCE ROW LEVEL SECURITY;
ALTER TABLE public.organization_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_roles FORCE ROW LEVEL SECURITY;
ALTER TABLE public.role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.role_permissions FORCE ROW LEVEL SECURITY;
ALTER TABLE public.membership_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.membership_roles FORCE ROW LEVEL SECURITY;
ALTER TABLE public.organization_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_invitations FORCE ROW LEVEL SECURITY;
ALTER TABLE public.organization_invitation_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_invitation_roles FORCE ROW LEVEL SECURITY;

CREATE POLICY permissions_select ON public.permissions
  FOR SELECT TO app_authenticated
  USING (true);

CREATE POLICY organization_roles_select ON public.organization_roles
  FOR SELECT TO app_authenticated
  USING (app.is_active_member(organization_id));

CREATE POLICY role_permissions_select ON public.role_permissions
  FOR SELECT TO app_authenticated
  USING (app.is_active_member(organization_id));

CREATE POLICY membership_roles_select ON public.membership_roles
  FOR SELECT TO app_authenticated
  USING (app.can_see_membership_roles(organization_id, membership_id));

CREATE POLICY organization_invitations_select ON public.organization_invitations
  FOR SELECT TO app_authenticated
  USING (app.has_permission(organization_id, 'team.invite'));

CREATE POLICY organization_invitation_roles_select ON public.organization_invitation_roles
  FOR SELECT TO app_authenticated
  USING (app.has_permission(organization_id, 'team.invite'));

REVOKE ALL ON public.permissions, public.organization_roles, public.role_permissions,
  public.membership_roles, public.organization_invitations, public.organization_invitation_roles
  FROM PUBLIC, anon, authenticated;

GRANT SELECT ON public.permissions, public.organization_roles, public.role_permissions,
  public.membership_roles, public.organization_invitation_roles TO app_authenticated;

-- token_hash is deliberately left out of the column list.
GRANT SELECT (id, organization_id, email, status, invited_by, created_at, expires_at,
              accepted_by, accepted_at, revoked_by, revoked_at)
  ON public.organization_invitations TO app_authenticated;

REVOKE ALL ON FUNCTION
  app.roles_owner_locked(),
  app.role_permissions_owner_locked(),
  app.membership_roles_guard(),
  app.invitation_roles_guard(),
  app.my_permission_codes(uuid),
  app.has_permission(uuid, text),
  app.can_see_membership_roles(uuid, uuid)
  FROM PUBLIC, anon, authenticated;

-- Policies call these as the invoking role.
GRANT EXECUTE ON FUNCTION
  app.my_permission_codes(uuid),
  app.has_permission(uuid, text),
  app.can_see_membership_roles(uuid, uuid)
  TO app_authenticated;

-- ---------------------------------------------------------------------------
-- Step 4. Seeds: permission catalog (21 codes) and role templates
-- ---------------------------------------------------------------------------
INSERT INTO public.permissions (code, description, area, is_enforced, sort_order) VALUES
  ('org.settings.manage',       'Edit organization profile',               'organization',  false,  1),
  ('members.view',              'List members and applications',           'membership',    true,   2),
  ('members.manage',            'Approve, reject, suspend, reinstate, and remove members', 'membership', true, 3),
  ('team.invite',               'Create, list, and revoke invitations',    'team',          true,   4),
  ('roles.manage',              'Create, edit, and delete roles, and assign and revoke them', 'roles', true, 5),
  ('events.manage',             'Create and edit events',                  'events',        false,  6),
  ('events.publish',            'Publish an event',                        'events',        false,  7),
  ('registrations.view',        'List event registrations',                'registrations', false,  8),
  ('payments.verify',           'Verify payment proofs',                   'payments',      false,  9),
  ('attendance.scan',           'Scan tickets',                            'attendance',    false, 10),
  ('attendance.view',           'View attendance',                         'attendance',    false, 11),
  ('attendance.reverse',        'Reverse a check-in',                      'attendance',    false, 12),
  ('finance.view',              'View the cashbook',                       'finance',       false, 13),
  ('finance.record',            'Create income and expense entries',       'finance',       false, 14),
  ('finance.approve_expense',   'Approve or reject an expense',            'finance',       false, 15),
  ('finance.adjust',            'Create adjustment entries',               'finance',       false, 16),
  ('documents.upload',          'Upload documents',                        'documents',     false, 17),
  ('documents.manage',          'Archive documents and change access level', 'documents',   false, 18),
  ('documents.view_restricted', 'View restricted documents',               'documents',     false, 19),
  ('announcements.manage',      'Create and archive announcements',        'announcements', false, 20),
  ('audit.view',                'Read the audit log',                      'audit',         false, 21);

-- Creates the five template roles and their grants for one organization. Idempotent: a template
-- that already exists is left untouched, including any edits to its grants. Writes no audit row.
CREATE FUNCTION app.seed_role_templates(org uuid) RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
DECLARE
  t record;
  rid uuid;
BEGIN
  PERFORM set_config('app.role_seed', 'on', true);
  FOR t IN
    SELECT * FROM (VALUES
      ('owner', 'Owner', 'Controls the organization workspace.', true, NULL::text[]),
      ('administrator', 'Administrator', 'Manages daily operations.', false, NULL::text[]),
      ('treasurer', 'Treasurer', 'Handles payments and the cashbook.', false,
        ARRAY['payments.verify', 'finance.view', 'finance.record', 'finance.adjust',
              'documents.upload', 'documents.view_restricted']),
      ('event_manager', 'Event Manager', 'Runs events and attendance.', false,
        ARRAY['members.view', 'events.manage', 'events.publish', 'registrations.view',
              'attendance.scan', 'attendance.view', 'documents.upload', 'announcements.manage']),
      ('member', 'Member', 'No extra permissions.', false, ARRAY[]::text[])
    ) AS v(template_key, name, description, is_owner_role, codes)
  LOOP
    rid := NULL;
    INSERT INTO public.organization_roles
      (organization_id, name, description, template_key, is_owner_role)
    VALUES (org, t.name, t.description, t.template_key, t.is_owner_role)
    ON CONFLICT DO NOTHING
    RETURNING id INTO rid;
    CONTINUE WHEN rid IS NULL;
    INSERT INTO public.role_permissions (organization_id, role_id, permission_id)
    SELECT org, rid, p.id
      FROM public.permissions p
     WHERE t.codes IS NULL OR p.code = ANY (t.codes)
    ON CONFLICT DO NOTHING;
  END LOOP;
  PERFORM set_config('app.role_seed', 'off', true);
END
$$;

CREATE FUNCTION app.organizations_seed_roles() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  PERFORM app.seed_role_templates(NEW.id);
  RETURN NEW;
END
$$;

CREATE TRIGGER organizations_seed_roles
  AFTER INSERT ON public.organizations
  FOR EACH ROW EXECUTE FUNCTION app.organizations_seed_roles();

REVOKE ALL ON FUNCTION app.seed_role_templates(uuid), app.organizations_seed_roles()
  FROM PUBLIC, anon, authenticated, app_authenticated;

-- Backfill for organizations that exist before this migration. No audit rows.
DO $$
DECLARE
  o record;
BEGIN
  FOR o IN SELECT id FROM public.organizations LOOP
    PERFORM app.seed_role_templates(o.id);
  END LOOP;
END
$$;

-- ===========================================================================
-- Spec 05-membership-rbac, task 1.3.
-- Permission helpers and the SECURITY DEFINER functions. Every mutating function takes the
-- membership lock first, then checks the organization status and the caller's permission under
-- that lock, then writes the change and its audit row through audit.append_internal.
--
-- ROLLBACK NOTE for this section (run before the section 1.2 rollback steps):
--   DROP FUNCTION IF EXISTS
--     app.apply_for_membership(text, uuid), app.decide_membership(uuid, uuid, text, uuid),
--     app.leave_organization(uuid, uuid), app.set_membership_roles(uuid, uuid, uuid[], uuid),
--     app.create_role(uuid, text, text, text[], uuid),
--     app.update_role(uuid, uuid, text, text, text[], uuid),
--     app.delete_role(uuid, uuid, uuid),
--     app.create_invitation(uuid, text, uuid[], text, uuid),
--     app.revoke_invitation(uuid, uuid, uuid), app.accept_invitation(text, uuid),
--     app.list_members(uuid, text, boolean, integer, integer),
--     app.member_directory(uuid, integer, integer), app.my_applications(),
--     app.inviter_still_allowed(uuid, uuid), app.require_permission(uuid, text),
--     app.require_operational(uuid), app.lock_membership_set(uuid), app.org_is_approved(uuid),
--     app.caller_can_grant(uuid, text[]), app.role_codes(uuid, uuid),
--     app.codes_of_membership(uuid, uuid), app.raise_membership_conflict(text);
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- Internal helpers (not granted to app_authenticated; called by the definer functions below)
-- ---------------------------------------------------------------------------

-- Codes the target membership holds. Owner: every catalog code. Others: union of the codes of
-- their roles regardless of status, so that reinstating or removing a suspended member is
-- checked against the privileges the member would hold.
CREATE FUNCTION app.codes_of_membership(org uuid, membership uuid) RETURNS text[]
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT COALESCE((
      SELECT CASE
        WHEN m.is_owner THEN
          (SELECT array_agg(p.code ORDER BY p.sort_order) FROM public.permissions p)
        ELSE
          (SELECT array_agg(DISTINCT p.code)
             FROM public.membership_roles mr
             JOIN public.role_permissions rp
               ON rp.organization_id = mr.organization_id AND rp.role_id = mr.role_id
             JOIN public.permissions p ON p.id = rp.permission_id
            WHERE mr.organization_id = m.organization_id AND mr.membership_id = m.id)
      END
        FROM public.organization_memberships m
       WHERE m.organization_id = org AND m.id = membership
    ), ARRAY[]::text[])
  $$;

CREATE FUNCTION app.role_codes(org uuid, role uuid) RETURNS text[]
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT COALESCE(array_agg(p.code ORDER BY p.sort_order), ARRAY[]::text[])
      FROM public.role_permissions rp
      JOIN public.permissions p ON p.id = rp.permission_id
     WHERE rp.organization_id = org AND rp.role_id = role
  $$;

-- The caller is the active owner, or holds every code in the list.
CREATE FUNCTION app.caller_can_grant(org uuid, codes text[]) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT EXISTS (
             SELECT 1 FROM public.organization_memberships m
              WHERE m.organization_id = org AND m.user_id = app.current_user_id()
                AND m.status = 'active' AND m.is_owner)
        OR COALESCE(codes, ARRAY[]::text[]) <@ app.my_permission_codes(org)
  $$;

CREATE FUNCTION app.org_is_approved(org uuid) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
    SELECT EXISTS (SELECT 1 FROM public.organizations o WHERE o.id = org AND o.status = 'approved')
  $$;

-- The single lock order shared by every function and by app.transfer_ownership.
CREATE FUNCTION app.lock_membership_set(org uuid) RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  PERFORM 1 FROM public.organization_memberships m
   WHERE m.organization_id = org
   ORDER BY m.id
     FOR UPDATE;
END
$$;

CREATE FUNCTION app.require_operational(org uuid) RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  IF app.current_user_id() IS NULL THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;
  IF NOT app.org_is_approved(org) THEN
    RAISE EXCEPTION 'organization_not_operational' USING ERRCODE = 'P0001';
  END IF;
END
$$;

CREATE FUNCTION app.require_permission(org uuid, code text) RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  IF app.current_user_id() IS NULL OR NOT app.has_permission(org, code) THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;
END
$$;

-- The inviter still has an active membership and is the owner or holds every code of every
-- invited role. Evaluated against the inviter, not the caller.
CREATE FUNCTION app.inviter_still_allowed(org uuid, invitation uuid) RETURNS boolean
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
DECLARE
  inviter public.organization_memberships%ROWTYPE;
  inviter_codes text[];
BEGIN
  SELECT m.* INTO inviter
    FROM public.organization_invitations i
    JOIN public.organization_memberships m
      ON m.organization_id = i.organization_id AND m.user_id = i.invited_by
   WHERE i.organization_id = org AND i.id = invitation;
  IF NOT FOUND OR inviter.status <> 'active' THEN
    RETURN false;
  END IF;
  IF inviter.is_owner THEN
    RETURN true;
  END IF;
  inviter_codes := app.codes_of_membership(org, inviter.id);
  RETURN NOT EXISTS (
    SELECT 1
      FROM public.organization_invitation_roles ir
     WHERE ir.organization_id = org AND ir.invitation_id = invitation
       AND NOT (app.role_codes(org, ir.role_id) <@ inviter_codes)
  );
END
$$;

-- Raises the 409 that matches an existing membership status for apply and accept.
CREATE FUNCTION app.raise_membership_conflict(current_status text) RETURNS void
  LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog
  AS $$
BEGIN
  CASE current_status
    WHEN 'pending'   THEN RAISE EXCEPTION 'application_pending' USING ERRCODE = 'P0001';
    WHEN 'active'    THEN RAISE EXCEPTION 'already_member' USING ERRCODE = 'P0001';
    WHEN 'suspended' THEN RAISE EXCEPTION 'membership_suspended' USING ERRCODE = 'P0001';
    WHEN 'removed'   THEN RAISE EXCEPTION 'membership_removed' USING ERRCODE = 'P0001';
    ELSE RAISE EXCEPTION 'invalid_transition' USING ERRCODE = 'P0001';
  END CASE;
END
$$;

-- ---------------------------------------------------------------------------
-- Membership functions
-- ---------------------------------------------------------------------------

CREATE FUNCTION app.apply_for_membership(slug text, request_id uuid)
  RETURNS TABLE (membership_id uuid, status text)
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_column
DECLARE
  caller uuid := app.current_user_id();
  org uuid;
  prev text;
  mid uuid;
BEGIN
  IF caller IS NULL THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;
  SELECT o.id INTO org
    FROM public.organizations o
   WHERE o.slug::text = lower(btrim(apply_for_membership.slug)) AND o.status = 'approved';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;

  -- Locks only the caller's own row. Concurrent applications by one user serialize on it.
  SELECT m.status INTO prev
    FROM public.organization_memberships m
   WHERE m.organization_id = org AND m.user_id = caller
     FOR UPDATE;
  IF FOUND AND prev NOT IN ('rejected', 'left') THEN
    PERFORM app.raise_membership_conflict(prev);
  END IF;

  INSERT INTO public.organization_memberships AS m (organization_id, user_id, status)
  VALUES (org, caller, 'pending')
  ON CONFLICT (organization_id, user_id) DO UPDATE
     SET status = 'pending', requested_at = now(), decided_by = NULL, decided_at = NULL,
         status_changed_at = now()
   WHERE m.status IN ('rejected', 'left')
  RETURNING m.id INTO mid;
  IF mid IS NULL THEN
    -- A concurrent insert won the race: report the status it left behind.
    SELECT m.status INTO prev
      FROM public.organization_memberships m
     WHERE m.organization_id = org AND m.user_id = caller;
    PERFORM app.raise_membership_conflict(prev);
  END IF;

  PERFORM audit.append_internal('membership.requested', org, 'membership', mid, caller,
            request_id, jsonb_build_object('previous_status', prev, 'reapplied', prev IS NOT NULL));
  RETURN QUERY SELECT mid, 'pending'::text;
END
$$;

CREATE FUNCTION app.decide_membership(org uuid, membership uuid, decision text, request_id uuid)
  RETURNS text
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  target public.organization_memberships%ROWTYPE;
  new_status text;
  cleared uuid[];
BEGIN
  PERFORM app.lock_membership_set(org);
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'members.manage');

  IF decision IS NULL OR decision NOT IN ('approve', 'reject', 'suspend', 'reinstate', 'remove') THEN
    RAISE EXCEPTION 'invalid_transition' USING ERRCODE = 'P0001';
  END IF;

  SELECT m.* INTO target
    FROM public.organization_memberships m
   WHERE m.organization_id = org AND m.id = membership;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF target.user_id = caller THEN
    RAISE EXCEPTION 'self_change_not_allowed' USING ERRCODE = 'P0001';
  END IF;
  IF target.is_owner AND decision IN ('suspend', 'remove') THEN
    RAISE EXCEPTION 'owner_protected' USING ERRCODE = 'P0001';
  END IF;

  new_status := app.next_membership_status(target.status, decision);
  IF new_status IS NULL THEN
    RAISE EXCEPTION 'invalid_transition' USING ERRCODE = 'P0001';
  END IF;

  IF decision IN ('suspend', 'reinstate', 'remove')
     AND NOT app.caller_can_grant(org, app.codes_of_membership(org, target.id)) THEN
    RAISE EXCEPTION 'escalation_not_allowed' USING ERRCODE = 'P0001';
  END IF;

  IF decision IN ('reject', 'remove') THEN
    WITH d AS (
      DELETE FROM public.membership_roles mr
       WHERE mr.organization_id = org AND mr.membership_id = target.id
      RETURNING mr.role_id)
    SELECT COALESCE(array_agg(d.role_id ORDER BY d.role_id), ARRAY[]::uuid[]) INTO cleared FROM d;
  END IF;

  UPDATE public.organization_memberships m
     SET status = new_status, decided_by = caller, decided_at = now(), status_changed_at = now()
   WHERE m.organization_id = org AND m.id = target.id;

  PERFORM audit.append_internal(
    'membership.' || CASE decision
                       WHEN 'approve'   THEN 'approved'
                       WHEN 'reject'    THEN 'rejected'
                       WHEN 'suspend'   THEN 'suspended'
                       WHEN 'reinstate' THEN 'reinstated'
                       ELSE 'removed'
                     END,
    org, 'membership', target.id, target.user_id, request_id,
    jsonb_build_object('previous_status', target.status, 'new_status', new_status,
                       'cleared_role_ids', to_jsonb(COALESCE(cleared, ARRAY[]::uuid[]))));
  RETURN new_status;
END
$$;

CREATE FUNCTION app.leave_organization(org uuid, request_id uuid) RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  mem public.organization_memberships%ROWTYPE;
  cleared uuid[];
BEGIN
  PERFORM app.lock_membership_set(org);
  PERFORM app.require_operational(org);

  SELECT m.* INTO mem
    FROM public.organization_memberships m
   WHERE m.organization_id = org AND m.user_id = caller AND m.status = 'active';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF mem.is_owner THEN
    RAISE EXCEPTION 'owner_protected' USING ERRCODE = 'P0001';
  END IF;

  WITH d AS (
    DELETE FROM public.membership_roles mr
     WHERE mr.organization_id = org AND mr.membership_id = mem.id
    RETURNING mr.role_id)
  SELECT COALESCE(array_agg(d.role_id ORDER BY d.role_id), ARRAY[]::uuid[]) INTO cleared FROM d;

  UPDATE public.organization_memberships m
     SET status = 'left', status_changed_at = now()
   WHERE m.organization_id = org AND m.id = mem.id;

  PERFORM audit.append_internal('membership.left', org, 'membership', mem.id, caller, request_id,
            jsonb_build_object('previous_status', mem.status,
                               'cleared_role_ids', to_jsonb(cleared)));
END
$$;

CREATE FUNCTION app.set_membership_roles(org uuid, membership uuid, role_ids uuid[], request_id uuid)
  RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  target public.organization_memberships%ROWTYPE;
  desired uuid[];
  current_ids uuid[];
  added uuid[];
  removed uuid[];
  rid uuid;
BEGIN
  PERFORM app.lock_membership_set(org);
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'roles.manage');

  SELECT m.* INTO target
    FROM public.organization_memberships m
   WHERE m.organization_id = org AND m.id = membership;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF target.user_id = caller THEN
    RAISE EXCEPTION 'self_change_not_allowed' USING ERRCODE = 'P0001';
  END IF;
  IF target.status <> 'active' THEN
    RAISE EXCEPTION 'membership_not_active' USING ERRCODE = 'P0001';
  END IF;
  IF target.is_owner THEN
    RAISE EXCEPTION 'owner_cannot_hold_roles' USING ERRCODE = 'P0001';
  END IF;

  desired := ARRAY(SELECT DISTINCT d FROM unnest(COALESCE(role_ids, ARRAY[]::uuid[])) AS d);
  IF (SELECT count(*) FROM public.organization_roles r
       WHERE r.organization_id = org AND r.id = ANY (desired)) <> cardinality(desired) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM public.organization_roles r
              WHERE r.organization_id = org AND r.id = ANY (desired) AND r.is_owner_role) THEN
    RAISE EXCEPTION 'role_locked' USING ERRCODE = 'P0001';
  END IF;

  current_ids := ARRAY(SELECT mr.role_id FROM public.membership_roles mr
                        WHERE mr.organization_id = org AND mr.membership_id = target.id);
  added := ARRAY(SELECT unnest(desired) EXCEPT SELECT unnest(current_ids));
  removed := ARRAY(SELECT unnest(current_ids) EXCEPT SELECT unnest(desired));

  FOREACH rid IN ARRAY (added || removed) LOOP
    IF NOT app.caller_can_grant(org, app.role_codes(org, rid)) THEN
      RAISE EXCEPTION 'escalation_not_allowed' USING ERRCODE = 'P0001';
    END IF;
  END LOOP;

  FOREACH rid IN ARRAY removed LOOP
    DELETE FROM public.membership_roles mr
     WHERE mr.organization_id = org AND mr.membership_id = target.id AND mr.role_id = rid;
    PERFORM audit.append_internal('membership.role_revoked', org, 'membership', target.id,
              target.user_id, request_id, jsonb_build_object('role_id', rid));
  END LOOP;
  FOREACH rid IN ARRAY added LOOP
    INSERT INTO public.membership_roles (organization_id, membership_id, role_id, assigned_by)
    VALUES (org, target.id, rid, caller);
    PERFORM audit.append_internal('membership.role_assigned', org, 'membership', target.id,
              target.user_id, request_id, jsonb_build_object('role_id', rid));
  END LOOP;
END
$$;

-- ---------------------------------------------------------------------------
-- Role functions
-- ---------------------------------------------------------------------------

CREATE FUNCTION app.create_role(org uuid, name text, description text, codes text[], request_id uuid)
  RETURNS uuid
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  clean_name text := btrim(name);
  wanted text[];
  rid uuid;
BEGIN
  PERFORM app.lock_membership_set(org);
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'roles.manage');

  wanted := ARRAY(SELECT DISTINCT c FROM unnest(COALESCE(codes, ARRAY[]::text[])) AS c ORDER BY c);
  IF (SELECT count(*) FROM public.permissions p WHERE p.code = ANY (wanted)) <> cardinality(wanted) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF NOT app.caller_can_grant(org, wanted) THEN
    RAISE EXCEPTION 'escalation_not_allowed' USING ERRCODE = 'P0001';
  END IF;
  IF (SELECT count(*) FROM public.organization_roles r WHERE r.organization_id = org) >= 25 THEN
    RAISE EXCEPTION 'role_limit_reached' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM public.organization_roles r
              WHERE r.organization_id = org AND lower(r.name) = lower(clean_name)) THEN
    RAISE EXCEPTION 'role_name_taken' USING ERRCODE = 'P0001';
  END IF;

  INSERT INTO public.organization_roles (organization_id, name, description, created_by)
  VALUES (org, clean_name, COALESCE(description, ''), caller)
  RETURNING id INTO rid;

  INSERT INTO public.role_permissions (organization_id, role_id, permission_id)
  SELECT org, rid, p.id FROM public.permissions p WHERE p.code = ANY (wanted);

  PERFORM audit.append_internal('role.created', org, 'role', rid, NULL, request_id,
            jsonb_build_object('role_id', rid, 'permission_codes', to_jsonb(wanted)));
  RETURN rid;
END
$$;

-- A NULL name, description, or codes argument leaves that part unchanged.
CREATE FUNCTION app.update_role(org uuid, role_id uuid, name text, description text,
                                codes text[], request_id uuid)
  RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  role_row public.organization_roles%ROWTYPE;
  clean_name text := btrim(name);
  current_codes text[];
  wanted text[];
  added text[];
  removed text[];
  renamed boolean := false;
BEGIN
  PERFORM app.lock_membership_set(org);
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'roles.manage');

  SELECT r.* INTO role_row
    FROM public.organization_roles r
   WHERE r.organization_id = org AND r.id = role_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF role_row.is_owner_role THEN
    RAISE EXCEPTION 'role_locked' USING ERRCODE = 'P0001';
  END IF;

  current_codes := app.role_codes(org, role_id);
  IF codes IS NULL THEN
    wanted := current_codes;
  ELSE
    wanted := ARRAY(SELECT DISTINCT c FROM unnest(codes) AS c ORDER BY c);
    IF (SELECT count(*) FROM public.permissions p WHERE p.code = ANY (wanted)) <> cardinality(wanted) THEN
      RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
    END IF;
  END IF;
  added := ARRAY(SELECT unnest(wanted) EXCEPT SELECT unnest(current_codes));
  removed := ARRAY(SELECT unnest(current_codes) EXCEPT SELECT unnest(wanted));

  IF NOT app.caller_can_grant(org, current_codes || added) THEN
    RAISE EXCEPTION 'escalation_not_allowed' USING ERRCODE = 'P0001';
  END IF;

  IF clean_name IS NOT NULL AND clean_name <> role_row.name THEN
    IF EXISTS (SELECT 1 FROM public.organization_roles r
                WHERE r.organization_id = org AND r.id <> role_id
                  AND lower(r.name) = lower(clean_name)) THEN
      RAISE EXCEPTION 'role_name_taken' USING ERRCODE = 'P0001';
    END IF;
    renamed := true;
  END IF;

  UPDATE public.organization_roles r
     SET name = COALESCE(clean_name, r.name),
         description = COALESCE(description, r.description),
         updated_at = now()
   WHERE r.organization_id = org AND r.id = role_id;

  DELETE FROM public.role_permissions rp
   USING public.permissions p
   WHERE rp.organization_id = org AND rp.role_id = role_id
     AND p.id = rp.permission_id AND p.code = ANY (removed);
  INSERT INTO public.role_permissions (organization_id, role_id, permission_id)
  SELECT org, role_id, p.id FROM public.permissions p WHERE p.code = ANY (added);

  PERFORM audit.append_internal('role.updated', org, 'role', role_id, NULL, request_id,
            jsonb_build_object('role_id', role_id, 'renamed', renamed,
                               'added_codes', to_jsonb(added), 'removed_codes', to_jsonb(removed)));
END
$$;

CREATE FUNCTION app.delete_role(org uuid, role_id uuid, request_id uuid) RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  role_row public.organization_roles%ROWTYPE;
  affected integer;
BEGIN
  PERFORM app.lock_membership_set(org);
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'roles.manage');

  SELECT r.* INTO role_row
    FROM public.organization_roles r
   WHERE r.organization_id = org AND r.id = role_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF role_row.is_owner_role THEN
    RAISE EXCEPTION 'role_locked' USING ERRCODE = 'P0001';
  END IF;
  IF NOT app.caller_can_grant(org, app.role_codes(org, role_id)) THEN
    RAISE EXCEPTION 'escalation_not_allowed' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM public.membership_roles mr
              WHERE mr.organization_id = org AND mr.role_id = role_id) THEN
    RAISE EXCEPTION 'role_in_use' USING ERRCODE = 'P0001';
  END IF;

  SELECT count(DISTINCT ir.invitation_id)::integer INTO affected
    FROM public.organization_invitation_roles ir
    JOIN public.organization_invitations i
      ON i.organization_id = ir.organization_id AND i.id = ir.invitation_id
   WHERE ir.organization_id = org AND ir.role_id = role_id AND i.status = 'pending';

  -- role_permissions and organization_invitation_roles rows go with the role (ON DELETE CASCADE).
  DELETE FROM public.organization_roles r WHERE r.organization_id = org AND r.id = role_id;

  PERFORM audit.append_internal('role.deleted', org, 'role', role_id, NULL, request_id,
            jsonb_build_object('role_id', role_id, 'pending_invitations_affected', affected));
END
$$;

-- ---------------------------------------------------------------------------
-- Invitation functions
-- ---------------------------------------------------------------------------

CREATE FUNCTION app.create_invitation(org uuid, email text, role_ids uuid[], token_hash text,
                                      request_id uuid)
  RETURNS TABLE (id uuid, created_at timestamptz, expires_at timestamptz)
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  clean_email text := lower(btrim(email));
  desired uuid[];
  rid uuid;
  inv_id uuid;
  starts timestamptz := now();
BEGIN
  PERFORM app.lock_membership_set(org);
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'team.invite');

  desired := ARRAY(SELECT DISTINCT d FROM unnest(COALESCE(role_ids, ARRAY[]::uuid[])) AS d);
  IF cardinality(desired) > 5 THEN
    RAISE EXCEPTION 'role_limit_reached' USING ERRCODE = 'P0001';
  END IF;
  IF (SELECT count(*) FROM public.organization_roles r
       WHERE r.organization_id = org AND r.id = ANY (desired)) <> cardinality(desired) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM public.organization_roles r
              WHERE r.organization_id = org AND r.id = ANY (desired) AND r.is_owner_role) THEN
    RAISE EXCEPTION 'role_locked' USING ERRCODE = 'P0001';
  END IF;
  FOREACH rid IN ARRAY desired LOOP
    IF NOT app.caller_can_grant(org, app.role_codes(org, rid)) THEN
      RAISE EXCEPTION 'escalation_not_allowed' USING ERRCODE = 'P0001';
    END IF;
  END LOOP;

  UPDATE public.organization_invitations i
     SET status = 'expired'
   WHERE i.organization_id = org AND i.email::text = clean_email
     AND i.status = 'pending' AND i.expires_at <= starts;

  IF (SELECT count(*) FROM public.organization_invitations i
       WHERE i.organization_id = org AND i.status = 'pending' AND i.expires_at > starts) >= 50 THEN
    RAISE EXCEPTION 'invitation_limit_reached' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM public.organization_invitations i
              WHERE i.organization_id = org AND i.email::text = clean_email
                AND i.status = 'pending') THEN
    RAISE EXCEPTION 'invitation_exists' USING ERRCODE = 'P0001';
  END IF;

  INSERT INTO public.organization_invitations
    (organization_id, email, token_hash, status, invited_by, created_at, expires_at)
  VALUES
    (org, clean_email::extensions.citext, token_hash, 'pending', caller, starts,
     starts + interval '7 days')
  RETURNING organization_invitations.id INTO inv_id;

  INSERT INTO public.organization_invitation_roles (organization_id, invitation_id, role_id)
  SELECT org, inv_id, d FROM unnest(desired) AS d;

  PERFORM audit.append_internal('invitation.created', org, 'invitation', inv_id, NULL, request_id,
            jsonb_build_object('invitation_id', inv_id, 'role_ids', to_jsonb(desired)));
  RETURN QUERY SELECT inv_id, starts, starts + interval '7 days';
END
$$;

CREATE FUNCTION app.revoke_invitation(org uuid, invitation_id uuid, request_id uuid) RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  inv public.organization_invitations%ROWTYPE;
  role_list uuid[];
BEGIN
  PERFORM app.lock_membership_set(org);
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'team.invite');

  SELECT i.* INTO inv
    FROM public.organization_invitations i
   WHERE i.organization_id = org AND i.id = invitation_id
     FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF inv.status <> 'pending' OR inv.expires_at <= now() THEN
    RAISE EXCEPTION 'invalid_transition' USING ERRCODE = 'P0001';
  END IF;

  role_list := ARRAY(SELECT ir.role_id FROM public.organization_invitation_roles ir
                      WHERE ir.organization_id = org AND ir.invitation_id = inv.id
                      ORDER BY ir.role_id);
  UPDATE public.organization_invitations i
     SET status = 'revoked', revoked_by = caller, revoked_at = now()
   WHERE i.organization_id = org AND i.id = inv.id;

  PERFORM audit.append_internal('invitation.revoked', org, 'invitation', inv.id, NULL, request_id,
            jsonb_build_object('invitation_id', inv.id, 'role_ids', to_jsonb(role_list)));
END
$$;

-- The invitee email and its confirmation come from auth.users for the caller, never from a
-- parameter. Every invalid-token case returns the same not_found and consumes nothing.
CREATE FUNCTION app.accept_invitation(token_hash text, request_id uuid)
  RETURNS TABLE (organization_id uuid, membership_id uuid)
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_column
DECLARE
  caller uuid := app.current_user_id();
  caller_email text;
  confirmed boolean;
  org uuid;
  inv public.organization_invitations%ROWTYPE;
  mem public.organization_memberships%ROWTYPE;
  granted uuid[];
BEGIN
  IF caller IS NULL THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;
  SELECT lower(u.email::text), u.email_confirmed_at IS NOT NULL
    INTO caller_email, confirmed
    FROM auth.users u
   WHERE u.id = caller;
  IF NOT FOUND OR NOT confirmed THEN
    RAISE EXCEPTION 'email_not_verified' USING ERRCODE = '42501';
  END IF;

  SELECT i.organization_id INTO org
    FROM public.organization_invitations i
   WHERE i.token_hash = accept_invitation.token_hash;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;

  PERFORM app.lock_membership_set(org);
  SELECT i.* INTO inv
    FROM public.organization_invitations i
   WHERE i.organization_id = org AND i.token_hash = accept_invitation.token_hash
     FOR UPDATE;
  IF NOT FOUND
     OR inv.status <> 'pending' OR inv.expires_at <= now()
     OR inv.email::text <> caller_email
     OR NOT app.org_is_approved(org)
     OR NOT app.inviter_still_allowed(org, inv.id) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;

  SELECT m.* INTO mem
    FROM public.organization_memberships m
   WHERE m.organization_id = org AND m.user_id = caller
     FOR UPDATE;
  IF NOT FOUND THEN
    INSERT INTO public.organization_memberships AS m
      (organization_id, user_id, status, decided_by, decided_at)
    VALUES (org, caller, 'active', inv.invited_by, now())
    RETURNING m.* INTO mem;
  ELSIF mem.status = 'active' THEN
    RAISE EXCEPTION 'already_member' USING ERRCODE = 'P0001';
  ELSIF mem.status = 'suspended' THEN
    RAISE EXCEPTION 'membership_suspended' USING ERRCODE = 'P0001';
  ELSE
    UPDATE public.organization_memberships m
       SET status = 'active', decided_by = inv.invited_by, decided_at = now(),
           status_changed_at = now()
     WHERE m.organization_id = org AND m.id = mem.id
    RETURNING m.* INTO mem;
  END IF;

  -- Roles deleted after the invitation was created have no row left here and are skipped.
  WITH g AS (
    INSERT INTO public.membership_roles (organization_id, membership_id, role_id, assigned_by)
    SELECT org, mem.id, ir.role_id, inv.invited_by
      FROM public.organization_invitation_roles ir
     WHERE ir.organization_id = org AND ir.invitation_id = inv.id
    ON CONFLICT DO NOTHING
    RETURNING role_id)
  SELECT COALESCE(array_agg(g.role_id ORDER BY g.role_id), ARRAY[]::uuid[]) INTO granted FROM g;

  UPDATE public.organization_invitations i
     SET status = 'accepted', accepted_by = caller, accepted_at = now()
   WHERE i.organization_id = org AND i.id = inv.id;

  PERFORM audit.append_internal('invitation.accepted', org, 'invitation', inv.id, caller,
            request_id, jsonb_build_object('invitation_id', inv.id, 'membership_id', mem.id,
                                           'role_ids', to_jsonb(granted)));
  RETURN QUERY SELECT org, mem.id;
END
$$;

-- ---------------------------------------------------------------------------
-- Read functions
-- ---------------------------------------------------------------------------

-- Requires members.view. Core team: active members who hold at least one role.
CREATE FUNCTION app.list_members(org uuid, status_filter text, core_team boolean,
                                 page_limit integer, page_offset integer)
  RETURNS TABLE (membership_id uuid, user_id uuid, display_name text, email text, status text,
                 is_owner boolean, requested_at timestamptz, joined_at timestamptz,
                 status_changed_at timestamptz, roles jsonb, total_count bigint)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_column
BEGIN
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'members.view');
  RETURN QUERY
  SELECT m.id, m.user_id, p.display_name, u.email::text, m.status, m.is_owner,
         m.requested_at, m.joined_at, m.status_changed_at,
         COALESCE((SELECT jsonb_agg(jsonb_build_object('id', r.id, 'name', r.name)
                                    ORDER BY lower(r.name), r.id)
                     FROM public.membership_roles mr
                     JOIN public.organization_roles r
                       ON r.organization_id = mr.organization_id AND r.id = mr.role_id
                    WHERE mr.organization_id = m.organization_id AND mr.membership_id = m.id),
                  '[]'::jsonb),
         count(*) OVER ()
    FROM public.organization_memberships m
    JOIN public.profiles p ON p.id = m.user_id
    LEFT JOIN auth.users u ON u.id = m.user_id
   WHERE m.organization_id = org
     AND (status_filter IS NULL OR m.status = status_filter)
     AND (list_members.core_team IS NULL
          OR (m.status = 'active'
              AND EXISTS (SELECT 1 FROM public.membership_roles mr
                           WHERE mr.organization_id = m.organization_id
                             AND mr.membership_id = m.id)) = list_members.core_team)
   ORDER BY m.status_changed_at DESC, m.id
   LIMIT least(greatest(COALESCE(page_limit, 50), 1), 50)
   OFFSET greatest(COALESCE(page_offset, 0), 0);
END
$$;

-- Any active member of an approved organization. Display names of active members only.
CREATE FUNCTION app.member_directory(org uuid, page_limit integer, page_offset integer)
  RETURNS TABLE (display_name text, total_count bigint)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_column
BEGIN
  IF app.current_user_id() IS NULL THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.organization_memberships m
                  WHERE m.organization_id = org AND m.user_id = app.current_user_id()
                    AND m.status = 'active') THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  PERFORM app.require_operational(org);
  RETURN QUERY
  SELECT p.display_name, count(*) OVER ()
    FROM public.organization_memberships m
    JOIN public.profiles p ON p.id = m.user_id
   WHERE m.organization_id = org AND m.status = 'active'
   ORDER BY lower(p.display_name), p.display_name, m.id
   LIMIT least(greatest(COALESCE(page_limit, 50), 1), 50)
   OFFSET greatest(COALESCE(page_offset, 0), 0);
END
$$;

-- The caller's own pending and rejected applications.
CREATE FUNCTION app.my_applications()
  RETURNS TABLE (membership_id uuid, organization_slug text, organization_name text,
                 status text, requested_at timestamptz, status_changed_at timestamptz)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_column
BEGIN
  IF app.current_user_id() IS NULL THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY
  SELECT m.id, o.slug::text, o.name, m.status, m.requested_at, m.status_changed_at
    FROM public.organization_memberships m
    JOIN public.organizations o ON o.id = m.organization_id
   WHERE m.user_id = app.current_user_id() AND m.status IN ('pending', 'rejected')
   ORDER BY m.requested_at DESC, m.id;
END
$$;

-- ---------------------------------------------------------------------------
-- Privileges
-- ---------------------------------------------------------------------------
REVOKE ALL ON FUNCTION
  app.codes_of_membership(uuid, uuid),
  app.role_codes(uuid, uuid),
  app.caller_can_grant(uuid, text[]),
  app.org_is_approved(uuid),
  app.lock_membership_set(uuid),
  app.require_operational(uuid),
  app.require_permission(uuid, text),
  app.inviter_still_allowed(uuid, uuid),
  app.raise_membership_conflict(text),
  app.apply_for_membership(text, uuid),
  app.decide_membership(uuid, uuid, text, uuid),
  app.leave_organization(uuid, uuid),
  app.set_membership_roles(uuid, uuid, uuid[], uuid),
  app.create_role(uuid, text, text, text[], uuid),
  app.update_role(uuid, uuid, text, text, text[], uuid),
  app.delete_role(uuid, uuid, uuid),
  app.create_invitation(uuid, text, uuid[], text, uuid),
  app.revoke_invitation(uuid, uuid, uuid),
  app.accept_invitation(text, uuid),
  app.list_members(uuid, text, boolean, integer, integer),
  app.member_directory(uuid, integer, integer),
  app.my_applications()
  FROM PUBLIC, anon, authenticated, app_authenticated;

-- Internal helpers stay ungranted. Only the API entry points are callable by app_authenticated.
GRANT EXECUTE ON FUNCTION
  app.apply_for_membership(text, uuid),
  app.decide_membership(uuid, uuid, text, uuid),
  app.leave_organization(uuid, uuid),
  app.set_membership_roles(uuid, uuid, uuid[], uuid),
  app.create_role(uuid, text, text, text[], uuid),
  app.update_role(uuid, uuid, text, text, text[], uuid),
  app.delete_role(uuid, uuid, uuid),
  app.create_invitation(uuid, text, uuid[], text, uuid),
  app.revoke_invitation(uuid, uuid, uuid),
  app.accept_invitation(text, uuid),
  app.list_members(uuid, text, boolean, integer, integer),
  app.member_directory(uuid, integer, integer),
  app.my_applications()
  TO app_authenticated;
