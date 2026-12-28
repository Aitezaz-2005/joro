# Requirements Document

## Introduction

Stage 6 adds events, event registration, QR tickets, and attendance to Joro. An Organization's Core Team creates, edits, publishes, cancels, completes, and archives events. Organization Members register for events. Free events confirm the registration at once and issue a QR ticket. Paid events create a registration in `pending_payment` and stay there, because payment verification belongs to Stage 8. Staff with the attendance permission validate tickets on the server and record one check-in per registration. Public pages list only published public events of approved organizations.

This stage reuses the Stage 4 and Stage 5 foundations: `organizations`, `organization_memberships`, the fixed permission catalog (`events.manage`, `events.publish`, `registrations.view`, `attendance.scan`, `attendance.view`, `attendance.reverse`), `require_permission`, the `audit.append` function, RLS session handling, the error envelope, the shared UI components, and the Official Blue theme. The design of record is `docs/DATABASE_SCHEMA.md` sections 4.10 to 4.13 (decision D-02 stores the ticket credential on `event_registrations`; D-05 stores capacity on ticket types) and `docs/API_PLAN.md` sections 2.2, 2.4, and 2.6. This stage extends those documents where the scope below differs (five event states, event format, visibility, cost designation, registration window, manual attendance).

Scope notes and assumptions:

- Only Organization Members with an active membership register for events, as in `docs/API_PLAN.md` section 2.4. Visitors who are not members see the public event page and a prompt to join the Organization.
- One active registration per user per event. A cancelled registration frees the capacity, and the same user may register again afterwards. Duplicate active registrations are rejected.
- The ticket token is stored only as a hash, so the plain token cannot be read again. The ticket issue operation rotates the token and returns the new token once. The "My tickets" screen calls that operation when a ticket is opened.
- "Override" means reversing a recorded check-in with `attendance.reverse`, a reason, and an audit entry. The reversed registration can then be checked in again.
- The Platform Administrator has no event permissions in this stage beyond what Stage 4 and Stage 5 already grant.
- A new frontend dependency for QR rendering or camera decoding needs an explained purpose and approval before use (workspace tech rule). The design phase proposes the choice.
- Out of scope: finance, payments and payment proof upload, documents, announcements, discovery search, refunds, waitlists, recurring events, and offline QR synchronization.

## Glossary

- **Joro_API**: The FastAPI backend that serves `/api/v1` routes and enforces authorization.
- **Joro_Database**: The PostgreSQL database with the Supabase migrations in `supabase/migrations`, including constraints, triggers, and RLS policies.
- **Joro_Web**: The React frontend.
- **Event_Service**: The Joro_API component that creates, edits, and transitions events and ticket types.
- **Registration_Service**: The Joro_API component that creates and cancels Event Registrations and enforces capacity.
- **Ticket_Service**: The Joro_API component that issues and rotates QR ticket tokens.
- **Attendance_Service**: The Joro_API component that validates tokens, records and reverses check-ins, and builds attendance summaries.
- **Public_Event_Service**: The Joro_API component that serves unauthenticated event routes under `/api/v1/public`.
- **Event**: An organization-owned record with a stored state, a format, a visibility, and a cost designation.
- **Stored_State**: One of `draft`, `published`, `cancelled`, `completed`, `archived`. The only event state saved in the Joro_Database.
- **Derived_State**: One of `registration_upcoming`, `registration_open`, `registration_closed`, `ongoing`, `ended`. Computed from timestamps and the Stored_State at read time and never saved.
- **Event_Format**: One of `physical`, `online`, `hybrid`.
- **Event_Visibility**: One of `public` or `members_only`.
- **Cost_Designation**: One of `free` or `paid`.
- **Ticket_Type**: A registrable option of an Event with a name, a price in minor units, a quantity (capacity), and a sales window.
- **Minor_Units**: Integer amounts of the smallest currency unit. 1 PKR equals 100 minor units.
- **Event_Registration**: A user's registration for an Event, with the statuses `pending_payment`, `confirmed`, `cancelled`, and `rejected`.
- **Active_Registration**: An Event_Registration with the status `pending_payment` or `confirmed`.
- **QR_Ticket**: The credential of a confirmed Event_Registration. Its token is shown to the registrant as a QR code.
- **Ticket_Token**: A cryptographically random opaque string that carries no personal data. Only its SHA-256 hash is stored.
- **Check_In**: An `event_checkins` row that records attendance of one Event_Registration.
- **Check_In_Method**: One of `qr` or `manual`.
- **Reversal**: Setting the reversal columns of a Check_In, which requires `attendance.reverse` and a reason.
- **Attendance_Staff**: An Organization Member whose roles include `attendance.scan`.
- **Core_Team**: Organization members with operational roles, as defined in `docs/GLOSSARY.md`.
- **Foreign_Resource**: A resource whose organization differs from the organization in the request path, or whose ID does not exist.
- **Not_Found_Response**: The 404 error envelope with the code `not_found` and the message "Resource not found." that Stage 5 returns for foreign and unknown resources.
- **Test_Database**: The local PostgreSQL database named by `JORO_TEST_DATABASE_URL`, reachable only on `127.0.0.1`.

## Requirements

### Requirement 1: Event data model and stored states

**User Story:** As an Organization Administrator, I want events with a clear lifecycle, so that I can plan, run, and close events in a controlled way.

#### Acceptance Criteria

