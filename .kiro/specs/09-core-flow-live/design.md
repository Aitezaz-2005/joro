# Design Document

## Overview

This stage adds one migration (`20250101000500_guest_registration_dashboard.sql`), a
handful of new FastAPI routes/services, and wires five frontend screens to real data. It
reuses the Stage 6 events/registration/attendance tables, services, and tests as much as
possible: ticket tokens, capacity locking, audit, and RLS helper conventions are copied,
not reinvented.

## Architecture

```
public (no auth)                         organization-scoped (RLS + permission)
─────────────────────                     ──────────────────────────────────────
GET  /public/events                       GET  /organizations/{id}/dashboard
POST /public/organizations/{slug}/events/{event_id}/registrations
POST /public/registrations/{id}/cancel
GET  /public/tickets/{token}
```

New DB objects:
- `event_registrations`: add nullable `attendee_name text`, `attendee_email_lower text`
  (generated or set by the function), `ip_hash text`, keep `user_id` nullable (it already
  is NOT NULL — this spec relaxes it; see Migration section). A row has XOR exactly one of
  `user_id` or (`attendee_name`, `attendee_email_lower`) — a check constraint enforces
  this.
- Partial unique index on `(event_id, lower(attendee_email_lower))` for active guest
  registrations, parallel to the existing `event_registrations_active_user_key`.
- `public_registration_rate_limits` table: `(key text, route text, window_start
  timestamptz, count int)` where `key` is `ip:<sha256>` or `email:<sha256>`, forced RLS
  with no SELECT policy for `app_authenticated` (only the SECURITY DEFINER function
  touches it, same pattern as `rate_limit_counters` but keyed by a hash instead of
  `user_id` because there is no authenticated user on a public route).
- `app.register_guest(org, event, name, email, request_id)` SECURITY DEFINER function:
  mirrors `app.register_for_event` but looks up the event by organization+id, takes
  `name`/`email` directly, checks the event is public (not members_only), checks
  `cost_designation = 'free'` and returns a distinguishable `payment_arranged_with_organizer`
  error for paid events before touching capacity, enforces the email-uniqueness index,
  and returns `(registration_id, token_hash_input_version)`. Token generation/hashing
  stays in Python (`app/events/tokens.py`); the function receives the hash only, exactly
  like `app.register_for_event` does today.
- `app.cancel_guest_registration(org, registration, token_hash, request_id)`: verifies the
  hash matches the stored one and the registration is not already cancelled/checked-in,
  then cancels and frees capacity, reusing the same code path as
  `app.cancel_registration` for the capacity/lock order but accepting a token hash instead
  of `app.current_user_id()`.
- `app.public_get_ticket(token_hash)`: returns event/org/attendee display fields for one
  matching, non-cancelled, confirmed registration (guest or member), SECURITY DEFINER,
  grantable to `app_authenticated` under the public (empty-claims) session.
- `app.public_list_events(q, category, limit, cursor_ts, cursor_id)`: replaces the current
  per-organization `app.public_list_events(slug, ...)` call site in `public.py` for the new
  cross-organization list; the existing per-slug function keeps its name and behavior
  unchanged (it is still used by the organization public page), and the new
  cross-organization query is a new function `app.public_search_events(...)` to avoid an
  overload/behavior clash.
- `app.organization_dashboard(org)`: one SECURITY DEFINER function returning the three
  aggregate numbers in a single round trip (three scalar subqueries in one `SELECT`, not
  three statements), after `app.require_operational(org)`.
- Seed: insert the `check_in_staff` role template the same way `TEMPLATES` in
  `backend/app/rbac/catalog.py` and `app.seed_role_templates` already do for
  `event_manager`/`treasurer`; backfill existing organizations exactly like the original
  05-membership-rbac migration backfilled templates.

Everything else (events, ticket types, attendance, invitations, memberships) is reused
unchanged.

## Guest vs. member registration model

