-- Spec 09-core-flow-live.
-- Adds: guest (no-account) event registration, a public cross-organization event search,
-- a public ticket-by-link lookup, one organization dashboard-numbers function, and the
-- "Check-in Staff" role template. Reuses every table, trigger, and function from
-- 20250101000400_events_registration_attendance.sql unchanged except where noted.
--
-- Depends on 20250101000100, 20250101000200, 20250101000300, 20250101000400. None of
-- those files is edited; `app.seed_role_templates` and `app.list_event_registrations` and
-- `app.event_attendance` are replaced in place with `CREATE OR REPLACE FUNCTION` (same
-- signature, so no caller or grant needs to change).
--
-- ROLLBACK NOTE (Supabase CLI migrations have no automatic down step). To revert, run in
-- order:
--   DROP FUNCTION IF EXISTS app.organization_dashboard(uuid), app.public_get_ticket(text),
--     app.public_search_events(text, text, integer, timestamptz, uuid),
--     app.cancel_guest_registration(uuid, text, uuid),
--     app.register_guest(text, uuid, text, text, text, uuid),
--     app.hit_public_rate_limit(text, text, integer),
--     app.export_event_registrations(uuid, uuid, uuid),
--     app.list_event_registrations(uuid, uuid, text, text, integer, timestamptz, uuid),
--     audit.append_system(text, uuid, text, uuid, uuid, jsonb);
--   DROP INDEX IF EXISTS public.event_registrations_active_guest_email_key;
--   ALTER TABLE public.event_registrations DROP CONSTRAINT IF EXISTS
--     event_registrations_identity_chk;
--   ALTER TABLE public.event_registrations ALTER COLUMN user_id SET NOT NULL;
--   ALTER TABLE public.event_registrations DROP COLUMN IF EXISTS attendee_name,
--     DROP COLUMN IF EXISTS attendee_email_lower;
--   DROP TABLE IF EXISTS public.public_registration_rate_limits;
--   -- Restore app.seed_role_templates, app.list_event_registrations, app.event_attendance
--   -- to their 20250101000400/20250101000300 bodies (CREATE OR REPLACE with the old SQL).
--   -- Existing "check_in_staff" role rows and any guest registration rows are not deleted
--   -- automatically; this only stops new ones from being created the new way.
-- Dropping the guest columns discards every guest registration's name and email.

-- ---------------------------------------------------------------------------
-- Guest registration columns on event_registrations
-- ---------------------------------------------------------------------------
ALTER TABLE public.event_registrations
  ALTER COLUMN user_id DROP NOT NULL,
  ADD COLUMN attendee_name text NULL,
  ADD COLUMN attendee_email_lower text NULL;

