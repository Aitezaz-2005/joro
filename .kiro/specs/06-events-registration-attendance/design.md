# Design Document: Events, Registration, and Attendance (06-events-registration-attendance)

## Overview

This spec adds the event layer on top of the tenancy and RBAC delivered by `04-organization-tenancy` and `05-membership-rbac`. It delivers:

- **Events** with five stored states (`draft`, `published`, `cancelled`, `completed`, `archived`) and five derived, never-stored states (`registration_upcoming`, `registration_open`, `registration_closed`, `ongoing`, `ended`).
- **Ticket types** with a price in minor units, a capacity, and a sales window.
- **Registrations.** Free events confirm at once and issue a QR ticket. Paid events create `pending_payment` and stop there. Stage 8 adds the only path to `confirmed` for a paid registration.
- **QR tickets.** An opaque random token, stored only as a SHA-256 hash, rotated each time the registrant opens the ticket.
- **Attendance.** Server-side token validation, single-use check-in, manual marking, reversal, and a summary.
- **Public pages** for published public events of approved organizations.
- **Frontend** screens for event management, public event page, My tickets, QR ticket view, participant list, and a scanner with a manual fallback.

Out of scope: finance, payments and proof upload, documents, announcements, discovery search, refunds, waitlists, recurring events, offline QR synchronization.

### How the existing code shapes this design

These findings from inspecting the repository drive the choices below.

| ID | Finding | Consequence |
|---|---|---|
| F-1 | Stage 5 writes through `SECURITY DEFINER` functions in schema `app`. `app_authenticated` has SELECT only on tenant tables, and no DELETE or TRUNCATE. | Every event write goes through an `app.*` function that takes the lock, calls `app.require_operational` and `app.require_permission`, applies the rule, writes the change, and writes the audit row. Same pattern for events as for roles. |
| F-2 | `audit.append()` requires an active member. Registrants and door staff are active members. | Events use `audit.append`, as Requirement 20.1 says. `audit.append_internal` is not needed. |
| F-3 | `profiles` RLS lets a user read only their own row. | Lists that show display names (participants, attendance, check-in response) are `SECURITY DEFINER` read functions that return display names only. |
| F-4 | `public_organizations` and `get_public_session` already exist. Public routes run as `app_authenticated` with empty claims. | Public events read through `SECURITY DEFINER` functions `app.public_list_events` and `app.public_get_event`. The tables grant nothing to a request without claims. |
| F-5 | `require_permission(code)` and `PermissionContext` exist in `auth/tenancy.py`. The route-table test requires exactly one access kind per route. | New routes use the existing `permission` and `operational_member` kinds. No new kind. The six event codes are already in the Stage 5 catalog and the `PermissionCode` literal. Only `is_enforced` changes. |
| F-6 | The rate limiter keeps a per-user, per-route counter in a fixed 60-second window, with policy classes `read` and `write`. | Check-in gets its own policy class `scan` with its own setting, so a busy door does not hit the generic write limit. |
| F-7 | Database error codes raised by the functions are mapped by `app/rbac/errors.py`. | A new `app/events/errors.py` uses the same mechanism for the new codes. |
| F-8 | `audit.has_forbidden_key` rejects keys that look like secrets, and `audit/service.py` forbids `reason`, `status_reason`, `email`. | Audit metadata uses `ticket_version`, `reason_length`, `changed_fields`, and identifiers. Never `token`, `hash`, or `reason`. |
| F-9 | Frontend `lib/api/no-product-routes.test.ts` restricts where `/organizations` paths may appear. `lib/rbac` and `lib/org/paths.ts` hold permission and path helpers. `components/states.tsx`, `page-header.tsx`, `status-badge.tsx`, and `ui/alert-dialog.tsx` exist. | New API modules are added to that test's allow-list. Screens reuse the shared components. |
| F-10 | The frontend has no public page route and no `qrcode` or scanner package. | A public route `/public/:slug/events/:eventId` is added outside `RequireAuth`. Two packages are proposed (decision U-1). |

## Summary for user

### Event states

| Kind | Values | Where it lives |
|---|---|---|
| Stored | `draft`, `published`, `cancelled`, `completed`, `archived` | `events.status` column |
| Derived registration state | `registration_upcoming`, `registration_open`, `registration_closed`, or null | Computed per response from `registration_opens_at`, `registration_closes_at`. Null unless the event is `published`. |
| Derived timing state | `ongoing`, `ended`, or null | Computed from `starts_at`, `ends_at`. Null while the event is `draft` or `cancelled`, or before it starts. |

Allowed stored transitions: `draft` to `published` or `cancelled`. `published` to `cancelled` or `completed`. `completed` or `cancelled` to `archived`. Everything else is rejected by the database.

### Registration rules

- Only active organization members register. Both public and members-only events require membership.
- One active registration (`pending_payment` or `confirmed`) per user per event. A cancelled user may register again.
- Free ticket type: status `confirmed` and a QR ticket in the same transaction. Paid ticket type: `pending_payment`, no ticket, counts against capacity. A trigger forbids `confirmed` for a price above 0 until Stage 8.
- Checks run inside one transaction in this order: membership, event state (`event_cancelled`, `event_not_open`), registration window (`registration_closed`), ticket type active and in its sales window (`ticket_type_unavailable`), duplicate (`already_registered`), capacity (`event_full`).
- Capacity: the function locks the ticket type row, counts active registrations, inserts if below capacity. A deferred constraint trigger re-checks.
- Windows use the database clock after the locks are held.
- Cancellation by the registrant or by `events.manage` frees one place and clears the ticket hash. It is refused once a non-reversed check-in exists.

### QR design

- Token: `secrets.token_urlsafe(32)` (43 characters, 256 bits). No personal data in it.
- Stored: SHA-256 hex in `ticket_token_hash`, unique where not null. The plain token is never stored, logged, or audited.
- Issue and rotation: `POST .../registrations/{id}/ticket` by the registrant only, on a `confirmed` registration of a `published` event. Each call replaces the hash, adds 1 to `ticket_version`, and returns the token once. The old token stops working at once.
- QR payload: the token string only. The browser draws it. The token stays in component memory and is not written to storage.
- Scan: `POST .../events/{event}/check-ins {token}`. The server hashes the token, looks up a `confirmed` registration of that event, and inserts a check-in. A partial unique index on non-reversed check-ins makes the check-in single-use. Every unknown, malformed, rotated, cancelled, foreign-event, or foreign-organization token returns the same 404 `ticket_not_found`.
- Fallback: staff paste or type the token into a manual entry form that calls the same route. A separate "mark present" action works by registration ID.

### Permission codes used

| Code | Protects |
|---|---|
| `events.manage` | Create and edit event, ticket types, cancel, complete, archive, view drafts, cancel another user's registration |
| `events.publish` | Publish |
| `registrations.view` | Participant list, registration counts |
| `attendance.scan` | QR check-in, manual check-in |
| `attendance.view` | Attendance summary |
| `attendance.reverse` | Reverse a check-in |

No code is added or removed. The migration sets `is_enforced = true` on these six rows.

### Unresolved decisions

| ID | Decision | Status |
|---|---|---|
| U-1 | New frontend packages `qrcode.react` (draw the QR) and `jsqr` (camera fallback decoder). See "Decision needing approval". | **Needs your approval** before any install. This is the only blocking decision. |

