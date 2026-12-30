# Implementation Plan

Conventions: backend commands run from `backend/` with `.venv` and
`JORO_TEST_DATABASE_URL` set to the local test database; never the hosted Supabase
project. Frontend commands run from `frontend/`. Each task that touches code includes its
own narrow tests; run the full suite only in the final task. Waves marked "parallel" have
no file overlap and can run concurrently.

- [x] 1. Migration: guest registration columns, rate-limit table, Check-in Staff template
  - Add nullable `attendee_name`, `attendee_email_lower` to `event_registrations`; make
    `user_id` nullable; add the identity XOR check constraint; add the partial unique
    index on `(event_id, attendee_email_lower)` for active guest rows.
  - Create `public_registration_rate_limits` table with forced RLS, no SELECT grant to
    `app_authenticated` beyond what the SECURITY DEFINER functions need.
  - Seed the `check_in_staff` role template (name "Check-in Staff", codes
    `attendance.scan`, `attendance.view`) for every existing organization and for new ones
    (extend `app.seed_role_templates` the same way `event_manager` was added).
  - Write `backend/tests/db/test_guest_registration_migration.py` and
    `test_guest_registration_rls.py`: column/constraint/index existence, forced RLS, the
    identity XOR constraint rejects both-null and both-set rows, the template is seeded
    for a freshly created organization and backfilled on an existing one.
  - Run narrow: `pytest tests/db/test_guest_registration_migration.py
    tests/db/test_guest_registration_rls.py -q` against the local test database.
  - _Requirements: 2.2, 2.3, 5.1, 7.1_

- [x] 2. Migration: SECURITY DEFINER functions for guest flow, ticket lookup, search, dashboard
  - Add `app.register_guest`, `app.cancel_guest_registration`, `app.public_get_ticket`,
    `app.public_search_events`, `app.organization_dashboard` as described in design.md,
    following the lock order, error-code, and `search_path=''` conventions of the Stage 6
    functions. Add `COALESCE(p.display_name, r.attendee_name)` to
    `app.list_event_registrations` and `app.event_attendance` so guests show up on the
    organizer's registration list and attendance screen.
  - `REVOKE ALL ... GRANT EXECUTE ... TO app_authenticated` for every new function,
    matching the existing block style.
  - Write `backend/tests/db/test_guest_registration_functions.py`: each function's
    happy path and its documented error codes, called directly over a raw connection
    with `SET ROLE app_authenticated` and empty claims (mirrors existing db tests).
  - Run narrow: `pytest tests/db/test_guest_registration_functions.py -q`.
  - _Requirements: 2.1, 2.3, 2.4, 2.6, 2.8, 2.9, 2.10, 3.1, 3.2, 3.3, 4.1, 4.2, 6.2_

- [x] 3. Backend: rate-limit-by-key support
  - Add `CounterStore.hit_by_key(key, route, now)` and `PostgresCounterStoreByKey`
    (or extend `PostgresCounterStore`) backed by `public_registration_rate_limits`,
    hashing the input key before storage, reusing `evaluate_window`.
  - Add a `rate_limit_public(route, class_, key_fn)` FastAPI dependency in
    `app/auth/dependencies.py` alongside the existing `rate_limit`.
  - Unit test `backend/tests/unit/test_ratelimit_public.py`: two different IP hashes get
    independent windows; the same IP across two emails shares the IP window but not the
    email window; no raw key is ever passed to storage unhashed (assert the stored value
    is 64 hex chars).
  - Run narrow: `pytest tests/unit/test_ratelimit_public.py -q`.
  - _Requirements: 2.5, 7.5_

