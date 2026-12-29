# Implementation Plan

## Overview

Build every version 1 screen in `frontend/`, using the real API where the backend works and a flagged demo layer elsewhere. Reuse shared components, layouts and tokens. Each screen task includes its component test with the four states and a vitest-axe check. Run narrow tests per task and full suites only in the last task. Language: TypeScript.

## Tasks

- [x] 1. Foundation
  - [x] 1.1 Add flags, badge, and deployment config
    - Add `src/lib/features.ts` with all Paused_Feature flags set to false and `isEnabled`
    - Add optional `VITE_USE_DEMO_DATA` to `lib/env.ts`, `src/lib/demo-flag.ts`, and `.env.example`
    - Add `components/demo-badge.tsx` and a `PermissionDenied` state in `components/states.tsx` if missing
    - Add `frontend/vercel.json` with the single-page-app rewrite
    - Test: flags default false, badge renders "Demo data", `vercel.json` and `.env.example` contain the expected entries
    - _Requirements: 6.3, 7.1, 8.1, 9.3, 9.4_
  - [x] 1.2 Convert the route table to lazy routes with feature gating
    - Use the route `lazy` property for every route and register all new paths from the design, with minimal placeholder screens for files created later
    - Hide navigation links and return not-found for routes of disabled Paused_Features
    - Add redirect from `/public/:slug/events/:eventId` to the new event page path
    - Update `router.test.tsx`; assert each route module is a separate chunk
    - _Requirements: 7.2, 9.1_

- [x] 2. Data seams and pure logic
  - [x] 2.1 Create the demo layer
    - Add `src/demo/` with events, tickets, dashboard numbers, and team data, and `crypto.getRandomValues` token generation
    - Add hooks that import `@/demo` only inside a `VITE_USE_DEMO_DATA === "true"` branch through dynamic import, and return an unavailable state otherwise
    - Test: with the flag off, hooks return unavailable and never import the demo module; a build check asserts no demo chunk
    - Write property test for Property 4: ticket tokens contain no personal data
    - **Property 4: Ticket tokens contain no personal data**
    - **Validates: Requirements 3.2**
    - _Requirements: 6.2, 6.4, 6.5_
  - [x] 2.2 Create the device ticket store
    - Add `lib/tickets/device-tickets.ts` with Zod validation, `loadTickets`, `saveTicket`, `removeTicket`, and a storage-failure notice
    - Write property test for Property 2: device ticket round trip
    - **Property 2: Device ticket round trip**
    - **Validates: Requirements 3.3, 3.4**
    - Write property test for Property 3: removal affects only the removed ticket
    - **Property 3: Removal affects only the removed ticket**
    - **Validates: Requirements 3.5**
    - _Requirements: 3.3, 3.4, 3.5_
  - [x] 2.3 Create the explore filter
    - Add `lib/events/explore-filter.ts` with `filterEvents`
    - Write property test for Property 1: explore filter returns exactly the matching events
    - **Property 1: Explore filter returns exactly the matching events**
    - **Validates: Requirements 2.2, 2.3**
    - _Requirements: 2.2, 2.3_

- [x] 3. Public screens (mobile first)
  - [x] 3.1 Landing and society public page
    - Rebuild landing from `public_landing_page_official_blue` with version 1 copy only
    - Build `/s/:slug` from `organization_public_profile_*` using the real public organization and events API
    - Component tests for both screens
    - _Requirements: 2.1, 8.1, 8.3_
  - [x] 3.2 Explore events
    - Build `/explore` from `discover_organizations_*` with search, city and category filters, empty state with clear-filters control, and Demo_Badge
    - Component tests including the empty state
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 6.3, 8.1_
  - [x] 3.3 Event page and registration
    - Build the event page (gap G-1) with full and closed states that disable registration
    - Build the registration form (name, email) with Zod validation; on success save to device tickets and open the ticket page
    - Component tests for valid submit, invalid fields, and full event
    - _Requirements: 2.1, 2.5, 2.6, 2.7, 3.3, 8.3_