Assumptions I made that you can overrule without blocking work are listed under "Resolved design choices" (D-1 to D-16). The three that change visible behavior: D-6 (a scan-only user sees no counts), D-9 (cancelling an event does not cancel its registrations), D-12 (requirement 3.5 reading: time windows can only widen while registrations exist).

## Decision needing approval

### U-1. QR packages (workspace tech rule: new dependencies need an explained purpose and approval)

| Package | Purpose | Why this one |
|---|---|---|
| `qrcode.react` | Draw the ticket QR as inline SVG from the token. | The smallest React-native generator. SVG output needs no canvas, so it works in jsdom tests and scales crisply on phones. It has no runtime dependencies. License ISC. |
| `jsqr` | Decode a QR from camera frames in browsers without `BarcodeDetector` (Safari on iOS, Firefox). | Decodes plain `ImageData`, has no dependencies, and runs in a main-thread loop. License Apache-2.0. |

The scanner uses the native `BarcodeDetector` API first, where `"BarcodeDetector" in window` and `getSupportedFormats()` includes `qr_code`. It falls back to `jsqr`. If the camera is denied or missing, the manual entry form shows.

Alternatives considered:

| Option | Packages added | Trade-off |
|---|---|---|
| A (proposed) | 2 | Works on all current phones. |
| B | 1 (`qr-scanner`) plus `qrcode.react` = 2 | Bundles a worker and a larger codebase for the same result. |
| C | 1 (`qrcode.react` only) | Camera scanning only where `BarcodeDetector` exists. iPhone staff would use the manual form. Smallest, but weakest at the door. |

Install versions and bundle size are checked with `npm view` and a build before the packages are committed. Both libraries run in the browser only. Neither receives data from the server beyond the token the registrant already holds. `npm audit` runs as part of the existing quality gate.

If you pick option C, only the scanner hook changes: the `jsqr` branch is removed.

## Resolved design choices

| ID | Decision | Reason |
|---|---|---|
| D-1 | All writes are `SECURITY DEFINER` functions in `app`. Python calls `require_permission` first (order: 401, 404 for non-members, 403, then body validation). The function re-checks the permission under the lock. | F-1, and the same order as Stage 5. |
| D-2 | Event, ticket type, and registration lists read under RLS. Lists that need display names, and availability and attendance counts, use `SECURITY DEFINER` read functions that check the permission themselves. | F-3. Members must not count other users' registrations through RLS. |
| D-3 | Lock order is event row, then ticket type row, then registration row, then check-in. Registration takes the event row `FOR SHARE`. Transition functions take it `FOR UPDATE`. | A cancel or publish cannot interleave with a registration that already passed the state check. A fixed order avoids deadlocks. |
| D-4 | Registration defaults: `registration_opens_at` defaults to creation time and `registration_closes_at` defaults to `starts_at`. A ticket type's sales window defaults to the event's registration window at creation. These defaults are written by the service so both columns are `NOT NULL`. | The "advanced" section of the form is optional (Requirement 21.2). |
| D-5 | Derived state functions take `now` as a parameter. Routes inject `Clock` (UTC). The database clock decides every write rule. The read-time value is informational. | Testable and deterministic (Requirement 2.8). |
| D-6 | `attendance.scan` alone gives the scanner and check-in results. Counts and the participant list need `attendance.view`. The attendance screen shows the scanner without counts for a scan-only user. | Requirement 15.2 ties the summary to `attendance.view`. |
| D-7 | A draft event ID returns the Not_Found_Response to callers without `events.manage`, including registration attempts. A caller with `events.manage` gets `event_not_open`. | Requirement 6.2 and 9.11. A caller with `events.publish` but not `events.manage` cannot see drafts. The built-in Administrator and Event Manager templates hold both. |
| D-8 | Registration responses return the ticket token once for a confirmed free registration. A paid registration returns no token field. | Requirement 7.2 and 8.1. |
| D-9 | Cancelling an event does not change its registrations. Registrants may still cancel. Check-in is blocked by `event_not_open_for_check_in`. | Refund and notification handling belongs to later stages. |
| D-10 | Cursor pagination uses an opaque base64url cursor of `(sort_key, id)` and keyset queries. A malformed cursor returns 422 `invalid_cursor`. | Requirement 6.1 and 15.1. Stable under inserts. |
| D-11 | The public event page finds the viewer's organization ID by matching the slug against the existing "my organizations" list. No new route exposes organization IDs publicly. | Requirement 17.4 omits internal identifiers. |
| D-12 | Requirement 3.5 reading: while any Active_Registration exists, `starts_at` may only move earlier or stay, `ends_at` may only move later or stay, and `registration_closes_at` may only move later or stay. Any other change returns 409 `event_field_locked`. | Registrants keep an event time window that still contains the one they signed up for. |
| D-13 | Scan body accepts any string up to 512 characters. A string that does not match the 43-character URL-safe format returns `ticket_not_found` without a database call. Longer than 512 returns 422. | Requirement 12.5 lists "malformed" under the single 404 body. |
| D-14 | Pure Python modules `events/states.py`, `events/rules.py`, `events/tokens.py`, and `events/cursor.py` hold the state derivation, rule oracles, token functions, and cursor codec. Rule oracles are test oracles. Runtime enforcement stays in SQL. | Same approach as Stage 5 (D-13 there). Property tests compare SQL with the oracle. |
| D-15 | Ticket columns change only inside functions that set the transaction-local flag `app.ticket_write = on`. A trigger rejects ticket column changes without it. | Requirement 11.8. Same pattern as `app.role_seed`. `app_authenticated` has no UPDATE grant on the table, so it cannot reach the flag. |
| D-16 | `online_url` must be `https` and at most 2048 characters. `location` at most 200. Neither is rendered as HTML. The frontend renders the link with `rel="noopener noreferrer"`. | Prevents script and mixed-content links. |

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        PUB[Public event page]
        ORG[Event list, form, detail, participants]
        MY[My tickets + QR view]
        ATT[Attendance: scanner + manual form]
        API[API client + TanStack Query]
        PUB --> API
        ORG --> API
        MY --> API
        ATT --> API
    end
    subgraph FastAPI
        RL[rate_limit] --> AU[authenticated]
        AU --> MB[member] --> OM[operational_member]
        OM --> RP[require_permission code]
        RP --> PB[parsed_body]
        PB --> SV[EventService, RegistrationService, TicketService, AttendanceService]
        PS[PublicEventService]
        SV --> ST[events/states.py, rules.py, tokens.py]
        SV --> RE[EventsRepository]
        PS --> RE
        SV --> ER[events/errors.py]
    end
    subgraph PostgreSQL
        FN[app.* SECURITY DEFINER functions]
        TR[triggers: transition, lock, capacity, ticket columns, check-in]
        TB[(events, event_ticket_types, event_registrations, event_checkins, audit_logs)]
        FN --> TB
        TB --> TR
    end
    API --> RL
    RE --> FN
```

Dependency order on a permission route is the Stage 5 order: `rate_limit`, `authenticated`, `member` (404 for non-members), `operational_member` (403 `organization_not_operational`), `require_permission` (403 `forbidden`), then `parsed_body(after=<same permission dependency>)`. A foreign event, ticket type, registration, or check-in ID returns the 404 from the function after the permission passes. A caller who lacks the permission gets 403 before any ID lookup, except for the participant list and attendance routes, where Requirement 15.6 asks for 404 on a foreign event before the permission check. Those two routes use `operational_member` and let the function check event existence first, then the permission.

### Event lifecycle

```mermaid
stateDiagram-v2
    [*] --> draft: create
    draft --> published: publish (events.publish)
    draft --> cancelled: cancel
    published --> cancelled: cancel
    published --> completed: complete (after ends_at)
    completed --> archived: archive
    cancelled --> archived: archive
