-- Spec 06-events-registration-attendance, task 2.1.
-- Tables events, event_ticket_types, event_registrations, event_checkins with constraints,
-- guard triggers, forced RLS, SELECT-only grants, and the is_enforced flip for six permission codes.
-- Task 2.2 appends the app.* SECURITY DEFINER functions to this same file.
--
-- Depends on 20250101000100, 20250101000200, and 20250101000300. None of them is edited.
-- Trigger errors use the error code as the message text (for example 'event_full') with the
-- SQLSTATE noted in each trigger, so the functions and the API can map them.
--
-- ROLLBACK NOTE (Supabase CLI migrations have no automatic down step). To revert this file,
-- revert any later section of it first (the app.* functions), then run in order:
--   UPDATE public.permissions SET is_enforced = false
--    WHERE code IN ('events.manage', 'events.publish', 'registrations.view',
--                   'attendance.scan', 'attendance.view', 'attendance.reverse');
--   DROP TABLE IF EXISTS public.event_checkins, public.event_registrations,
--     public.event_ticket_types, public.events;
--   DROP FUNCTION IF EXISTS app.events_transition_guard(), app.events_lock_guard(),
--     app.events_publish_guard(), app.events_no_delete(), app.ticket_types_currency(),
--     app.ticket_types_price_guard(), app.ticket_types_registration_guard(),
--     app.registrations_status_guard(), app.registrations_ticket_guard(),
--     app.registrations_capacity_check(), app.checkins_event_match(),
--     app.checkins_update_guard();
-- Dropping the tables discards every event, ticket type, registration, and check-in.
-- Audit rows already written stay (audit_logs is append-only).

-- ---------------------------------------------------------------------------
-- Tables
-- ---------------------------------------------------------------------------
CREATE TABLE public.events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES public.organizations(id) ON DELETE RESTRICT,
  title text NOT NULL,
  description text NOT NULL DEFAULT '',
  format text NOT NULL,
  visibility text NOT NULL DEFAULT 'public',
  cost_designation text NOT NULL,
  starts_at timestamptz NOT NULL,
  ends_at timestamptz NOT NULL,
  registration_opens_at timestamptz NOT NULL,
  registration_closes_at timestamptz NOT NULL,
  location text NULL,
  online_url text NULL,
  status text NOT NULL DEFAULT 'draft',
  published_at timestamptz NULL,
  cancelled_at timestamptz NULL,
  completed_at timestamptz NULL,
  archived_at timestamptz NULL,
  cancel_reason text NULL,
  created_by uuid NOT NULL REFERENCES public.profiles(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT events_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT events_title_len CHECK (char_length(btrim(title)) BETWEEN 3 AND 120),
  CONSTRAINT events_description_len CHECK (char_length(description) <= 5000),
  CONSTRAINT events_format_chk CHECK (format IN ('physical', 'online', 'hybrid')),
  CONSTRAINT events_visibility_chk CHECK (visibility IN ('public', 'members_only')),
  CONSTRAINT events_cost_designation_chk CHECK (cost_designation IN ('free', 'paid')),
  CONSTRAINT events_time_order_chk CHECK (ends_at > starts_at),
  CONSTRAINT events_registration_window_chk CHECK (
    registration_closes_at > registration_opens_at AND registration_closes_at <= ends_at),
  CONSTRAINT events_location_len CHECK (location IS NULL OR char_length(location) <= 200),
  CONSTRAINT events_online_url_chk CHECK (
    online_url IS NULL OR (char_length(online_url) <= 2048 AND online_url ~ '^https://')),
  CONSTRAINT events_status_chk CHECK (
    status IN ('draft', 'published', 'cancelled', 'completed', 'archived')),
  CONSTRAINT events_cancel_reason_len CHECK (
    cancel_reason IS NULL OR char_length(btrim(cancel_reason)) BETWEEN 3 AND 500),
  CONSTRAINT events_publish_fields_chk CHECK (
    status IN ('draft', 'cancelled')
    OR ((format = 'online' OR btrim(coalesce(location, '')) <> '')
        AND (format = 'physical' OR btrim(coalesce(online_url, '')) <> ''))),
  CONSTRAINT events_status_ts_chk CHECK (
    (status NOT IN ('published', 'completed') OR published_at IS NOT NULL)
    AND (status <> 'completed' OR completed_at IS NOT NULL)
    AND (status <> 'cancelled' OR (cancelled_at IS NOT NULL AND cancel_reason IS NOT NULL))
    AND (status <> 'archived' OR archived_at IS NOT NULL))
);

CREATE INDEX events_org_status_starts_idx
  ON public.events (organization_id, status, starts_at DESC, id);
CREATE INDEX events_public_starts_idx
  ON public.events (starts_at) WHERE status = 'published' AND visibility = 'public';

