# Requirements Document

## Introduction

Spec `08-frontend-first` shipped every version 1 screen, five of them reading `src/demo`
fixed data because no backend endpoint existed yet (Explore events, Event registration,
Ticket by link, Dashboard numbers, Team). Stages 4 to 7 already deliver organizations,
membership and RBAC, and events/registration/attendance with full tests. This spec adds
only the backend pieces those five screens are missing, wires the five screens to the
real API, and confirms the screens that were already marked Real still work end to end.
No payment processing is built: Version 1 is free events only, and a paid event is
rejected with a clear message.

## Glossary

- **Attendee**: A person who registers for an event with name and email, no password.
- **Guest_Registration**: An Event_Registration whose `user_id` is NULL and whose name
  and email are stored on the row.
- **Ticket_Access_Token**: The opaque, high-entropy, random string already defined in
  `backend/app/events/tokens.py`. Only its SHA-256 hash is stored.
- **Ticket_Link**: `/tickets/{token}` — the private URL an Attendee uses to view a ticket,
  with no sign-in.
- **Core_Team_Role**: One of the three fixed UI roles: Owner, Manager, Check-in Staff.
- **Dashboard_Numbers**: Upcoming events, registrations this week, and check-in rate for
  one organization.
- **Demo_Badge**: The existing "Demo data" label component.
- **Organization_Category**: The existing fixed category of an organization
  (`organization_categories`). There is no city field in the schema; see Deviation D-1.

## Deviations from the prompt (resolved up front, recorded here and in
`docs/DESIGN_DEVIATIONS.md` / `docs/KNOWN_LIMITATIONS.md`)

- **D-1 (city filter)**: Neither `organizations` nor `events` has a city column. Adding
  one is a schema and design change outside this spec's reuse-first goal. Explore events
  filters by Organization_Category (existing) and free-text search (title, description,
  organization name) instead of city. The screen's "City" filter is replaced by nothing
  extra; `docs/KNOWN_LIMITATIONS.md` records that city-based search is not implemented.
- **D-2 (per-event category)**: Events have no category of their own; the category shown
  and filtered on Explore is the organization's category.

## Requirements

### Requirement 1: Public event search (Explore events)

**User Story:** As a visitor, I want to search and filter published public events across
every organization, so that I can find one to attend.

#### Acceptance Criteria

1. THE System SHALL provide `GET /api/v1/public/events` returning only events that are
   `status = published`, `visibility = public`, and belong to an organization with
   `status = approved`.
2. THE System SHALL support `q` (matches event title, event description, or organization
   name, case-insensitive), `category` (organization category code), `limit`, and
   `cursor` query parameters.
3. THE System SHALL paginate the list (default 20, max 50) and SHALL use an index that
   supports the filter and sort to avoid a sequential scan at the expected data size.
4. THE System SHALL return only public fields: event id, title, description (trimmed to a
   safe preview length is not required, full text is already public), format, location
   (physical/hybrid only), starts_at, ends_at, cost_designation, organization slug,
   organization name, organization category code and label. SHALL NOT return
   `online_url`, organization id, or any identifier of another organization's internal
   data.
5. IF a draft, cancelled, completed, archived, members_only, or paid-but-unpublished event
   exists THEN THE System SHALL exclude it from this list.
6. THE System SHALL respond with the same shape whether zero, one, or many organizations
   match, and SHALL NOT N+1 query per event (one query for events, one batched query for
   ticket availability).
7. THE Frontend SHALL switch the Explore events screen to this endpoint, remove its Demo
   data badge, and keep the existing search input and category filter working against the
   real response; the city filter control is removed per Deviation D-1.

### Requirement 2: Attendee registration without a password

**User Story:** As an attendee, I want to register for a free event with just my name and
email, so that I get a ticket without creating an account.

#### Acceptance Criteria

1. THE System SHALL provide `POST /api/v1/public/organizations/{slug}/events/{event_id}/registrations`
   accepting `name` (1–120 chars, trimmed) and `email` (valid, max 254 chars, normalized
   to lowercase for storage and uniqueness) and no other field (`extra="forbid"`).
2. THE System SHALL store the Attendee's name and email on the `event_registrations` row
   and SHALL leave `user_id` NULL for a Guest_Registration. A signed-in user's existing
   registration path (Stage 6, authenticated, `user_id` set) SHALL be unchanged.
3. THE System SHALL enforce one active (pending_payment or confirmed) registration per
   email per event, case-insensitively, at the database level with a unique constraint or
   index, not only in application code.
4. THE System SHALL enforce the ticket type capacity inside the same transaction and lock
   order already used by `app.register_for_event`, so no concurrent requests can oversell.