```

### Registration and ticket sequence (free event)

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant D as PostgreSQL
    B->>A: POST /organizations/{org}/events/{event}/registrations {ticket_type_id}
    A->>A: generate token, hash it
    A->>D: app.register_for_event(org, event, tt, hash, request_id)
    D->>D: member check, lock event (share), lock ticket type, check state, windows, duplicate, capacity
    D->>D: insert confirmed registration + ticket hash, audit registration.created, ticket.issued
    D-->>A: registration row
    A-->>B: 201 registration + token (once)
    B->>B: draw QR from token (memory only)
```

For a paid ticket type the function inserts `pending_payment`, stores no hash, and Python discards the generated token.

### Check-in sequence

```mermaid
sequenceDiagram
    participant S as Staff browser
    participant A as FastAPI
    participant D as PostgreSQL
    S->>A: POST /organizations/{org}/events/{event}/check-ins {token}
    A->>A: rate limit (scan), require attendance.scan (before reading body)
    A->>A: format check, hash
    A->>D: app.record_check_in(org, event, hash, request_id)
    D->>D: event published and not ended
    D->>D: find confirmed registration by hash, lock it
    D->>D: existing non-reversed check-in? insert check-in
    D->>D: audit checkin.recorded
    D-->>A: display name, ticket type name, time
    A-->>S: 201
    Note over A: On rejection: WARN log with code only, no token, no audit row
```

## Components and Interfaces

### Backend modules

| Path | Purpose | New or changed |
|---|---|---|
| `supabase/migrations/20250101000400_events_registration_attendance.sql` | Schema, functions, triggers, RLS, grants, `is_enforced` update | New |
| `backend/app/events/states.py` | `derive_states(stored, now, opens, closes, starts, ends)`, `ticket_available(...)` | New |
| `backend/app/events/rules.py` | Pure oracles: `decide_registration`, `validate_time_change`, `summarize_attendance`, `next_event_status` | New |
| `backend/app/events/tokens.py` | `generate_token()`, `hash_token(token)`, `verify_token(token, stored_hash)`, `is_well_formed(token)` | New |
| `backend/app/events/cursor.py` | `encode_cursor`, `decode_cursor` | New |
| `backend/app/events/errors.py` | Maps database error codes to `AppError` | New |
| `backend/app/events/repository.py` | `EventsRepository`. Bound-parameter calls to `app.*` functions and read queries | New |
| `backend/app/events/schemas.py` | Request models (`extra="forbid"`), response models, mappers | New |
| `backend/app/events/service.py` | `EventService`, `RegistrationService`, `TicketService`, `AttendanceService`, `PublicEventService` | New |
| `backend/app/api/events.py`, `registrations.py`, `attendance.py` | Org-scoped routers | New |
| `backend/app/api/public.py` | Add two public event routes | Changed (additive) |
| `backend/app/api/me.py` | Add `GET /me/registrations` | Changed (additive) |
| `backend/app/auth/tenancy.py` | Add module-level dependencies `EVENTS_MANAGE`, `EVENTS_PUBLISH`, `REGISTRATIONS_VIEW`, `ATTENDANCE_SCAN`, `ATTENDANCE_VIEW`, `ATTENDANCE_REVERSE` | Changed (additive) |
| `backend/app/ratelimit` and settings | New policy class `scan` with a per-minute limit setting | Changed (additive) |
| `backend/app/rbac/catalog.py` | `ENFORCED_CODES` gains the six codes. No code is added. | Changed |
| `backend/app/factory.py` | Include the three routers | Changed |

### HTTP routes

All paths are under `/api/v1`. Kind is the access kind the route-table test sees.

| Method and path | Kind | Permission | Body | Success | Route-specific errors |
|---|---|---|---|---|---|
| GET `/organizations/{org}/events` | `operational_member` | none (drafts need `events.manage`) | query `status`, `limit`, `cursor` | 200 page | 422 bad status, `invalid_cursor` |
| POST `/organizations/{org}/events` | `permission` | `events.manage` | `EventCreate` | 201 event | 422 |
| GET `/organizations/{org}/events/{event}` | `operational_member` | none | | 200 event | 404 draft without `events.manage` |
| PATCH `/organizations/{org}/events/{event}` | `permission` | `events.manage` | `EventUpdate` | 200 event | 404. 409 `event_locked`, `event_field_locked`, `cost_designation_conflict` |
| POST `/organizations/{org}/events/{event}/publish` | `permission` | `events.publish` | empty | 200 event | 409 `no_ticket_type`, `event_incomplete`, `invalid_event_transition` |
| POST `/organizations/{org}/events/{event}/cancel` | `permission` | `events.manage` | `{reason}` | 200 event | 409 `invalid_event_transition` |
| POST `/organizations/{org}/events/{event}/complete` | `permission` | `events.manage` | empty | 200 event | 409 `event_not_ended`, `invalid_event_transition` |
| POST `/organizations/{org}/events/{event}/archive` | `permission` | `events.manage` | empty | 200 event | 409 `invalid_event_transition` |
| POST `/organizations/{org}/events/{event}/ticket-types` | `permission` | `events.manage` | `TicketTypeCreate` | 201 ticket type | 409 `event_locked`, `ticket_price_invalid`, `ticket_type_name_taken` |
| PATCH `/organizations/{org}/events/{event}/ticket-types/{id}` | `permission` | `events.manage` | `TicketTypeUpdate` | 200 ticket type | 404. 409 `event_locked`, `ticket_type_locked`, `ticket_price_invalid`, `ticket_type_name_taken` |
| POST `/organizations/{org}/events/{event}/registrations` | `operational_member` | none (active member) | `{ticket_type_id}` | 201 registration plus one-time `ticket_token` when confirmed | 404 non-member, event, ticket type. 409 `event_cancelled`, `event_not_open`, `registration_closed`, `ticket_type_unavailable`, `already_registered`, `event_full` |
| GET `/organizations/{org}/events/{event}/registrations` | `operational_member`, then function check | `registrations.view` | query `status`, `limit`, `cursor` | 200 page | 403, 404 |
| POST `/organizations/{org}/registrations/{id}/cancel` | `operational_member` | registrant or `events.manage` | empty | 200 registration | 404. 409 `invalid_registration_transition`, `registration_checked_in` |
| POST `/organizations/{org}/registrations/{id}/ticket` | `operational_member` | registrant only | empty | 200 `{ticket_token, ticket_version}` | 404. 409 `registration_not_confirmed`, `event_cancelled`, `event_not_open` |
| POST `/organizations/{org}/events/{event}/check-ins` | `permission` | `attendance.scan` | `{token}` | 201 `{attendee_display_name, ticket_type_name, checked_in_at}` | 404 `ticket_not_found`. 409 `ticket_already_used`, `event_not_open_for_check_in`. 429 |
| POST `/organizations/{org}/events/{event}/check-ins/manual` | `permission` | `attendance.scan` | `{registration_id}` | 201 same shape | 404. 409 `registration_not_confirmed`, `ticket_already_used`, `event_not_open_for_check_in` |
| GET `/organizations/{org}/events/{event}/attendance` | `operational_member`, then function check | `attendance.view` | query `limit`, `cursor` | 200 counts plus page | 403, 404 |
| POST `/organizations/{org}/check-ins/{id}/reversal` | `permission` | `attendance.reverse` | `{reason}` | 200 check-in | 404. 409 `checkin_already_reversed` |
| GET `/me/registrations` | `authenticated` | none | query `limit`, `cursor` | 200 page | |
| GET `/public/organizations/{slug}/events` | public | none | query `limit`, `cursor` | 200 page | 404 |
| GET `/public/organizations/{slug}/events/{event_id}` | public | none | | 200 event | 404 identical body for every miss |

