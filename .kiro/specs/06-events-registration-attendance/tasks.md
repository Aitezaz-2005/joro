# Implementation Plan: Events, Registration, and Attendance (06-events-registration-attendance)

## Overview

Python 3.12 and TypeScript, as in the approved stack. The plan runs in this order: branch, one migration with its SQL tests, pure backend modules, service and API layers, backend tests, frontend, Playwright, docs, final gates, review file, and pull request.

Rules for every task:

- Every test task is required. No task in this file is optional.
- Database tests use `JORO_TEST_DATABASE_URL` through `backend/tests/db_guard.py`. The host must be `127.0.0.1`. A skipped test is a failure.
- The six event permission codes already exist. The migration only sets `is_enforced = true`.
- Do not install `qrcode.react` or `jsqr` until decision U-1 is approved (task 11.1).

## Tasks

- [x] 1. Branch and baseline
  - [x] 1.1 Create the feature branch and record the baseline
    - Confirm `git status` is clean, then create `feature/06-events-registration-attendance` from the current integration branch
    - Run `backend/scripts/setup_test_db.py` against the local test database and record passed, failed, and skipped counts of the existing backend and frontend suites in one line each
    - Baseline must show zero failures and zero skips. If not, stop and report.
    - _Requirements: 25.13, 25.14, 25.15_

- [x] 2. Database migration
  - [x] 2.1 Write the migration part 1: tables, constraints, triggers, RLS, grants, seed
    - Create `supabase/migrations/20250101000400_events_registration_attendance.sql` with a ROLLBACK NOTE block at the top
    - Create `events`, `event_ticket_types`, `event_registrations`, `event_checkins` with every column, CHECK, composite FK, partial unique index, and index listed in the design
    - Add triggers: `events_transition_guard`, `events_lock_guard`, `events_publish_guard`, `events_no_delete`, ticket type currency, price, registration, and delete guards, `registrations_status_guard` (paid never `confirmed`), `registrations_ticket_guard` (flag `app.ticket_write`), deferred `registrations_capacity_check`, `registrations_no_delete`, `checkins_event_match`, `checkins_update_guard`, `checkins_no_delete`
    - Enable and FORCE RLS on all four tables, add SELECT-only policies, revoke everything from `PUBLIC`, `anon`, `authenticated`, grant SELECT only to `app_authenticated`
    - Add `UPDATE public.permissions SET is_enforced = true` for the six codes. Insert and delete no permission row. Leave the three existing migrations unchanged.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 2.7, 4.2, 4.3, 4.4, 4.7, 4.8, 4.9, 8.3, 9.4, 9.5, 10.8, 11.3, 11.8, 12.3, 14.6, 14.7, 24.1, 24.2, 24.3, 24.4, 24.7_

  - [x] 2.2 Write the migration part 2: `app.*` SECURITY DEFINER functions
    - Append to the same migration file: `create_event`, `update_event`, `transition_event`, `create_ticket_type`, `update_ticket_type`, `register_for_event`, `cancel_registration`, `issue_ticket`, `record_check_in`, `record_manual_check_in`, `reverse_check_in`, `event_ticket_availability`, `event_registration_counts`, `list_event_registrations`, `event_attendance`, `my_registrations`, `public_list_events`, `public_get_event`
    - Use `SET search_path = ''`, EXECUTE to `app_authenticated` only, lock order event, ticket type, registration, check-in (D-3), `clock_timestamp()` after locks, `audit.append` in the same function, and error codes as listed in the design
    - Audit metadata uses identifiers, `changed_fields`, `ticket_version`, `reason_length`, `from`, `to`. Never token, hash, reason text, description, or email.
    - _Requirements: 3.9, 4.10, 5.1, 5.8, 5.10, 7.2, 7.5, 9.1, 9.13, 10.1, 10.6, 11.4, 11.7, 12.1, 12.8, 13.5, 14.1, 14.4, 15.2, 16.1, 16.3, 17.6, 20.1, 20.5, 24.3_

  - [x] 2.3 Write migration apply and validation tests
    - Create `backend/tests/db/test_events_migration.py`
    - Cover: apply on an empty Test_Database, apply on a database with Stage 5 data via `setup_test_db.py`, `scripts/check-migrations.py` passes, the three earlier migration files are byte-identical (`git diff --stat supabase/migrations` shows only the new file), the rollback note exists, exactly six `is_enforced` rows flipped and the permission row count unchanged, no column stores a derived state
    - _Requirements: 2.7, 24.1, 24.2, 24.4, 24.5, 24.6, 24.7, 25.1_

  - [x] 2.4 Write constraint and trigger tests
    - Create `backend/tests/db/test_events_constraints.py` using direct SQL as the owner role
    - Cover: every allowed and every rejected status pair, `ends_at` and registration window checks, publish location and link rules for `physical`, `online`, `hybrid`, locked fields, ticket type price, capacity, window, case-insensitive name, post-registration price and capacity guards, direct `UPDATE ... status = 'confirmed'` on a paid registration, direct `INSERT` of a paid `confirmed` row, ticket column change without the flag, duplicate active registration, duplicate token hash, capacity overflow by direct insert (deferred trigger), check-in event mismatch, second non-reversed check-in, reversal columns set once, composite FK to another organization's event, DELETE and TRUNCATE on all four tables
    - _Requirements: 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 4.2, 4.3, 4.4, 4.7, 4.8, 4.9, 8.3, 9.4, 9.5, 10.8, 11.3, 11.8, 12.3, 14.6, 14.7, 25.1, 25.8_

  - [x] 2.5 Write FORCE RLS and grant tests
    - Create `backend/tests/db/test_events_rls.py`
    - Cover: `relrowsecurity` and `relforcerowsecurity` true on all four tables, no INSERT, UPDATE, DELETE, or TRUNCATE privilege for `PUBLIC`, `anon`, `authenticated`, `app_authenticated`, SELECT policy results per persona (member, draft without and with `events.manage`, registrant, `registrations.view`, scan-only, non-member, other organization), a request without claims reads zero rows from the four tables, and EXECUTE on each `app.*` function is limited to `app_authenticated`
    - _Requirements: 17.6, 18.1, 18.2, 18.3, 24.3, 25.1_