`event_registrations.user_id` becomes nullable. A new check constraint:
```sql
CONSTRAINT event_registrations_identity_chk CHECK (
  (user_id IS NOT NULL AND attendee_name IS NULL AND attendee_email_lower IS NULL)
  OR (user_id IS NULL AND attendee_name IS NOT NULL AND attendee_email_lower IS NOT NULL)
)
```
`registrations_select` RLS policy gains an OR branch: a guest row is visible to
`app_authenticated` only through the SECURITY DEFINER ticket/cancel functions (which run
as the function owner and bypass RLS), never through a direct `SELECT` by any session,
because no public session has an identity to match against. Members-list/attendance
queries that join `profiles` for the display name already use `LEFT JOIN` or must switch
to `LEFT JOIN` + `COALESCE(p.display_name, r.attendee_name)` so a guest shows up correctly
on the organizer's registrations list — this is the one touch point into existing Stage 6
read functions (`app.list_event_registrations`, `app.event_attendance`), both get a
`COALESCE` added, no signature change.

## Rate limiting without a user id

`PostgresCounterStore.hit` takes a `user_id: UUID`. The public registration route has no
user. We add `hit_by_key(key: str, route: str, now: datetime)` on `CounterStore` (new
method, existing method untouched) backed by `public_registration_rate_limits`, used only
by the two public write routes (register, cancel). The FastAPI dependency
`rate_limit(...)` already takes a route name; we add a `rate_limit_public(route, class_,
key_fn)` variant that derives the key from request IP (`request.client.host`, hashed with
SHA-256 before storage) and, for registration, also enforces a second call keyed by the
normalized email (read from the already-validated body) — both must pass. No raw IP or
email is persisted, only the hash, following the existing redaction convention.

## Explore events (cross-organization public list)

`GET /public/events` calls `app.public_search_events(q, category_code, limit, cursor)`.
The query joins `events` to `organizations` and `organization_categories`, filters
`e.status='published' AND e.visibility='public' AND o.status='approved'`, applies
`ILIKE` on title/description/org name when `q` is present, filters on category code, and
orders by `starts_at, id` for cursor pagination — identical index usage to the existing
per-slug function. A new index
`CREATE INDEX events_public_search_idx ON events (status, visibility, starts_at, id) WHERE status='published' AND visibility='public'`
already exists as `events_public_starts_idx`; it is reused, no new index needed for the
event side. A new index on `organizations(category_id) WHERE status='approved'` is added
only if `EXPLAIN` on the dev DB shows a sequential scan under test data volume (task 2
measures this with the existing `organizations_category_idx`, which likely suffices —
confirmed during task execution, documented in the review).

Ticket availability for the result page is fetched with the existing
`app.event_ticket_availability`-style batched query (one extra query for the whole page,
not per event), returning an `is_full` flag merged client-side per event the same way
`event_ticket_availability` already does for the per-organization list.

## Frontend