Rate-limit names: `events.list`, `events.read`, `events.write`, `registrations.create`, `registrations.cancel`, `tickets.issue`, `checkins.scan` (class `scan`), `checkins.manual`, `checkins.reverse`, `attendance.read`, `registrations.list`, `me.registrations`, `public.events`. The existing `read` and `write` classes apply to the others.

The two list routes that return 404 before 403 use `operational_member` with the function doing the existence check and then the permission check. They still declare exactly one access dependency (Requirement 18.8).

### Request and response models

Every request model uses `ConfigDict(extra="forbid")` with strict strings, as in Stage 5. A client cannot send `organization_id`, `created_by`, `status`, `price_minor_snapshot`, `payment_status`, `confirmed`, `user_id`, or any field not listed.

```python
Title = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=3, max_length=120)]
Description = Annotated[str, StringConstraints(strict=True, max_length=5000)]
Reason = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=3, max_length=500)]
EventFormat = Literal["physical", "online", "hybrid"]
EventVisibility = Literal["public", "members_only"]
CostDesignation = Literal["free", "paid"]

class EventCreate(BaseModel):
    title: Title; description: Description = ""
    format: EventFormat; visibility: EventVisibility = "public"; cost_designation: CostDesignation
    starts_at: AwareDatetime; ends_at: AwareDatetime
    registration_opens_at: AwareDatetime | None = None; registration_closes_at: AwareDatetime | None = None
    location: Location | None = None; online_url: HttpsUrl | None = None
    # model validator: ends_at > starts_at, opens < closes <= ends_at after defaults (D-4)

class EventUpdate(BaseModel):   # every field optional; at least one required
class TicketTypeCreate(BaseModel):
    name: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=2, max_length=60)]
    price_minor: Annotated[int, Field(strict=True, ge=0, le=10_000_000_00)]
    capacity: Annotated[int, Field(strict=True, ge=1, le=100_000)]
    sales_open_at: AwareDatetime | None = None; sales_close_at: AwareDatetime | None = None
class TicketTypeUpdate(BaseModel):  # name, price_minor, capacity, sales_open_at, sales_close_at, is_active, all optional
class RegistrationCreate(BaseModel):  ticket_type_id: UUID
class CancelReason(BaseModel): reason: Reason
class CheckInScan(BaseModel): token: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=512)]
class ManualCheckIn(BaseModel): registration_id: UUID
class CheckInReversal(BaseModel): reason: Reason
```

Timestamps are accepted only with an offset (`AwareDatetime`) and normalized to UTC. Response models are built only by mapper functions with an allow-list of fields.

| Model | Fields |
|---|---|
| `EventModel` | `id`, `title`, `description`, `format`, `visibility`, `cost_designation`, `starts_at`, `ends_at`, `registration_opens_at`, `registration_closes_at`, `location`, `online_url` (only for `events.manage` or an active registration holder), `status`, `registration_state`, `timing_state`, `published_at`, `cancelled_at`, `cancel_reason` (only for `events.manage`), `ticket_types[]`, `my_registration_id`, `registration_counts` (only for `registrations.view` or `events.manage`) |
| `TicketTypeModel` | `id`, `name`, `price_minor`, `currency`, `capacity` (only for `events.manage`), `sales_open_at`, `sales_close_at`, `is_active`, `is_available` |
| `RegistrationModel` | `id`, `event_id`, `ticket_type_id`, `ticket_type_name`, `status`, `price_minor_snapshot`, `currency`, `created_at`, `cancelled_at` |
| `RegistrationCreated` | `RegistrationModel` plus `ticket_token` and `ticket_version` when confirmed |
| `ParticipantModel` | `registration_id`, `display_name`, `ticket_type_name`, `status`, `registered_at` |
| `AttendanceParticipant` | `ParticipantModel` fields plus `checked_in_at`, `check_in_id`, `check_in_method` |
| `AttendanceSummary` | `confirmed_count`, `checked_in_count`, `not_checked_in_count`, `items`, `next_cursor` |
| `CheckInResult` | `attendee_display_name`, `ticket_type_name`, `checked_in_at` |
| `MyRegistrationModel` | `id`, `event_id`, `event_title`, `starts_at`, `organization_id`, `organization_name`, `status`, `registration_state`, `timing_state` |
| `PublicEventModel` | `id`, `title`, `description`, `format`, `location` (physical and hybrid only), `starts_at`, `ends_at`, `cost_designation`, `registration_state`, `timing_state`, `ticket_types[]` with `name`, `price_minor`, `currency`, `is_available` |
| `Page[T]` | `items`, `next_cursor` |

`ParticipantModel` never carries an email, hash, version, or token. `PublicEventModel` is a different class from `EventModel`, so adding a field to one cannot leak through the other.

### Pure functions

```python
# events/states.py
RegistrationState = Literal["registration_upcoming", "registration_open", "registration_closed"]
TimingState = Literal["ongoing", "ended"]

@dataclass(frozen=True)
class DerivedStates:
    registration: RegistrationState | None
    timing: TimingState | None

def derive_states(stored: StoredState, now: datetime, opens: datetime, closes: datetime,
                  starts: datetime, ends: datetime) -> DerivedStates: ...
# registration: only when stored == "published": now < opens -> upcoming; now < closes -> open; else closed
# timing: None for draft and cancelled, and None while now < starts; "ongoing" when starts <= now < ends; "ended" when now >= ends
```

```python
# events/tokens.py
def generate_token() -> str:        # secrets.token_urlsafe(32), 43 characters
def hash_token(token: str) -> str:  # sha256 hex, 64 characters
def verify_token(token: str, stored_hash: str) -> bool:  # hmac.compare_digest on hashes
def is_well_formed(token: str) -> bool:  # ^[A-Za-z0-9_-]{43}$
```

```python
# events/rules.py (test oracles, D-14)
def decide_registration(*, is_member, can_manage, event_status, now, opens, closes,
                        ticket_active, sales_open, sales_close, has_active_registration,
                        active_count, capacity) -> Literal["ok"] | RegistrationError: ...
def validate_time_change(old: EventTimes, new: EventTimes, has_active_registration: bool) -> bool: ...
def summarize_attendance(rows: Sequence[AttendanceRow]) -> AttendanceCounts: ...
```

`decide_registration` returns the first failing check in the order given in the Summary: not a member, draft hidden, `event_cancelled`, `event_not_open`, `registration_closed`, `ticket_type_unavailable`, `already_registered`, `event_full`.

## Data Models

### Migration `20250101000400_events_registration_attendance.sql`

One new file that applies after `20250101000300`. The three applied migrations are not edited. The file starts with a ROLLBACK NOTE block like the others. All timestamps are `timestamptz`. All four new tables have RLS enabled and forced. `PUBLIC`, `anon`, and `authenticated` have no privileges. `app_authenticated` has SELECT only. There is no INSERT, UPDATE, or DELETE policy and no such grant.