- [x] 3. Checkpoint - Migration quality gates
  - Run against the local test DB (`JORO_TEST_DATABASE_URL` on `127.0.0.1`): `backend/scripts/setup_test_db.py`, `scripts/check-migrations.py`, `ruff check`, `ruff format --check`, `mypy`, and the full backend `pytest`. Zero failures, zero skips. Ensure all tests pass, ask the user if questions arise.

- [x] 4. Commit the migration
  - [x] 4.1 Create the migration commit
    - Stage by explicit path: the migration file and `backend/tests/db/test_events_*.py`. Commit message `feat(events): add events, registrations, check-ins migration and SQL tests`. No `git add .`.
    - _Requirements: 24.1, 24.2_

- [x] 5. Backend pure modules and property tests
  - [x] 5.1 Implement `backend/app/events/states.py`
    - `StoredState`, `RegistrationState`, `TimingState`, frozen `DerivedStates`, `derive_states(stored, now, opens, closes, starts, ends)`, `ticket_available(...)`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.9_

  - [x] 5.2 Implement `backend/app/events/tokens.py`
    - `generate_token()` (`secrets.token_urlsafe(32)`), `hash_token()` (SHA-256 hex), `verify_token()` (`hmac.compare_digest`), `is_well_formed()` (`^[A-Za-z0-9_-]{43}$`)
    - _Requirements: 11.1, 11.2, 11.10_

  - [x] 5.3 Implement `backend/app/events/cursor.py`
    - `encode_cursor` and `decode_cursor` for opaque base64url `(sort_key, id)`. A bad cursor raises a typed error that maps to 422 `invalid_cursor`.
    - _Requirements: 6.1, 15.1_

  - [x] 5.4 Implement `backend/app/events/rules.py`
    - Test oracles `decide_registration`, `validate_time_change` (D-12), `summarize_attendance`, `next_event_status`. No runtime caller uses them for a decision.
    - _Requirements: 3.5, 5.1, 9.2, 9.6, 9.8, 9.9, 9.10, 9.11, 15.7_

  - [x] 5.5 Add error mapping, enforced codes, access dependencies, and the `scan` rate-limit class
    - Create `backend/app/events/errors.py` mapping every new database code in the design to `AppError`, using the `app/rbac/errors.py` mechanism
    - Add the six codes to `ENFORCED_CODES` in `backend/app/rbac/catalog.py`. Add `EVENTS_MANAGE`, `EVENTS_PUBLISH`, `REGISTRATIONS_VIEW`, `ATTENDANCE_SCAN`, `ATTENDANCE_VIEW`, `ATTENDANCE_REVERSE` to `backend/app/auth/tenancy.py`. Add policy class `scan` with a per-minute setting and a placeholder in `backend/.env.example`.
    - _Requirements: 12.10, 18.8, 19.1, 24.7_

  - [x] 5.6 Write property test for derived states
    - Create `backend/tests/property/test_events_states_properties.py`
    - **Property 1: Derived states follow the timestamp thresholds**
    - Tag `# Feature: 06-events-registration-attendance, Property 1`. `max_examples >= 100`.
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6**

  - [x] 5.7 Write property test for determinism and monotonicity
    - Same file family: `backend/tests/property/test_events_states_monotonic_properties.py`
    - **Property 2: Derived states are deterministic and monotonic in time**
    - **Validates: Requirements 2.8**

  - [x] 5.8 Write property test for token format
    - Create `backend/tests/property/test_events_token_format_properties.py`
    - **Property 9: Ticket tokens are random, URL-safe, and sufficiently long**
    - **Validates: Requirements 11.1**

  - [x] 5.9 Write property test for token hash round trip
    - Create `backend/tests/property/test_events_token_hash_properties.py`
    - **Property 10: Token hash round trip**
    - **Validates: Requirements 11.10**

  - [x] 5.10 Write unit tests for cursor, oracles, and error mapping
    - Create `backend/tests/unit/test_events_cursor_rules_errors.py`
    - Cover: cursor encode and decode round trip and malformed input, `decide_registration` order of checks, `validate_time_change` per D-12, `summarize_attendance`, every database code maps to the HTTP status in the design, unknown code maps to the generic 500 envelope, `ENFORCED_CODES` equals the six codes plus the Stage 5 set
    - _Requirements: 3.5, 6.1, 9.6, 15.1, 15.7, 18.2, 24.7_