Each of the five screens swaps its `src/lib/data/demo-source` call for a new typed client
function in `src/lib/api/public.ts` / `src/lib/api/events.ts` / `src/lib/api/dashboard.ts`
(new) / `src/lib/api/team.ts` (new), following the existing `src/lib/api/client.ts`
fetch wrapper and `src/lib/api/errors.ts` error mapping. The `DemoBadge` is removed from
each screen's success path; `VITE_USE_DEMO_DATA` fallback behavior (try real API, fall
back to demo only when the flag is on and the call fails) is kept exactly like the Event
page and Organization public page already do, per `docs/FRONTEND_STATUS.md` row
"Real, demo fallback". The Team screen keeps its three-role `<select>` UI, mapping value
`"owner"` to a disabled/hidden invite option (nobody is invited as Owner — ownership
transfer is out of scope and already excluded in `RBAC_MATRIX.md` section 2 "Not
permissions"), `"manager"` to the Administrator role ID fetched from `GET
/organizations/{id}/roles`, and `"check_in_staff"` to the new template's role ID.

## Error codes added

| Code | HTTP | Meaning |
|---|---|---|
| `payment_arranged_with_organizer` | 422 | Paid event, no ticket created |
| `event_members_only` | 404 | Public guest route, members-only event (same 404 as not found, per security rule; message text only distinguishes at the registration-specific endpoint, not via status code) |
| `ticket_not_found` | 404 | Reused from Stage 6 attendance code for the public ticket lookup |
| `registration_closed`, `event_cancelled`, `event_not_open`, `event_full`, `already_registered` | reused from Stage 6 |

Per security rule ("Foreign-organization objects return 404"), guest-facing errors stay
coarse: invalid slug/event, members-only, and cancelled event all resolve to 404 at the
registration endpoint rather than leaking existence of a hidden event; only the business
errors genuinely needed for UX (`event_full`, `already_registered`, payment-arranged) are
422 with a specific code, none of which reveal another person's data.

## Testing strategy

- Reuse `backend/tests/api/events_support.py` fixtures; add a guest-registration support
  module mirroring it.
- New test files under `backend/tests/api/`: `test_public_events_search.py`,
  `test_guest_registration.py`, `test_guest_ticket.py`, `test_dashboard.py`,
  `test_team_roles.py`.
- New test files under `backend/tests/concurrency/`: guest capacity race, extending the
  existing concurrency harness.
- New test under `backend/tests/db/`: migration/RLS/constraint tests for the new table and
  columns, mirroring `test_events_constraints.py`/`test_events_rls.py`.
- Frontend: update `event-register.test.tsx`, `ticket-page.test.tsx`, `explore.test.tsx`,
  `team.test.tsx`, add a dashboard numbers test, extend `e2e/events-registration-attendance.spec.ts`
  with the one required end-to-end Playwright flow (signup → approval → publish → guest
  registers → ticket shown → staff scans → duplicate scan rejected → cross-org isolation).
- `frontend/e2e/design-check.spec.ts` gets the five screens added/confirmed at 1440px and
  390px, with a match table written into the review.

## Implementation notes (decisions made while executing)

- **Ticket token never in a URL.** The ticket lookup is `POST /public/tickets/lookup` with the token in the body (same rule as invitation tokens), not `GET /public/tickets/{token}`. The frontend link is `/tickets#<token>`; the fragment is never sent to the web host. Old `/tickets/<token>` links are moved to the fragment form.
- **Guest audit actor.** `audit.append` requires a signed-in caller, so guest registration and guest cancel write through a new internal `audit.append_system` (`actor_type = 'system'`, no actor), not granted to any API role.
- **Organization from the slug.** `app.register_guest` takes the public slug and resolves an approved organization itself. `app.cancel_guest_registration` takes only the registration ID and token hash and reads the organization from the row.
- **Guest-safe check-in.** `record_check_in` and `record_manual_check_in` looked up the attendee name with an inner join on `profiles`; they are replaced with a `LEFT JOIN` and the `attendee_name` fallback. `event_registrations_cancelled_chk` is relaxed for guest rows (no `cancelled_by`).
- **Gaps found in the "already real" flows and fixed here.** There was no CSV export anywhere (added `GET .../registrations/export` with formula neutralization and an audit row) and no search on the registrations list (added a `q` name search as a seven-argument overload of `app.list_event_registrations`).
- **Public rate limits** are module constants (20 per minute per IP, 5 per minute per email, 60 per minute per IP for ticket lookups), not settings, so the settings round-trip tests are untouched.
- **Duplicate email.** A second registration of the same email for the same event is 409 `already_registered` with one fixed message. The response does not depend on whether the email has an account or other registrations. Fully hiding duplicates needs email verification (recorded in `docs/KNOWN_LIMITATIONS.md`).

## Migration rollback

Follows the existing convention: a comment block listing the exact `DROP
FUNCTION`/`ALTER TABLE ... DROP COLUMN`/`UPDATE permissions SET is_enforced=false` (none
needed, no new enforced code) statements in reverse order, at the top of the file, as in
`20250101000400`.