ALTER TABLE public.event_registrations
  ADD CONSTRAINT event_registrations_attendee_name_len CHECK (
    attendee_name IS NULL OR char_length(btrim(attendee_name)) BETWEEN 1 AND 120),
  ADD CONSTRAINT event_registrations_attendee_email_fmt CHECK (
    attendee_email_lower IS NULL
    OR (char_length(attendee_email_lower) <= 254
        AND attendee_email_lower = lower(attendee_email_lower)
        AND attendee_email_lower ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$')),
  -- A row is a member registration (user_id set, no attendee fields) or a guest
  -- registration (user_id NULL, both attendee fields set). Never a mix, never neither.
  ADD CONSTRAINT event_registrations_identity_chk CHECK (
    (user_id IS NOT NULL AND attendee_name IS NULL AND attendee_email_lower IS NULL)
    OR (user_id IS NULL AND attendee_name IS NOT NULL AND attendee_email_lower IS NOT NULL)
  );

-- A guest cancels through the ticket link, so there is no user for cancelled_by. Member
-- rows keep the original rule (cancelled_at and cancelled_by set together).
ALTER TABLE public.event_registrations DROP CONSTRAINT event_registrations_cancelled_chk;
ALTER TABLE public.event_registrations ADD CONSTRAINT event_registrations_cancelled_chk CHECK (
  (cancelled_by IS NULL OR cancelled_at IS NOT NULL)
  AND (cancelled_at IS NULL OR cancelled_by IS NOT NULL OR user_id IS NULL)
  AND ((status = 'cancelled') = (cancelled_at IS NOT NULL)));

-- One active (pending_payment or confirmed) guest registration per event per email,
-- case-insensitively (attendee_email_lower is already lowercased by the function below).
CREATE UNIQUE INDEX event_registrations_active_guest_email_key
  ON public.event_registrations (event_id, attendee_email_lower)
  WHERE status IN ('pending_payment', 'confirmed') AND attendee_email_lower IS NOT NULL;

-- ---------------------------------------------------------------------------
-- Public registration rate limits, keyed by a hash (IP or normalized email), never a
-- user_id (there is no signed-in user on these routes). No SELECT policy for
-- app_authenticated: only the SECURITY DEFINER function below touches this table.
-- ---------------------------------------------------------------------------
CREATE TABLE public.public_registration_rate_limits (
  rate_key text NOT NULL,
  route text NOT NULL
    CONSTRAINT public_rate_limits_route_len CHECK (char_length(route) BETWEEN 1 AND 64),
  window_start timestamptz NOT NULL,
  count integer NOT NULL CHECK (count >= 1),
  CONSTRAINT public_rate_limits_key_fmt CHECK (rate_key ~ '^(ip|email):[0-9a-f]{64}$'),
  PRIMARY KEY (rate_key, route, window_start)
);

ALTER TABLE public.public_registration_rate_limits ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.public_registration_rate_limits FORCE ROW LEVEL SECURITY;
-- No policy is created, so no role can read or write this table directly; only a
-- SECURITY DEFINER function (which bypasses RLS as the table owner) can.
REVOKE ALL ON public.public_registration_rate_limits FROM PUBLIC, anon, authenticated,
  app_authenticated;

CREATE FUNCTION app.hit_public_rate_limit(p_key text, p_route text, p_window_s integer)
  RETURNS TABLE (hit_count integer, window_start timestamptz, db_now timestamptz)
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_column
DECLARE
  w timestamptz;
  n integer;
BEGIN
  IF p_key !~ '^(ip|email):[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;
  w := to_timestamp(floor(extract(epoch FROM clock_timestamp()) / p_window_s) * p_window_s);
  INSERT INTO public.public_registration_rate_limits AS t (rate_key, route, window_start, count)
  VALUES (p_key, p_route, w, 1)
  ON CONFLICT (rate_key, route, window_start) DO UPDATE SET count = t.count + 1
  RETURNING t.count INTO n;
  DELETE FROM public.public_registration_rate_limits AS d
   WHERE d.rate_key = p_key AND d.window_start < clock_timestamp() - interval '1 hour';
  RETURN QUERY SELECT n, w, clock_timestamp();
END
$$;

REVOKE ALL ON FUNCTION app.hit_public_rate_limit(text, text, integer)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION app.hit_public_rate_limit(text, text, integer) TO app_authenticated;

-- ---------------------------------------------------------------------------
-- Check-in Staff role template: attendance.scan and attendance.view only.
-- Widen the template_key check constraint from 20250101000300, then replace
-- app.seed_role_templates with the same body plus the new template, and backfill.
-- ---------------------------------------------------------------------------
ALTER TABLE public.organization_roles DROP CONSTRAINT organization_roles_template_chk;
ALTER TABLE public.organization_roles ADD CONSTRAINT organization_roles_template_chk CHECK (
  template_key IS NULL
  OR template_key IN ('owner', 'administrator', 'treasurer', 'event_manager',
                      'check_in_staff', 'member'));

CREATE OR REPLACE FUNCTION app.seed_role_templates(org uuid) RETURNS void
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
      ('check_in_staff', 'Check-in Staff', 'Scans tickets at the door.', false,
        ARRAY['attendance.scan', 'attendance.view']),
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

-- Backfill for organizations created before this migration. No audit rows (matches the
-- convention of the original seed in 20250101000300).
DO $$
DECLARE
  o record;
BEGIN
  FOR o IN SELECT id FROM public.organizations LOOP
    PERFORM app.seed_role_templates(o.id);
  END LOOP;
END
$$;

-- ---------------------------------------------------------------------------
-- System audit writer for actions taken without a signed-in user (guest registration,
-- guest cancel). actor_type 'system', actor_user_id NULL. The immutability triggers, the
-- secret-key trigger, and the 8 KB cap on audit_logs apply unchanged. Not granted to any
-- API role; only the SECURITY DEFINER functions below call it.
-- ---------------------------------------------------------------------------
CREATE FUNCTION audit.append_system(action text, org uuid, target_type text, target_id uuid,
                                    request_id uuid, metadata jsonb)
  RETURNS uuid
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_variable
DECLARE
  new_id uuid;
BEGIN
  INSERT INTO public.audit_logs
    (organization_id, actor_user_id, actor_type, action, target_type, target_id, request_id,
     metadata)
  VALUES
    (org, NULL, 'system', action, target_type, target_id, request_id,
     COALESCE(metadata, '{}'::jsonb))
  RETURNING id INTO new_id;
  RETURN new_id;
END
$$;

REVOKE ALL ON FUNCTION audit.append_system(text, uuid, text, uuid, uuid, jsonb)
  FROM PUBLIC, anon, authenticated, app_authenticated;

-- ---------------------------------------------------------------------------
-- Guest registration, guest cancel. Mirrors app.register_for_event /
-- app.cancel_registration (same lock order: event, then ticket type, then registration)
-- but takes name/email directly and has no app.current_user_id(). The organization is
-- resolved from the public slug and must be approved.
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.register_guest(org_slug text, event uuid, attendee_name text,
                                   attendee_email text, token_hash text, request_id uuid)
  RETURNS TABLE (registration_id uuid, status text, ticket_version integer)
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
DECLARE
  org uuid;
  ev public.events%ROWTYPE;
  tt public.event_ticket_types%ROWTYPE;
  t timestamptz;
  clean_name text := btrim(attendee_name);
  clean_email text := lower(btrim(attendee_email));
  new_status text;
  new_id uuid;
BEGIN
  IF clean_name IS NULL OR char_length(clean_name) NOT BETWEEN 1 AND 120
     OR clean_email IS NULL OR char_length(clean_email) > 254
     OR clean_email !~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;

  SELECT o.id INTO org
    FROM public.organizations o
   WHERE o.slug::text = lower(btrim(org_slug)) AND o.status = 'approved';
  IF org IS NULL THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;

  SELECT e.* INTO ev
    FROM public.events e
   WHERE e.organization_id = org AND e.id = register_guest.event
     AND e.status = 'published' AND e.visibility = 'public'
     FOR SHARE;
  IF NOT FOUND THEN
    -- Draft, cancelled, completed, archived, members_only, or foreign: one 404 upstream,
    -- so this function never distinguishes them from each other.
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;

  t := clock_timestamp();
  IF t < ev.registration_opens_at OR t >= ev.registration_closes_at THEN
    RAISE EXCEPTION 'registration_closed' USING ERRCODE = 'P0001';
  END IF;
  IF ev.cost_designation = 'paid' THEN
    RAISE EXCEPTION 'payment_arranged_with_organizer' USING ERRCODE = 'P0001';
  END IF;

  SELECT x.* INTO tt
    FROM public.event_ticket_types x
   WHERE x.organization_id = org AND x.event_id = register_guest.event AND x.is_active
     AND x.price_minor = 0
   ORDER BY x.created_at
   LIMIT 1
     FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'ticket_type_unavailable' USING ERRCODE = 'P0001';
  END IF;
  IF t < tt.sales_open_at OR t >= tt.sales_close_at THEN
    RAISE EXCEPTION 'ticket_type_unavailable' USING ERRCODE = 'P0001';
  END IF;
  IF (SELECT count(*) FROM public.event_registrations r
       WHERE r.ticket_type_id = tt.id AND r.status IN ('pending_payment', 'confirmed'))
     >= tt.capacity THEN
    RAISE EXCEPTION 'event_full' USING ERRCODE = 'P0001';
  END IF;
  IF token_hash IS NULL OR token_hash !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;

  new_status := 'confirmed';
  BEGIN
    INSERT INTO public.event_registrations AS r
      (organization_id, event_id, ticket_type_id, user_id, status, price_minor_snapshot,
       currency, attendee_name, attendee_email_lower, ticket_token_hash, ticket_version,
       ticket_issued_at)
    VALUES
      (org, register_guest.event, tt.id, NULL, new_status, tt.price_minor, tt.currency,
       clean_name, clean_email, token_hash, 1, t)
    RETURNING r.id INTO new_id;
  EXCEPTION WHEN unique_violation THEN
    -- Same outcome for a concurrent duplicate email as for a pre-existing one: the
    -- response never reveals which case happened (Requirement 2.7).
    RAISE EXCEPTION 'already_registered' USING ERRCODE = 'P0001';
  END;

  PERFORM audit.append_system('registration.created', org, 'registration', new_id,
            request_id,
            jsonb_build_object('registration_id', new_id, 'event_id', register_guest.event,
                               'ticket_type_id', tt.id, 'status', new_status, 'guest', true));
  PERFORM audit.append_system('ticket.issued', org, 'registration', new_id, request_id,
            jsonb_build_object('registration_id', new_id, 'event_id', register_guest.event,
                               'ticket_version', 1));
  RETURN QUERY SELECT new_id, new_status, 1;
END
$$;

-- Cancel by ticket hash instead of app.current_user_id(). Any mismatch (wrong hash,
-- unknown id, member registration, already cancelled) is the same 'not_found' so a
-- guessed registration id reveals nothing. The organization comes from the row itself.
CREATE FUNCTION app.cancel_guest_registration(registration uuid, token_hash text,
                                              request_id uuid)
  RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_variable
DECLARE
  org uuid;
  probe public.event_registrations%ROWTYPE;
  reg public.event_registrations%ROWTYPE;
  t timestamptz;
BEGIN
  IF token_hash IS NULL OR token_hash !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  SELECT r.* INTO probe
    FROM public.event_registrations r
   WHERE r.id = registration AND r.user_id IS NULL AND r.status = 'confirmed'
     AND r.ticket_token_hash = token_hash;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  org := probe.organization_id;

  PERFORM 1 FROM public.events e
   WHERE e.organization_id = org AND e.id = probe.event_id
     FOR SHARE;
  PERFORM 1 FROM public.event_ticket_types x
   WHERE x.organization_id = org AND x.id = probe.ticket_type_id
     FOR UPDATE;
  SELECT r.* INTO reg
    FROM public.event_registrations r
   WHERE r.organization_id = org AND r.id = registration
     FOR UPDATE;

  IF reg.status NOT IN ('pending_payment', 'confirmed') THEN
    RAISE EXCEPTION 'invalid_registration_transition' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM public.event_checkins c
              WHERE c.organization_id = org AND c.registration_id = registration
                AND c.reversed_at IS NULL) THEN
    RAISE EXCEPTION 'registration_checked_in' USING ERRCODE = 'P0001';
  END IF;

  t := clock_timestamp();
  PERFORM set_config('app.ticket_write', 'on', true);
  UPDATE public.event_registrations r
     SET status = 'cancelled', cancelled_at = t, cancelled_by = NULL,
         ticket_token_hash = NULL, updated_at = t
   WHERE r.organization_id = org AND r.id = registration;
  PERFORM set_config('app.ticket_write', 'off', true);

  PERFORM audit.append_system('registration.cancelled', org, 'registration', registration,
            request_id,
            jsonb_build_object('registration_id', registration, 'event_id', reg.event_id,
                               'from', reg.status, 'guest', true));
END
$$;

-- ---------------------------------------------------------------------------
-- Public ticket-by-link lookup. Works for a guest or a member registration. No email
-- returned. The caller hashes the token before calling this function.
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.public_get_ticket(token_hash text)
  RETURNS TABLE (registration_id uuid, event_title text, starts_at timestamptz,
                 ends_at timestamptz, format text, location text, organization_name text,
                 holder_name text, status text)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  IF token_hash IS NULL OR token_hash !~ '^[0-9a-f]{64}$' THEN
    RETURN;
  END IF;
  RETURN QUERY
  SELECT r.id, e.title, e.starts_at, e.ends_at, e.format,
         CASE WHEN e.format IN ('physical', 'hybrid') THEN e.location END,
         o.name, COALESCE(p.display_name, r.attendee_name), r.status
    FROM public.event_registrations r
    JOIN public.events e ON e.organization_id = r.organization_id AND e.id = r.event_id
    JOIN public.organizations o ON o.id = r.organization_id
    LEFT JOIN public.profiles p ON p.id = r.user_id
   WHERE r.ticket_token_hash = token_hash AND r.status = 'confirmed';
END
$$;

REVOKE ALL ON FUNCTION app.public_get_ticket(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION app.public_get_ticket(text) TO app_authenticated;

REVOKE ALL ON FUNCTION app.register_guest(text, uuid, text, text, text, uuid),
  app.cancel_guest_registration(uuid, text, uuid)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION app.register_guest(text, uuid, text, text, text, uuid),
  app.cancel_guest_registration(uuid, text, uuid)
  TO app_authenticated;

-- ---------------------------------------------------------------------------
-- Public cross-organization event search (Explore events). Published, public events of
-- approved organizations only. q matches title, description, or organization name.
-- category is the organization's category code (Deviation D-2; there is no event-level
-- category). No city filter exists (Deviation D-1).
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.public_search_events(q text, category_filter text, page_limit integer,
                                         cursor_ts timestamptz, cursor_id uuid)
  RETURNS TABLE (event_id uuid, title text, description text, format text, location text,
                 starts_at timestamptz, ends_at timestamptz, cost_designation text,
                 registration_opens_at timestamptz, registration_closes_at timestamptz,
                 organization_slug text, organization_name text, category_code text,
                 category_label text, ticket_types jsonb)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
#variable_conflict use_column
DECLARE
  clean_q text := nullif(btrim(q), '');
  clean_category text := nullif(btrim(category_filter), '');
BEGIN
  RETURN QUERY
  SELECT e.id, e.title, e.description, e.format,
         CASE WHEN e.format IN ('physical', 'hybrid') THEN e.location END,
         e.starts_at, e.ends_at, e.cost_designation, e.registration_opens_at,
         e.registration_closes_at, o.slug::text, o.name, c.code, c.label,
         COALESCE((SELECT jsonb_agg(jsonb_build_object(
                     'name', x.name, 'price_minor', x.price_minor, 'currency', x.currency,
                     'is_available',
                       x.is_active AND clock_timestamp() >= x.sales_open_at
                       AND clock_timestamp() < x.sales_close_at
                       AND (SELECT count(*) FROM public.event_registrations r
                             WHERE r.ticket_type_id = x.id
                               AND r.status IN ('pending_payment', 'confirmed')) < x.capacity)
                   ORDER BY lower(x.name), x.id)
                     FROM public.event_ticket_types x
                    WHERE x.organization_id = e.organization_id AND x.event_id = e.id),
                  '[]'::jsonb)
    FROM public.events e
    JOIN public.organizations o ON o.id = e.organization_id
    JOIN public.organization_categories c ON c.id = o.category_id
   WHERE o.status = 'approved' AND e.status = 'published' AND e.visibility = 'public'
     AND (clean_category IS NULL OR c.code = clean_category)
     AND (clean_q IS NULL
          OR e.title ILIKE '%' || clean_q || '%'
          OR e.description ILIKE '%' || clean_q || '%'
          OR o.name ILIKE '%' || clean_q || '%')
     AND (cursor_ts IS NULL OR (e.starts_at, e.id) > (cursor_ts, cursor_id))
   ORDER BY e.starts_at, e.id
   LIMIT least(greatest(COALESCE(page_limit, 20), 1), 51);
END
$$;

REVOKE ALL ON FUNCTION app.public_search_events(text, text, integer, timestamptz, uuid)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION app.public_search_events(text, text, integer, timestamptz, uuid)
  TO app_authenticated;
-- Note: the SQL signature keeps positional parameter types (text, text, integer,
-- timestamptz, uuid); only the second parameter's internal name changed from
-- category_code (clashed with the OUT column of the same name) to category_filter.

-- ---------------------------------------------------------------------------
-- Organization dashboard numbers: one round trip, three aggregate subqueries. Any active
-- member may read it (same posture as the member directory), counts are limited to what
-- RLS would already let that organization's own data show.
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.organization_dashboard(org uuid)
  RETURNS TABLE (upcoming_events bigint, registrations_this_week bigint,
                 confirmed_count bigint, checked_in_count bigint)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  PERFORM app.require_operational(org);
  IF NOT app.is_active_member(org) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  RETURN QUERY
  SELECT
    (SELECT count(*) FROM public.events e
      WHERE e.organization_id = org AND e.status = 'published' AND e.starts_at > now()),
    (SELECT count(*) FROM public.event_registrations r
      WHERE r.organization_id = org AND r.status IN ('pending_payment', 'confirmed')
        AND r.created_at >= now() - interval '7 days'),
    (SELECT count(*) FROM public.event_registrations r
      JOIN public.events e ON e.organization_id = r.organization_id AND e.id = r.event_id
      WHERE r.organization_id = org AND r.status = 'confirmed' AND e.starts_at <= now()),
    (SELECT count(*) FROM public.event_registrations r
      JOIN public.events e ON e.organization_id = r.organization_id AND e.id = r.event_id
      JOIN public.event_checkins c
        ON c.organization_id = r.organization_id AND c.registration_id = r.id
       AND c.reversed_at IS NULL
      WHERE r.organization_id = org AND r.status = 'confirmed' AND e.starts_at <= now());
END
$$;

REVOKE ALL ON FUNCTION app.organization_dashboard(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION app.organization_dashboard(uuid) TO app_authenticated;

-- ---------------------------------------------------------------------------
-- Show guests on the organizer's registration list and attendance screen: fall back to
-- attendee_name when there is no profile (guest row). Same signature, same grants as
-- 20250101000400; only the SELECT list's display name expression changes.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION app.list_event_registrations(org uuid, event uuid, status_filter text,
                                                         page_limit integer, cursor_ts timestamptz,
                                                         cursor_id uuid)
  RETURNS TABLE (registration_id uuid, display_name text, ticket_type_name text, status text,
                 registered_at timestamptz)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
BEGIN
  PERFORM app.require_operational(org);
  IF NOT app.is_active_member(org) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.events e
                  WHERE e.organization_id = org AND e.id = list_event_registrations.event
                    AND (e.status <> 'draft' OR app.has_permission(org, 'events.manage'))) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  PERFORM app.require_permission(org, 'registrations.view');
  IF status_filter IS NOT NULL
     AND status_filter NOT IN ('pending_payment', 'confirmed', 'cancelled', 'rejected') THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;
  RETURN QUERY
  SELECT r.id, COALESCE(p.display_name, r.attendee_name), x.name, r.status, r.created_at
    FROM public.event_registrations r
    LEFT JOIN public.profiles p ON p.id = r.user_id
    JOIN public.event_ticket_types x ON x.organization_id = r.organization_id AND x.id = r.ticket_type_id
   WHERE r.organization_id = org AND r.event_id = list_event_registrations.event
     AND (status_filter IS NULL OR r.status = status_filter)
     AND (cursor_ts IS NULL OR (r.created_at, r.id) > (cursor_ts, cursor_id))
   ORDER BY r.created_at, r.id
   LIMIT least(greatest(COALESCE(page_limit, 50), 1), 101);