CREATE TABLE public.event_ticket_types (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  name text NOT NULL,
  price_minor bigint NOT NULL,
  currency char(3) NOT NULL,
  capacity integer NOT NULL,
  sales_open_at timestamptz NOT NULL,
  sales_close_at timestamptz NOT NULL,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT event_ticket_types_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT event_ticket_types_event_fk FOREIGN KEY (organization_id, event_id)
    REFERENCES public.events (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT event_ticket_types_name_len CHECK (char_length(btrim(name)) BETWEEN 2 AND 60),
  CONSTRAINT event_ticket_types_price_chk CHECK (price_minor >= 0),
  CONSTRAINT event_ticket_types_currency_fmt CHECK (currency ~ '^[A-Z]{3}$'),
  CONSTRAINT event_ticket_types_capacity_chk CHECK (capacity >= 1),
  CONSTRAINT event_ticket_types_sales_window_chk CHECK (sales_close_at > sales_open_at)
);

CREATE UNIQUE INDEX event_ticket_types_name_key
  ON public.event_ticket_types (event_id, lower(btrim(name)));
CREATE INDEX event_ticket_types_org_event_idx
  ON public.event_ticket_types (organization_id, event_id);

CREATE TABLE public.event_registrations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  ticket_type_id uuid NOT NULL,
  user_id uuid NOT NULL REFERENCES public.profiles(id),
  status text NOT NULL,
  price_minor_snapshot bigint NOT NULL,
  currency char(3) NOT NULL,
  ticket_token_hash char(64) NULL,
  ticket_version integer NOT NULL DEFAULT 0,
  ticket_issued_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  cancelled_at timestamptz NULL,
  cancelled_by uuid NULL REFERENCES public.profiles(id),
  CONSTRAINT event_registrations_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT event_registrations_event_fk FOREIGN KEY (organization_id, event_id)
    REFERENCES public.events (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT event_registrations_ticket_type_fk FOREIGN KEY (organization_id, ticket_type_id)
    REFERENCES public.event_ticket_types (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT event_registrations_status_chk CHECK (
    status IN ('pending_payment', 'confirmed', 'cancelled', 'rejected')),
  CONSTRAINT event_registrations_price_chk CHECK (price_minor_snapshot >= 0),
  CONSTRAINT event_registrations_currency_fmt CHECK (currency ~ '^[A-Z]{3}$'),
  CONSTRAINT event_registrations_hash_fmt CHECK (
    ticket_token_hash IS NULL OR ticket_token_hash ~ '^[0-9a-f]{64}$'),
  CONSTRAINT event_registrations_version_chk CHECK (ticket_version >= 0),
  CONSTRAINT registrations_ticket_chk CHECK (
    ticket_token_hash IS NULL OR status = 'confirmed'),
  CONSTRAINT event_registrations_cancelled_chk CHECK (
    (cancelled_at IS NULL) = (cancelled_by IS NULL)
    AND ((status = 'cancelled') = (cancelled_at IS NOT NULL)))
);

CREATE UNIQUE INDEX event_registrations_active_user_key
  ON public.event_registrations (event_id, user_id)
  WHERE status IN ('pending_payment', 'confirmed');
CREATE UNIQUE INDEX event_registrations_token_hash_key
  ON public.event_registrations (ticket_token_hash) WHERE ticket_token_hash IS NOT NULL;
CREATE INDEX event_registrations_event_status_idx
  ON public.event_registrations (organization_id, event_id, status, created_at, id);
CREATE INDEX event_registrations_user_idx
  ON public.event_registrations (user_id, created_at DESC, id);
CREATE INDEX event_registrations_ticket_type_active_idx
  ON public.event_registrations (ticket_type_id)
  WHERE status IN ('pending_payment', 'confirmed');

CREATE TABLE public.event_checkins (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  event_id uuid NOT NULL,
  registration_id uuid NOT NULL,
  method text NOT NULL,
  checked_in_by uuid NOT NULL REFERENCES public.profiles(id),
  checked_in_at timestamptz NOT NULL DEFAULT now(),
  reversed_at timestamptz NULL,
  reversed_by uuid NULL REFERENCES public.profiles(id),
  reversal_reason text NULL,
  CONSTRAINT event_checkins_org_id_key UNIQUE (organization_id, id),
  CONSTRAINT event_checkins_event_fk FOREIGN KEY (organization_id, event_id)
    REFERENCES public.events (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT event_checkins_registration_fk FOREIGN KEY (organization_id, registration_id)
    REFERENCES public.event_registrations (organization_id, id) ON DELETE RESTRICT,
  CONSTRAINT event_checkins_method_chk CHECK (method IN ('qr', 'manual')),
  CONSTRAINT event_checkins_reversal_chk CHECK (
    (reversed_at IS NULL) = (reversed_by IS NULL)
    AND (reversed_at IS NULL) = (reversal_reason IS NULL)),
  CONSTRAINT event_checkins_reason_len CHECK (
    reversal_reason IS NULL OR char_length(btrim(reversal_reason)) BETWEEN 3 AND 500)
);

CREATE UNIQUE INDEX event_checkins_active_registration_key
  ON public.event_checkins (registration_id) WHERE reversed_at IS NULL;
CREATE INDEX event_checkins_event_idx
  ON public.event_checkins (organization_id, event_id, checked_in_at DESC);

-- ---------------------------------------------------------------------------
-- Guard triggers. Triggers that read other tables are SECURITY DEFINER so forced RLS
-- never hides rows from them. None is granted to an API role.
-- ---------------------------------------------------------------------------

-- Shared by the delete and truncate triggers of all four tables (SQLSTATE 23514).
CREATE FUNCTION app.events_no_delete() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  RAISE EXCEPTION 'delete_not_permitted' USING ERRCODE = '23514';
END
$$;

-- events: status transition pairs (SQLSTATE 23514, 'invalid_event_transition').
CREATE FUNCTION app.events_transition_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
       (OLD.status = 'draft'     AND NEW.status IN ('published', 'cancelled'))
    OR (OLD.status = 'published' AND NEW.status IN ('cancelled', 'completed'))
    OR (OLD.status IN ('completed', 'cancelled') AND NEW.status = 'archived')
  ) THEN
    RAISE EXCEPTION 'invalid_event_transition' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER events_transition_guard
  BEFORE UPDATE OF status ON public.events
  FOR EACH ROW EXECUTE FUNCTION app.events_transition_guard();

-- events: content is frozen after completed, cancelled, archived ('event_locked'); format,
-- visibility, and cost_designation are frozen while published ('event_field_locked').
-- The transition function changes only status and timestamp columns, which stay allowed.
CREATE FUNCTION app.events_lock_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF NEW.organization_id IS DISTINCT FROM OLD.organization_id
     OR NEW.created_by IS DISTINCT FROM OLD.created_by THEN
    RAISE EXCEPTION 'event_field_locked' USING ERRCODE = '23514';
  END IF;
  IF OLD.status IN ('completed', 'cancelled', 'archived') AND
     (OLD.title, OLD.description, OLD.format, OLD.visibility, OLD.cost_designation,
      OLD.starts_at, OLD.ends_at, OLD.registration_opens_at, OLD.registration_closes_at,
      OLD.location, OLD.online_url)
     IS DISTINCT FROM
     (NEW.title, NEW.description, NEW.format, NEW.visibility, NEW.cost_designation,
      NEW.starts_at, NEW.ends_at, NEW.registration_opens_at, NEW.registration_closes_at,
      NEW.location, NEW.online_url) THEN
    RAISE EXCEPTION 'event_locked' USING ERRCODE = '23514';
  END IF;
  IF OLD.status = 'published' AND
     (OLD.format, OLD.visibility, OLD.cost_designation)
     IS DISTINCT FROM (NEW.format, NEW.visibility, NEW.cost_designation) THEN
    RAISE EXCEPTION 'event_field_locked' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER events_lock_guard
  BEFORE UPDATE ON public.events
  FOR EACH ROW EXECUTE FUNCTION app.events_lock_guard();

-- events: publishing needs at least one active ticket type ('no_ticket_type', 23514).
CREATE FUNCTION app.events_publish_guard() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  IF NEW.status = 'published' AND OLD.status IS DISTINCT FROM 'published'
     AND NOT EXISTS (SELECT 1 FROM public.event_ticket_types t
                      WHERE t.organization_id = NEW.organization_id
                        AND t.event_id = NEW.id AND t.is_active) THEN
    RAISE EXCEPTION 'no_ticket_type' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER events_publish_guard
  BEFORE UPDATE OF status ON public.events
  FOR EACH ROW EXECUTE FUNCTION app.events_publish_guard();

CREATE TRIGGER events_no_delete
  BEFORE DELETE ON public.events
  FOR EACH ROW EXECUTE FUNCTION app.events_no_delete();
CREATE TRIGGER events_no_truncate
  BEFORE TRUNCATE ON public.events
  FOR EACH STATEMENT EXECUTE FUNCTION app.events_no_delete();

-- ticket types: currency always comes from the organization; the client value is ignored.
CREATE FUNCTION app.ticket_types_currency() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  SELECT o.currency INTO NEW.currency
    FROM public.organizations o WHERE o.id = NEW.organization_id;
  RETURN NEW;
END
$$;

CREATE TRIGGER ticket_types_currency
  BEFORE INSERT ON public.event_ticket_types
  FOR EACH ROW EXECUTE FUNCTION app.ticket_types_currency();

-- ticket types: price matches the event cost designation ('ticket_price_invalid'), and the
-- sales window ends no later than the event ('ticket_sales_window_invalid'). SQLSTATE 23514.
CREATE FUNCTION app.ticket_types_price_guard() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
DECLARE
  ev public.events%ROWTYPE;
BEGIN
  SELECT * INTO ev FROM public.events e
   WHERE e.organization_id = NEW.organization_id AND e.id = NEW.event_id;
  IF NOT FOUND THEN
    RETURN NEW;
  END IF;
  IF (ev.cost_designation = 'free' AND NEW.price_minor <> 0)
     OR (ev.cost_designation = 'paid' AND NEW.price_minor <= 0) THEN
    RAISE EXCEPTION 'ticket_price_invalid' USING ERRCODE = '23514';
  END IF;
  IF NEW.sales_close_at > ev.ends_at THEN
    RAISE EXCEPTION 'ticket_sales_window_invalid' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER ticket_types_price_guard
  BEFORE INSERT OR UPDATE ON public.event_ticket_types
  FOR EACH ROW EXECUTE FUNCTION app.ticket_types_price_guard();

-- ticket types: after any registration exists, price and currency are fixed and capacity
-- cannot drop below the active count ('ticket_type_locked', 23514). The UPDATE already holds
-- the ticket type row lock that registration takes, so the count cannot move underneath it.
CREATE FUNCTION app.ticket_types_registration_guard() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
BEGIN
  IF NEW.organization_id IS DISTINCT FROM OLD.organization_id
     OR NEW.event_id IS DISTINCT FROM OLD.event_id THEN
    RAISE EXCEPTION 'ticket_type_locked' USING ERRCODE = '23514';
  END IF;
  IF (NEW.price_minor IS DISTINCT FROM OLD.price_minor
      OR NEW.currency IS DISTINCT FROM OLD.currency)
     AND EXISTS (SELECT 1 FROM public.event_registrations r WHERE r.ticket_type_id = OLD.id) THEN
    RAISE EXCEPTION 'ticket_type_locked' USING ERRCODE = '23514';
  END IF;
  IF NEW.capacity < OLD.capacity
     AND NEW.capacity < (SELECT count(*) FROM public.event_registrations r
                          WHERE r.ticket_type_id = OLD.id
                            AND r.status IN ('pending_payment', 'confirmed')) THEN
    RAISE EXCEPTION 'ticket_type_locked' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER ticket_types_registration_guard
  BEFORE UPDATE ON public.event_ticket_types
  FOR EACH ROW EXECUTE FUNCTION app.ticket_types_registration_guard();

CREATE TRIGGER ticket_types_no_delete
  BEFORE DELETE ON public.event_ticket_types
  FOR EACH ROW EXECUTE FUNCTION app.events_no_delete();
CREATE TRIGGER ticket_types_no_truncate
  BEFORE TRUNCATE ON public.event_ticket_types
  FOR EACH STATEMENT EXECUTE FUNCTION app.events_no_delete();

-- registrations: allowed status pairs, and a paid registration is never 'confirmed' until
-- Stage 8 replaces this trigger (Requirement 8.3). SQLSTATE 23514.
CREATE FUNCTION app.registrations_status_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF NEW.status = 'confirmed' AND NEW.price_minor_snapshot > 0 THEN
    RAISE EXCEPTION 'paid_registration_not_confirmable' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF NEW.organization_id IS DISTINCT FROM OLD.organization_id
       OR NEW.event_id IS DISTINCT FROM OLD.event_id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id THEN
      RAISE EXCEPTION 'registration_field_locked' USING ERRCODE = '23514';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
         (OLD.status = 'pending_payment' AND NEW.status IN ('confirmed', 'rejected', 'cancelled'))
      OR (OLD.status = 'confirmed' AND NEW.status = 'cancelled')
    ) THEN
      RAISE EXCEPTION 'invalid_registration_transition' USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER registrations_status_guard
  BEFORE INSERT OR UPDATE ON public.event_registrations
  FOR EACH ROW EXECUTE FUNCTION app.registrations_status_guard();

-- registrations: ticket columns change only while app.ticket_write is 'on' (transaction-local,
-- set by the SECURITY DEFINER functions; app_authenticated cannot UPDATE the table). 42501.
CREATE FUNCTION app.registrations_ticket_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF (NEW.ticket_token_hash IS DISTINCT FROM OLD.ticket_token_hash
      OR NEW.ticket_version IS DISTINCT FROM OLD.ticket_version
      OR NEW.ticket_issued_at IS DISTINCT FROM OLD.ticket_issued_at)
     AND coalesce(current_setting('app.ticket_write', true), 'off') <> 'on' THEN
    RAISE EXCEPTION 'ticket_write_not_permitted' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER registrations_ticket_guard
  BEFORE UPDATE ON public.event_registrations
  FOR EACH ROW EXECUTE FUNCTION app.registrations_ticket_guard();

-- registrations: deferred capacity re-check. Locks the ticket type row, then counts active
-- rows in a fresh statement snapshot, so a direct insert serializes against the functions
-- and cannot oversell ('event_full', 23514).
CREATE FUNCTION app.registrations_capacity_check() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
DECLARE
  cap integer;
  active_count bigint;
BEGIN
  IF NEW.status NOT IN ('pending_payment', 'confirmed') THEN
    RETURN NULL;
  END IF;
  SELECT t.capacity INTO cap
    FROM public.event_ticket_types t
   WHERE t.organization_id = NEW.organization_id AND t.id = NEW.ticket_type_id
     FOR UPDATE;
  SELECT count(*) INTO active_count
    FROM public.event_registrations r
   WHERE r.ticket_type_id = NEW.ticket_type_id
     AND r.status IN ('pending_payment', 'confirmed');
  IF active_count > cap THEN
    RAISE EXCEPTION 'event_full' USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END
$$;

CREATE CONSTRAINT TRIGGER registrations_capacity_check
  AFTER INSERT OR UPDATE OF status, ticket_type_id ON public.event_registrations
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.registrations_capacity_check();

CREATE TRIGGER registrations_no_delete
  BEFORE DELETE ON public.event_registrations
  FOR EACH ROW EXECUTE FUNCTION app.events_no_delete();
CREATE TRIGGER registrations_no_truncate
  BEFORE TRUNCATE ON public.event_registrations
  FOR EACH STATEMENT EXECUTE FUNCTION app.events_no_delete();

-- check-ins: the registration belongs to the stated event ('checkin_event_mismatch') and is
-- confirmed ('registration_not_confirmed'). SQLSTATE 23514.
CREATE FUNCTION app.checkins_event_match() RETURNS trigger
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
  AS $$
DECLARE
  reg_event uuid;
  reg_status text;
BEGIN
  SELECT r.event_id, r.status INTO reg_event, reg_status
    FROM public.event_registrations r
   WHERE r.organization_id = NEW.organization_id AND r.id = NEW.registration_id;
  IF reg_event IS DISTINCT FROM NEW.event_id THEN
    RAISE EXCEPTION 'checkin_event_mismatch' USING ERRCODE = '23514';
  END IF;
  IF reg_status IS DISTINCT FROM 'confirmed' THEN
    RAISE EXCEPTION 'registration_not_confirmed' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER checkins_event_match
  BEFORE INSERT ON public.event_checkins
  FOR EACH ROW EXECUTE FUNCTION app.checkins_event_match();

-- check-ins: an UPDATE may only set the three reversal columns, once ('checkin_already_reversed',
-- 'checkin_field_locked'). SQLSTATE 23514.
CREATE FUNCTION app.checkins_update_guard() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog
  AS $$
BEGIN
  IF OLD.reversed_at IS NOT NULL THEN
    RAISE EXCEPTION 'checkin_already_reversed' USING ERRCODE = '23514';
  END IF;
  IF (OLD.id, OLD.organization_id, OLD.event_id, OLD.registration_id, OLD.method,
      OLD.checked_in_by, OLD.checked_in_at)
     IS DISTINCT FROM
     (NEW.id, NEW.organization_id, NEW.event_id, NEW.registration_id, NEW.method,
      NEW.checked_in_by, NEW.checked_in_at) THEN
    RAISE EXCEPTION 'checkin_field_locked' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER checkins_update_guard
  BEFORE UPDATE ON public.event_checkins
  FOR EACH ROW EXECUTE FUNCTION app.checkins_update_guard();

CREATE TRIGGER checkins_no_delete
  BEFORE DELETE ON public.event_checkins
  FOR EACH ROW EXECUTE FUNCTION app.events_no_delete();
CREATE TRIGGER checkins_no_truncate
  BEFORE TRUNCATE ON public.event_checkins
  FOR EACH STATEMENT EXECUTE FUNCTION app.events_no_delete();

REVOKE ALL ON FUNCTION
  app.events_no_delete(),
  app.events_transition_guard(),
  app.events_lock_guard(),
  app.events_publish_guard(),
  app.ticket_types_currency(),
  app.ticket_types_price_guard(),
  app.ticket_types_registration_guard(),
  app.registrations_status_guard(),
  app.registrations_ticket_guard(),
  app.registrations_capacity_check(),
  app.checkins_event_match(),
  app.checkins_update_guard()
  FROM PUBLIC, anon, authenticated;

-- ---------------------------------------------------------------------------
-- RLS and privileges: SELECT only. No INSERT, UPDATE, or DELETE policy exists.
-- ---------------------------------------------------------------------------
ALTER TABLE public.events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.events FORCE ROW LEVEL SECURITY;
ALTER TABLE public.event_ticket_types ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.event_ticket_types FORCE ROW LEVEL SECURITY;
ALTER TABLE public.event_registrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.event_registrations FORCE ROW LEVEL SECURITY;
ALTER TABLE public.event_checkins ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.event_checkins FORCE ROW LEVEL SECURITY;

CREATE POLICY events_select ON public.events
  FOR SELECT TO app_authenticated
  USING (
    app.is_active_member(organization_id)
    AND (status <> 'draft' OR app.has_permission(organization_id, 'events.manage'))
  );

-- Visible when the parent event is visible (the subquery runs under the events policy).
CREATE POLICY event_ticket_types_select ON public.event_ticket_types
  FOR SELECT TO app_authenticated
  USING (EXISTS (
    SELECT 1 FROM public.events e
     WHERE e.organization_id = event_ticket_types.organization_id
       AND e.id = event_ticket_types.event_id
  ));

CREATE POLICY event_registrations_select ON public.event_registrations
  FOR SELECT TO app_authenticated
  USING (
    user_id = app.current_user_id()
    OR app.has_permission(organization_id, 'registrations.view')
  );

CREATE POLICY event_checkins_select ON public.event_checkins
  FOR SELECT TO app_authenticated
  USING (
    app.has_permission(organization_id, 'attendance.view')
    OR app.has_permission(organization_id, 'attendance.scan')
    OR EXISTS (
      SELECT 1 FROM public.event_registrations r
       WHERE r.organization_id = event_checkins.organization_id
         AND r.id = event_checkins.registration_id
         AND r.user_id = app.current_user_id()
    )
  );

REVOKE ALL ON public.events, public.event_ticket_types, public.event_registrations,
  public.event_checkins FROM PUBLIC, anon, authenticated, app_authenticated;

GRANT SELECT ON public.events, public.event_ticket_types, public.event_registrations,
  public.event_checkins TO app_authenticated;

-- ---------------------------------------------------------------------------
-- Seed: the six event permission codes already exist. Only is_enforced changes.
-- No permission row is inserted or deleted.
-- ---------------------------------------------------------------------------
UPDATE public.permissions
   SET is_enforced = true
 WHERE code IN ('events.manage', 'events.publish', 'registrations.view',
                'attendance.scan', 'attendance.view', 'attendance.reverse');

-- ===========================================================================
-- Part 2 (task 2.2): app.* SECURITY DEFINER functions
-- ===========================================================================
-- Conventions. Every function sets search_path = '' and qualifies every object. Errors raise
-- the error code as the message with SQLSTATE P0001 (not_found, event_full, ...), or 42501 for
-- 'forbidden'. Lock order is event, ticket type, registration, check-in (D-3). Write functions
-- take clock_timestamp() after their locks are held. Audit rows go through audit.append in
-- the same transaction. Metadata holds identifiers, changed_fields, ticket_version,
-- reason_length, from, and to. Never a token, hash, reason text, description, or email.
-- Ticket columns change only while app.ticket_write is 'on' (set transaction-locally here).
-- ROLLBACK for this part: DROP FUNCTION IF EXISTS every app.* function created below by name.

-- ---------------------------------------------------------------------------
-- Event writes
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.create_event(org uuid, patch jsonb, request_id uuid) RETURNS uuid
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  t timestamptz;
  starts timestamptz;
  opens timestamptz;
  closes timestamptz;
  new_id uuid;
BEGIN
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'events.manage');
  IF patch IS NULL OR jsonb_typeof(patch) <> 'object'
     OR EXISTS (SELECT 1 FROM jsonb_object_keys(patch) k
                 WHERE k <> ALL (ARRAY['title', 'description', 'format', 'visibility',
                                       'cost_designation', 'starts_at', 'ends_at',
                                       'registration_opens_at', 'registration_closes_at',
                                       'location', 'online_url']))
     OR EXISTS (SELECT 1 FROM jsonb_each(patch) e
                 WHERE e.value = 'null'::jsonb AND e.key NOT IN ('location', 'online_url')
                   AND e.key NOT IN ('registration_opens_at', 'registration_closes_at'))
     OR NOT (patch ? 'title' AND patch ? 'format' AND patch ? 'cost_designation'
             AND patch ? 'starts_at' AND patch ? 'ends_at') THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;

  t := clock_timestamp();
  starts := (patch ->> 'starts_at')::timestamptz;
  -- D-4: the registration window defaults to creation time through the event start.
  opens := COALESCE((patch ->> 'registration_opens_at')::timestamptz, t);
  closes := COALESCE((patch ->> 'registration_closes_at')::timestamptz, starts);

  INSERT INTO public.events
    (organization_id, title, description, format, visibility, cost_designation, starts_at,
     ends_at, registration_opens_at, registration_closes_at, location, online_url, created_by)
  VALUES
    (org, btrim(patch ->> 'title'), COALESCE(patch ->> 'description', ''), patch ->> 'format',
     COALESCE(patch ->> 'visibility', 'public'), patch ->> 'cost_designation', starts,
     (patch ->> 'ends_at')::timestamptz, opens, closes, patch ->> 'location',
     patch ->> 'online_url', caller)
  RETURNING id INTO new_id;

  PERFORM audit.append('event.created', org, 'event', new_id, 'user', request_id,
            jsonb_build_object('event_id', new_id));
  RETURN new_id;