1. THE Joro_Database SHALL store an Event with the attributes organization, title, description, Event_Format, Event_Visibility, Cost_Designation, starts_at, ends_at, registration_opens_at, registration_closes_at, location, online_url, Stored_State, and created_by, using `timestamptz` values in UTC.
2. THE Joro_Database SHALL restrict the Stored_State of an Event to `draft`, `published`, `cancelled`, `completed`, and `archived`.
3. THE Joro_Database SHALL permit only these Stored_State transitions: `draft` to `published`, `draft` to `cancelled`, `published` to `cancelled`, `published` to `completed`, `completed` to `archived`, and `cancelled` to `archived`.
4. IF a statement attempts any other Stored_State transition, THEN THE Joro_Database SHALL reject the statement with a check violation.
5. THE Joro_Database SHALL reject an Event whose ends_at is not later than starts_at.
6. THE Joro_Database SHALL reject an Event whose registration_closes_at is not later than registration_opens_at or is later than ends_at.
7. WHEN the Event_Format is `physical` or `hybrid`, THE Joro_Database SHALL require a non-empty location before the Stored_State becomes `published`.
8. WHEN the Event_Format is `online` or `hybrid`, THE Joro_Database SHALL require a non-empty online_url before the Stored_State becomes `published`.
9. THE Joro_Database SHALL scope every Event by `organization_id` with a composite key `(organization_id, id)` so that child tables reference the Event within the same organization.
10. THE Joro_Database SHALL reject a DELETE statement on an Event row.

### Requirement 2: Derived event states

**User Story:** As a member, I want to see whether registration is open and whether an event is running, so that I know what I can do.

#### Acceptance Criteria

1. THE Joro_API SHALL compute the Derived_State of an Event from the current UTC time, registration_opens_at, registration_closes_at, starts_at, ends_at, and the Stored_State at the time of each response.
2. WHILE the current time is earlier than registration_opens_at, THE Joro_API SHALL report the registration state `registration_upcoming`.
3. WHILE the current time is not earlier than registration_opens_at and is earlier than registration_closes_at, THE Joro_API SHALL report the registration state `registration_open`.
4. WHILE the current time is not earlier than registration_closes_at, THE Joro_API SHALL report the registration state `registration_closed`.
5. WHILE the current time is not earlier than starts_at and is earlier than ends_at, THE Joro_API SHALL report the timing state `ongoing`.
6. WHILE the current time is not earlier than ends_at, THE Joro_API SHALL report the timing state `ended`.
7. THE Joro_Database SHALL contain no column that stores a Derived_State.
8. FOR ALL combinations of valid timestamps and any current time, THE Joro_API SHALL derive the same Derived_State values from the same inputs (determinism property).
9. THE Joro_API SHALL compute Derived_State values in one shared function that the Event routes, the Registration_Service, and the Attendance_Service all call.

### Requirement 3: Create and edit events

**User Story:** As a Core_Team member with event permission, I want to create and edit events, so that I can prepare them before publishing.

#### Acceptance Criteria

1. WHEN a caller with `events.manage` submits a valid event body to `POST /api/v1/organizations/{org}/events`, THE Event_Service SHALL create the Event with the Stored_State `draft` and return it with status 201.
2. WHEN a caller with `events.manage` submits a valid body to `PATCH /api/v1/organizations/{org}/events/{event}`, THE Event_Service SHALL update only the supplied fields and return the Event.
3. WHILE the Stored_State of an Event is `completed`, `cancelled`, or `archived`, THE Event_Service SHALL reject an edit with status 409 and the code `event_locked`.
4. WHILE the Stored_State of an Event is `published`, THE Event_Service SHALL reject a change of Event_Format, Event_Visibility, or Cost_Designation with status 409 and the code `event_field_locked`.
5. WHILE an Active_Registration exists for an Event, THE Event_Service SHALL reject a change of starts_at, ends_at, or registration_closes_at that leaves a confirmed registrant's event time outside the new values with status 409 and the code `event_field_locked`.
6. THE Event_Service SHALL accept request bodies that contain only the fields of the operation, and SHALL reject any extra field with status 422.
7. THE Event_Service SHALL derive the organization from the request path and set `created_by` from the verified token, ignoring any value for organization, creator, or Stored_State in the body.
8. IF the body fails validation (title length outside 3 to 120 characters, description longer than 5000 characters, or timestamps out of order), THEN THE Event_Service SHALL return status 422 with the standard validation error envelope.
9. WHEN an Event is created or edited, THE Event_Service SHALL write the audit actions `event.created` or `event.updated` in the same transaction, with metadata that lists the changed field names and contains no description text.
10. FOR ALL valid event bodies, creating an Event and then reading it SHALL return the submitted field values unchanged (round-trip property).

### Requirement 4: Ticket types

**User Story:** As an event manager, I want ticket types with price, quantity, and sales window, so that I control who can register and at what price.

#### Acceptance Criteria

