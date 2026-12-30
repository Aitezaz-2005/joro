# Frontend Status

Specs `08-frontend-first` and `09-core-flow-live`. Each version 1 screen and where its data comes from.

- **Real**: reads and writes the FastAPI backend through `src/lib/api`.
- **Demo**: reads `src/demo` only when `VITE_USE_DEMO_DATA=true`, and shows the "Demo data" badge. With the flag off or unset, the build contains no demo code (`npm run check:no-demo`).
- **Real, demo fallback**: tries the real API first. Only when that fails and the flag is on does it read the demo layer, and only then does it show the "Demo data" badge.
- **Device**: reads the browser's `localStorage` on this device only.

| # | Screen | Route | Data | Notes |
|---|---|---|---|---|
| 1 | Landing | `/` | None | Version 1 copy only. |
| 2 | Explore events | `/explore` | Real, demo fallback | `GET /public/events` with `q`, `category`, `cursor`. "Show more events" loads the next page. No city filter (no city in the data). |
| 3 | Event page | `/s/:slug/events/:eventId` | Real, demo fallback | `GET /public/organizations/{slug}/events/{id}`. Full, closed, and paid states disable registration. The old `/public/:slug/events/:eventId` path redirects here. |
| 4 | Organization public page | `/s/:slug` | Real, demo fallback | `GET /public/organizations/{slug}` and its events. |
| 5 | Event registration | `/s/:slug/events/:eventId/register` | Real | `POST /public/organizations/{slug}/events/{id}/registrations` with name and email only. The ticket (token, registration ID, event title, holder name, never the email) is saved on the device. A demo event (flag on) stays in the demo layer. |
| 6 | Ticket page | `/tickets#<token>` | Real, device fallback | `POST /public/tickets/lookup` with the token in the body. Offline, it shows the copy saved on this device. "Cancel my registration" calls `POST /public/registrations/{id}/cancel`. Old `/tickets/<token>` links move the token into the fragment. |
| 7 | My tickets | `/my-tickets` | Device | Lists and removes device tickets only. Public route, no sign-in. |
| 8 | Profile | `/profile` | Real | `GET /me`. |
| 9 | Organization signup (guided) | `/organizations/new` | Real | Three steps over `POST /organizations`. |
| 10 | Dashboard | `/organizations/:id` | Real | Details from `GET /organizations/{id}`. Numbers from `GET /organizations/{id}/dashboard` (upcoming events, registrations this week, check-in rate). |
| 11 | Events list | `/organizations/:id/events` | Real | |
| 12 | Event create and edit | `.../events/new`, `.../events/:eventId/edit` | Real | Saving returns to the events list. |
| 13 | Registrations list | `.../events/:eventId/registrations` | Real | Name search (`q`), status filter, cursor paging, "Export CSV" (`GET .../registrations/export`, Owner and Manager). |
| 14 | QR check-in | `.../events/:eventId/attendance` | Real | The scanner and `jsqr` load only when this screen opens. Manual code fallback. Guest tickets check in like member tickets. |
| 15 | Team | `/organizations/:id/members` | Real | Owner, Manager (Administrator template), Check-in Staff (`check_in_staff` template). Members from `GET .../memberships`, invite with `POST .../invitations` (link shown once, email simulated), change role with `PUT .../memberships/{id}/roles`, remove with `POST .../memberships/{id}/decision`. |
| 16 | Organizations waiting for approval | `/platform/organizations` | Real | Opens on pending organizations. Non-administrators see the permission-denied state. |

No screen of the core flow reads the demo layer while the API answers. The demo layer is still used for the demo walk (`npm run test:e2e:demo`) and for the fallback paths above.

## Paused features

`src/lib/features.ts` keeps every paused feature off. Their routes (`members/applications`, `members/roles`, `members/invitations`, `/organizations/join`) are not registered, so they show the not-found screen, and no navigation links to them. Their code, backend, migrations and tests are unchanged.

## Commands

- `npm run test:e2e:demo`: builds a demo bundle into `dist-demo`, runs the 320 px demo walk and captures the design screenshots into `test-results/design-check/`.
- `npm run test:e2e:integration`: the real end-to-end flows against a local backend and the local test database.
- `npm run check`: lint, typecheck, format check, unit tests, build, and the no-demo build check.