#### Table `events`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | `gen_random_uuid()` |
| `organization_id` | uuid NOT NULL | FK `organizations(id)` `ON DELETE RESTRICT` |
| `title` | text NOT NULL | CHECK 3 to 120 characters after `btrim` |
| `description` | text NOT NULL DEFAULT `''` | CHECK at most 5000 |
| `format` | text NOT NULL | CHECK in `physical`, `online`, `hybrid` |
| `visibility` | text NOT NULL DEFAULT `'public'` | CHECK in `public`, `members_only` |
| `cost_designation` | text NOT NULL | CHECK in `free`, `paid` |
| `starts_at`, `ends_at` | timestamptz NOT NULL | CHECK `ends_at > starts_at` |
| `registration_opens_at`, `registration_closes_at` | timestamptz NOT NULL | CHECK `registration_closes_at > registration_opens_at AND registration_closes_at <= ends_at` |
| `location` | text NULL | CHECK length at most 200 |
| `online_url` | text NULL | CHECK length at most 2048 and `~ '^https://'` |
| `status` | text NOT NULL DEFAULT `'draft'` | CHECK in the five Stored_States |
| `published_at`, `cancelled_at`, `completed_at`, `archived_at` | timestamptz NULL | Set by the transition function |
| `cancel_reason` | text NULL | CHECK 3 to 500 when set |
| `created_by` | uuid NOT NULL | FK `profiles(id)` |
| `created_at`, `updated_at` | timestamptz NOT NULL | |

Constraints and triggers:

| Object | Behavior |
|---|---|
| `UNIQUE (organization_id, id)` | Target of composite foreign keys. |
| CHECK `events_publish_fields_chk` | `status IN ('draft','cancelled') OR ((format = 'online' OR btrim(coalesce(location,'')) <> '') AND (format = 'physical' OR btrim(coalesce(online_url,'')) <> ''))`. Covers 1.7 and 1.8. |
| CHECK `events_status_ts_chk` | `published`, `completed`, `archived` need `published_at`. `cancelled` needs `cancelled_at` and `cancel_reason`. |
| Trigger `events_transition_guard` (`BEFORE UPDATE OF status`) | Allows only the six pairs. Raises `23514`. |
| Trigger `events_lock_guard` (`BEFORE UPDATE`) | Rejects any change to content columns when the old status is `completed`, `cancelled`, or `archived`. Rejects a change of `format`, `visibility`, or `cost_designation` when the old status is `published`. Both raise `23514`. The transition function sets only status and timestamp columns, which the guard permits. |
| Trigger `events_publish_guard` (`BEFORE UPDATE OF status`) | A change to `published` requires at least one active ticket type. |
| Trigger `events_no_delete` (`BEFORE DELETE OR TRUNCATE`) | Raises `23514`. |

Indexes: `(organization_id, status, starts_at DESC, id)` for the list. Partial `(starts_at) WHERE status = 'published' AND visibility = 'public'` for public listing.

RLS: SELECT when `app.is_active_member(organization_id) AND (status <> 'draft' OR app.has_permission(organization_id, 'events.manage'))`.

#### Table `event_ticket_types`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `organization_id`, `event_id` | uuid NOT NULL | Composite FK `(organization_id, event_id)` to `events(organization_id, id)` |
| `name` | text NOT NULL | CHECK 2 to 60 after `btrim` |
| `price_minor` | bigint NOT NULL | CHECK `>= 0` |
| `currency` | char(3) NOT NULL | Set from `organizations.currency` by a `BEFORE INSERT` trigger. The client value is ignored. |
| `capacity` | integer NOT NULL | CHECK `>= 1` |
| `sales_open_at`, `sales_close_at` | timestamptz NOT NULL | CHECK `sales_close_at > sales_open_at`. A trigger also checks `sales_close_at <= events.ends_at`. |
| `is_active` | boolean NOT NULL DEFAULT true | |
| `created_at`, `updated_at` | timestamptz NOT NULL | |

Constraints and triggers: `UNIQUE (organization_id, id)`. Unique index `(event_id, lower(btrim(name)))`. Trigger `ticket_types_price_guard`: price must be 0 when the event is `free` and above 0 when `paid`. Trigger `ticket_types_registration_guard` (`BEFORE UPDATE`): once any registration exists for the type, `price_minor` and `currency` cannot change, and `capacity` cannot drop below the active registration count. This trigger first takes the ticket type row lock that registration also takes. Trigger `ticket_types_no_delete`.

Index: `(organization_id, event_id)`. RLS: SELECT when the parent event is visible to the caller (`EXISTS` against `events` under the same rule).

#### Table `event_registrations`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `organization_id`, `event_id`, `ticket_type_id` | uuid NOT NULL | Composite FKs to `events(organization_id, id)` and `event_ticket_types(organization_id, id)` |
| `user_id` | uuid NOT NULL | FK `profiles(id)` |
| `status` | text NOT NULL | CHECK in `pending_payment`, `confirmed`, `cancelled`, `rejected` |
| `price_minor_snapshot` | bigint NOT NULL | CHECK `>= 0` |
| `currency` | char(3) NOT NULL | |
| `ticket_token_hash` | char(64) NULL | CHECK `~ '^[0-9a-f]{64}$'` |
| `ticket_version` | integer NOT NULL DEFAULT 0 | CHECK `>= 0` |
| `ticket_issued_at` | timestamptz NULL | |
| `created_at`, `updated_at` | timestamptz NOT NULL | |
| `cancelled_at`, `cancelled_by` | timestamptz, uuid | CHECK: both set when `status = 'cancelled'`, both null otherwise |

Constraints and triggers:

| Object | Behavior |
|---|---|
| `UNIQUE (organization_id, id)` | |
| Partial unique index `(event_id, user_id) WHERE status IN ('pending_payment','confirmed')` | Requirement 9.5. |
| Partial unique index `(ticket_token_hash) WHERE ticket_token_hash IS NOT NULL` | Requirement 11.3. |
| CHECK `registrations_ticket_chk` | A hash requires `status = 'confirmed'`. |
| Trigger `registrations_status_guard` | Allowed pairs: `pending_payment` to `confirmed`, `rejected`, `cancelled`. `confirmed` to `cancelled`. Others terminal. A status of `confirmed` with `price_minor_snapshot > 0` is rejected on insert and update (Requirement 8.3). Stage 8 replaces this trigger. |
| Trigger `registrations_ticket_guard` | Rejects a change of `ticket_token_hash`, `ticket_version`, or `ticket_issued_at` unless `current_setting('app.ticket_write', true) = 'on'` (D-15). |
| Constraint trigger `registrations_capacity_check` | `AFTER INSERT OR UPDATE OF status, ticket_type_id`, `DEFERRABLE INITIALLY DEFERRED`, `FOR EACH ROW`. For an active row, it locks the ticket type row `FOR UPDATE`, counts active rows in a fresh statement snapshot, and raises `23514` `event_full` when the count exceeds the capacity. The lock makes a bypass of the function serialize against it under READ COMMITTED. |
| Trigger `registrations_no_delete` | Raises `23514`. |

Indexes: `(organization_id, event_id, status, created_at, id)`, `(user_id, created_at DESC, id)`, `(ticket_type_id) WHERE status IN ('pending_payment','confirmed')`.

RLS: SELECT when `user_id = app.current_user_id()` or `app.has_permission(organization_id, 'registrations.view')`. The table is read only through SELECT; list responses go through the allow-list mapper, so email, hash, and version never leave the service.