- [x] 6. Backend schemas, repository, and services
  - [x] 6.1 Implement `backend/app/events/schemas.py`
    - Request models with `ConfigDict(extra="forbid")` and strict types: `EventCreate`, `EventUpdate`, `TicketTypeCreate`, `TicketTypeUpdate`, `RegistrationCreate`, `CancelReason`, `CheckInScan`, `ManualCheckIn`, `CheckInReversal`. `AwareDatetime` only, normalized to UTC. `online_url` must be https.
    - Response models and allow-list mappers: `EventModel`, `TicketTypeModel`, `RegistrationModel`, `RegistrationCreated`, `ParticipantModel`, `AttendanceParticipant`, `AttendanceSummary`, `CheckInResult`, `MyRegistrationModel`, `PublicEventModel` (a separate class from `EventModel`), `Page[T]`
    - _Requirements: 3.6, 3.7, 3.8, 6.4, 6.5, 6.6, 8.7, 12.2, 15.4, 17.3, 17.4, 18.9_

  - [x] 6.2 Implement `backend/app/events/repository.py`
    - `EventsRepository` with bound-parameter calls to every `app.*` function and the read queries. Map the unique violation on `(event_id, user_id)` to `already_registered`. Keep `request_id` flowing to each write.
    - _Requirements: 9.5, 9.7, 18.1, 20.1_

  - [x] 6.3 Implement `EventService` in `backend/app/events/service.py`
    - Create, update, transition (publish, cancel, complete, archive), ticket type create and update, list and detail with draft hiding, derived states, availability flags, counts and `online_url` visibility rules, status filter validation, cursor pagination
    - _Requirements: 2.9, 3.1, 3.2, 3.3, 3.4, 3.5, 4.1, 4.5, 4.6, 4.11, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.9, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7_

  - [x] 6.4 Implement `RegistrationService` and `TicketService` in the same service module
    - Token generation before the function call, one-time `ticket_token` for a confirmed free registration only, discard for paid, cancel, ticket issue and rotation, participant list, `my_registrations`
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 8.1, 8.2, 8.4, 10.1, 10.2, 11.4, 11.5, 11.6, 15.1, 15.4, 16.1, 16.2, 16.3_

  - [x] 6.5 Implement `AttendanceService` and `PublicEventService` in the same service module
    - Format check before any database call (D-13), hash, `record_check_in`, manual check-in, reversal, attendance summary, WARN log with code only on rejection, public list and detail through the `app.public_*` functions
    - _Requirements: 12.1, 12.2, 12.4, 12.5, 12.6, 12.9, 13.1, 13.6, 14.1, 15.2, 15.3, 17.1, 17.2, 17.3, 17.4, 17.5, 17.7_

- [x] 7. API routers and wiring
  - [x] 7.1 Implement `backend/app/api/events.py`
    - Routes for list, create, detail, patch, publish, cancel, complete, archive, ticket type create and patch. One access dependency per route, in the order of the design. Rate-limit names from the design.
    - _Requirements: 3.1, 3.2, 4.1, 5.1, 5.4, 5.5, 5.7, 6.1, 18.8, 19.1_

  - [x] 7.2 Implement `backend/app/api/registrations.py`
    - Routes for register, participant list, cancel, ticket issue. The participant list uses `operational_member` and the function checks existence before permission.
    - _Requirements: 7.1, 10.1, 11.4, 15.1, 15.5, 15.6, 18.8_

  - [x] 7.3 Implement `backend/app/api/attendance.py`
    - Routes for QR check-in (class `scan`, `attendance.scan` checked before the body is parsed), manual check-in, attendance summary, reversal
    - _Requirements: 12.1, 12.10, 12.12, 13.1, 14.1, 14.3, 15.2, 15.6_

  - [x] 7.4 Add public and `me` routes
    - Additive changes to `backend/app/api/public.py` (two event routes) and `backend/app/api/me.py` (`GET /me/registrations`)
    - _Requirements: 16.1, 17.1, 17.2_

  - [x] 7.5 Wire routers and update the route-table test
    - Include the three routers in `backend/app/factory.py`. Update the existing route-table test so every new route is listed with exactly one access kind. Do not weaken any assertion.
    - _Requirements: 18.8, 25.15_

  - [x] 7.6 Add shared test helpers
    - Create `backend/tests/api/events_support.py` with factories for organizations, personas (owner, event manager, scan-only, view-only, plain member, pending, suspended, non-member, Platform Administrator without membership), events, ticket types, registrations, tokens, and a fixed-clock helper. Reuse Stage 5 fixtures.
    - _Requirements: 25.2, 25.3_