- [x] 4. Backend: guest registration schemas and service
  - Add `GuestRegistrationCreate`, `GuestRegistrationCreated`, `GuestCancelRequest`,
    `TicketPublicModel` Pydantic schemas (`extra="forbid"`) in `app/events/schemas.py`.
  - Add `GuestRegistrationService.register(...)` and `.cancel(...)` in
    `app/events/service.py`, calling the new repository methods that wrap
    `app.register_guest` / `app.cancel_guest_registration`, translating DB error codes to
    `AppError` via the existing `translate_db_errors` map (extend the map with the two new
    codes).
  - Write `backend/tests/unit/test_guest_registration_schemas.py`: name/email validation,
    `extra="forbid"` rejects unknown fields, email is lowercased before it leaves the
    schema.
  - Run narrow: `pytest tests/unit/test_guest_registration_schemas.py -q`.
  - _Requirements: 2.1, 2.2, 2.9, 7.3_

- [x] 5. Backend: public registration, cancel, and ticket routes (parallel with 6, 7)
  - Add to `app/api/public.py`: `POST
    /public/organizations/{slug}/events/{event_id}/registrations`,
    `POST /public/registrations/{registration_id}/cancel`, `GET /public/tickets/{token}`.
    Apply `rate_limit_public` on the two writes (IP always, email additionally on
    register). Hash the token in Python before any query; never interpolate the raw token
    into a query string.
  - Ensure the access-log/redaction middleware does not log the raw token or full email
    for these routes (extend `app/core/logging.py` redaction patterns if the path or body
    could appear in a log line).
  - Write `backend/tests/api/test_guest_registration.py`: free event success returns a
    token once; duplicate email (case-insensitive) rejected; capacity-full rejected; paid
    event rejected with no row created; cancelled/draft/members-only/past event rejected
    with 404; rate limit by IP and by email enforced (429 after the configured count);
    cross-organization event id returns 404; no email or token appears in the response of
    any error case that shouldn't have one.
  - Write `backend/tests/api/test_guest_ticket.py`: wrong/tampered/missing token returns
    404; correct token returns event + attendee fields, no email field in the response;
    cancelled registration's ticket returns 404; token never logged (assert log capture
    has no 43-char token substring).
  - Run narrow: `pytest tests/api/test_guest_registration.py tests/api/test_guest_ticket.py -q`.
  - _Requirements: 2.1, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 3.1, 3.2, 3.3, 7.2, 7.5_

- [x] 6. Backend: concurrency and property tests for guest capacity (parallel with 5, 7)
  - Extend `backend/tests/concurrency/test_events_concurrency.py` (or add
    `test_guest_registration_concurrency.py`) with simultaneous guest registrations
    against a capacity-1 ticket type, asserting exactly one confirmed row.
  - Add a Hypothesis property test mirroring `test_events_no_oversell_properties.py` for
    the guest path: any interleaving of N concurrent guest registration attempts never
    exceeds capacity.
  - Run narrow: `pytest tests/concurrency/test_guest_registration_concurrency.py -q`
    (and the property test file).
  - _Requirements: 2.4_

- [x] 7. Backend: public cross-organization event search route (parallel with 5, 6)
  - Add `GET /public/events` to `app/api/public.py` with `q`, `category`, `limit`,
    `cursor` query params, calling `app.public_search_events` through a new
    `PublicEventSearchService`.
  - Add the response schema with the exact public field allow-list from design.md.
  - Write `backend/tests/api/test_public_events_search.py`: excludes draft/cancelled/
    completed/archived/members_only events and events of non-approved organizations;
    `q` matches title, description, and organization name; `category` filters correctly;
    pagination cursor is stable; response never includes `online_url` or organization id;
    query-count assertion (capture engine echo or a query counter fixture) shows a fixed,
    small number of statements regardless of result size (no N+1).
  - Run narrow: `pytest tests/api/test_public_events_search.py -q`.
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 7.6_

- [x] 8. Backend: dashboard numbers route
  - Add `GET /organizations/{organization_id}/dashboard` to a new
    `app/api/dashboard.py` using `operational_member`, calling
    `app.organization_dashboard` through a new `DashboardService`; register the router in
    `app/factory.py`.
  - Write `backend/tests/api/test_dashboard.py`: correct counts for upcoming events,
    7-day registrations, and check-in rate (including the 0-denominator case); 404 for
    non-member and foreign organization id; query-count assertion shows one round trip.
  - Run narrow: `pytest tests/api/test_dashboard.py -q`.
  - _Requirements: 4.1, 4.2, 4.3, 7.2, 7.6_

