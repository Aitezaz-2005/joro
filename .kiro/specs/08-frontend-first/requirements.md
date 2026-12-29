# Requirements Document

## Introduction

Frontend-first delivery of every version 1 screen of Joro, matching the Official Blue Stitch designs and deployable on Vercel before every screen is connected to the backend. Screens whose backend works use the real API. Other screens use a demo data layer that is switched on only by an environment flag and always shows a "Demo data" badge. Paused features are hidden by a small feature-flag file. Design sources and gaps are recorded in `docs/DESIGN_MAP.md` and `docs/DESIGN_GAPS.md`.

## Glossary

- **Frontend**: The React and Vite single-page application in `frontend/`.
- **Screen**: One routed page of the Frontend listed in `docs/DESIGN_MAP.md`.
- **Demo_Layer**: Code under `frontend/src/demo/` that returns fixed sample data for Screens without a working backend.
- **Demo_Flag**: The environment variable `VITE_USE_DEMO_DATA`.
- **Demo_Badge**: A visible label reading "Demo data".
- **Feature_Flags**: A single TypeScript file that lists which paused features are visible.
- **Paused_Feature**: Custom roles editor, member applications and memberships, finance, documents, announcements, paid payments, or advanced dashboards.
- **Device_Tickets**: Tickets saved in the browser's local storage on this device.
- **Design_Check**: Comparison of Playwright screenshots at 1440 px and 390 px with each design `screen.png`.
- **Route_Loader**: Lazy loading of a route module through dynamic import.
- **Frontend_Status**: The document `docs/FRONTEND_STATUS.md`.
- **Review**: The document `docs/reviews/08-frontend-first-REVIEW.md`.

## Requirements

### Requirement 1: Design mapping

**User Story:** As a developer, I want each screen mapped to a design file, so that I know what to match and where designs are missing.

#### Acceptance Criteria

1. THE Frontend SHALL have a `docs/DESIGN_MAP.md` that lists every Screen with its design folder and a status of exact, adapted, or gap.
2. THE Frontend SHALL have a `docs/DESIGN_GAPS.md` that lists every Screen with status gap and the designed Screen it is adapted from.
3. WHEN a Screen has status gap, THE Frontend SHALL build it from the closest designed Screen using existing tokens and shared components.

### Requirement 2: Public screens

**User Story:** As a visitor, I want to browse societies and events and register, so that I can attend an event.

#### Acceptance Criteria

1. THE Frontend SHALL provide Screens for landing, explore events, event page, society public page, and event registration.
2. WHEN a visitor enters search text, THE Frontend SHALL list only events whose title or society name contains the text, ignoring case.
3. WHEN a visitor selects a city or a category, THE Frontend SHALL list only events matching every selected filter.
4. WHEN no event matches the search and filters, THE Frontend SHALL show an empty state with a control that clears the filters.
5. WHEN a visitor submits the registration form with a valid name and email, THE Frontend SHALL show the ticket page for the new registration.
6. IF the registration form has an empty name or an invalid email, THEN THE Frontend SHALL show a field error and not submit.
7. IF an event is full or closed, THEN THE Frontend SHALL show that state on the event page and disable registration.

### Requirement 3: Attendee screens

**User Story:** As an attendee, I want my ticket on my phone without a password, so that I can enter the event.

#### Acceptance Criteria

1. THE Frontend SHALL provide Screens for the ticket page, my tickets, and a simple profile.
2. THE Frontend SHALL render the ticket QR code from an opaque token that contains no personal data.
3. WHEN a registration succeeds, THE Frontend SHALL save the ticket link in Device_Tickets.
4. THE Frontend SHALL list only Device_Tickets on the my tickets Screen.
5. WHEN a visitor removes a ticket from my tickets, THE Frontend SHALL remove it from Device_Tickets only.
6. IF a ticket link is not found, THEN THE Frontend SHALL show a not-found state on the ticket page.

### Requirement 4: Organizer screens

**User Story:** As an organizer, I want to register my society, create events, check people in, and manage my team, so that I can run events.

#### Acceptance Criteria