- [x] 8. Backend integration and property tests
  - [x] 8.1 Write the RBAC matrix test
    - Create `backend/tests/api/test_events_rbac_matrix.py`
    - Every new endpoint with one allowed persona and each denied persona: non-member (404), pending, suspended, member without the code (403), scan-only on reversal (403), Platform Administrator without membership. Check 401 for no token. Check order 401, 404, 403, 422.
    - _Requirements: 12.12, 14.3, 18.3, 18.4, 19.1, 19.7, 25.2_

  - [x] 8.2 Write the cross-organization test
    - Create `backend/tests/api/test_events_cross_org.py`
    - Every endpoint with a foreign-organization event, ticket type, registration, check-in, and token. The body must equal the body for a nonexistent ID, byte for byte.
    - _Requirements: 15.6, 18.1, 18.2, 18.3, 25.3_

  - [x] 8.3 Write event and ticket type API tests
    - Create `backend/tests/api/test_events_crud.py`
    - Cover: create, patch, 422 on extra field, title and description limits, timestamp order, forged `organization_id`, `status`, `created_by`, locked states (`event_locked`), locked fields on published (`event_field_locked`), D-12 time changes, ticket type price rules, `ticket_type_locked`, name uniqueness, publish with and without a ticket type, `event_incomplete`, transitions including repeats and `event_not_ended`, draft hidden for callers without `events.manage`, status filter 422, `invalid_cursor`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 4.1, 4.5, 4.6, 4.7, 4.8, 4.9, 4.11, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.9, 6.1, 6.2, 6.3, 6.7_

  - [x] 8.4 Write registration rule tests
    - Create `backend/tests/api/test_events_registration_rules.py`
    - Cover: free registration confirms and returns a token once, duplicate (`already_registered`), before the window opens, after the window closes, before and after the ticket sales window, inactive ticket type, cancelled event (`event_cancelled`), draft event (404 without `events.manage`, `event_not_open` with it), ticket type of another event (404), forged `status`, `payment_status`, `confirmed`, `user_id`, price (422), a client-supplied time header or field is ignored, membership required for both `public` and `members_only`
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.6, 7.7, 8.7, 9.2, 9.6, 9.8, 9.9, 9.10, 9.11, 9.12, 9.13_

  - [x] 8.5 Write cancellation and my-registrations tests
    - Create `backend/tests/api/test_events_cancel_and_mine.py`
    - Cover: registrant cancel, manager cancel with `cancelled_by`, capacity released, repeat cancel (`invalid_registration_transition`), cancel after check-in (`registration_checked_in`), stranger gets 404, `GET /me/registrations` shows only own rows and hides organizations that are not `approved`
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.7, 16.1, 16.2, 16.3_

  - [x] 8.6 Write the paid-never-confirmed test
    - Create `backend/tests/api/test_events_paid_never_confirmed.py`
    - A paid registration is `pending_payment` with no token and no hash. `POST .../ticket` returns `registration_not_confirmed`. Manual check-in returns `registration_not_confirmed`. No route, body field, or header sets `confirmed`. A direct database `UPDATE` to `confirmed` fails. Pending registrations count against capacity.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.6, 8.7, 13.2, 25.8_

  - [x] 8.7 Write the exposure test
    - Create `backend/tests/api/test_events_exposure.py`
    - Draft, members-only, and cancelled events are absent from public list and detail. They are also absent for non-members. Public response uses the fixed field set and omits `online_url`, cancel reason, counts, registrant data, and organization identifiers. Organizations that are `pending`, `rejected`, or `suspended` give 404. Sold-out flag without counts. Participant and attendance responses contain no `email`, `ticket_token_hash`, `ticket_version`, or `ticket_token`. `online_url` only for managers and registration holders.
    - _Requirements: 6.5, 6.6, 15.4, 17.1, 17.2, 17.3, 17.4, 17.5, 17.7, 25.6_

  - [x] 8.8 Write the QR token misuse test
    - Create `backend/tests/api/test_events_token_misuse.py`
    - Invalid, malformed, over-512 (422), rotated, reused (`ticket_already_used`), cancelled-registration, wrong-event, and foreign-organization tokens. All unusable tokens return one identical 404 `ticket_not_found` body. The token and hash never appear in logs, errors, or audit rows. A ticket token is not accepted as an access token. `attendance.scan` is checked before the body is read.
    - _Requirements: 11.2, 11.5, 12.4, 12.5, 12.9, 12.11, 12.12, 25.7_

  - [x] 8.9 Write check-in, manual entry, reversal, and rate-limit tests
    - Create `backend/tests/api/test_events_checkin_flow.py`
    - Cover: QR check-in response fields, `event_not_open_for_check_in` for non-published and ended events, manual check-in by registration ID and by pasted token, 404 for other event and organization, reversal then new check-in with the reversed row kept, `checkin_already_reversed`, scan-only cannot reverse, 429 with `Retry-After` on the scan route, ticket rotation, one-time token return
    - _Requirements: 11.4, 12.1, 12.2, 12.6, 12.10, 13.1, 13.2, 13.3, 13.4, 13.6, 14.1, 14.2, 14.3, 14.5_

  - [x] 8.10 Write the concurrency test
    - Create `backend/tests/concurrency/test_events_concurrency.py`
    - Using separate sessions and `asyncio.gather`: N users compete for the last places (no overselling), one user sends simultaneous registrations (one wins, rest `already_registered`), two simultaneous scans of one token (one check-in, one `ticket_already_used`), two simultaneous transitions (one success, one 409), cancel racing register on a full event, capacity edit racing register
    - _Requirements: 5.10, 9.1, 9.3, 9.7, 12.7, 25.4_

  - [x] 8.11 Write the audit test
    - Create `backend/tests/api/test_events_audit.py`
    - One row per action: `event.created`, `event.updated`, `event.published`, `event.cancelled`, `event.completed`, `event.archived`, `ticket_type.created`, `ticket_type.updated`, `registration.created`, `registration.cancelled`, `ticket.issued`, `checkin.recorded` (qr and manual), `checkin.reversed`. No row for a rejected or rolled-back request, a repeat transition, or a rejected scan. No `token`, `hash`, `reason`, `description`, or `email` key or value in metadata. A failed audit write returns 503 and leaves no change.
    - _Requirements: 3.9, 4.10, 5.8, 5.9, 7.5, 10.6, 11.7, 12.8, 12.9, 13.5, 14.4, 20.1, 20.5, 25.9_

  - [x] 8.12 Write property test for event round trip
    - Create `backend/tests/property/test_events_roundtrip_properties.py` (uses the Test_Database)
    - **Property 3: Event create then read round trip, including partial updates**
    - **Validates: Requirements 3.2, 3.10**

  - [x] 8.13 Write property test for invalid bodies
    - Create `backend/tests/property/test_events_invalid_body_properties.py`
    - **Property 4: Invalid event bodies are rejected without side effects**
    - **Validates: Requirements 3.6, 3.8**

  - [x] 8.14 Write property test for locked events
    - Create `backend/tests/property/test_events_locked_properties.py`
    - **Property 5: Locked events reject edits and keep their data**
    - **Validates: Requirements 3.3, 3.4**

  - [x] 8.15 Write property test for registration gating
    - Create `backend/tests/property/test_events_registration_gating_properties.py`
    - **Property 6: Registration gating matches the decision oracle**
    - **Validates: Requirements 9.2, 9.6, 9.8, 9.9, 9.10, 9.11**

  - [x] 8.16 Write property test for no overselling
    - Create `backend/tests/property/test_events_no_oversell_properties.py`
    - **Property 7: No overselling under concurrent registration**
    - **Validates: Requirements 9.1, 9.3, 9.7**

  - [x] 8.17 Write property test for the capacity invariant
    - Create `backend/tests/property/test_events_capacity_state_machine.py` using `RuleBasedStateMachine`
    - **Property 8: Registration and cancellation keep the capacity invariant**
    - **Validates: Requirements 9.5, 10.1, 10.3, 10.4, 10.9**

  - [x] 8.18 Write property test for rotation and token secrecy
    - Create `backend/tests/property/test_events_rotation_properties.py`
    - **Property 11: Rotation leaves exactly one valid token and nothing stores the plain token**
    - **Validates: Requirements 11.2, 11.4, 11.5**

  - [x] 8.19 Write property test for attendance counts
    - Create `backend/tests/property/test_events_attendance_counts_properties.py`
    - **Property 12: Attendance counts are consistent**
    - **Validates: Requirements 15.2, 15.3, 15.7**

  - [x] 8.20 Write property test for pagination
    - Create `backend/tests/property/test_events_pagination_properties.py`
    - **Property 13: Pagination returns every row once, in order**
    - **Validates: Requirements 15.1**

  - [x] 8.21 Write property test for list secrecy
    - Create `backend/tests/property/test_events_list_exposure_properties.py`
    - **Property 14: List responses never expose secrets**
    - **Validates: Requirements 15.4**