- [x] 9. Backend: Check-in Staff RBAC matrix tests
  - Extend `backend/tests/api/test_events_rbac_matrix.py` (or add
    `test_checkin_staff_role.py`): a membership holding only the Check-in Staff template
    can scan and view attendance but gets 403 on `events.manage`, `roles.manage`,
    `members.manage`, `team.invite` routes; Administrator-template member can do
    everything Manager needs (events, registrations, team, roles) but is still subject to
    the existing last-owner and self-change rules.
  - Write a last-owner protection test specific to the Manager/Check-in Staff mapping:
    removing or demoting the sole active owner is rejected regardless of which role the
    caller holds.
  - Run narrow: `pytest tests/api/test_checkin_staff_role.py -q`.
  - _Requirements: 5.1, 5.2, 5.4, 5.5_

- [x] 10. Backend: CSV export formula-injection fix and registrations/check-in gap check
  - Locate the existing CSV export code path (Stage 6/7); add/verify neutralization of
    leading `=`, `+`, `-`, `@`, tab, and carriage return on every exported cell.
  - Re-run the existing check-in duplicate/invalid/wrong-event tests
    (`test_events_checkin_flow.py`, `test_events_token_misuse.py`) to confirm no
    regression; fix any gap found and note it in the review.
  - Write `backend/tests/unit/test_csv_formula_injection.py` if no equivalent test exists,
    asserting a cell value of `=1+1` is written as `'=1+1`.
  - Run narrow: `pytest tests/unit/test_csv_formula_injection.py
    tests/api/test_events_checkin_flow.py tests/api/test_events_token_misuse.py -q`.
  - _Requirements: 6.1, 6.2, 6.3_

- [x] 11. Backend: OpenAPI/audit wiring and full backend regression
  - Register any new router in `app/factory.py` and `app/api/_openapi.py` if needed;
    confirm `PUBLIC_ROUTE_PREFIXES` covers the new public routes.
  - Confirm every new sensitive action writes an audit row (guest cancel, Check-in Staff
    template seed) with no email/token in metadata; add a unit test on the metadata
    allow-list if the existing `_check_metadata` guard needs a new forbidden key.
  - Run the full backend suite: `pytest -q` (local test database, nothing skipped) and
    `ruff check` / the project's lint command; record pass/fail counts for the review.
  - _Requirements: 7.4, 7.5, 8.3_

- [x] 12. Frontend: typed API clients for public search, guest registration, ticket, dashboard, team
  - Add `listPublicEvents`, `registerGuest`, `cancelGuestRegistration`, `getTicketByToken`
    to `src/lib/api/public.ts`/`events.ts`; add `getDashboard` to new
    `src/lib/api/dashboard.ts`; add role-id lookup helpers to `src/lib/api/team.ts`,
    reusing `src/lib/api/roles.ts` and `members.ts`.
  - Write/extend `src/lib/api/*.test.ts` for each new client function: request shape,
    error mapping, response parsing.
  - Run narrow: `npm run test -- src/lib/api`.
  - _Requirements: 1.7, 2.11, 3.4, 4.4, 5.3_

- [x] 13. Frontend: Explore events screen on real data (parallel with 14, 15)
  - Replace `useExploreEvents` demo call with the real `listPublicEvents` client; remove
    the city filter control per Deviation D-1; keep the category filter wired to the
    organization category codes; remove the Demo data badge on the success path, keep the
    `VITE_USE_DEMO_DATA` fallback only on error exactly like `event-detail`/
    `organization-page` already do.
  - Update `src/routes/explore.test.tsx` for the real data path (mock the API client, not
    the demo layer) and keep one test for the demo-fallback path behind the flag.
  - Run narrow: `npm run test -- src/routes/explore.test.tsx`.
  - _Requirements: 1.7_