END
$$;

-- Same list with a name search (the organizer's registrations screen). A new overload with
-- one extra argument; the six-argument version above keeps working for older callers.
-- The search runs inside one event's rows, which the (organization_id, event_id, status,
-- created_at, id) index already narrows, so no extra index is needed.
CREATE FUNCTION app.list_event_registrations(org uuid, event uuid, status_filter text,
                                             name_query text, page_limit integer,
                                             cursor_ts timestamptz, cursor_id uuid)
  RETURNS TABLE (registration_id uuid, display_name text, ticket_type_name text, status text,
                 registered_at timestamptz)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
DECLARE
  needle text := nullif(btrim(name_query), '');
BEGIN
  IF needle IS NOT NULL AND char_length(needle) > 100 THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;
  -- Escape LIKE wildcards so the search is a plain substring match.
  needle := replace(replace(replace(needle, '\', '\\'), '%', '\%'), '_', '\_');
  IF needle IS NULL THEN
    RETURN QUERY
    SELECT * FROM app.list_event_registrations(org, event, status_filter, page_limit,
                                               cursor_ts, cursor_id);
    RETURN;
  END IF;
  -- Same checks as the six-argument version, in the same order (404 before 403).
  PERFORM app.require_operational(org);
  IF NOT app.is_active_member(org) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.events e
                  WHERE e.organization_id = org AND e.id = list_event_registrations.event
                    AND (e.status <> 'draft' OR app.has_permission(org, 'events.manage'))) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  PERFORM app.require_permission(org, 'registrations.view');
  IF status_filter IS NOT NULL
     AND status_filter NOT IN ('pending_payment', 'confirmed', 'cancelled', 'rejected') THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;
  RETURN QUERY
  SELECT r.id, COALESCE(p.display_name, r.attendee_name), x.name, r.status, r.created_at
    FROM public.event_registrations r
    LEFT JOIN public.profiles p ON p.id = r.user_id
    JOIN public.event_ticket_types x ON x.organization_id = r.organization_id AND x.id = r.ticket_type_id
   WHERE r.organization_id = org AND r.event_id = list_event_registrations.event
     AND (status_filter IS NULL OR r.status = status_filter)
     AND COALESCE(p.display_name, r.attendee_name) ILIKE '%' || needle || '%'
     AND (cursor_ts IS NULL OR (r.created_at, r.id) > (cursor_ts, cursor_id))
   ORDER BY r.created_at, r.id
   LIMIT least(greatest(COALESCE(page_limit, 50), 1), 101);
END
$$;

REVOKE ALL ON FUNCTION
  app.list_event_registrations(uuid, uuid, text, text, integer, timestamptz, uuid)
  FROM PUBLIC, anon, authenticated, app_authenticated;
GRANT EXECUTE ON FUNCTION
  app.list_event_registrations(uuid, uuid, text, text, integer, timestamptz, uuid)
  TO app_authenticated;

CREATE OR REPLACE FUNCTION app.event_attendance(org uuid, event uuid, page_limit integer,
                                                cursor_ts timestamptz, cursor_id uuid)
  RETURNS TABLE (confirmed_count bigint, checked_in_count bigint, not_checked_in_count bigint,
                 registration_id uuid, display_name text, ticket_type_name text, status text,
                 registered_at timestamptz, checked_in_at timestamptz, check_in_id uuid,
                 check_in_method text)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
BEGIN
  PERFORM app.require_operational(org);
  IF NOT app.is_active_member(org) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.events e
                  WHERE e.organization_id = org AND e.id = event_attendance.event
                    AND (e.status <> 'draft' OR app.has_permission(org, 'events.manage'))) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  PERFORM app.require_permission(org, 'attendance.view');
  RETURN QUERY
  WITH counts AS (
    SELECT count(*) FILTER (WHERE r.status = 'confirmed') AS confirmed_count,
           count(*) FILTER (WHERE r.status = 'confirmed' AND c.id IS NOT NULL) AS checked_in_count,
           count(*) FILTER (WHERE r.status = 'confirmed' AND c.id IS NULL) AS not_checked_in_count
      FROM public.event_registrations r
      LEFT JOIN public.event_checkins c
             ON c.organization_id = r.organization_id AND c.registration_id = r.id
            AND c.reversed_at IS NULL
     WHERE r.organization_id = org AND r.event_id = event_attendance.event
  ), page AS (
    SELECT r.id AS reg_id, COALESCE(p.display_name, r.attendee_name) AS dname, x.name AS tname,
           r.status AS rstatus, r.created_at AS rcreated, c.checked_in_at AS cin_at,
           c.id AS cin_id, c.method AS cin_method
      FROM public.event_registrations r
      LEFT JOIN public.profiles p ON p.id = r.user_id
      JOIN public.event_ticket_types x
        ON x.organization_id = r.organization_id AND x.id = r.ticket_type_id
      LEFT JOIN public.event_checkins c
             ON c.organization_id = r.organization_id AND c.registration_id = r.id
            AND c.reversed_at IS NULL
     WHERE r.organization_id = org AND r.event_id = event_attendance.event
       AND r.status = 'confirmed'
       AND (cursor_ts IS NULL OR (r.created_at, r.id) > (cursor_ts, cursor_id))
     ORDER BY r.created_at, r.id
     LIMIT least(greatest(COALESCE(page_limit, 50), 1), 101)
  )
  SELECT k.confirmed_count, k.checked_in_count, k.not_checked_in_count, g.reg_id, g.dname,
         g.tname, g.rstatus, g.rcreated, g.cin_at, g.cin_id, g.cin_method
    FROM counts k
    LEFT JOIN page g ON true
   ORDER BY g.rcreated, g.reg_id;
END
$$;

-- ---------------------------------------------------------------------------
-- Registrations CSV export (Owner and Manager: registrations.view). Bounded at 10001 rows
-- so the API can refuse an export that is too large. One audit row per export, with the
-- row count only (no names, no emails). Email comes from attendee_email_lower for a guest
-- and from auth.users for a member registration.
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.export_event_registrations(org uuid, event uuid, request_id uuid)
  RETURNS TABLE (display_name text, email text, ticket_type_name text, status text,
                 registered_at timestamptz, checked_in_at timestamptz)
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
DECLARE
  n bigint;
BEGIN
  PERFORM app.require_operational(org);
  IF NOT app.is_active_member(org) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.events e
                  WHERE e.organization_id = org AND e.id = export_event_registrations.event
                    AND (e.status <> 'draft' OR app.has_permission(org, 'events.manage'))) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  PERFORM app.require_permission(org, 'registrations.view');
  SELECT count(*) INTO n FROM public.event_registrations r
   WHERE r.organization_id = org AND r.event_id = export_event_registrations.event;
  PERFORM audit.append('registrations.exported', org, 'event', export_event_registrations.event,
            'user', request_id,
            jsonb_build_object('event_id', export_event_registrations.event,
                               'row_count', least(n, 10000)));
  RETURN QUERY
  SELECT COALESCE(p.display_name, r.attendee_name),
         COALESCE(r.attendee_email_lower, u.email::text),
         x.name, r.status, r.created_at, c.checked_in_at
    FROM public.event_registrations r
    LEFT JOIN public.profiles p ON p.id = r.user_id
    LEFT JOIN auth.users u ON u.id = r.user_id
    JOIN public.event_ticket_types x
      ON x.organization_id = r.organization_id AND x.id = r.ticket_type_id
    LEFT JOIN public.event_checkins c
      ON c.organization_id = r.organization_id AND c.registration_id = r.id
     AND c.reversed_at IS NULL
   WHERE r.organization_id = org AND r.event_id = export_event_registrations.event
   ORDER BY r.created_at, r.id
   LIMIT 10001;