- [x] 9. Checkpoint - Backend quality gates
  - Run against the local test DB (`JORO_TEST_DATABASE_URL` on `127.0.0.1`): `ruff check`, `ruff format --check`, `mypy`, full backend `pytest` (all Stage 1 to 5 and 5b tests plus every new test), `scripts/check-migrations.py`. Zero failures, zero skips, route-table test green. Ensure all tests pass, ask the user if questions arise.

- [x] 10. Commit the backend
  - [x] 10.1 Create the backend commit
    - Stage by explicit path: `backend/app/events`, `backend/app/api/events.py`, `registrations.py`, `attendance.py`, `public.py`, `me.py`, `backend/app/auth/tenancy.py`, `backend/app/rbac/catalog.py`, rate-limit and settings files, `backend/app/factory.py`, `backend/.env.example`, `backend/tests`. Commit message `feat(events): add event, registration, ticket, and attendance API with tests`. Never stage `backend/.env`.
    - _Requirements: 25.2, 25.3, 25.12, 25.15_

- [x] 11. Frontend foundation
  - [x] 11.1 Install the QR packages (gated on decision U-1, option A assumed)
    - **Gate:** do nothing until the user approves U-1. Assumed option A: `qrcode.react` (draw the ticket QR as inline SVG) and `jsqr` (camera fallback decoder). If the user picks option C, install only `qrcode.react` and drop the `jsqr` branch in 11.5. If approval is missing, stop and ask.
    - Check versions, license, and size with `npm view` and a production build. Run `npm install` in `frontend/` so `package.json` and `package-lock.json` change. Run `npm audit` and record the result for the two packages.
    - _Requirements: 11.9, 23.1, 25.10_

  - [x] 11.2 Add the events API client
    - Create `frontend/src/lib/api/events.ts` with typed calls and Zod response schemas for every route in the design. Map every error code to a message in `frontend/src/lib/api/errors.ts` (`event_full`, `already_registered`, `registration_closed`, `event_cancelled`, `ticket_already_used`, `ticket_not_found`, `event_not_open_for_check_in`, and the rest). Add the new module to the allow-list in `frontend/src/lib/api/no-product-routes.test.ts`.
    - _Requirements: 18.2, 22.10, 23.1_

  - [x] 11.3 Add the event helpers
    - Create `frontend/src/lib/events/money.ts` (`parsePkrToMinor`, `formatMinor`, integer math on strings, at most two decimals), `time.ts` (`localInputToUtcIso`, `utcIsoToLocalInput`), `state-labels.ts` (stored and derived state labels and `StatusBadge` tones)
    - _Requirements: 21.2, 22.1_

  - [x] 11.4 Add `QrTicket`
    - Create `frontend/src/components/qr-ticket.tsx` using `QRCodeSVG` with value equal to the token only, level `M`. No storage write, no token logging.
    - _Requirements: 11.9, 16.4, 22.5_

  - [x] 11.5 Add the scanner pieces
    - Create `frontend/src/lib/events/use-qr-scanner.ts` (`BarcodeDetector` first, `jsqr` fallback, stop tracks on unmount, same token ignored for 3 seconds, report `denied` or `unavailable`), `frontend/src/components/qr-scanner.tsx`, `frontend/src/components/manual-code-form.tsx`
    - _Requirements: 13.6, 23.3, 23.4, 23.5_