#### Table `event_checkins`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `organization_id`, `event_id`, `registration_id` | uuid NOT NULL | Composite FKs to `events` and `event_registrations` |
| `method` | text NOT NULL | CHECK in `qr`, `manual` |
| `checked_in_by` | uuid NOT NULL | FK `profiles(id)` |
| `checked_in_at` | timestamptz NOT NULL DEFAULT now() | |
| `reversed_at`, `reversed_by`, `reversal_reason` | timestamptz, uuid, text | CHECK `(reversed_at IS NULL) = (reversed_by IS NULL)` and `(reversed_at IS NULL) = (reversal_reason IS NULL)`. Reason 3 to 500. |

Constraints and triggers: `UNIQUE (organization_id, id)`. Partial unique index `(registration_id) WHERE reversed_at IS NULL` (Requirement 12.3). Trigger `checkins_event_match` (`BEFORE INSERT`): the registration's event equals `event_id` (14.7). Trigger `checkins_update_guard`: an UPDATE may only set the three reversal columns, once. Trigger `checkins_no_delete` for DELETE and TRUNCATE.

Index: `(organization_id, event_id, checked_in_at DESC)`. RLS: SELECT when the caller holds `attendance.view` or `attendance.scan`, or owns the registration.

#### Seeds

`UPDATE public.permissions SET is_enforced = true WHERE code IN ('events.manage','events.publish','registrations.view','attendance.scan','attendance.view','attendance.reverse')`. No row is inserted or deleted (Requirement 24.7). The existing role templates already carry these codes.

### SQL functions (schema `app`, `SECURITY DEFINER`, `SET search_path = ''`, EXECUTE to `app_authenticated` only)

Each function begins with `app.require_operational(org)`. Then it takes its locks, checks the permission or ownership with `app.require_permission` or an explicit check, applies the rule, writes, and calls `audit.append`. Errors are raised as `RAISE EXCEPTION '<code>' USING ERRCODE = '<class>'` using the same convention as Stage 5. A non-existent, foreign, or invisible object raises `not_found`.

| Function | Purpose | Audit |
|---|---|---|
| `app.create_event(org, patch jsonb, request_id)` | Insert draft. Whitelist of keys. `created_by` from claims. | `event.created` |
| `app.update_event(org, event, patch jsonb, request_id)` | Lock event `FOR UPDATE`. Apply lock rules and D-12. Cost designation change is refused when a ticket type price conflicts. | `event.updated` with `changed_fields` |
| `app.transition_event(org, event, action, reason, request_id)` | `publish` needs `events.publish`. Others need `events.manage`. Conditional `UPDATE ... WHERE status = expected`. No row means `invalid_event_transition`. | `event.published`, `.cancelled`, `.completed`, `.archived` with `from` and `to` |
| `app.create_ticket_type(org, event, patch jsonb, request_id)` | Needs `events.manage`. Event must not be `cancelled`, `completed`, `archived`. | `ticket_type.created` |
| `app.update_ticket_type(org, event, id, patch jsonb, request_id)` | Locks event share, ticket type update. | `ticket_type.updated` |
| `app.register_for_event(org, event, tt, token_hash, request_id)` | See below. | `registration.created`, and `ticket.issued` when confirmed |
| `app.cancel_registration(org, id, request_id)` | Registrant or `events.manage`. Locks registration, checks check-in, clears hash with the ticket flag. | `registration.cancelled` |
| `app.issue_ticket(org, id, token_hash, request_id)` | Registrant only. Locks registration. Sets hash, increments version. | `ticket.issued` |
| `app.record_check_in(org, event, token_hash, request_id)` | Needs `attendance.scan`. See sequence above. | `checkin.recorded` |
| `app.record_manual_check_in(org, event, registration, request_id)` | Needs `attendance.scan`. | `checkin.recorded` with method `manual` |
| `app.reverse_check_in(org, id, reason, request_id)` | Needs `attendance.reverse`. | `checkin.reversed` with `reason_length` |
| `app.event_ticket_availability(org, event_ids uuid[])` | Returns `(ticket_type_id, is_full)` for visible events. No counts. | none |
| `app.event_registration_counts(org, event_ids uuid[])` | Needs `registrations.view` or `events.manage`. | none |
| `app.list_event_registrations(org, event, status, limit, cursor_ts, cursor_id)` | Existence check first, then `registrations.view`. Returns display names only. | none |
| `app.event_attendance(org, event, limit, cursor_ts, cursor_id)` | Existence check first, then `attendance.view`. Counts and page from one statement. | none |
| `app.my_registrations(limit, cursor_ts, cursor_id)` | Caller's rows in `approved` organizations. | none |
| `app.public_list_events(slug, limit, cursor_ts, cursor_id)` | Published, `public`, approved organization. | none |
| `app.public_get_event(slug, event_id)` | Same filter. Returns zero rows for any miss. | none |

`app.register_for_event` in order:

1. `require_operational(org)`. Check `app.is_active_member(org)`, else `not_found`.
2. Read the event `FOR SHARE`. Missing or other organization: `not_found`. Draft without `events.manage`: `not_found`.
3. Lock the ticket type row `FOR UPDATE` where `event_id` matches, else `not_found`.
4. Take `t := clock_timestamp()`.
5. `cancelled`: `event_cancelled`. Not `published`: `event_not_open`.
6. `t < registration_opens_at OR t >= registration_closes_at`: `registration_closed`.
7. Ticket type inactive or `t` outside its sales window: `ticket_type_unavailable`.
8. Existing active registration for this user and event: `already_registered`.
9. Active count `>= capacity`: `event_full`.
10. Insert. Price and currency come from the ticket type. Status is `confirmed` when the price is 0, else `pending_payment`. For a confirmed row, set the hash and version 1 under the ticket flag.
11. Audit.

A unique violation on `(event_id, user_id)` from a concurrent request on a different ticket type is mapped to `already_registered` by the repository.

### Indexes for the oracle queries

Attendance summary query (one statement, used by `app.event_attendance`):

```sql
SELECT count(*) FILTER (WHERE r.status = 'confirmed')                       AS confirmed_count,
       count(*) FILTER (WHERE r.status = 'confirmed' AND c.id IS NOT NULL)  AS checked_in_count,
       count(*) FILTER (WHERE r.status = 'confirmed' AND c.id IS NULL)      AS not_checked_in_count
FROM event_registrations r
LEFT JOIN event_checkins c ON c.registration_id = r.id AND c.reversed_at IS NULL
WHERE r.organization_id = :org AND r.event_id = :event;
```

## Frontend Design

### Modules

| Path | Purpose |
|---|---|
| `src/lib/api/events.ts` | Typed client and Zod response schemas for the routes above. Added to the allow-list in `no-product-routes.test.ts`. |
| `src/lib/events/money.ts` | `parsePkrToMinor(text)` and `formatMinor(minor, currency)`. Accepts up to two decimals. Integer math on strings only. |
| `src/lib/events/time.ts` | `localInputToUtcIso`, `utcIsoToLocalInput`. Display uses `Intl.DateTimeFormat` in the viewer's zone. |
| `src/lib/events/state-labels.ts` | Maps stored and derived states to labels and `StatusBadge` tones. |
| `src/components/qr-ticket.tsx` | `QrTicket({ token })` draws `QRCodeSVG` with value `token`, level `M`. Holds nothing in storage. |
| `src/components/qr-scanner.tsx` and `src/lib/events/use-qr-scanner.ts` | Camera loop. `BarcodeDetector` first, `jsqr` fallback. Stops tracks on unmount. Same token is ignored for 3 seconds. Reports `denied` or `unavailable` so the page shows the manual form. |
| `src/components/manual-code-form.tsx` | Text field for the token. Submits to the scan route. |
| `src/routes/events.tsx`, `event-form.tsx`, `event-detail.tsx`, `event-registrations.tsx`, `event-attendance.tsx`, `my-tickets.tsx`, `public-event.tsx` | Screens. |