5. THE System SHALL rate-limit this endpoint by client IP address and, separately, by the
   normalized email address, each on its own fixed window, reusing the existing
   `CounterStore` mechanism with a key that is not `user_id`.
6. IF the event is not published, is cancelled, is in the past (registration window
   closed), or has `visibility = members_only` THEN THE System SHALL reject the request
   with a specific, documented error code and SHALL create no registration row.
7. THE System responses SHALL NOT reveal whether the submitted email already has a
   registration for this event; the "already registered" and "capacity full" and other
   business errors SHALL be distinguishable from each other but SHALL NOT leak another
   person's registration state keyed on email (the existing `already_registered` error is
   keyed on the event and the same email's own prior attempt only, returned identically
   regardless of whose email it is).
8. IF the event's `cost_designation` is `paid` THEN THE System SHALL create no registration
   and no ticket, and SHALL return a response whose message states that payment is
   arranged with the organizer.
9. THE System SHALL issue a Ticket_Access_Token and store only its hash immediately on a
   successful free registration, and SHALL return the plain token exactly once, in this
   call's response body only.
10. THE System SHALL provide `POST /api/v1/public/registrations/{registration_id}/cancel`
    accepting the Ticket_Access_Token (not a session) as proof of ownership, cancelling the
    registration, freeing its capacity slot, and invalidating the stored ticket hash. A
    foreign or wrong token SHALL return the same 404 as a missing registration.
11. THE Frontend SHALL switch the Event registration screen to this endpoint, remove its
    Demo data badge, save the returned ticket link on the device, and show the organizer
    message for a paid event without navigating to a ticket page. The frontend SHALL offer
    a cancel action on the ticket page that calls requirement 2.10.

### Requirement 3: Ticket by link

**User Story:** As an attendee, I want to open my ticket from a private link, so that I
can show my QR code at the door without signing in.

#### Acceptance Criteria

1. THE System SHALL provide `GET /api/v1/public/tickets/{token}` that accepts the plain
   Ticket_Access_Token from the URL, hashes it, and looks up the match by hash only; the
   plain token SHALL NOT be used in any `WHERE` clause other than after hashing, and
   SHALL NOT be logged (request path is covered by the existing access-log token
   redaction, extended to this route if needed).
2. THE System SHALL return the event title, start and end time, location or online
   indicator consistent with Requirement 1.4, organization name, the Attendee's display
   name, registration status, and the same opaque token (for re-rendering the QR code),
   and SHALL NOT return the email address.
3. IF the token is missing, malformed, belongs to a cancelled registration, or does not
   match any stored hash THEN THE System SHALL return 404 `not_found` with no distinction
   in timing or message from any other 404 (constant-time hash comparison already exists
   in `app.events.tokens.verify_token`; the lookup route SHALL compare against the stored
   hash the same way for every request, e.g. by querying on the hash value computed
   server-side).
4. THE Frontend's ticket page SHALL call this endpoint, remove its Demo data badge, and
   keep using `src/lib/tickets/device-tickets` to list saved links in "My tickets".

### Requirement 4: Dashboard numbers

**User Story:** As an organizer, I want one screen that shows my organization's key
numbers, so that I do not have to open several pages.

#### Acceptance Criteria

1. THE System SHALL provide `GET /api/v1/organizations/{organization_id}/dashboard` for
   an operational member, returning: count of upcoming published events (starts_at in the
   future), count of registrations created in the last 7 days (any status that counts as
   active registration), and a check-in rate for events that have started (checked-in
   confirmed registrations ÷ confirmed registrations, 0 when the denominator is 0).
2. THE System SHALL compute all three numbers with a bounded number of queries that does
   not grow with the number of events or registrations (aggregate queries only, no
   per-event loop).
3. THE System SHALL deny the request with 404 for a non-member or foreign organization and
   SHALL NOT require a specific permission beyond active membership, matching the existing
   "any member may see summary counts" posture used for the member directory; counts
   SHALL reflect only data the organization's own RLS policies would allow that member to
   see (no permission escalation through the aggregate).
4. THE Frontend's dashboard screen SHALL call this endpoint for its number tiles, remove
   the Demo data badge from those tiles, and keep the existing detail cards (real) as is.

### Requirement 5: Team page with three fixed UI roles

**User Story:** As an organization owner, I want to see Owner, Manager, and Check-in Staff
only, so that the team page matches how we actually run events.

#### Acceptance Criteria

1. THE System SHALL add a default "Check-in Staff" role template seeded for every
   organization (existing and new) with exactly `attendance.scan` and `attendance.view`,
   alongside the existing Owner (implicit), Administrator, Event Manager, Treasurer, and
   Member templates, and SHALL record it in `docs/RBAC_MATRIX.md`.