- [x] 12. Frontend screens and routing
  - [x] 12.1 Build the event list and detail screens
    - Create `frontend/src/routes/events.tsx` and `event-detail.tsx`. Status filter, loading, empty, error with retry, and permission-denied states from the shared components. Publish, Complete, Archive, and Cancel (reason dialog, 3 to 500 characters). Buttons hide when state or permission does not allow them.
    - _Requirements: 21.1, 21.3, 21.4, 21.5, 21.6, 21.7, 21.8_

  - [x] 12.2 Build the event form
    - Create `frontend/src/routes/event-form.tsx` with React Hook Form and Zod. Essentials first and a collapsed Advanced options section. Ticket types with PKR amounts converted by `parsePkrToMinor`. Local date inputs sent as UTC ISO.
    - _Requirements: 21.2, 21.3_

  - [x] 12.3 Build the participant list screen
    - Create `frontend/src/routes/event-registrations.tsx` with cursor pagination and the shared states
    - _Requirements: 23.1, 23.2_

  - [x] 12.4 Build the attendance screen
    - Create `frontend/src/routes/event-attendance.tsx` with scanner, manual entry form, counts for `attendance.view` only (D-6), distinct panels for `ticket_already_used`, `ticket_not_found`, `event_not_open_for_check_in`, and a reverse dialog for `attendance.reverse`
    - _Requirements: 23.2, 23.3, 23.4, 23.5, 23.6, 23.7, 23.8, 23.9_

  - [x] 12.5 Build My tickets and the QR view
    - Create `frontend/src/routes/my-tickets.tsx`. List from `GET /me/registrations`. A confirmed row calls the ticket route and shows `QrTicket` in memory. A `pending_payment` row shows "Pending payment" with no QR and no payment-success wording.
    - _Requirements: 8.5, 16.4, 22.5, 22.6, 22.7_

  - [x] 12.6 Build the public event page
    - Create `frontend/src/routes/public-event.tsx`. Action area per viewer: sign-in prompt, join prompt, disabled button with reason, Register button. Free success shows the QR. Paid success shows "Pending payment" and a note that payment verification is not available yet. Render `online_url` links with `rel="noopener noreferrer"`.
    - _Requirements: 8.5, 22.1, 22.2, 22.3, 22.4, 22.8, 22.9, 22.10_

  - [x] 12.7 Wire routes and navigation
    - Register all routes from the design in the router, with `/public/:slug/events/:eventId` outside `RequireAuth`. Show navigation items only for permissions returned by `GET /organizations/{org}/me/permissions`. Add event path helpers to `lib/org/paths.ts`.
    - _Requirements: 21.8, 22.1, 23.1_