END
$$;

CREATE FUNCTION app.update_event(org uuid, event uuid, patch jsonb, request_id uuid) RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_variable
DECLARE
  cur public.events%ROWTYPE;
  nxt public.events%ROWTYPE;
  changed text[];
BEGIN
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'events.manage');
  IF patch IS NULL OR jsonb_typeof(patch) <> 'object' OR patch = '{}'::jsonb
     OR EXISTS (SELECT 1 FROM jsonb_object_keys(patch) k
                 WHERE k <> ALL (ARRAY['title', 'description', 'format', 'visibility',
                                       'cost_designation', 'starts_at', 'ends_at',
                                       'registration_opens_at', 'registration_closes_at',
                                       'location', 'online_url']))
     OR EXISTS (SELECT 1 FROM jsonb_each(patch) e
                 WHERE e.value = 'null'::jsonb AND e.key NOT IN ('location', 'online_url')) THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;

  SELECT e.* INTO cur
    FROM public.events e
   WHERE e.organization_id = org AND e.id = event
     FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF cur.status IN ('completed', 'cancelled', 'archived') THEN
    RAISE EXCEPTION 'event_locked' USING ERRCODE = 'P0001';
  END IF;

  nxt := cur;
  IF patch ? 'title' THEN nxt.title := btrim(patch ->> 'title'); END IF;
  IF patch ? 'description' THEN nxt.description := patch ->> 'description'; END IF;
  IF patch ? 'format' THEN nxt.format := patch ->> 'format'; END IF;
  IF patch ? 'visibility' THEN nxt.visibility := patch ->> 'visibility'; END IF;
  IF patch ? 'cost_designation' THEN nxt.cost_designation := patch ->> 'cost_designation'; END IF;
  IF patch ? 'starts_at' THEN nxt.starts_at := (patch ->> 'starts_at')::timestamptz; END IF;
  IF patch ? 'ends_at' THEN nxt.ends_at := (patch ->> 'ends_at')::timestamptz; END IF;
  IF patch ? 'registration_opens_at' THEN
    nxt.registration_opens_at := (patch ->> 'registration_opens_at')::timestamptz;
  END IF;
  IF patch ? 'registration_closes_at' THEN
    nxt.registration_closes_at := (patch ->> 'registration_closes_at')::timestamptz;
  END IF;
  IF patch ? 'location' THEN nxt.location := patch ->> 'location'; END IF;
  IF patch ? 'online_url' THEN nxt.online_url := patch ->> 'online_url'; END IF;

  IF cur.status = 'published'
     AND (cur.format, cur.visibility, cur.cost_designation)
         IS DISTINCT FROM (nxt.format, nxt.visibility, nxt.cost_designation) THEN
    RAISE EXCEPTION 'event_field_locked' USING ERRCODE = 'P0001';
  END IF;

  IF nxt.cost_designation IS DISTINCT FROM cur.cost_designation AND EXISTS (
       SELECT 1 FROM public.event_ticket_types t
        WHERE t.organization_id = org AND t.event_id = event
          AND ((nxt.cost_designation = 'free' AND t.price_minor <> 0)
               OR (nxt.cost_designation = 'paid' AND t.price_minor <= 0))) THEN
    RAISE EXCEPTION 'cost_designation_conflict' USING ERRCODE = 'P0001';
  END IF;

  -- D-12: while an active registration exists, the time window may only widen.
  IF (nxt.starts_at > cur.starts_at OR nxt.ends_at < cur.ends_at
      OR nxt.registration_closes_at < cur.registration_closes_at)
     AND EXISTS (SELECT 1 FROM public.event_registrations r
                  WHERE r.organization_id = org AND r.event_id = event
                    AND r.status IN ('pending_payment', 'confirmed')) THEN
    RAISE EXCEPTION 'event_field_locked' USING ERRCODE = 'P0001';
  END IF;

  IF nxt.ends_at < cur.ends_at AND EXISTS (
       SELECT 1 FROM public.event_ticket_types t
        WHERE t.organization_id = org AND t.event_id = event
          AND t.sales_close_at > nxt.ends_at) THEN
    RAISE EXCEPTION 'ticket_sales_window_invalid' USING ERRCODE = 'P0001';
  END IF;

  IF cur.status = 'published'
     AND ((nxt.format <> 'online' AND btrim(COALESCE(nxt.location, '')) = '')
          OR (nxt.format <> 'physical' AND btrim(COALESCE(nxt.online_url, '')) = '')) THEN
    RAISE EXCEPTION 'event_incomplete' USING ERRCODE = 'P0001';
  END IF;

  SELECT COALESCE(array_agg(n.key ORDER BY n.key), ARRAY[]::text[]) INTO changed
    FROM jsonb_each(to_jsonb(nxt)) n
    JOIN jsonb_each(to_jsonb(cur)) o ON o.key = n.key
   WHERE n.value IS DISTINCT FROM o.value AND n.key <> 'updated_at';

  UPDATE public.events e
     SET title = nxt.title, description = nxt.description, format = nxt.format,
         visibility = nxt.visibility, cost_designation = nxt.cost_designation,
         starts_at = nxt.starts_at, ends_at = nxt.ends_at,
         registration_opens_at = nxt.registration_opens_at,
         registration_closes_at = nxt.registration_closes_at,
         location = nxt.location, online_url = nxt.online_url, updated_at = clock_timestamp()
   WHERE e.organization_id = org AND e.id = event;

  PERFORM audit.append('event.updated', org, 'event', event, 'user', request_id,
            jsonb_build_object('event_id', event, 'changed_fields', to_jsonb(changed)));