1. WHEN a caller with `events.manage` submits a valid body to `POST /api/v1/organizations/{org}/events/{event}/ticket-types`, THE Event_Service SHALL create a Ticket_Type with a name, a price in Minor_Units, a capacity, a sales window, and `is_active` set to true.
2. THE Joro_Database SHALL store the price as an integer number of Minor_Units, SHALL reject a negative price, and SHALL set the currency from the organization currency (PKR for the demonstration organizations).
3. THE Joro_Database SHALL reject a Ticket_Type whose capacity is less than 1.
4. THE Joro_Database SHALL reject a Ticket_Type whose sales_close_at is not later than sales_open_at or is later than the ends_at of the Event.
5. WHILE the Cost_Designation of an Event is `free`, THE Event_Service SHALL accept only Ticket_Types with a price of 0.
6. WHILE the Cost_Designation of an Event is `paid`, THE Event_Service SHALL accept only Ticket_Types with a price greater than 0.
7. WHEN any Event_Registration exists for a Ticket_Type, THE Joro_Database SHALL reject a change of its price or currency and SHALL reject a capacity lower than the count of Active_Registrations for that Ticket_Type.
8. THE Joro_Database SHALL enforce a unique ticket type name per Event, compared case-insensitively.
9. THE Joro_Database SHALL reject a DELETE statement on a Ticket_Type, and the Event_Service SHALL deactivate a Ticket_Type by setting `is_active` to false.
10. WHEN a Ticket_Type is created or changed, THE Event_Service SHALL write the audit actions `ticket_type.created` or `ticket_type.updated` in the same transaction.
11. WHEN a caller with `events.manage` creates a Ticket_Type for an Event whose Stored_State is `cancelled`, `completed`, or `archived`, THE Event_Service SHALL return status 409 with the code `event_locked`.

### Requirement 5: Publish, cancel, complete, and archive

**User Story:** As a Core_Team member, I want to publish, cancel, complete, and archive events, so that the public and members see the right state.

#### Acceptance Criteria

1. WHEN a caller with `events.publish` posts to `/api/v1/organizations/{org}/events/{event}/publish` for an Event in the Stored_State `draft` that has at least one active Ticket_Type, THE Event_Service SHALL set the Stored_State to `published`, set `published_at`, and return the Event.
2. IF the Event has no active Ticket_Type, THEN THE Event_Service SHALL return status 409 with the code `no_ticket_type`.
3. IF the Stored_State of the Event is not `draft`, THEN THE Event_Service SHALL return status 409 with the code `invalid_event_transition` on a publish request.
4. WHEN a caller with `events.manage` posts a reason of 3 to 500 characters to the cancel route of an Event in the Stored_State `draft` or `published`, THE Event_Service SHALL set the Stored_State to `cancelled`, set `cancelled_at` and `cancel_reason`, and return the Event.
5. WHEN a caller with `events.manage` posts to the complete route of an Event in the Stored_State `published` whose ends_at has passed, THE Event_Service SHALL set the Stored_State to `completed`.
6. IF the ends_at of the Event has not passed, THEN THE Event_Service SHALL return status 409 with the code `event_not_ended` on a complete request.
7. WHEN a caller with `events.manage` posts to the archive route of an Event in the Stored_State `completed` or `cancelled`, THE Event_Service SHALL set the Stored_State to `archived`.
8. THE Event_Service SHALL write one audit row for each of `event.published`, `event.cancelled`, `event.completed`, and `event.archived` in the same transaction as the transition, with the previous and new Stored_State in the metadata.
9. WHEN a transition request repeats an already applied transition with the same target state, THE Event_Service SHALL return status 409 with the code `invalid_event_transition` and SHALL write no second audit row.
10. THE Event_Service SHALL perform each transition with a conditional update on the current Stored_State, so that two simultaneous transition requests produce one success and one 409 response.

### Requirement 6: Event listing and detail for members

**User Story:** As an Organization Member, I want to list and open events of my organization, so that I can find events to join.

#### Acceptance Criteria

1. WHEN an active member of an operational organization requests `GET /api/v1/organizations/{org}/events`, THE Event_Service SHALL return the events visible to that member, with a limit (default 25, maximum 100) and a cursor.
2. WHILE the caller lacks `events.manage`, THE Event_Service SHALL exclude events in the Stored_State `draft` from list and detail responses and SHALL return the Not_Found_Response for a draft event ID.
3. WHILE the caller holds `events.manage`, THE Event_Service SHALL include draft events in list and detail responses.
4. THE Event_Service SHALL include in each event response the Stored_State, the Derived_State values, the ticket types with an availability flag, and whether the caller holds an Active_Registration.
5. WHILE the caller lacks `registrations.view` and `events.manage`, THE Event_Service SHALL omit registration counts from event responses.
6. WHILE the caller is not an Active_Registration holder and lacks `events.manage`, THE Event_Service SHALL omit the online_url from event responses.
7. WHERE a status filter is supplied, THE Event_Service SHALL return only events with that Stored_State and SHALL return status 422 for a value outside the five Stored_States.

### Requirement 7: Registration for free events

**User Story:** As an Organization Member, I want to register for a free event and receive a ticket immediately, so that I can attend without waiting.

#### Acceptance Criteria

1. WHEN an active member posts a body that contains only `ticket_type_id` to `/api/v1/organizations/{org}/events/{event}/registrations` for a published free Event within its registration window and ticket sales window, THE Registration_Service SHALL create an Event_Registration with the status `confirmed`.
2. WHEN the Registration_Service confirms a free registration, THE Ticket_Service SHALL issue a QR_Ticket in the same transaction and return the Ticket_Token once in the response with status 201.
3. THE Registration_Service SHALL set the price snapshot and currency from the Ticket_Type in the database and SHALL ignore any price, status, capacity, user, or organization value in the request.
4. THE Registration_Service SHALL set the registrant from the verified token.
5. WHEN a registration is created, THE Registration_Service SHALL write the audit action `registration.created` in the same transaction, with the Ticket_Type identifier and status in the metadata and no Ticket_Token.
6. IF the caller has no active membership in the path organization, THEN THE Registration_Service SHALL return the Not_Found_Response.
7. IF the Ticket_Type does not belong to the Event in the path, THEN THE Registration_Service SHALL return the Not_Found_Response.