END
$$;

REVOKE ALL ON FUNCTION app.export_event_registrations(uuid, uuid, uuid)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION app.export_event_registrations(uuid, uuid, uuid) TO app_authenticated;

-- Check-in for guest tickets: the 20250101000400 bodies read the attendee name with an
-- inner join on profiles, which returns no row for a guest. Same bodies, same signatures;
-- only the final name lookup changes to a LEFT JOIN with the attendee_name fallback.
CREATE OR REPLACE FUNCTION app.record_check_in(org uuid, event uuid, token_hash text,
                                               request_id uuid)
  RETURNS TABLE (checkin_id uuid, attendee_display_name text, ticket_type_name text,
                 checked_in_at timestamptz)
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
DECLARE
  caller uuid := app.current_user_id();
  ev public.events%ROWTYPE;
  reg public.event_registrations%ROWTYPE;
  t timestamptz;
  new_id uuid;
  attendee text;
  tt_name text;
BEGIN
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'attendance.scan');

  SELECT e.* INTO ev
    FROM public.events e
   WHERE e.organization_id = org AND e.id = record_check_in.event
     FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  t := clock_timestamp();
  IF ev.status <> 'published' OR t >= ev.ends_at THEN
    RAISE EXCEPTION 'event_not_open_for_check_in' USING ERRCODE = 'P0001';
  END IF;

  SELECT r.* INTO reg
    FROM public.event_registrations r
   WHERE r.organization_id = org AND r.event_id = record_check_in.event
     AND r.status = 'confirmed' AND r.ticket_token_hash = record_check_in.token_hash
     FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'ticket_not_found' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM public.event_checkins c
              WHERE c.registration_id = reg.id AND c.reversed_at IS NULL) THEN
    RAISE EXCEPTION 'ticket_already_used' USING ERRCODE = 'P0001';
  END IF;

  BEGIN
    INSERT INTO public.event_checkins AS c
      (organization_id, event_id, registration_id, method, checked_in_by, checked_in_at)
    VALUES (org, record_check_in.event, reg.id, 'qr', caller, t)
    RETURNING c.id INTO new_id;
  EXCEPTION WHEN unique_violation THEN
    RAISE EXCEPTION 'ticket_already_used' USING ERRCODE = 'P0001';
  END;

  SELECT COALESCE(p.display_name, reg.attendee_name), x.name INTO attendee, tt_name
    FROM public.event_ticket_types x
    LEFT JOIN public.profiles p ON p.id = reg.user_id
   WHERE x.organization_id = org AND x.id = reg.ticket_type_id;

  PERFORM audit.append('checkin.recorded', org, 'checkin', new_id, 'user', request_id,
            jsonb_build_object('checkin_id', new_id, 'event_id', record_check_in.event,
                               'registration_id', reg.id, 'method', 'qr'));
  RETURN QUERY SELECT new_id, attendee, tt_name, t;