END
$$;

-- action: publish (events.publish), cancel, complete, archive (events.manage). Returns the new status.
CREATE FUNCTION app.transition_event(org uuid, event uuid, action text, reason text,
                                     request_id uuid)
  RETURNS text
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_variable
DECLARE
  cur public.events%ROWTYPE;
  target text;
  clean_reason text;
  t timestamptz;
  rows_changed integer;
BEGIN
  PERFORM app.require_operational(org);
  IF action IS NULL OR action NOT IN ('publish', 'cancel', 'complete', 'archive') THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;
  PERFORM app.require_permission(org, CASE action WHEN 'publish' THEN 'events.publish'
                                                  ELSE 'events.manage' END);
  IF action = 'cancel' THEN
    clean_reason := btrim(reason);
    IF clean_reason IS NULL OR char_length(clean_reason) NOT BETWEEN 3 AND 500 THEN
      RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
    END IF;
  END IF;

  SELECT e.* INTO cur
    FROM public.events e
   WHERE e.organization_id = org AND e.id = event
     FOR UPDATE;
  IF NOT FOUND OR (cur.status = 'draft' AND NOT app.has_permission(org, 'events.manage')) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;

  t := clock_timestamp();
  target := CASE action
    WHEN 'publish' THEN CASE WHEN cur.status = 'draft' THEN 'published' END
    WHEN 'cancel' THEN CASE WHEN cur.status IN ('draft', 'published') THEN 'cancelled' END
    WHEN 'complete' THEN CASE WHEN cur.status = 'published' THEN 'completed' END
    ELSE CASE WHEN cur.status IN ('completed', 'cancelled') THEN 'archived' END
  END;
  IF target IS NULL THEN
    RAISE EXCEPTION 'invalid_event_transition' USING ERRCODE = 'P0001';
  END IF;
  IF action = 'complete' AND t < cur.ends_at THEN
    RAISE EXCEPTION 'event_not_ended' USING ERRCODE = 'P0001';
  END IF;
  IF action = 'publish' THEN
    IF (cur.format <> 'online' AND btrim(COALESCE(cur.location, '')) = '')
       OR (cur.format <> 'physical' AND btrim(COALESCE(cur.online_url, '')) = '') THEN
      RAISE EXCEPTION 'event_incomplete' USING ERRCODE = 'P0001';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.event_ticket_types tt
                    WHERE tt.organization_id = org AND tt.event_id = event AND tt.is_active) THEN
      RAISE EXCEPTION 'no_ticket_type' USING ERRCODE = 'P0001';
    END IF;
  END IF;

  UPDATE public.events e
     SET status = target,
         published_at = CASE WHEN action = 'publish' THEN t ELSE e.published_at END,
         cancelled_at = CASE WHEN action = 'cancel' THEN t ELSE e.cancelled_at END,
         cancel_reason = CASE WHEN action = 'cancel' THEN clean_reason ELSE e.cancel_reason END,
         completed_at = CASE WHEN action = 'complete' THEN t ELSE e.completed_at END,
         archived_at = CASE WHEN action = 'archive' THEN t ELSE e.archived_at END,
         updated_at = t
   WHERE e.organization_id = org AND e.id = event AND e.status = cur.status;
  GET DIAGNOSTICS rows_changed = ROW_COUNT;
  IF rows_changed <> 1 THEN
    RAISE EXCEPTION 'invalid_event_transition' USING ERRCODE = 'P0001';
  END IF;

  PERFORM audit.append('event.' || CASE action WHEN 'publish' THEN 'published'
                                               WHEN 'cancel' THEN 'cancelled'
                                               WHEN 'complete' THEN 'completed'
                                               ELSE 'archived' END,
            org, 'event', event, 'user', request_id,
            jsonb_build_object('event_id', event, 'from', cur.status, 'to', target)
            || CASE WHEN action = 'cancel'
                    THEN jsonb_build_object('reason_length', char_length(clean_reason))
                    ELSE '{}'::jsonb END);
  RETURN target;