### Requirement 8: Registration for paid events

**User Story:** As an Organization Member, I want to reserve a place at a paid event, so that I can pay when payment is available.

#### Acceptance Criteria

1. WHEN an active member registers for a published paid Event within its windows, THE Registration_Service SHALL create an Event_Registration with the status `pending_payment`, the price snapshot from the Ticket_Type, and no ticket.
2. WHILE an Event_Registration has the status `pending_payment`, THE Ticket_Service SHALL reject a ticket issue request with status 409 and the code `registration_not_confirmed`.
3. THE Joro_Database SHALL reject any change of an Event_Registration to `confirmed` when the price snapshot is greater than 0, until Stage 8 adds a verified payment path.
4. THE Registration_Service SHALL expose no route, field, or setting in this stage that sets a paid registration to `confirmed`.
5. THE Joro_Web SHALL label a `pending_payment` registration "Pending payment" and SHALL NOT display a QR code or a success message that implies payment for it.
6. WHILE an Event_Registration has the status `pending_payment`, THE Registration_Service SHALL count the registration against the Ticket_Type capacity.
7. IF a caller attempts to set `status`, `payment_status`, or `confirmed` in a registration body, THEN THE Registration_Service SHALL return status 422.

### Requirement 9: Capacity, windows, and duplicate control

**User Story:** As an event manager, I want capacity and windows enforced reliably, so that events are never oversold.

#### Acceptance Criteria

1. THE Registration_Service SHALL lock the Ticket_Type row inside the registration transaction, count the Active_Registrations, and insert only when the count is below the capacity.
2. IF the count of Active_Registrations equals the capacity, THEN THE Registration_Service SHALL return status 409 with the code `event_full`.
3. WHEN N simultaneous registration requests from N different users target a Ticket_Type with capacity C, THE Registration_Service SHALL create exactly the smaller of N and C Active_Registrations and return `event_full` for the remaining requests (no overselling property).
4. THE Joro_Database SHALL re-check the capacity with a deferred constraint trigger, so that a bypass of the Registration_Service cannot exceed the capacity.
5. THE Joro_Database SHALL enforce a unique key on `(event_id, user_id)` over Active_Registrations.
6. IF a user with an Active_Registration for the Event submits another registration, THEN THE Registration_Service SHALL return status 409 with the code `already_registered` and SHALL create no row.
7. WHEN two simultaneous registration requests come from the same user for the same Event, THE Registration_Service SHALL create one Event_Registration and return `already_registered` for the other request.
8. IF the current time is earlier than registration_opens_at or not earlier than registration_closes_at, THEN THE Registration_Service SHALL return status 409 with the code `registration_closed` and SHALL create no row.
9. IF the current time is outside the sales window of the Ticket_Type or the Ticket_Type is inactive, THEN THE Registration_Service SHALL return status 409 with the code `ticket_type_unavailable`.
10. IF the Stored_State of the Event is `cancelled`, THEN THE Registration_Service SHALL return status 409 with the code `event_cancelled` and SHALL create no row.
11. IF the Stored_State of the Event is not `published` and not `cancelled`, THEN THE Registration_Service SHALL return status 409 with the code `event_not_open`.
12. WHILE an Event has the Event_Visibility `members_only` or `public`, THE Registration_Service SHALL accept registrations only from active members of the organization.
13. THE Registration_Service SHALL evaluate the windows against the database clock inside the registration transaction, not against a client-supplied time.

### Requirement 10: Registration cancellation

**User Story:** As a registrant, I want to cancel my registration, so that my place becomes available to others.

#### Acceptance Criteria

1. WHEN the registrant posts to `/api/v1/organizations/{org}/registrations/{id}/cancel` for an Active_Registration, THE Registration_Service SHALL set the status to `cancelled`, set `cancelled_at` and `cancelled_by`, and clear the ticket hash.
2. WHEN a caller with `events.manage` cancels an Active_Registration of another user, THE Registration_Service SHALL apply the same change and record the caller as `cancelled_by`.
3. WHEN a registration is cancelled, THE Registration_Service SHALL release one unit of capacity, so that a later registration for the same Ticket_Type can succeed.
4. IF the status of the Event_Registration is `cancelled` or `rejected`, THEN THE Registration_Service SHALL return status 409 with the code `invalid_registration_transition`.
5. IF a caller is neither the registrant nor holds `events.manage`, THEN THE Registration_Service SHALL return the Not_Found_Response.
6. WHEN a registration is cancelled, THE Registration_Service SHALL write the audit action `registration.cancelled` in the same transaction, with the previous status in the metadata.
7. WHEN the registration has a recorded Check_In that is not reversed, THE Registration_Service SHALL return status 409 with the code `registration_checked_in`.
8. THE Joro_Database SHALL reject a DELETE statement on an Event_Registration.
9. FOR ALL sequences of registrations and cancellations on a Ticket_Type, the count of Active_Registrations SHALL stay between 0 and the capacity (invariant property).

### Requirement 11: QR ticket token

**User Story:** As a registrant, I want a QR ticket that contains no personal data, so that sharing a screenshot does not expose my identity.

#### Acceptance Criteria