- [x] 4. Attendee screens
  - [x] 4.1 Ticket page and my tickets
    - Build `/tickets/:token` from `mobile_qr_ticket` using the existing `qr-ticket.tsx`, with a not-found state
    - Build `/my-tickets` (gap G-2) from device tickets only, with remove
    - Component tests including not found, empty list, and remove
    - _Requirements: 3.1, 3.2, 3.4, 3.5, 3.6, 8.1_
  - [x] 4.2 Simple profile
    - Compose a single-card profile (gap G-3) with name, email, and sign-out using the existing profile data
    - Component test with the four states
    - _Requirements: 3.1, 8.1_

- [x] 5. Organizer screens
  - [x] 5.1 Guided society signup
    - Build a stepper (account, society details, review) with progress indicator over the existing organization create hook
    - Component test for step navigation and validation
    - _Requirements: 4.1, 4.2_
  - [x] 5.2 Dashboard and events list
    - Dashboard from `organization_dashboard` with at most four numbers and no paused tiles
    - Events list from `events_desktop` using the real events API
    - Component tests with the four states
    - _Requirements: 4.1, 4.3, 8.1_
  - [x] 5.3 Event create and edit form
    - Build the form (gap G-4) with a Zod rule that the end is after the start; save returns to the events list
    - Component tests for valid save and end-before-start error
    - _Requirements: 4.1, 4.4, 4.5_
  - [x] 5.4 Registrations list and QR check-in
    - Registrations list from the members table pattern using the real API
    - Check-in from `attendance_*` with the scanner loaded by dynamic import and manual code fallback; success and already-checked-in states
    - Component tests for scan success and already used
    - _Requirements: 4.1, 4.6, 4.7, 9.2_
  - [x] 5.5 Team page
    - Build the team page from `members_*` with roles Owner, Manager, Check-in Staff only and an invite form that adds a pending invitation
    - Component tests for role options and invite
    - _Requirements: 4.1, 4.8, 4.9_

- [x] 6. Platform administrator screen
  - Build the approval queue (gap G-5) with approve and decline over the real platform API and a permission-denied state for non-administrators
  - Component tests including permission denied and removal after decision
  - _Requirements: 5.1, 5.2, 5.3_

- [x] 7. Checkpoint: screens complete
  - Run the narrow tests added so far; fix failures before continuing

- [x] 8. States, accessibility, and 320 px pass
  - Verify every data screen shows loading, empty, error, and permission-denied states
  - Fix overflow at 320 px and any axe violation found
  - _Requirements: 8.1, 8.2, 8.4_

- [x] 9. End-to-end and design check
  - [x] 9.1 Playwright demo walk
    - One test with the demo flag on that visits every screen, checks the Demo_Badge where expected, and asserts no horizontal scroll at 320 px
    - _Requirements: 6.3, 8.2, 10.4_
  - [x] 9.2 Screenshot comparison
    - Capture every screen at 1440 px and 390 px, compare with each `screen.png`, fix visible differences, and record results as exact, close, or deviation
    - _Requirements: 10.1, 10.2_

- [x] 10. Documentation
  - Write `docs/FRONTEND_STATUS.md` (real versus demo per screen), `docs/reviews/08-frontend-first-REVIEW.md` (short, with the design check table), and list accessibility fixes in `docs/DESIGN_DEVIATIONS.md`
  - _Requirements: 1.1, 1.2, 6.6, 7.3, 10.2_

- [x] 11. Final gates and pull request
  - Run lint, typecheck, full unit tests, build, and the Playwright walk
  - Create branch `feature/08-frontend-first`, commit only this work, push, and open a pull request
  - _Requirements: 9.5, 10.3, 10.5_

## Notes

- Every Screen uses the existing tokens and shared components. Do not rebuild them.
- Do not modify backend code, migrations, or tests.
- Use only the local test database for any backend integration test.
- Property tests use fast-check with at least 100 runs.

## Task Dependency Graph

```json
{
"waves": [
  { "id": 0, "tasks": ["1.1"] },
  { "id": 1, "tasks": ["1.2", "2.1", "2.2", "2.3"] },
  { "id": 2, "tasks": ["3.1", "3.2", "3.3", "4.1", "4.2", "5.1", "5.2", "5.3", "5.4", "5.5", "6"] },
  { "id": 3, "tasks": ["7"] },
  { "id": 4, "tasks": ["8"] },
  { "id": 5, "tasks": ["9.1", "9.2"] },
  { "id": 6, "tasks": ["10"] },
  { "id": 7, "tasks": ["11"] }
]
}
```