### Routes

| Path | Guard | Screen |
|---|---|---|
| `/organizations/:organizationId/events` | `RequireAuth` | List with status filter |
| `/organizations/:organizationId/events/new` and `.../events/:eventId/edit` | `RequireAuth`, `events.manage` | Form |
| `/organizations/:organizationId/events/:eventId` | `RequireAuth` | Detail with actions and registration |
| `/organizations/:organizationId/events/:eventId/registrations` | `RequireAuth`, `registrations.view` | Participants |
| `/organizations/:organizationId/events/:eventId/attendance` | `RequireAuth`, `attendance.view` or `attendance.scan` | Scanner, manual form, counts |
| `/my-tickets` and `/my-tickets/:registrationId` | `RequireAuth` | List and QR view |
| `/public/:slug/events/:eventId` | none | Public event page |

Navigation shows an item only when `GET /organizations/{org}/me/permissions` returns the needed code. The server enforces regardless.

### Behavior notes

- **Event form.** Essentials first: title, format, start, end, location or link, cost designation, ticket types. A collapsed "Advanced options" section holds registration window, visibility, per-ticket sales window, and description. Amounts are typed as PKR, converted by `parsePkrToMinor`, and sent as integers. Date inputs are local, sent as UTC ISO.
- **Event detail actions.** Publish, Complete, Archive, and Cancel (an `AlertDialog` asks for a reason of 3 to 500 characters). Buttons hide when the state or permission does not allow them.
- **Public page.** Shows the public field set. The action area depends on the viewer: sign-in prompt, join prompt, a disabled button with a reason (not yet open, closed, full, cancelled), or the Register button. A free success shows the QR. A paid success shows "Pending payment" and a note that payment verification is not available yet. No QR and no payment wording for `pending_payment`.
- **Error messages.** `event_full`, `already_registered`, `registration_closed`, `event_cancelled` each map to a specific message. Scan results use distinct panels for `ticket_already_used`, `ticket_not_found`, and `event_not_open_for_check_in`.
- **My tickets.** Lists `GET /me/registrations`. Opening a confirmed row calls the ticket route, shows the QR in memory, and discards the token when the view closes.
- **Layout and accessibility.** Single-column below 640 px, no horizontal scroll at 320 px. All controls labelled and keyboard operable. `vitest-axe` runs on each screen. States use the shared loading, empty, error (with retry), and permission-denied components.
- **Design reference.** `design/…Official Blue theme/events_desktop`, `attendance_desktop`, `attendance_mobile`, and `mobile_qr_ticket`.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Prework reflection merged related criteria. Properties 5 to 8 and 12 run against the Test_Database. The rest run on pure functions or serializers.

### Property 1: Derived states follow the timestamp thresholds

*For any* ordered timestamps `opens < closes <= ends` and `starts < ends`, any stored state, and any current time, `derive_states` returns the registration state `registration_upcoming` when `now < opens`, `registration_open` when `opens <= now < closes`, and `registration_closed` when `now >= closes`, only when the stored state is `published` (otherwise null). It returns the timing state `ongoing` when `starts <= now < ends` and `ended` when `now >= ends` for stored states other than `draft` and `cancelled` (otherwise null), and null before `starts`.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6**

### Property 2: Derived states are deterministic and monotonic in time

*For any* valid event timestamps and stored state, calling `derive_states` twice with the same inputs returns equal results, and *for any* two times `t1 <= t2` the registration state at `t2` is never earlier in the order upcoming, open, closed than at `t1`, and the timing state never moves from `ended` back to `ongoing`.

**Validates: Requirements 2.8**

### Property 3: Event create then read round trip, including partial updates

*For any* valid event body, creating the event and reading it back returns every submitted field value unchanged after UTC normalization. *For any* valid subset patch applied afterwards to a draft event, the patched fields equal the patch and every unpatched field is unchanged.

**Validates: Requirements 3.2, 3.10**

### Property 4: Invalid event bodies are rejected without side effects

*For any* event body that has a title outside 3 to 120 characters, a description over 5000 characters, out-of-order timestamps, or any extra field, the API returns 422 and creates no row and no audit row. *For any* body that satisfies every limit and has no extra field, validation accepts it.

**Validates: Requirements 3.6, 3.8**

### Property 5: Locked events reject edits and keep their data

*For any* event in the stored state `completed`, `cancelled`, or `archived` and any non-empty edit patch, the update returns 409 `event_locked` and the event row is unchanged. *For any* `published` event and any patch that changes `format`, `visibility`, or `cost_designation`, the update returns 409 `event_field_locked` and the event row is unchanged.

**Validates: Requirements 3.3, 3.4**

### Property 6: Registration gating matches the decision oracle

*For any* combination of caller membership, event stored state, current time, registration window, ticket type activity and sales window, existing registration, active count, and capacity, the outcome of `app.register_for_event` (success or error code) equals the result of `decide_registration`, and a failing outcome creates no registration row.

**Validates: Requirements 9.2, 9.6, 9.8, 9.9, 9.10, 9.11**

### Property 7: No overselling under concurrent registration

*For any* capacity C from 1 to 8 and any number N of distinct users from 1 to 12 who register at the same time for one ticket type, exactly `min(N, C)` registrations are active afterward, every other request returns `event_full`, and the active count never exceeds C. The same holds for N simultaneous requests from one user: exactly one succeeds and the rest return `already_registered`.

**Validates: Requirements 9.1, 9.3, 9.7**

### Property 8: Registration and cancellation keep the capacity invariant

*For any* sequence of register and cancel operations by any users on a ticket type with capacity C, the number of active registrations stays between 0 and C after every step, no user holds more than one active registration for the event, each operation's outcome matches a simple in-memory model, cancelling an already cancelled registration returns `invalid_registration_transition`, and a cancellation at full capacity lets the next registration succeed.

**Validates: Requirements 9.5, 10.1, 10.3, 10.4, 10.9**

### Property 9: Ticket tokens are random, URL-safe, and sufficiently long

*For any* number of generated tokens, each token decodes to at least 32 bytes, contains only URL-safe characters, matches the 43-character format, and is distinct from every other generated token.

**Validates: Requirements 11.1**

### Property 10: Token hash round trip

*For any* generated token `a`, `verify_token(a, hash_token(a))` is true, `hash_token(a)` is 64 lowercase hexadecimal characters, and *for any* different string `b`, `verify_token(b, hash_token(a))` is false.

**Validates: Requirements 11.10**

### Property 11: Rotation leaves exactly one valid token and nothing stores the plain token

*For any* number k of ticket issuances (1 to 6) on a confirmed registration, the stored version equals k, only the token from the last issuance is accepted by the check-in lookup, and every earlier token returns `ticket_not_found`. *For any* issued token, the token string appears in no registration column, no audit row, and no captured log line.

**Validates: Requirements 11.2, 11.4, 11.5**

### Property 12: Attendance counts are consistent