1. WHEN the Ticket_Service issues a ticket, THE Ticket_Service SHALL generate the Ticket_Token with at least 32 random bytes from the Python `secrets` module, encoded in URL-safe text.
2. THE Ticket_Service SHALL store only the SHA-256 hash of the Ticket_Token in `ticket_token_hash` and SHALL store no plain token in the database, in logs, in audit metadata, or in error messages.
3. THE Joro_Database SHALL enforce a unique `ticket_token_hash` where the hash is not null.
4. WHEN the registrant posts to `/api/v1/organizations/{org}/registrations/{id}/ticket` for a `confirmed` Event_Registration of a published Event, THE Ticket_Service SHALL replace the stored hash with a new hash, increment `ticket_version`, and return the new Ticket_Token once.
5. WHEN the Ticket_Service rotates a ticket, THE Ticket_Service SHALL make the previous Ticket_Token invalid immediately.
6. IF a caller other than the registrant requests a ticket, THEN THE Ticket_Service SHALL return the Not_Found_Response.
7. WHEN a ticket is issued or rotated, THE Ticket_Service SHALL write the audit action `ticket.issued` with the ticket version in the metadata and without the token or hash.
8. THE Joro_Database SHALL reject any change of the ticket columns outside the ticket issue function.
9. THE Joro_Web SHALL generate the QR code image on the client from the Ticket_Token, SHALL encode only the Ticket_Token in the QR payload, and SHALL keep the token in memory for the open ticket view only.
10. FOR ALL generated Ticket_Tokens, hashing the token and comparing it with the stored hash SHALL succeed for the issued token and fail for any other token (hash round-trip property).

### Requirement 12: Check-in by QR scan

**User Story:** As Attendance_Staff, I want to validate a scanned ticket on the server, so that only valid tickets admit attendees.

#### Acceptance Criteria

1. WHEN a caller with `attendance.scan` posts `{token}` to `/api/v1/organizations/{org}/events/{event}/check-ins` for a published Event that has not ended, THE Attendance_Service SHALL hash the token, find the confirmed Event_Registration for that Event with that hash, and create a Check_In with the method `qr`.
2. THE Attendance_Service SHALL return in the check-in response only the registrant display name, the Ticket_Type name, and the check-in time.
3. THE Joro_Database SHALL enforce at most one Check_In per Event_Registration that is not reversed, using a partial unique index on `registration_id` where `reversed_at` is null.
4. IF the Check_In for the registration already exists and is not reversed, THEN THE Attendance_Service SHALL return status 409 with the code `ticket_already_used` and SHALL create no row.
5. IF the token is unknown, malformed, rotated, belongs to a cancelled registration, belongs to another Event, or belongs to another organization, THEN THE Attendance_Service SHALL return status 404 with the code `ticket_not_found` and one identical response body for all of these cases.
6. IF the Stored_State of the Event is not `published` or the Event has ended, THEN THE Attendance_Service SHALL return status 409 with the code `event_not_open_for_check_in`.
7. WHEN two simultaneous scans submit the same valid token, THE Attendance_Service SHALL create one Check_In and return `ticket_already_used` for the other scan.
8. WHEN a Check_In is created, THE Attendance_Service SHALL write the audit action `checkin.recorded` in the same transaction, with the method and registration identifier in the metadata and no token.
9. WHEN a scan is rejected, THE Attendance_Service SHALL write one structured log entry at WARN level with the rejection code and no token, and SHALL write no audit row.
10. THE Attendance_Service SHALL rate-limit the check-in route per caller and return status 429 when the limit is exceeded.
11. THE Joro_API SHALL treat possession of a Ticket_Token as proof of registration only, and no route SHALL accept a Ticket_Token in place of an access token.
12. IF the caller lacks `attendance.scan`, THEN THE Attendance_Service SHALL return status 403 before it reads the token.

### Requirement 13: Manual attendance marking

**User Story:** As Attendance_Staff, I want to mark attendance by hand, so that guests with a dead phone or an unreadable code can still enter.

#### Acceptance Criteria

1. WHEN a caller with `attendance.scan` posts a registration identifier to `/api/v1/organizations/{org}/events/{event}/check-ins/manual` for a confirmed Event_Registration of that Event, THE Attendance_Service SHALL create a Check_In with the method `manual` under the same conditions and unique constraint as a QR check-in.
2. IF the registration is not confirmed, THEN THE Attendance_Service SHALL return status 409 with the code `registration_not_confirmed`.
3. IF the registration belongs to another Event or another organization or does not exist, THEN THE Attendance_Service SHALL return the Not_Found_Response.
4. IF the registration already has a Check_In that is not reversed, THEN THE Attendance_Service SHALL return status 409 with the code `ticket_already_used`.
5. WHEN a manual Check_In is created, THE Attendance_Service SHALL write the audit action `checkin.recorded` with the method `manual`.
6. THE Attendance_Service SHALL accept a manual entry code as an alternative to a camera scan, where the code is the Ticket_Token typed or pasted by the staff member, and SHALL process it as in Requirement 12.

### Requirement 14: Check-in reversal (override)

**User Story:** As an Organization Administrator, I want to reverse a mistaken check-in, so that attendance records stay correct.

#### Acceptance Criteria

1. WHEN a caller with `attendance.reverse` posts a reason of 3 to 500 characters to `/api/v1/organizations/{org}/check-ins/{id}/reversal`, THE Attendance_Service SHALL set `reversed_at`, `reversed_by`, and `reversal_reason` on the Check_In.
2. IF the Check_In is already reversed, THEN THE Attendance_Service SHALL return status 409 with the code `checkin_already_reversed`.
3. IF the caller holds `attendance.scan` but not `attendance.reverse`, THEN THE Attendance_Service SHALL return status 403.
4. WHEN a Check_In is reversed, THE Attendance_Service SHALL write the audit action `checkin.reversed` with a reason length and no reason text.
5. WHEN a Check_In is reversed, THE Attendance_Service SHALL permit a new Check_In for the same registration, and THE Joro_Database SHALL keep the reversed row.
6. THE Joro_Database SHALL permit an UPDATE on a Check_In only to set the three reversal columns once, and SHALL reject a DELETE or TRUNCATE on `event_checkins`.
7. THE Joro_Database SHALL reject a Check_In whose Event differs from the Event of its registration.