- [x] 14. Frontend: Event registration and Ticket page screens on real data (parallel with 13, 15)
  - Replace `registerGuest`/`findTicketByToken` demo calls with the real clients; handle
    the paid-event response by showing the organizer message instead of navigating to a
    ticket; add the cancel action on the ticket page calling `cancelGuestRegistration`.
  - Update `src/routes/event-register.test.tsx` and `src/routes/ticket-page.test.tsx` for
    the real paths, including the paid-event case and the cancel action; keep one
    demo-fallback test per screen.
  - Run narrow: `npm run test -- src/routes/event-register.test.tsx src/routes/ticket-page.test.tsx`.
  - _Requirements: 2.11, 3.4_

- [x] 15. Frontend: Dashboard numbers and Team screens on real data (parallel with 13, 14)
  - Replace the dashboard demo number tiles with `getDashboard`; replace the Team screen's
    demo list/invite with real memberships/invitations, mapping the three UI roles to
    role IDs as in design.md, showing the invitation link once with the simulated-email
    label, and wiring remove/change-role actions with last-owner protection surfaced as a
    clear error.
  - Update the dashboard numbers test and `src/routes/team.test.tsx` for the real paths,
    including last-owner-protected error display and the "role changed" success path.
  - Run narrow: `npm run test -- src/routes/team.test.tsx`.
  - _Requirements: 4.4, 5.2, 5.3, 5.4_

- [x] 16. Frontend: remove now-unused demo code paths and update status docs
  - Remove dead demo-only branches for the five screens from `src/lib/data/demo-source.ts`
    only where `VITE_USE_DEMO_DATA` fallback is not required (keep the fallback plumbing
    required by task 13–15); run `npm run check:no-demo` to confirm the flag-off build has
    no demo code.
  - Update `docs/FRONTEND_STATUS.md` rows 2, 5, 6, 10 (numbers), 15 to "Real" or
    "Real, demo fallback".
  - Run narrow: `npm run check:no-demo`.
  - _Requirements: 8.2_

- [x] 17. End-to-end Playwright flow and design screenshot comparison
  - Extend `frontend/e2e/events-registration-attendance.spec.ts` (or add a new spec) with
    the one required flow: society signup → email confirm → approval → create and publish
    event → guest registers → ticket shown → staff scans → duplicate scan rejected →
    second organization cannot see the registration.
  - Run `design-check.spec.ts` for Explore, Event registration, Ticket page, Dashboard,
    Team at 1440px and 390px; produce the match table (including screens not compared last
    time) for the review file.
  - Run narrow: the new/extended e2e spec and the design-check spec only (not the full
    e2e suite) against a local backend and local test database.
  - _Requirements: 8.3 (supports), design.md Testing strategy_

- [x] 18. Documentation updates
  - Update `docs/DATABASE_SCHEMA.md` (new columns, table, functions), `docs/API_PLAN.md`
    (new routes, auth column, error codes), `docs/RBAC_MATRIX.md` (Check-in Staff
    template, three-UI-role mapping, section 7 route table additions), and
    `docs/KNOWN_LIMITATIONS.md` (simulated invitation email already noted; add: guest
    registration has no email verification; city-based search not implemented).
  - _Requirements: 8.1_

- [x] 19. Full regression, review, and PR
  - Run full backend suite (`pytest -q`, local test database) and full frontend suite
    (`npm run check`), recording exact pass counts; fix any failure found (budget: 3
    attempts per failing test before flagging as a decision needed).
  - Write `docs/reviews/09-core-flow-live-REVIEW.md` with real test counts, the design
    match table from task 17, and a PASS or BLOCKED verdict; do not claim PASS if any
    Critical/High issue remains or any test was skipped.
  - Commit this spec's work only, push `feature/09-core-flow-live`, and open a pull
    request against `feature/08-frontend-first`.
  - _Requirements: 8.3_