END
$$;

-- ---------------------------------------------------------------------------
-- Ticket type writes
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.create_ticket_type(org uuid, event uuid, patch jsonb, request_id uuid)
  RETURNS uuid
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_variable
DECLARE
  ev public.events%ROWTYPE;
  org_currency text;
  new_id uuid;
BEGIN
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'events.manage');
  IF patch IS NULL OR jsonb_typeof(patch) <> 'object'
     OR EXISTS (SELECT 1 FROM jsonb_object_keys(patch) k
                 WHERE k <> ALL (ARRAY['name', 'price_minor', 'capacity', 'sales_open_at',
                                       'sales_close_at', 'is_active']))
     OR EXISTS (SELECT 1 FROM jsonb_each(patch) e WHERE e.value = 'null'::jsonb)
     OR NOT (patch ? 'name' AND patch ? 'price_minor' AND patch ? 'capacity') THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;

  SELECT e.* INTO ev
    FROM public.events e
   WHERE e.organization_id = org AND e.id = event
     FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF ev.status IN ('completed', 'cancelled', 'archived') THEN
    RAISE EXCEPTION 'event_locked' USING ERRCODE = 'P0001';
  END IF;
  SELECT o.currency INTO org_currency FROM public.organizations o WHERE o.id = org;

  BEGIN
    INSERT INTO public.event_ticket_types
      (organization_id, event_id, name, price_minor, currency, capacity, sales_open_at,
       sales_close_at, is_active)
    VALUES
      (org, event, btrim(patch ->> 'name'), (patch ->> 'price_minor')::bigint, org_currency,
       (patch ->> 'capacity')::integer,
       COALESCE((patch ->> 'sales_open_at')::timestamptz, ev.registration_opens_at),
       COALESCE((patch ->> 'sales_close_at')::timestamptz, ev.registration_closes_at),
       COALESCE((patch ->> 'is_active')::boolean, true))
    RETURNING id INTO new_id;
  EXCEPTION WHEN unique_violation THEN
    RAISE EXCEPTION 'ticket_type_name_taken' USING ERRCODE = 'P0001';
  END;

  PERFORM audit.append('ticket_type.created', org, 'ticket_type', new_id, 'user', request_id,
            jsonb_build_object('event_id', event, 'ticket_type_id', new_id));
  RETURN new_id;