2. THE Frontend's Team screen SHALL map its three fixed UI roles to backend roles as
   follows: "Owner" to the implicit Owner membership, "Manager" to the existing
   "Administrator" role template (full operational control short of ownership), and
   "Check-in Staff" to the new template from criterion 1. The mapping SHALL be documented
   in `docs/RBAC_MATRIX.md` and SHALL use existing `roles.manage`/`team.invite` endpoints
   with no new backend role concept.
3. THE Frontend's Team screen SHALL remove its Demo data badge, list real members through
   `GET /organizations/{id}/memberships` and invitations through the existing invitation
   endpoints, and invite using `POST /organizations/{id}/invitations` with the mapped
   role ID, displaying the generated invitation link once with a label stating the email
   is simulated.
4. THE Owner SHALL be able to change a member's Core_Team_Role (by replacing their role
   assignment with the mapped role's ID) or remove a member, through the existing
   `PUT .../memberships/{id}/roles` and decision endpoints; both SHALL already refuse to
   demote or remove the last active owner (existing `owner_protected` rule) with no change
   needed to that rule.
5. THE System SHALL continue to reject a Check-in Staff member's attempt to call any
   `events.manage` or `roles.manage`/`members.manage`/`team.invite` route with 403, which
   the existing permission dependencies already enforce once the template holds only the
   two attendance codes.

### Requirement 6: Confirm already-real flows still work end to end

**User Story:** As a developer, I want the previously delivered flows re-verified against
the real API after this stage's changes, so that nothing regresses.

#### Acceptance Criteria

1. THE System SHALL keep working, unmodified in behavior except for bug fixes found during
   this spec: organization signup and email confirmation, the guided register form,
   waiting-for-approval and dashboard detail views, platform admin approval, event create,
   edit, publish, and cancel, registrations list with search/status filter/paging, QR
   check-in and manual code fallback with duplicate/invalid/wrong-event handling, and CSV
   export of registrations for Owner and Manager.
2. THE System's CSV export SHALL neutralize spreadsheet formula injection: any cell value
   starting with `=`, `+`, `-`, `@`, tab, or carriage return SHALL be prefixed with a
   single quote (or equivalent neutralization) before being written to the CSV.
3. IF any gap is found in a flow listed in criterion 1 while building this spec THEN THE
   System SHALL fix it as part of this spec and record the fix in the review document.

### Requirement 7: Security and tenancy baseline for new endpoints

**User Story:** As the platform owner, I want every new endpoint to follow the existing
tenant-isolation and authorization rules, so that one organization's data never leaks to
another.

#### Acceptance Criteria

1. THE System SHALL scope every new tenant-owned table by `organization_id` with forced
   RLS and a composite foreign key pattern consistent with `event_registrations`.
2. THE System SHALL return 404 for a foreign or unknown organization, event, or
   registration ID on every new or extended endpoint, verified by a cross-organization
   test.
3. THE System SHALL use Pydantic input schemas with `extra="forbid"` on every new request
   body and SHALL NOT accept `price`, `status`, `capacity`, `organization_id`, or any
   trust-sensitive field from the client on any endpoint touched by this spec.
4. THE System SHALL write an audit log row for: guest registration cancellation by the
   attendee, Check-in Staff role template creation (system action, once), and any other
   sensitive action newly introduced, consistent with existing `audit.append` usage; it
   SHALL NOT write the email address or the plain ticket token into audit metadata.
5. THE System SHALL NOT log the plain Ticket_Access_Token, the plain invitation token, or
   a full email address at any log level; existing redaction SHALL be extended to any new
   log line this spec adds.
6. THE System SHALL paginate every new list endpoint and SHALL have a supporting index for
   its filter and sort columns.

### Requirement 8: Documentation and review

**User Story:** As a maintainer, I want the documents and review updated truthfully, so
that the next spec can trust them.

#### Acceptance Criteria

1. THE System SHALL update `docs/DATABASE_SCHEMA.md`, `docs/API_PLAN.md`,
   `docs/RBAC_MATRIX.md`, and `docs/KNOWN_LIMITATIONS.md` to describe every change in this
   spec, including that invitation email is simulated and guest registration has no email
   verification.
2. THE System SHALL update `docs/FRONTEND_STATUS.md` so the five screens read "Real" (or
   "Real, demo fallback" where the frontend still falls back when `VITE_USE_DEMO_DATA` is
   on and the call fails) and SHALL remove the Demo data badge logic for those screens'
   real-data paths.
3. THE System SHALL produce `docs/reviews/09-core-flow-live-REVIEW.md` with real executed
   test counts (not estimates) and a PASS or BLOCKED verdict, and SHALL NOT claim PASS if
   any Critical or High issue remains open or any test was skipped.