- [x] 13. Frontend tests
  - [x] 13.1 Write helper tests
    - Create `frontend/src/lib/events/helpers.test.ts` with unit tests and `fast-check` round trips for `parsePkrToMinor`, `formatMinor`, and the time helpers
    - _Requirements: 21.2, 25.10_

  - [x] 13.2 Write API client and error mapping tests
    - Create `frontend/src/lib/api/events.test.ts`. Zod parse of valid and invalid responses, every error code has a message, the allow-list test still passes.
    - _Requirements: 22.10, 25.10_

  - [x] 13.3 Write event form component tests
    - Create `frontend/src/routes/event-form.test.tsx`. Advanced section collapsed by default, PKR to minor units, validation messages, UTC conversion, submit payload has no forbidden field.
    - _Requirements: 21.2, 21.3, 25.10_

  - [x] 13.4 Write event list and detail state tests
    - Create `frontend/src/routes/events.test.tsx`. Loading, empty, error with retry, permission-denied, draft shown only with `events.manage`, action buttons per state and permission, cancel dialog reason limits.
    - _Requirements: 21.4, 21.5, 21.6, 21.7, 21.8, 25.10_

  - [x] 13.5 Write public event page state tests
    - Create `frontend/src/routes/public-event.test.tsx`. Signed out, non-member, upcoming, closed, full, cancelled, Register button, free success with QR, paid pending with no QR and no payment-success wording, a specific message for each of `event_full`, `already_registered`, `registration_closed`, `event_cancelled`.
    - _Requirements: 8.5, 22.2, 22.3, 22.4, 22.6, 22.7, 22.10, 25.10_

  - [x] 13.6 Write My tickets and QR view tests
    - Create `frontend/src/routes/my-tickets.test.tsx` and `frontend/src/components/qr-ticket.test.tsx`. The QR payload equals the token. The token is not written to `localStorage`, `sessionStorage`, cookies, or the console. The token is discarded when the view closes. A `pending_payment` row shows no QR.
    - _Requirements: 8.5, 11.9, 16.4, 25.10_

  - [x] 13.7 Write participant list tests
    - Create `frontend/src/routes/event-registrations.test.tsx`. Rows, pagination, states, permission-denied, no email or secret fields rendered.
    - _Requirements: 15.4, 23.1, 25.10_

  - [x] 13.8 Write attendance screen tests
    - Create `frontend/src/routes/event-attendance.test.tsx`. Camera denied shows the manual form with an explanation, manual entry submits the token, distinct panels for each scan error, scan-only user sees no counts, reverse dialog needs a reason of 3 to 500 characters and hides without `attendance.reverse`.
    - _Requirements: 13.6, 14.1, 23.3, 23.4, 23.5, 23.6, 23.7, 23.8, 25.10_

  - [x] 13.9 Write accessibility and layout tests
    - Create `frontend/src/routes/events-a11y.test.tsx`. `vitest-axe` on every new screen, labelled and keyboard-operable controls, a 320 px layout check with no horizontal overflow class and no fixed width above 320 px.
    - _Requirements: 21.1, 22.1, 23.9, 25.10_

  - [x] 13.10 Write scanner hook tests
    - Create `frontend/src/lib/events/use-qr-scanner.test.ts`. Uses `BarcodeDetector` when it supports `qr_code`, falls back to `jsqr`, reports `denied` and `unavailable`, stops tracks on unmount, `fast-check` property that the same token inside 3 seconds is reported once.
    - _Requirements: 23.3, 23.4, 25.10_

- [x] 14. Checkpoint - Frontend quality gates
  - From `frontend/`: `npm run check` (lint, type check, format check, `vitest --run`, build) and `npm audit` (record the two new packages). Zero failures, zero skipped tests. Ensure all tests pass, ask the user if questions arise.

- [x] 15. Commit the frontend
  - [x] 15.1 Create the packages commit
    - Stage only `frontend/package.json` and `frontend/package-lock.json`. Message `chore(frontend): add qrcode.react and jsqr for event tickets (U-1)`. Skip this commit and report if 11.1 was not approved.
    - _Requirements: 11.9_

  - [x] 15.2 Create the frontend commit
    - Stage by explicit path under `frontend/src`. Message `feat(events): add event, ticket, scanner, and public event screens with tests`.
    - _Requirements: 21.1, 22.1, 23.1, 25.10_

- [x] 16. End-to-end flow
  - [x] 16.1 Write the Playwright flow
    - Create `frontend/e2e/events-registration-attendance.spec.ts`, following `membership-rbac.spec.ts`: create an event, publish it, register a member, show the QR ticket, check the member in, show the rejected duplicate scan
    - Do not start a dev server. Run `npx playwright test events-registration-attendance` only if the Playwright config starts its own servers. Otherwise give the user the command and mark the run "Not run" in the review.
    - _Requirements: 25.11_

- [x] 17. Documentation
  - [x] 17.1 Update `docs/DATABASE_SCHEMA.md`
    - Sections 4.10 to 4.13: final columns, constraints, triggers, RLS intent, five stored states, `Event_Format`, `Event_Visibility`, `Cost_Designation`, registration window, `Check_In_Method`, function list
    - _Requirements: 26.1_

  - [x] 17.2 Update `docs/API_PLAN.md`
    - Every new route with method, path, permission, errors, rate-limit name, and audit action, plus a "Delivered by 06-events-registration-attendance" section
    - _Requirements: 26.2_

  - [x] 17.3 Update `docs/RBAC_MATRIX.md`
    - Mark the six event codes as enforced and list the routes each code protects
    - _Requirements: 26.3_

  - [x] 17.4 Update `docs/TRACEABILITY.md` and `docs/TEST_DATABASE.md`
    - Map each requirement of this spec to its test files. Update test counts and new files.
    - _Requirements: 26.4_