1. THE Frontend SHALL provide Screens for guided society signup, dashboard, events list, event create and edit, registrations list, QR check-in, and team.
2. THE Frontend SHALL split society signup into steps with a visible progress indicator.
3. THE Frontend SHALL show on the dashboard no more than four numbers.
4. WHEN an organizer submits the event form with valid values, THE Frontend SHALL save the event and return to the events list.
5. IF the event end time is before the start time, THEN THE Frontend SHALL show a field error and not submit.
6. WHEN the check-in Screen scans a valid ticket token, THE Frontend SHALL show the attendee name and a success state.
7. IF a scanned ticket was already used, THEN THE Frontend SHALL show an already-checked-in state.
8. THE Frontend SHALL offer only the roles Owner, Manager, and Check-in Staff on the team Screen.
9. WHEN an organizer invites a person by email with a role, THE Frontend SHALL add a pending invitation to the team list.

### Requirement 5: Platform administrator screen

**User Story:** As a platform administrator, I want to see societies waiting for approval, so that I can approve or decline them.

#### Acceptance Criteria

1. THE Frontend SHALL provide a Screen listing societies waiting for approval.
2. WHEN an administrator approves or declines a society, THE Frontend SHALL remove it from the waiting list.
3. IF the signed-in user is not a Platform Administrator, THEN THE Frontend SHALL show the permission-denied state on that Screen.

### Requirement 6: Real data and demo data

**User Story:** As a developer, I want real and demo data kept apart, so that demo code never ships in real use.

#### Acceptance Criteria

1. WHERE a Screen's backend works, THE Frontend SHALL use the real API on that Screen.
2. WHERE a Screen has no working backend and the Demo_Flag is true, THE Frontend SHALL read from the Demo_Layer.
3. WHILE a Screen reads from the Demo_Layer, THE Frontend SHALL show the Demo_Badge on that Screen.
4. WHILE the Demo_Flag is false or unset, THE Frontend SHALL NOT include the Demo_Layer in the production bundle.
5. WHILE the Demo_Flag is false or unset, THE Frontend SHALL show the empty or error state on a Screen without a working backend.
6. THE Frontend SHALL document in Frontend_Status which Screens use real data and which use demo data.

### Requirement 7: Paused features

**User Story:** As a product owner, I want paused features hidden, so that version 1 stays simple.

#### Acceptance Criteria

1. THE Frontend SHALL hide every Paused_Feature through Feature_Flags.
2. WHILE a Paused_Feature flag is false, THE Frontend SHALL NOT show its navigation links and SHALL show the not-found Screen for its routes.
3. THE Frontend SHALL keep backend code, migrations, and existing tests for Paused_Features unchanged.

### Requirement 8: Screen states and responsiveness

**User Story:** As a user on a small phone, I want every screen to work and explain itself, so that I am never stuck.

#### Acceptance Criteria

1. THE Frontend SHALL show a loading, an empty, an error, and a permission-denied state on every Screen that loads data.
2. THE Frontend SHALL render every Screen at a viewport width of 320 px without horizontal scrolling.
3. THE Frontend SHALL design the event page, registration, ticket, and check-in Screens for mobile first.
4. THE Frontend SHALL have no accessibility violations reported by the automated axe check on each new Screen.

### Requirement 9: Performance and deployment

**User Story:** As a developer, I want a small, deployable build, so that the app is fast on Vercel.

#### Acceptance Criteria

1. THE Frontend SHALL load every route through the Route_Loader.
2. THE Frontend SHALL load the QR scanner library only when the check-in Screen opens.
3. THE Frontend SHALL include a `vercel.json` that rewrites all non-file paths to `index.html`.
4. THE Frontend SHALL keep `.env.example` updated with every variable the Frontend reads, including the Demo_Flag.
5. WHEN `npm run build` runs, THE Frontend SHALL complete without errors.

### Requirement 10: Design check and verification

**User Story:** As a reviewer, I want evidence the screens match the designs, so that I can trust the result.

#### Acceptance Criteria

1. WHEN the Design_Check runs, THE Frontend SHALL produce a screenshot of every Screen at 1440 px and 390 px.
2. THE Review SHALL list for each Screen the design file and a result of exact, close, or deviation.
3. THE Frontend SHALL have a component test for every new Screen.
4. THE Frontend SHALL have one Playwright test in demo mode that visits every Screen.
5. WHEN the work is complete, THE Frontend SHALL pass lint, typecheck, unit tests, and build.
