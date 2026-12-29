# Design Document

## Overview

Complete the version 1 Frontend on top of the existing shared components (`components/`, `components/ui`, `components/rbac`), layouts (`AppShell`, `AuthLayout`) and tokens (`index.css`). Screens with a working backend keep using TanStack Query hooks in `lib/api`. Screens without one go through a data-source seam that selects the real API or the Demo_Layer.

Key decisions:

- **One seam per missing backend area.** A hook such as `useExploreEvents` calls the real API when one exists, otherwise `demoSource` when the Demo_Flag is on, otherwise returns an unavailable state. Screens never import `src/demo/` directly.
- **Demo code unreachable when the flag is off.** `src/demo/` is imported only through `await import("@/demo")` inside a branch on `import.meta.env.VITE_USE_DEMO_DATA === "true"`. Vite replaces the constant at build time and drops the branch and the chunk.
- **No new dependency.** Lazy loading uses React Router's `lazy` route property. The QR scanner (`jsqr`) is already behind `qr-scanner.tsx` and moves into the check-in route chunk.
- **Feature flags** live in `src/lib/features.ts` as a frozen object. Navigation and routes read it.
- **Device tickets** are a small `localStorage` store with a typed, validated schema.
- **Backend untouched.** No changes to backend code, migrations or tests.

### Real versus demo data

| Area | Source |
|---|---|
| Organization create, status, public organization page and events, organizer events CRUD, registrations list, check-in, invitations, platform approvals, profile | Real API (`lib/api`) |
| Explore events across societies (city and category filters), guest registration without password, ticket by link token, dashboard numbers, three-role team labels | Demo_Layer (no backend endpoint yet) |

Final classification is confirmed per screen when writing `docs/FRONTEND_STATUS.md`.

## Architecture

```mermaid
flowchart LR
  Route[Lazy route] --> Hook[Data hook]
  Hook -->|backend works| API[lib/api]
  Hook -->|no backend, flag on| Demo[src/demo via dynamic import]
  Hook -->|no backend, flag off| Unavail[Unavailable state]
  Route --> Badge[DemoBadge when demo]
  Route --> Shared[Shared components and tokens]
```

## Components and Interfaces

- `src/lib/features.ts`: `export const features = { customRoles: false, memberApplications: false, finance: false, documents: false, announcements: false, paidPayments: false, advancedDashboards: false } as const;` plus `isEnabled(name)`.
- `src/lib/demo-flag.ts`: `export const USE_DEMO = import.meta.env.VITE_USE_DEMO_DATA === "true";` Parsed in `lib/env.ts` as an optional variable.
- `src/components/demo-badge.tsx`: "Demo data" label using existing badge tokens.
- `src/components/states.tsx` (existing): reused for loading, empty, error, permission-denied. Add a `PermissionDenied` variant only if missing.
- `src/lib/events/explore-filter.ts`: `filterEvents(events, { q, city, category }) => ExploreEvent[]`.
- `src/lib/tickets/device-tickets.ts`: `loadTickets()`, `saveTicket(t)`, `removeTicket(id)`, `ticketSchema`.
- `src/demo/` (`index.ts`, `events.ts`, `tickets.ts`, `dashboard.ts`, `team.ts`): fixed sample data and in-memory mutations. Token generation uses `crypto.getRandomValues`.
- Routes (all `lazy`): `/`, `/explore`, `/s/:slug`, `/s/:slug/events/:eventId`, `/s/:slug/events/:eventId/register`, `/tickets/:token`, `/my-tickets`, `/profile`, `/organizations/new` (stepper), `/organizations/:id` (dashboard), `events`, `events/new`, `events/:eventId/edit`, `events/:eventId/registrations`, `events/:eventId/attendance`, `members` (team), `/platform/organizations`. Existing `/public/:slug/events/:eventId` redirects to the new path.
- `vercel.json`: `{ "rewrites": [{ "source": "/(.*)", "destination": "/index.html" }] }`. Static files are served first by Vercel, so assets are not rewritten.

## Data Models

```ts
type ExploreEvent = { id: string; slug: string; societyName: string; title: string;
  city: string; category: string; startsAt: string; endsAt: string;
  capacity: number | null; registered: number; status: "open" | "full" | "closed" };
type DeviceTicket = { token: string; eventId: string; eventTitle: string;
  startsAt: string; holderName: string; savedAt: string };
type Role = "owner" | "manager" | "check_in_staff";
```

`DeviceTicket` is stored under one `localStorage` key as a JSON array and validated with Zod on read. Invalid entries are dropped. The token is 32 random bytes, base64url, and contains no personal data.

## Error Handling

Every data screen renders one of four states through the shared state components: loading skeleton, empty, error with retry, and permission denied (HTTP 403 or role missing). A 404 for another organization's object renders the not-found screen. Form errors use React Hook Form with Zod. localStorage failures (private mode, quota) are caught and show a notice that tickets could not be saved on this device.

## Testing Strategy

- **Property tests (fast-check, at least 100 runs):** `filterEvents` and the device ticket store, plus token privacy.
- **Component tests (Vitest and Testing Library):** one file per new screen covering the four states and the main action, with a vitest-axe check.
- **Smoke checks:** build output has no `demo` chunk when the flag is off. `vercel.json`, `.env.example` and lazy chunks are asserted by a small test.
- **Playwright:** one walk through every screen in demo mode with the 320 px overflow check, and the screenshot capture at 1440 px and 390 px for the design check.
- **Gates:** lint, typecheck, unit tests, build.

## Correctness Properties

### Property 1: Explore filter returns exactly the matching events

*For any* list of events and any search text, city and category, `filterEvents` returns exactly the events whose title or society name contains the text (ignoring case) and whose city and category equal each selected filter, in the original order.

**Validates: Requirements 2.2, 2.3**

### Property 2: Device ticket round trip

*For any* set of valid tickets saved one by one, `loadTickets` returns exactly those tickets with no duplicates by token, and nothing else.

**Validates: Requirements 3.3, 3.4**

### Property 3: Removal affects only the removed ticket

*For any* stored set of tickets and any one token in it, `removeTicket` leaves every other ticket unchanged and the removed token absent.

**Validates: Requirements 3.5**

### Property 4: Ticket tokens contain no personal data

*For any* holder name of at least 8 characters and any email, the generated ticket token does not contain the name or the email as a substring and matches `^[A-Za-z0-9_-]{43}$`.

**Validates: Requirements 3.2**
