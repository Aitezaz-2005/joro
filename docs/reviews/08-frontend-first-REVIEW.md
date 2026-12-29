# Review: 08-frontend-first

## Summary

Every version 1 screen exists in `frontend/`, loads through a lazy route, and has a component test with an axe check. Screens with a working backend use the real API. Explore, guest registration, ticket-by-link, dashboard numbers and the three-role team use a demo layer that is reachable only when `VITE_USE_DEMO_DATA=true` and always shows "Demo data". Real versus demo per screen: `docs/FRONTEND_STATUS.md`.

## Checks

| Check | Result |
|---|---|
| Lint, typecheck, Prettier | Pass |
| Unit and component tests (Vitest) | Pass, 41+ files, includes property tests 1 to 4 (fast-check, 100+ runs) |
| `npm run build` | Pass |
| No demo code in the production build (`check:no-demo`) | Pass |
| Playwright demo walk at 320 px, every screen, badge check | Pass |
| Design screenshots at 1440 px and 390 px | Captured in `test-results/design-check/` |

## Design check

Screenshots were compared by eye with each `screen.png`. "close" means same layout, tokens and components with small differences listed in `DESIGN_DEVIATIONS.md`.

| Screen | Design file | Result |
|---|---|---|
| Landing | `public_landing_page_official_blue` | close (version 1 copy, no pricing or testimonials) |
| Explore events | `discover_organizations_desktop`, `_mobile` | close (no card photos) |
| Event page | gap G-1, from `organization_public_profile_mobile` | deviation (gap) |
| Organization public page | `organization_public_profile_desktop`, `_mobile` | close |
| Event registration | `sign_up_mobile` | close |
| Ticket page | `mobile_qr_ticket` | close (no seating fields, no photo header) |
| My tickets | gap G-2, from `mobile_qr_ticket` | deviation (gap) |
| Profile | gap G-3, from `sign_up_desktop` | deviation (gap) |
| Organization signup | `sign_up_desktop`, `_mobile` | close (stepper added) |
| Dashboard | `organization_dashboard` | close (four tiles, no finance, records or tabs) |
| Events list | `events_desktop` | close |
| Event create and edit | gap G-4, from `events_desktop` | deviation (gap) |
| Registrations list | `attendance_desktop`, `members_desktop` | close |
| QR check-in | `attendance_mobile`, `attendance_desktop` | close |
| Team | `members_desktop`, `members_mobile` | close (three fixed roles) |
| Approval queue | gap G-5, from `members_desktop` | deviation (gap) |

## Open points

- Backend endpoints needed to retire the demo layer: cross-organization event search, guest registration without a password, ticket lookup by link token, dashboard numbers, and fixed three-role team management.
- The main bundle is about 700 kB before gzip (Supabase client and shared UI). Route code is split; a vendor split can follow.
- Existing tests changed only where the version 1 screens changed: the stepper, the pending-first approval queue, "Team" in navigation, saving an event returns to the list, and longer async timeouts for lazy routes.