- [x] 18. Final checkpoint - Full quality gates
  - Run every gate against the local test DB (`JORO_TEST_DATABASE_URL` on `127.0.0.1`): frontend `npm run check`, backend `ruff check`, `ruff format --check`, `mypy`, full `pytest` with no skips, `scripts/check-migrations.py`, the secret scan and dependency checks used by `.github/workflows/ci.yml`, and Playwright if it can run. Record each command and its counts. Ensure all tests pass, ask the user if questions arise.

- [x] 19. Review file and verdict
  - [x] 19.1 Create `docs/reviews/06-events-registration-attendance-REVIEW.md`
    - Follow the layout of `05-membership-rbac-REVIEW.md`: verdict, results table (passed, failed, skipped per suite), new tests by file, requirement-to-test coverage, test environment, findings, conditions
    - State only results from commands that ran. Mark every other command "Not run".
    - Verdict is BLOCKED if any Critical or High finding is open, any test was skipped, any required test is missing, or U-1 packages were not reviewed. Otherwise PASS.
    - _Requirements: 26.5, 26.6, 26.7_

- [x] 20. Commit tests, docs, and review
  - [x] 20.1 Create the end-to-end commit
    - Stage `frontend/e2e/events-registration-attendance.spec.ts`. Message `test(events): add Playwright flow for events and attendance`.
    - _Requirements: 25.11_

  - [x] 20.2 Create the docs commit
    - Stage the four updated files under `docs/`. Message `docs(events): update schema, API plan, RBAC matrix, and traceability`.
    - _Requirements: 26.1, 26.2, 26.3, 26.4_

  - [x] 20.3 Create the review commit
    - Stage `docs/reviews/06-events-registration-attendance-REVIEW.md`. Message `docs(events): add stage 6 review (PASS or BLOCKED)`.
    - _Requirements: 26.5_

- [x] 21. Pull request
  - [x] 21.1 Push the branch and open the pull request
    - Ask the user before pushing. Then push `feature/06-events-registration-attendance` and open a pull request with `gh pr create`. The body has a short summary, the review verdict, the gate counts, the U-1 decision, and the list of commits. Never force push. Never merge.
    - _Requirements: 26.5_

## Notes

- No task is optional. Every test sub-task is required, and skipping one makes the review BLOCKED.
- Keep command output short. Use `pytest -q --tb=short`, `npm run check --silent`, and `ruff --quiet`. Write full logs to a temp file and show only the last 30 lines, the pass, fail, and skip counts, and the failing test names.
- Run database tests only with `JORO_TEST_DATABASE_URL` on `127.0.0.1`. Never point it at a Supabase project. The guard in `tests/db_guard.py` must stay in place.
- Do not run dev servers or watchers from the agent shell. Give the user the command instead.
- Stage by explicit path in every commit. Never stage `backend/.env`.
- Property test coverage: P1 (5.6), P2 (5.7), P3 (8.12), P4 (8.13), P5 (8.14), P6 (8.15), P7 (8.16, 8.10), P8 (8.17), P9 (5.8), P10 (5.9), P11 (8.18), P12 (8.19), P13 (8.20), P14 (8.21).
- Task 11.1 waits for U-1 approval. Option A (`qrcode.react` and `jsqr`) is assumed. Option C removes `jsqr` only.
- Checkpoints 3, 9, 14, and 18 are not in the dependency graph. Run each when every task in the waves before it has finished. Checkpoint 3 follows wave 3, checkpoint 14 follows wave 6, checkpoint 9 follows wave 9, and checkpoint 18 follows wave 14.
- Commit tasks run alone in their wave so that only one git operation is active at a time.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["2.1", "5.1", "5.2", "5.3", "5.4", "5.5", "11.2", "11.3"] },
    { "id": 2, "tasks": ["2.2", "5.6", "5.7", "5.8", "5.9", "5.10", "6.1", "11.1", "13.1", "13.2"] },
    { "id": 3, "tasks": ["2.3", "2.4", "2.5", "6.2", "11.4", "11.5"] },
    { "id": 4, "tasks": ["4.1", "6.3", "12.1", "12.2", "12.3", "12.4", "12.5", "12.6", "13.10"] },
    { "id": 5, "tasks": ["6.4", "12.7", "13.3", "13.4", "13.5", "13.6", "13.7", "13.8"] },
    { "id": 6, "tasks": ["6.5", "13.9"] },
    { "id": 7, "tasks": ["7.1", "7.2", "7.3", "7.4"] },
    { "id": 8, "tasks": ["7.5", "7.6"] },
    { "id": 9, "tasks": ["8.1", "8.2", "8.3", "8.4", "8.5", "8.6", "8.7", "8.8", "8.9", "8.10", "8.11", "8.12", "8.13", "8.14", "8.15", "8.16", "8.17", "8.18", "8.19", "8.20", "8.21"] },
    { "id": 10, "tasks": ["10.1", "16.1"] },
    { "id": 11, "tasks": ["15.1", "17.1", "17.2", "17.3", "17.4"] },
    { "id": 12, "tasks": ["15.2"] },
    { "id": 13, "tasks": ["20.1"] },
    { "id": 14, "tasks": ["20.2"] },
    { "id": 15, "tasks": ["19.1"] },
    { "id": 16, "tasks": ["20.3"] },
    { "id": 17, "tasks": ["21.1"] }
  ]
}
```