### Requirement 15: Participant list and attendance summary

**User Story:** As an event manager, I want to see who registered and who attended, so that I can run the event.

#### Acceptance Criteria

1. WHEN a caller with `registrations.view` requests the registrations of an Event, THE Registration_Service SHALL return registrations with the registrant display name, Ticket_Type name, status, and registration time, using limit and cursor pagination.
2. WHEN a caller with `attendance.view` requests `/api/v1/organizations/{org}/events/{event}/attendance`, THE Attendance_Service SHALL return the participants with their check-in state and the counts of confirmed registrations, checked-in registrations, and not yet checked-in registrations.
3. THE Attendance_Service SHALL exclude `pending_payment`, `cancelled`, and `rejected` registrations from the checked-in and not-checked-in counts.
4. THE Registration_Service SHALL omit email addresses, ticket hashes, ticket versions, and Ticket_Tokens from list responses.
5. IF the caller lacks the required permission, THEN THE Joro_API SHALL return status 403 for the list or attendance route.
6. IF the Event belongs to another organization or does not exist, THEN THE Joro_API SHALL return the Not_Found_Response before it checks the permission.
7. FOR ALL attendance responses, checked-in count plus not-checked-in count SHALL equal the confirmed count (invariant property).

### Requirement 16: My registrations and tickets

**User Story:** As a registrant, I want to see my registrations and open my tickets, so that I can enter events.

#### Acceptance Criteria

1. WHEN an authenticated user requests `GET /api/v1/me/registrations`, THE Registration_Service SHALL return only the registrations of that user across organizations, with the event title, start time, organization name, status, and Derived_State.
2. THE Registration_Service SHALL return no registration of another user from `GET /api/v1/me/registrations`.
3. THE Registration_Service SHALL exclude registrations of organizations that are not approved from the response.
4. WHERE a registration has the status `confirmed`, THE Joro_Web SHALL show an action that requests a ticket and then displays the QR code.

### Requirement 17: Public event routes

**User Story:** As a visitor, I want to see public events of active organizations, so that I can decide to join.

#### Acceptance Criteria

1. WHEN an unauthenticated caller requests `GET /api/v1/public/organizations/{slug}/events`, THE Public_Event_Service SHALL return only events with the Stored_State `published` and the Event_Visibility `public` of an organization with the status `approved`.
2. WHEN an unauthenticated caller requests `GET /api/v1/public/organizations/{slug}/events/{event_id}` for an event outside that set, THE Public_Event_Service SHALL return the Not_Found_Response with a body identical to the body for a nonexistent event.
3. THE Public_Event_Service SHALL return a fixed field set: title, description, Event_Format, location (physical and hybrid only), starts_at, ends_at, Cost_Designation, Derived_State values, and Ticket_Types with name, price, currency, and an availability flag.
4. THE Public_Event_Service SHALL omit online_url, draft data, cancel reasons, registration counts, registrant data, and internal identifiers other than the event ID.
5. IF the organization is `pending`, `rejected`, or `suspended`, THEN THE Public_Event_Service SHALL return the Not_Found_Response for the events list and detail.
6. THE Public_Event_Service SHALL read through a database view or function that applies the filters of acceptance criterion 1, and the Joro_Database SHALL grant `app_authenticated` no direct SELECT on the event tables for a request without claims.
7. WHERE a Ticket_Type is sold out, THE Public_Event_Service SHALL set the availability flag to false without disclosing the number of registrations.

### Requirement 18: Tenant isolation and error shape

**User Story:** As an organization owner, I want my events and registrations invisible to other organizations, so that tenants stay isolated.

#### Acceptance Criteria

1. THE Joro_API SHALL derive the organization of every new route from the path, verify it against the database, and ignore any `organization_id` in the body, query, or headers.
2. IF an event, ticket type, registration, or check-in ID belongs to another organization or does not exist, THEN THE Joro_API SHALL return the Not_Found_Response with a body identical to the body for a nonexistent ID.
3. IF the caller has no active membership in the path organization, THEN THE Joro_API SHALL return the Not_Found_Response for every new organization route.
4. IF the organization is not `approved`, THEN THE Joro_API SHALL return status 403 with the code `organization_not_operational` for every new organization route, as Stage 5 does for existing routes.
5. THE Joro_Database SHALL use composite foreign keys `(organization_id, id)` for `event_ticket_types`, `event_registrations`, and `event_checkins`, so that a child row cannot reference a parent of another organization.
6. THE Joro_Database SHALL enable and force RLS on `events`, `event_ticket_types`, `event_registrations`, and `event_checkins`, and SHALL define no policy that permits a row outside the caller's organization.
7. THE Joro_Database SHALL revoke all privileges on the four new tables from `PUBLIC`, `anon`, and `authenticated`, and SHALL revoke DELETE and TRUNCATE from `app_authenticated`.
8. THE Joro_API SHALL declare exactly one access dependency on each new route, and the route-table unit test of Stage 5 SHALL cover every new route.
9. THE Joro_API SHALL use request models with `extra="forbid"` for every new request body.

### Requirement 19: Permission enforcement