END
$$;

CREATE FUNCTION app.update_ticket_type(org uuid, event uuid, ticket_type uuid, patch jsonb,
                                       request_id uuid)
  RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_variable
DECLARE
  ev public.events%ROWTYPE;
  cur public.event_ticket_types%ROWTYPE;
  nxt public.event_ticket_types%ROWTYPE;
  changed text[];
BEGIN
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'events.manage');
  IF patch IS NULL OR jsonb_typeof(patch) <> 'object' OR patch = '{}'::jsonb
     OR EXISTS (SELECT 1 FROM jsonb_object_keys(patch) k
                 WHERE k <> ALL (ARRAY['name', 'price_minor', 'capacity', 'sales_open_at',
                                       'sales_close_at', 'is_active']))
     OR EXISTS (SELECT 1 FROM jsonb_each(patch) e WHERE e.value = 'null'::jsonb) THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;

  SELECT e.* INTO ev
    FROM public.events e
   WHERE e.organization_id = org AND e.id = event
     FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  SELECT t.* INTO cur
    FROM public.event_ticket_types t
   WHERE t.organization_id = org AND t.event_id = event AND t.id = ticket_type
     FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF ev.status IN ('completed', 'cancelled', 'archived') THEN
    RAISE EXCEPTION 'event_locked' USING ERRCODE = 'P0001';
  END IF;

  nxt := cur;
  IF patch ? 'name' THEN nxt.name := btrim(patch ->> 'name'); END IF;
  IF patch ? 'price_minor' THEN nxt.price_minor := (patch ->> 'price_minor')::bigint; END IF;
  IF patch ? 'capacity' THEN nxt.capacity := (patch ->> 'capacity')::integer; END IF;
  IF patch ? 'sales_open_at' THEN nxt.sales_open_at := (patch ->> 'sales_open_at')::timestamptz; END IF;
  IF patch ? 'sales_close_at' THEN nxt.sales_close_at := (patch ->> 'sales_close_at')::timestamptz; END IF;
  IF patch ? 'is_active' THEN nxt.is_active := (patch ->> 'is_active')::boolean; END IF;

  SELECT COALESCE(array_agg(n.key ORDER BY n.key), ARRAY[]::text[]) INTO changed
    FROM jsonb_each(to_jsonb(nxt)) n
    JOIN jsonb_each(to_jsonb(cur)) o ON o.key = n.key
   WHERE n.value IS DISTINCT FROM o.value AND n.key <> 'updated_at';

  BEGIN
    UPDATE public.event_ticket_types t
       SET name = nxt.name, price_minor = nxt.price_minor, capacity = nxt.capacity,
           sales_open_at = nxt.sales_open_at, sales_close_at = nxt.sales_close_at,
           is_active = nxt.is_active, updated_at = clock_timestamp()
     WHERE t.organization_id = org AND t.id = ticket_type;
  EXCEPTION WHEN unique_violation THEN
    RAISE EXCEPTION 'ticket_type_name_taken' USING ERRCODE = 'P0001';
  END;

  PERFORM audit.append('ticket_type.updated', org, 'ticket_type', ticket_type, 'user', request_id,
            jsonb_build_object('event_id', event, 'ticket_type_id', ticket_type,
                               'changed_fields', to_jsonb(changed)));
END
$$;

-- ---------------------------------------------------------------------------
-- Registration and ticket writes
-- ---------------------------------------------------------------------------
-- token_hash is the SHA-256 hex of a token generated by the API. It is stored only for a free
-- (confirmed) registration and ignored for a paid one. A paid registration is pending_payment.
CREATE FUNCTION app.register_for_event(org uuid, event uuid, ticket_type uuid, token_hash text,
                                       request_id uuid)
  RETURNS TABLE (registration_id uuid, status text, ticket_version integer)
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
DECLARE
  caller uuid := app.current_user_id();
  ev public.events%ROWTYPE;
  tt public.event_ticket_types%ROWTYPE;
  t timestamptz;
  new_status text;
  new_id uuid;
  cname text;
BEGIN
  PERFORM app.require_operational(org);
  IF NOT app.is_active_member(org) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;

  SELECT e.* INTO ev
    FROM public.events e
   WHERE e.organization_id = org AND e.id = register_for_event.event
     FOR SHARE;
  IF NOT FOUND OR (ev.status = 'draft' AND NOT app.has_permission(org, 'events.manage')) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  SELECT x.* INTO tt
    FROM public.event_ticket_types x
   WHERE x.organization_id = org AND x.event_id = register_for_event.event
     AND x.id = register_for_event.ticket_type
     FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;

  t := clock_timestamp();
  IF ev.status = 'cancelled' THEN
    RAISE EXCEPTION 'event_cancelled' USING ERRCODE = 'P0001';
  END IF;
  IF ev.status <> 'published' THEN
    RAISE EXCEPTION 'event_not_open' USING ERRCODE = 'P0001';
  END IF;
  IF t < ev.registration_opens_at OR t >= ev.registration_closes_at THEN
    RAISE EXCEPTION 'registration_closed' USING ERRCODE = 'P0001';
  END IF;
  IF NOT tt.is_active OR t < tt.sales_open_at OR t >= tt.sales_close_at THEN
    RAISE EXCEPTION 'ticket_type_unavailable' USING ERRCODE = 'P0001';
  END IF;
  IF EXISTS (SELECT 1 FROM public.event_registrations r
              WHERE r.event_id = register_for_event.event AND r.user_id = caller
                AND r.status IN ('pending_payment', 'confirmed')) THEN
    RAISE EXCEPTION 'already_registered' USING ERRCODE = 'P0001';
  END IF;
  IF (SELECT count(*) FROM public.event_registrations r
       WHERE r.ticket_type_id = tt.id AND r.status IN ('pending_payment', 'confirmed'))
     >= tt.capacity THEN
    RAISE EXCEPTION 'event_full' USING ERRCODE = 'P0001';
  END IF;

  new_status := CASE WHEN tt.price_minor = 0 THEN 'confirmed' ELSE 'pending_payment' END;
  IF new_status = 'confirmed' AND (token_hash IS NULL OR token_hash !~ '^[0-9a-f]{64}$') THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;

  BEGIN
    INSERT INTO public.event_registrations AS r
      (organization_id, event_id, ticket_type_id, user_id, status, price_minor_snapshot,
       currency, ticket_token_hash, ticket_version, ticket_issued_at)
    VALUES
      (org, register_for_event.event, tt.id, caller, new_status, tt.price_minor, tt.currency,
       CASE WHEN new_status = 'confirmed' THEN token_hash END,
       CASE WHEN new_status = 'confirmed' THEN 1 ELSE 0 END,
       CASE WHEN new_status = 'confirmed' THEN t END)
    RETURNING r.id INTO new_id;
  EXCEPTION WHEN unique_violation THEN
    GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME;
    IF cname = 'event_registrations_active_user_key' THEN
      RAISE EXCEPTION 'already_registered' USING ERRCODE = 'P0001';
    END IF;
    RAISE;
  END;

  PERFORM audit.append('registration.created', org, 'registration', new_id, 'user', request_id,
            jsonb_build_object('registration_id', new_id, 'event_id', register_for_event.event,
                               'ticket_type_id', tt.id, 'status', new_status));
  IF new_status = 'confirmed' THEN
    PERFORM audit.append('ticket.issued', org, 'registration', new_id, 'user', request_id,
              jsonb_build_object('registration_id', new_id, 'event_id', register_for_event.event,
                                 'ticket_version', 1));
  END IF;
  RETURN QUERY SELECT new_id, new_status, CASE WHEN new_status = 'confirmed' THEN 1 ELSE 0 END;
END
$$;

-- The registrant or a caller with events.manage. Any other caller sees not_found.
CREATE FUNCTION app.cancel_registration(org uuid, registration uuid, request_id uuid)
  RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  probe public.event_registrations%ROWTYPE;
  reg public.event_registrations%ROWTYPE;
  by_manager boolean;
  t timestamptz;
