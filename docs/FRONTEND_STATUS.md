# Frontend Status

Spec `08-frontend-first`. Each version 1 screen and where its data comes from.

- **Real**: reads and writes the FastAPI backend through `src/lib/api`.
- **Demo**: reads `src/demo` only when `VITE_USE_DEMO_DATA=true`, and shows the "Demo data" badge. With the flag off or unset, the screen shows a "not available yet" empty state, and the build contains no demo code (`npm run check:no-demo`).
- **Real, demo fallback**: tries the real API first. Only when that fails and the flag is on does it read the demo layer.
- **Device**: reads the browser's `localStorage` on this device only.

| # | Screen | Route | Data | Notes |
|---|---|---|---|---|
| 1 | Landing | `/` | None | Version 1 copy only. |
| 2 | Explore events | `/explore` | Demo | There is no cross-organization event search endpoint yet. |
| 3 | Event page | `/s/:slug/events/:eventId` | Real, demo fallback | `GET /public/organizations/{slug}/events/{id}`. Full and closed states disable registration. The old `/public/:slug/events/:eventId` path redirects here. |
| 4 | Organization public page | `/s/:slug` | Real, demo fallback | `GET /public/organizations/{slug}` and its events. |
| 5 | Event registration | `/s/:slug/events/:eventId/register` | Demo | Guest registration without a password has no endpoint yet. The email is never stored. The ticket is saved on the device. |
| 6 | Ticket page | `/tickets/:token` | Device, demo fallback | No ticket-by-link endpoint yet. The QR code encodes only a 43-character random token. |
| 7 | My tickets | `/my-tickets` | Device | Lists and removes device tickets only. Public route, no sign-in. |
| 8 | Profile | `/profile` | Real | `GET /me`. One card: name, email, sign-out, display name, deactivation. |
| 9 | Organization signup (guided) | `/organizations/new` | Real | Three steps over `POST /organizations`. |
| 10 | Dashboard | `/organizations/:id` | Real (details) and Demo (numbers) | Four numbers at most; there is no dashboard numbers endpoint yet. |
| 11 | Events list | `/organizations/:id/events` | Real | |
| 12 | Event create and edit | `.../events/new`, `.../events/:eventId/edit` | Real | Saving returns to the events list. |
| 13 | Registrations list | `.../events/:eventId/registrations` | Real | |
| 14 | QR check-in | `.../events/:eventId/attendance` | Real | The scanner and `jsqr` load only when this screen opens. |
| 15 | Team | `/organizations/:id/members` | Demo | Real members and invitations use custom role IDs, so the three fixed roles (Owner, Manager, Check-in Staff) wait for a backend change. |
| 16 | Organizations waiting for approval | `/platform/organizations` | Real | Opens on pending organizations. Non-administrators see the permission-denied state. |

## Paused features

`src/lib/features.ts` keeps every paused feature off. Their routes (`members/applications`, `members/roles`, `members/invitations`, `/organizations/join`) are not registered, so they show the not-found screen, and no navigation links to them. Their code, backend, migrations and tests are unchanged.

## Commands

- `npm run test:e2e:demo`: builds a demo bundle into `dist-demo`, runs the 320 px demo walk and captures the design screenshots into `test-results/design-check/`.
- `npm run check`: lint, typecheck, format check, unit tests, build, and the no-demo build check.