**User Story:** As an Organization Owner, I want each action tied to one permission, so that I can give staff exactly what they need.

#### Acceptance Criteria

1. THE Joro_API SHALL check the permission on the server for every new route by reading the caller's permission codes from the database on each request.
2. THE Joro_API SHALL apply these permissions: `events.manage` for create, edit, ticket type creation and change, cancel, complete, and archive; `events.publish` for publish; `registrations.view` for the participant list; `attendance.scan` for check-in and manual marking; `attendance.view` for the attendance summary; `attendance.reverse` for reversal.
3. THE Joro_Database SHALL mark `events.manage`, `events.publish`, `registrations.view`, `attendance.scan`, `attendance.view`, and `attendance.reverse` as enforced in the `permissions` table, and THE Joro_API catalog SHALL list the same codes as enforced.
4. THE Joro_API SHALL change no permission code, role template, or catalog size in this stage.
5. IF a caller lacks the required permission, THEN THE Joro_API SHALL return status 403 with the code `forbidden` and SHALL change no data.
6. WHILE a membership is `suspended`, `removed`, `left`, `rejected`, or `pending`, THE Joro_API SHALL deny every new organization route as it denies existing routes.
7. THE Joro_API SHALL give a Platform Administrator no access to the new organization routes unless the Platform Administrator also holds an active membership with the permission.

### Requirement 20: Audit trail

**User Story:** As an Organization Owner, I want sensitive event actions recorded, so that I can review who did what.

#### Acceptance Criteria

1. THE Joro_API SHALL write an audit row through `audit.append` in the same transaction as each change for these actions: `event.created`, `event.updated`, `event.published`, `event.cancelled`, `event.completed`, `event.archived`, `ticket_type.created`, `ticket_type.updated`, `registration.created`, `registration.cancelled`, `ticket.issued`, `checkin.recorded`, and `checkin.reversed`.
2. IF the audit write fails, THEN THE Joro_API SHALL roll back the change and return status 503 with the code `service_unavailable`.
3. THE Joro_API SHALL exclude Ticket_Tokens, ticket hashes, descriptions, reasons, and email addresses from audit metadata.
4. THE Joro_Database SHALL keep audit rows append-only, as Stage 4 established, and this stage SHALL add no update or delete path for audit rows.
5. WHEN a rolled-back request attempted a change, THE Joro_Database SHALL contain no audit row for that request.

### Requirement 21: Event screens

**User Story:** As a Core_Team member, I want clear screens to manage events, so that I can create and publish an event without help.

#### Acceptance Criteria

1. THE Joro_Web SHALL provide an event list screen for an organization with a status filter and the Derived_State shown on each row.
2. THE Joro_Web SHALL provide an event form that shows the essential fields first (title, format, starts_at, ends_at, location or online link, cost designation, ticket types) and places advanced options (registration window, visibility, per-ticket sales window, description) in a collapsed section.
3. WHEN a user enters money amounts in the event form, THE Joro_Web SHALL accept PKR amounts with up to two decimals and SHALL send integer Minor_Units to the Joro_API.
4. THE Joro_Web SHALL provide the actions Publish, Cancel (with a reason), Complete, and Archive on the event detail screen, each with a confirmation step for Cancel.
5. THE Joro_Web SHALL show every timestamp in the viewer's local time zone and SHALL send UTC values.
6. THE Joro_Web SHALL follow the layouts of `design/` for events and use the shared components (page header, states, status badge, form, button, alert dialog).
7. THE Joro_Web SHALL show a loading state, an empty state, an error state with a retry action, and a permission-denied state on each new screen.
8. THE Joro_Web SHALL hide navigation items and action buttons for permissions the user lacks, and the Joro_API SHALL still enforce every permission.

### Requirement 22: Public page, registration, and tickets screens

**User Story:** As a member or visitor, I want to see an event, register, and show my ticket on my phone, so that entry is quick.

#### Acceptance Criteria

1. THE Joro_Web SHALL provide a public event page that shows the public field set of Requirement 17 and a registration button.
2. WHILE the viewer is not signed in, THE Joro_Web SHALL show a sign-in prompt in place of the registration button.
3. WHILE the viewer is signed in without an active membership in the organization, THE Joro_Web SHALL show a join-organization prompt in place of the registration button.
4. WHILE the Derived_State is not `registration_open`, THE Joro_Web SHALL disable the registration button and show the reason (not yet open, closed, full, cancelled).
5. WHEN a free registration succeeds, THE Joro_Web SHALL show the QR ticket.
6. WHEN a paid registration succeeds, THE Joro_Web SHALL show "Pending payment" and a note that payment verification is not available yet, and SHALL NOT show a QR code.
7. THE Joro_Web SHALL provide a "My tickets" screen that lists the viewer's registrations and a mobile QR ticket view with event title, time, and the QR code, following `design/` mobile_qr_ticket.
8. THE Joro_Web SHALL render each new screen without horizontal scrolling at a viewport width of 320 px.
9. THE Joro_Web SHALL meet the existing accessibility checks (labelled controls, keyboard operation, visible focus, `vitest-axe` with no violations) on each new screen.
10. IF the Joro_API returns `event_full`, `already_registered`, `registration_closed`, or `event_cancelled`, THEN THE Joro_Web SHALL show a specific message for that code.

### Requirement 23: Participant list and attendance screens

**User Story:** As Attendance_Staff, I want a scanner screen with a manual fallback, so that I can admit people at the door.

#### Acceptance Criteria