BEGIN
  PERFORM app.require_operational(org);
  IF NOT app.is_active_member(org) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  SELECT r.* INTO probe
    FROM public.event_registrations r
   WHERE r.organization_id = org AND r.id = registration;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  by_manager := app.has_permission(org, 'events.manage');
  IF probe.user_id <> caller AND NOT by_manager THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;

  -- Lock order: event, ticket type, registration.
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
     SET status = 'cancelled', cancelled_at = t, cancelled_by = caller,
         ticket_token_hash = NULL, updated_at = t
   WHERE r.organization_id = org AND r.id = registration;
  PERFORM set_config('app.ticket_write', 'off', true);

  PERFORM audit.append('registration.cancelled', org, 'registration', registration, 'user',
            request_id,
            jsonb_build_object('registration_id', registration, 'event_id', reg.event_id,
                               'from', reg.status, 'by_manager', reg.user_id <> caller));
END
$$;

-- Registrant only. Replaces the stored hash and adds 1 to ticket_version. Returns the version.
CREATE FUNCTION app.issue_ticket(org uuid, registration uuid, token_hash text, request_id uuid)
  RETURNS integer
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  probe public.event_registrations%ROWTYPE;
  reg public.event_registrations%ROWTYPE;
  ev public.events%ROWTYPE;
  t timestamptz;
  new_version integer;
BEGIN
  PERFORM app.require_operational(org);
  IF NOT app.is_active_member(org) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  SELECT r.* INTO probe
    FROM public.event_registrations r
   WHERE r.organization_id = org AND r.id = registration AND r.user_id = caller;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  IF token_hash IS NULL OR token_hash !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;

  SELECT e.* INTO ev
    FROM public.events e
   WHERE e.organization_id = org AND e.id = probe.event_id
     FOR SHARE;
  SELECT r.* INTO reg
    FROM public.event_registrations r
   WHERE r.organization_id = org AND r.id = registration
     FOR UPDATE;

  IF reg.status <> 'confirmed' THEN
    RAISE EXCEPTION 'registration_not_confirmed' USING ERRCODE = 'P0001';
  END IF;
  IF ev.status = 'cancelled' THEN
    RAISE EXCEPTION 'event_cancelled' USING ERRCODE = 'P0001';
  END IF;
  IF ev.status <> 'published' THEN
    RAISE EXCEPTION 'event_not_open' USING ERRCODE = 'P0001';
  END IF;

  t := clock_timestamp();
  new_version := reg.ticket_version + 1;
  PERFORM set_config('app.ticket_write', 'on', true);
  UPDATE public.event_registrations r
     SET ticket_token_hash = token_hash, ticket_version = new_version,
         ticket_issued_at = t, updated_at = t
   WHERE r.organization_id = org AND r.id = registration;
  PERFORM set_config('app.ticket_write', 'off', true);

  PERFORM audit.append('ticket.issued', org, 'registration', registration, 'user', request_id,
            jsonb_build_object('registration_id', registration, 'event_id', reg.event_id,
                               'ticket_version', new_version));
  RETURN new_version;
END
$$;

-- ---------------------------------------------------------------------------
-- Attendance writes
-- ---------------------------------------------------------------------------
-- Any unusable token (unknown, rotated, cancelled, other event or organization) raises the one
-- code ticket_not_found. No audit row is written for a rejection (the transaction rolls back).
CREATE FUNCTION app.record_check_in(org uuid, event uuid, token_hash text, request_id uuid)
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

  SELECT p.display_name, x.name INTO attendee, tt_name
    FROM public.profiles p, public.event_ticket_types x
   WHERE p.id = reg.user_id AND x.organization_id = org AND x.id = reg.ticket_type_id;

  PERFORM audit.append('checkin.recorded', org, 'checkin', new_id, 'user', request_id,
            jsonb_build_object('checkin_id', new_id, 'event_id', record_check_in.event,
                               'registration_id', reg.id, 'method', 'qr'));
  RETURN QUERY SELECT new_id, attendee, tt_name, t;
END
$$;