END
$$;

CREATE OR REPLACE FUNCTION app.record_manual_check_in(org uuid, event uuid, registration uuid,
                                                      request_id uuid)
  RETURNS TABLE (checkin_id uuid, attendee_display_name text, ticket_type_name text,
                 checked_in_at timestamptz)
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
DECLARE
  caller uuid := app.current_user_id();
  ev public.events%ROWTYPE;
  reg public.event_registrations%ROWTYPE;
  t timestamptz;
  new_id uuid;
  attendee text;
  tt_name text;
BEGIN
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'attendance.scan');

  SELECT e.* INTO ev
    FROM public.events e
   WHERE e.organization_id = org AND e.id = record_manual_check_in.event
     FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  t := clock_timestamp();
  IF ev.status <> 'published' OR t >= ev.ends_at THEN
    RAISE EXCEPTION 'event_not_open_for_check_in' USING ERRCODE = 'P0001';
  END IF;

  SELECT r.* INTO reg
    FROM public.event_registrations r
   WHERE r.organization_id = org AND r.event_id = record_manual_check_in.event
     AND r.id = record_manual_check_in.registration
     FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF reg.status <> 'confirmed' THEN
    RAISE EXCEPTION 'registration_not_confirmed' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM public.event_checkins c
              WHERE c.registration_id = reg.id AND c.reversed_at IS NULL) THEN
    RAISE EXCEPTION 'ticket_already_used' USING ERRCODE = 'P0001';
  END IF;

  BEGIN
    INSERT INTO public.event_checkins AS c
      (organization_id, event_id, registration_id, method, checked_in_by, checked_in_at)
    VALUES (org, record_manual_check_in.event, reg.id, 'manual', caller, t)
    RETURNING c.id INTO new_id;
  EXCEPTION WHEN unique_violation THEN
    RAISE EXCEPTION 'ticket_already_used' USING ERRCODE = 'P0001';
  END;

  SELECT COALESCE(p.display_name, reg.attendee_name), x.name INTO attendee, tt_name
    FROM public.event_ticket_types x
    LEFT JOIN public.profiles p ON p.id = reg.user_id
   WHERE x.organization_id = org AND x.id = reg.ticket_type_id;

  PERFORM audit.append('checkin.recorded', org, 'checkin', new_id, 'user', request_id,
            jsonb_build_object('checkin_id', new_id, 'event_id', record_manual_check_in.event,
                               'registration_id', reg.id, 'method', 'manual'));
  RETURN QUERY SELECT new_id, attendee, tt_name, t;
END
$$;

-- Grants are unchanged (CREATE OR REPLACE keeps the prior REVOKE/GRANT in effect), but
-- repeating them is harmless and keeps this file self-contained if it is ever replayed
-- alone against a database that only has 20250101000300 applied for roles.
REVOKE ALL ON FUNCTION app.list_event_registrations(uuid, uuid, text, integer, timestamptz, uuid),
  app.event_attendance(uuid, uuid, integer, timestamptz, uuid)
  FROM PUBLIC, anon, authenticated, app_authenticated;
GRANT EXECUTE ON FUNCTION app.list_event_registrations(uuid, uuid, text, integer, timestamptz, uuid),
  app.event_attendance(uuid, uuid, integer, timestamptz, uuid)
  TO app_authenticated;