1. THE Joro_Web SHALL provide a participant list screen for users with `registrations.view`.
2. THE Joro_Web SHALL provide an attendance screen for users with `attendance.view` or `attendance.scan` that shows the counts and the participant list with check-in state.
3. WHERE the user holds `attendance.scan`, THE Joro_Web SHALL show a camera scanner and a manual code entry form on the attendance screen.
4. IF camera access is denied or unavailable, THEN THE Joro_Web SHALL show the manual code entry form and a message that explains the fallback.
5. WHEN the Joro_API accepts a scan, THE Joro_Web SHALL show a success result with the attendee display name and update the counts.
6. WHEN the Joro_API returns `ticket_already_used`, `ticket_not_found`, or `event_not_open_for_check_in`, THE Joro_Web SHALL show a distinct error result for each code.
7. WHERE the user holds `attendance.scan`, THE Joro_Web SHALL provide a manual mark action for a confirmed participant.
8. WHERE the user holds `attendance.reverse`, THE Joro_Web SHALL provide a reverse action that asks for a reason in a confirmation dialog.
9. THE Joro_Web SHALL work at 320 px width and keep scan results visible without horizontal scrolling.

### Requirement 24: Database migration

**User Story:** As a maintainer, I want one reviewed migration for this stage, so that the schema is reproducible.

#### Acceptance Criteria

1. THE Joro_Database SHALL receive this stage's schema through one new file `supabase/migrations/20250101000400_events_registration_attendance.sql` that applies after the three existing migrations.
2. THE migration SHALL leave the three existing migration files unchanged.
3. THE migration SHALL create `events`, `event_ticket_types`, `event_registrations`, and `event_checkins`, their constraints, triggers, indexes, RLS policies, grants, and the database functions for registration, cancellation, ticket issue, check-in, and reversal.
4. THE migration SHALL include a rollback note, as the Stage 5 migration does.
5. THE migration SHALL apply on an empty Test_Database and on a database that holds the Stage 5 data, using `backend/scripts/setup_test_db.py`.
6. THE migration SHALL pass `scripts/check-migrations.py`.
7. THE migration SHALL set `is_enforced` to true for the six event permission codes without inserting or deleting any permission row.

### Requirement 25: Test coverage

**User Story:** As a reviewer, I want all stage behavior covered by tests that run, so that the verdict is based on evidence.

#### Acceptance Criteria

1. THE test suite SHALL include migration, constraint, and FORCE RLS tests for all four new tables against the Test_Database.
2. THE test suite SHALL include an RBAC matrix test that exercises every new endpoint with one allowed persona and each denied persona.
3. THE test suite SHALL include a cross-organization test for every new endpoint that asserts a Not_Found_Response body identical to the body for a nonexistent ID.
4. THE test suite SHALL include a concurrency test in which simultaneous registrations compete for the last places of a Ticket_Type, and SHALL assert that no overselling occurs.
5. THE test suite SHALL include tests for duplicate registration, duplicate check-in, registration before the window opens, after the window closes, outside the ticket sales window, and for a cancelled Event.
6. THE test suite SHALL include tests that show draft, members-only, and cancelled event data absent from public responses and from responses to non-members.
7. THE test suite SHALL include tests for an invalid, malformed, rotated, reused, and foreign-organization Ticket_Token.
8. THE test suite SHALL include a test that shows a paid registration cannot become `confirmed` through any route or direct database update in this stage.
9. THE test suite SHALL include tests that show audit rows for every action of Requirement 20 and no audit row for a rejected or rolled-back request.
10. THE test suite SHALL include Joro_Web component tests for the event form, event list states, public event page states, My tickets, the QR ticket view, the participant list, and the attendance screen including the manual entry fallback.
11. THE test suite SHALL include one Playwright flow that creates an event, publishes it, registers a member, shows the QR ticket, checks the member in, and shows a rejected duplicate scan.
12. THE test suite SHALL include property-based tests for the properties named in Requirements 2, 3, 9, 10, 11, and 15.
13. WHEN the backend suite runs with `JORO_TEST_DATABASE_URL` pointing to `127.0.0.1`, THE test suite SHALL skip no test.
14. IF `JORO_TEST_DATABASE_URL` is unset or points to a host other than the local host, THEN THE test guard SHALL stop the run with an error, as `backend/tests/db_guard.py` does.
15. THE test suite SHALL leave every test of Stages 1 to 5 and 5b passing without weakening an assertion.

### Requirement 26: Documentation and review

**User Story:** As a reviewer, I want the documents to match the code, so that the stage can be audited.

#### Acceptance Criteria

1. THE stage SHALL update `docs/DATABASE_SCHEMA.md` with the final columns, constraints, states, and RLS intent of the four tables, including the five Stored_States, Event_Format, Event_Visibility, Cost_Designation, the registration window, and the Check_In_Method.
2. THE stage SHALL update `docs/API_PLAN.md` with every new route, its permission, errors, and audit action.
3. THE stage SHALL update `docs/RBAC_MATRIX.md` to mark the six event permission codes as enforced and to list the routes each code protects.
4. THE stage SHALL update `docs/TRACEABILITY.md` to map each requirement of this document to its tests.
5. THE stage SHALL write `docs/reviews/06-events-registration-attendance-REVIEW.md` with the real command results, counts of passed, failed, and skipped tests, and a verdict of PASS or BLOCKED.
6. IF any Critical or High finding remains open, or any test is skipped, or any required test is missing, THEN THE review document SHALL state the verdict BLOCKED.
7. THE review document SHALL state only results from commands that ran, and SHALL mark every command that did not run as "Not run".