CREATE FUNCTION app.record_manual_check_in(org uuid, event uuid, registration uuid,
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

  SELECT p.display_name, x.name INTO attendee, tt_name
    FROM public.profiles p, public.event_ticket_types x
   WHERE p.id = reg.user_id AND x.organization_id = org AND x.id = reg.ticket_type_id;

  PERFORM audit.append('checkin.recorded', org, 'checkin', new_id, 'user', request_id,
            jsonb_build_object('checkin_id', new_id, 'event_id', record_manual_check_in.event,
                               'registration_id', reg.id, 'method', 'manual'));
  RETURN QUERY SELECT new_id, attendee, tt_name, t;
END
$$;

CREATE FUNCTION app.reverse_check_in(org uuid, checkin uuid, reason text, request_id uuid)
  RETURNS void
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_variable
DECLARE
  caller uuid := app.current_user_id();
  probe public.event_checkins%ROWTYPE;
  cur public.event_checkins%ROWTYPE;
  clean_reason text := btrim(reason);
BEGIN
  PERFORM app.require_operational(org);
  PERFORM app.require_permission(org, 'attendance.reverse');
  IF clean_reason IS NULL OR char_length(clean_reason) NOT BETWEEN 3 AND 500 THEN
    RAISE EXCEPTION 'invalid_input' USING ERRCODE = 'P0001';
  END IF;

  SELECT c.* INTO probe
    FROM public.event_checkins c
   WHERE c.organization_id = org AND c.id = checkin;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  PERFORM 1 FROM public.events e
   WHERE e.organization_id = org AND e.id = probe.event_id
     FOR SHARE;
  SELECT c.* INTO cur
    FROM public.event_checkins c
   WHERE c.organization_id = org AND c.id = checkin
     FOR UPDATE;
  IF cur.reversed_at IS NOT NULL THEN
    RAISE EXCEPTION 'checkin_already_reversed' USING ERRCODE = 'P0001';
  END IF;

  UPDATE public.event_checkins c
     SET reversed_at = clock_timestamp(), reversed_by = caller, reversal_reason = clean_reason
   WHERE c.organization_id = org AND c.id = checkin;

  PERFORM audit.append('checkin.reversed', org, 'checkin', checkin, 'user', request_id,
            jsonb_build_object('checkin_id', checkin, 'event_id', cur.event_id,
                               'registration_id', cur.registration_id,
                               'reason_length', char_length(clean_reason)));
END
$$;

-- ---------------------------------------------------------------------------
-- Reads. Display names only, never email, hash, or version. The cursor is (timestamp, id).
-- page_limit is capped at 101 so the API can request limit + 1 to detect a next page.
-- ---------------------------------------------------------------------------

-- Availability flag per ticket type of the events the caller may see. No counts.
CREATE FUNCTION app.event_ticket_availability(org uuid, event_ids uuid[])
  RETURNS TABLE (event_id uuid, ticket_type_id uuid, is_full boolean)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
BEGIN
  PERFORM app.require_operational(org);
  IF NOT app.is_active_member(org) THEN
    RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0001';
  END IF;
  RETURN QUERY
  SELECT x.event_id, x.id,
         (SELECT count(*) FROM public.event_registrations r
           WHERE r.ticket_type_id = x.id AND r.status IN ('pending_payment', 'confirmed'))
         >= x.capacity
    FROM public.event_ticket_types x
    JOIN public.events e ON e.organization_id = x.organization_id AND e.id = x.event_id
   WHERE x.organization_id = org AND x.event_id = ANY (COALESCE(event_ids, ARRAY[]::uuid[]))
     AND (e.status <> 'draft' OR app.has_permission(org, 'events.manage'))
   ORDER BY x.event_id, x.id;
END
$$;

CREATE FUNCTION app.event_registration_counts(org uuid, event_ids uuid[])
  RETURNS TABLE (event_id uuid, ticket_type_id uuid, confirmed_count bigint,
                 pending_payment_count bigint)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
BEGIN
  PERFORM app.require_operational(org);
  IF NOT (app.has_permission(org, 'registrations.view') OR app.has_permission(org, 'events.manage')) THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY
  SELECT x.event_id, x.id,
         count(*) FILTER (WHERE r.status = 'confirmed'),
         count(*) FILTER (WHERE r.status = 'pending_payment')
    FROM public.event_ticket_types x
    LEFT JOIN public.event_registrations r
           ON r.organization_id = x.organization_id AND r.ticket_type_id = x.id
   WHERE x.organization_id = org AND x.event_id = ANY (COALESCE(event_ids, ARRAY[]::uuid[]))
   GROUP BY x.event_id, x.id
   ORDER BY x.event_id, x.id;
END
$$;

-- Existence (and draft visibility) is checked before the permission, so a foreign event ID
-- gives not_found and not forbidden (Requirement 15.6).
CREATE FUNCTION app.list_event_registrations(org uuid, event uuid, status_filter text,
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
  SELECT r.id, p.display_name, x.name, r.status, r.created_at
    FROM public.event_registrations r
    JOIN public.profiles p ON p.id = r.user_id
    JOIN public.event_ticket_types x ON x.organization_id = r.organization_id AND x.id = r.ticket_type_id
   WHERE r.organization_id = org AND r.event_id = list_event_registrations.event
     AND (status_filter IS NULL OR r.status = status_filter)
     AND (cursor_ts IS NULL OR (r.created_at, r.id) > (cursor_ts, cursor_id))
   ORDER BY r.created_at, r.id
   LIMIT least(greatest(COALESCE(page_limit, 50), 1), 101);
END
$$;

-- Counts and one page in one statement. When the page is empty, one row with NULL item
-- columns still carries the counts. Items are the confirmed registrations.
CREATE FUNCTION app.event_attendance(org uuid, event uuid, page_limit integer,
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
    SELECT r.id AS reg_id, p.display_name AS dname, x.name AS tname, r.status AS rstatus,
           r.created_at AS rcreated, c.checked_in_at AS cin_at, c.id AS cin_id,
           c.method AS cin_method
      FROM public.event_registrations r
      JOIN public.profiles p ON p.id = r.user_id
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

-- The caller's own registrations in approved organizations, newest first.
CREATE FUNCTION app.my_registrations(page_limit integer, cursor_ts timestamptz, cursor_id uuid)
  RETURNS TABLE (registration_id uuid, event_id uuid, event_title text, starts_at timestamptz,
                 ends_at timestamptz, registration_opens_at timestamptz,
                 registration_closes_at timestamptz, event_status text, organization_id uuid,
                 organization_name text, organization_slug text, status text,
                 registered_at timestamptz)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
BEGIN
  IF app.current_user_id() IS NULL THEN
    RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY
  SELECT r.id, e.id, e.title, e.starts_at, e.ends_at, e.registration_opens_at,
         e.registration_closes_at, e.status, o.id, o.name, o.slug::text, r.status, r.created_at
    FROM public.event_registrations r
    JOIN public.events e ON e.organization_id = r.organization_id AND e.id = r.event_id
    JOIN public.organizations o ON o.id = r.organization_id AND o.status = 'approved'
   WHERE r.user_id = app.current_user_id()
     AND (cursor_ts IS NULL OR (r.created_at, r.id) < (cursor_ts, cursor_id))
   ORDER BY r.created_at DESC, r.id DESC
   LIMIT least(greatest(COALESCE(page_limit, 50), 1), 101);
END
$$;

-- ---------------------------------------------------------------------------
-- Public reads (empty claims allowed). Published, public events of approved organizations.
-- Fields are the fixed public set. Location only for physical and hybrid. No counts, no
-- online_url, no organization identifiers. Every miss returns zero rows.
-- ---------------------------------------------------------------------------
CREATE FUNCTION app.public_list_events(slug text, page_limit integer, cursor_ts timestamptz,
                                       cursor_id uuid)
  RETURNS TABLE (event_id uuid, title text, description text, format text, location text,
                 starts_at timestamptz, ends_at timestamptz, cost_designation text,
                 registration_opens_at timestamptz, registration_closes_at timestamptz,
                 ticket_types jsonb)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
BEGIN
  RETURN QUERY
  SELECT e.id, e.title, e.description, e.format,
         CASE WHEN e.format IN ('physical', 'hybrid') THEN e.location END,
         e.starts_at, e.ends_at, e.cost_designation, e.registration_opens_at,
         e.registration_closes_at,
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
   WHERE o.slug::text = lower(btrim(public_list_events.slug)) AND o.status = 'approved'
     AND e.status = 'published' AND e.visibility = 'public'
     AND (cursor_ts IS NULL OR (e.starts_at, e.id) > (cursor_ts, cursor_id))
   ORDER BY e.starts_at, e.id
   LIMIT least(greatest(COALESCE(page_limit, 20), 1), 101);
END
$$;

CREATE FUNCTION app.public_get_event(slug text, event_ref uuid)
  RETURNS TABLE (event_id uuid, title text, description text, format text, location text,
                 starts_at timestamptz, ends_at timestamptz, cost_designation text,
                 registration_opens_at timestamptz, registration_closes_at timestamptz,
                 ticket_types jsonb)
  LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = ''
  AS $$
#variable_conflict use_column
BEGIN
  RETURN QUERY
  SELECT e.id, e.title, e.description, e.format,
         CASE WHEN e.format IN ('physical', 'hybrid') THEN e.location END,
         e.starts_at, e.ends_at, e.cost_designation, e.registration_opens_at,
         e.registration_closes_at,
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
   WHERE o.slug::text = lower(btrim(public_get_event.slug)) AND o.status = 'approved'
     AND e.id = public_get_event.event_ref
     AND e.status = 'published' AND e.visibility = 'public';
END
$$;

-- ---------------------------------------------------------------------------
-- Privileges: EXECUTE for app_authenticated only.
-- ---------------------------------------------------------------------------
REVOKE ALL ON FUNCTION
  app.create_event(uuid, jsonb, uuid),
  app.update_event(uuid, uuid, jsonb, uuid),
  app.transition_event(uuid, uuid, text, text, uuid),
  app.create_ticket_type(uuid, uuid, jsonb, uuid),
  app.update_ticket_type(uuid, uuid, uuid, jsonb, uuid),
  app.register_for_event(uuid, uuid, uuid, text, uuid),
  app.cancel_registration(uuid, uuid, uuid),
  app.issue_ticket(uuid, uuid, text, uuid),
  app.record_check_in(uuid, uuid, text, uuid),
  app.record_manual_check_in(uuid, uuid, uuid, uuid),
  app.reverse_check_in(uuid, uuid, text, uuid),
  app.event_ticket_availability(uuid, uuid[]),
  app.event_registration_counts(uuid, uuid[]),
  app.list_event_registrations(uuid, uuid, text, integer, timestamptz, uuid),
  app.event_attendance(uuid, uuid, integer, timestamptz, uuid),
  app.my_registrations(integer, timestamptz, uuid),
  app.public_list_events(text, integer, timestamptz, uuid),
  app.public_get_event(text, uuid)
  FROM PUBLIC, anon, authenticated, app_authenticated;

GRANT EXECUTE ON FUNCTION
  app.create_event(uuid, jsonb, uuid),
  app.update_event(uuid, uuid, jsonb, uuid),
  app.transition_event(uuid, uuid, text, text, uuid),
  app.create_ticket_type(uuid, uuid, jsonb, uuid),
  app.update_ticket_type(uuid, uuid, uuid, jsonb, uuid),
  app.register_for_event(uuid, uuid, uuid, text, uuid),
  app.cancel_registration(uuid, uuid, uuid),
  app.issue_ticket(uuid, uuid, text, uuid),
  app.record_check_in(uuid, uuid, text, uuid),
  app.record_manual_check_in(uuid, uuid, uuid, uuid),
  app.reverse_check_in(uuid, uuid, text, uuid),
  app.event_ticket_availability(uuid, uuid[]),
  app.event_registration_counts(uuid, uuid[]),
  app.list_event_registrations(uuid, uuid, text, integer, timestamptz, uuid),
  app.event_attendance(uuid, uuid, integer, timestamptz, uuid),
  app.my_registrations(integer, timestamptz, uuid),
  app.public_list_events(text, integer, timestamptz, uuid),
  app.public_get_event(text, uuid)
  TO app_authenticated;