*For any* set of registrations with mixed statuses and check-ins (including reversed and re-checked ones), `checked_in_count + not_checked_in_count = confirmed_count`, `pending_payment`, `cancelled`, and `rejected` registrations are in none of the three counts, and the counts from `app.event_attendance` equal the counts from `summarize_attendance` on the same rows.

**Validates: Requirements 15.2, 15.3, 15.7**

### Property 13: Pagination returns every row once, in order

*For any* number of registrations N and page limit L between 1 and 100, following `next_cursor` until it is null returns every registration exactly once, in the documented sort order, with no page larger than L.

**Validates: Requirements 15.1**

### Property 14: List responses never expose secrets

*For any* registration data including random emails, hashes, versions, and tokens, the serialized participant and attendance responses contain none of the keys `email`, `ticket_token_hash`, `ticket_version`, `ticket_token`, and none of the generated secret values.

**Validates: Requirements 15.4**

## Error Handling

New database error codes and their HTTP mapping (`events/errors.py`, same envelope as Stage 5):

| Code | HTTP | Raised when |
|---|---|---|
| `not_found` | 404 | Foreign, unknown, or invisible resource. Same body for all. |
| `forbidden` | 403 | Missing permission. |
| `organization_not_operational` | 403 | Organization not `approved`. |
| `event_locked` | 409 | Edit or ticket type create on `completed`, `cancelled`, `archived`. |
| `event_field_locked` | 409 | Locked field on a published event, or a D-12 time change. |
| `cost_designation_conflict` | 409 | Cost change while ticket types contradict it. |
| `event_incomplete` | 409 | Publish without a required location or online link. |
| `no_ticket_type` | 409 | Publish without an active ticket type. |
| `invalid_event_transition` | 409 | Transition not allowed, repeated, or lost the race. |
| `event_not_ended` | 409 | Complete before `ends_at`. |
| `ticket_price_invalid` | 409 | Price does not match the cost designation. |
| `ticket_type_locked` | 409 | Price or currency change, or capacity below active count, after a registration exists. |
| `ticket_type_name_taken` | 409 | Duplicate name in the event, case-insensitive. |
| `event_cancelled`, `event_not_open` | 409 | Registration against a cancelled or non-published event. |
| `registration_closed` | 409 | Outside the registration window. |
| `ticket_type_unavailable` | 409 | Ticket type inactive or outside its sales window. |
| `already_registered` | 409 | Active registration exists. |
| `event_full` | 409 | Capacity reached. |
| `invalid_registration_transition` | 409 | Cancel of a cancelled or rejected registration. |
| `registration_checked_in` | 409 | Cancel after a non-reversed check-in. |
| `registration_not_confirmed` | 409 | Ticket request or manual check-in on a non-confirmed registration. |
| `ticket_not_found` | 404 | Any unusable scan token. One identical body. |
| `ticket_already_used` | 409 | Non-reversed check-in exists. |
| `event_not_open_for_check_in` | 409 | Event not `published` or already ended. |
| `checkin_already_reversed` | 409 | Reversal repeated. |
| `invalid_cursor` | 422 | Cursor does not decode. |
| `rate_limited` | 429 | Existing limiter envelope with `Retry-After`. |
| `service_unavailable` | 503 | Audit write failed. The transaction rolled back. |

Rules:

- Not-found and `ticket_not_found` bodies contain the code and message only, never the identifier or a reason, so existence cannot be inferred.
- A raised exception rolls back the whole transaction, so a rejected request leaves no row and no audit row (Requirement 20.5). The audit call is inside the same function, so a failed audit write rolls back the change and maps to 503.
- Scan rejections write one structured WARN log with the code and request ID. They never log the token, the hash, or the user's name.
- Unknown database errors map to the generic 500 envelope and are not echoed.
- Frontend: each code maps to a message in `lib/api/errors.ts`. Unknown codes show a generic message with the request ID. The camera denied or missing state shows the manual form with an explanation.

## Testing Strategy

Property-based testing applies to the pure functions (`states`, `rules`, `tokens`, `cursor`, serializers) and to the SQL functions through model comparison. It does not apply to UI rendering, RLS grants, migration shape, or one-shot audit writes. Those use example, SQL, and component tests.

### Property tests

- **Backend:** Hypothesis. Config: `max_examples=100` or more for every property. Database-backed properties (3, 5, 6, 7, 8, 11, 12, 13) use small bounds and a fresh event per example on the `JORO_TEST_DATABASE_URL` database through `tests/db_guard.py`. Property 7 uses `asyncio.gather` over separate sessions. Property 8 uses `RuleBasedStateMachine`.
- **Frontend:** `fast-check` (already installed) for `parsePkrToMinor` and `time.ts` round trips and for the scanner's duplicate suppression. These are supporting tests and not tied to a numbered property.
- Each property is one test. Tag format: `# Feature: 06-events-registration-attendance, Property N: <title>`. Files go in `backend/tests/property/test_events_*_properties.py`.
- Oracles live in `app/events/rules.py` and `states.py` (D-14). Runtime code never imports the oracle for a decision, only the SQL does, so the tests compare two separate implementations.

### Example and integration tests

| Area | Tests |
|---|---|
| Migration and constraints | Apply on an empty database and on Stage 5 data. Every constraint, trigger, and CHECK in the tables above, including transition pairs, publish field rules, ticket column guard, direct `confirmed` update on a paid row, DELETE and TRUNCATE rejection, deferred capacity trigger by direct insert, composite FK cross-organization insert. FORCE RLS on all four tables. Grants of `PUBLIC`, `anon`, `authenticated`, `app_authenticated`. `scripts/check-migrations.py` passes. |
| RBAC matrix | Every new endpoint with one allowed persona and each denied persona (non-member, pending, suspended, member without the code, scan-only on reversal, Platform Administrator without membership). |
| Tenant isolation | Every endpoint with a foreign-organization ID returns a body identical to the nonexistent-ID body. Draft, members-only, and cancelled data are absent from public responses and non-member responses. |
| Registration | Duplicate, before window, after window, outside sales window, cancelled event, draft event, forged body fields (422), client-supplied time ignored, paid flow leaves no token, free flow returns a token once. |
| Tickets and scans | Invalid, malformed, rotated, reused, cancelled-registration, wrong-event, and foreign-organization tokens return one identical body. Two simultaneous scans produce one check-in. Rate limit returns 429. Scan-only staff cannot reverse. Reversal then re-check-in. |
| Audit | One row per action in Requirement 20, none for rejected or rolled-back requests, no token, hash, description, reason, or email in metadata. |
| Existing suites | All Stage 1 to 5 and 5b tests pass unchanged. The route-table test covers every new route. |
| Frontend components | Event form (advanced section, PKR to minor units), list states, public page states (signed out, non-member, full, closed, free success, paid pending), My tickets, QR view (payload equals token, no storage writes), participants, attendance including camera denied fallback, distinct scan error panels, reverse dialog. `vitest-axe` on each screen. 320 px layout checks. |
| End to end | One Playwright flow: create an event, publish it, register a member, show the QR, check the member in, show a rejected duplicate scan. |

### Quality gates

Frontend lint, type check, tests, and build. Backend lint, mypy, tests with no skips when the database is reachable. Migration validation. Secret scanning and dependency review, including the two packages from U-1.

### Documentation

Update `docs/DATABASE_SCHEMA.md` (4.10 to 4.13), `docs/API_PLAN.md`, `docs/RBAC_MATRIX.md`, `docs/TRACEABILITY.md`, and write `docs/reviews/06-events-registration-attendance-REVIEW.md` from commands that actually ran.
