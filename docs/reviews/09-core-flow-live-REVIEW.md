# Review: 09-core-flow-live

## Summary

The five screens that showed demo data now use the real API: Explore events, guest registration, ticket by link, dashboard numbers, and Team. The backend gained one migration (`20250101000500_guest_registration_dashboard.sql`) and these routes:
- public event search
- guest registration and guest cancel
- ticket lookup (token in the request body)
- dashboard numbers
- registrations CSV export

The registrations list also gained a name search. No earlier migration was edited. Details: `docs/API_PLAN.md` 2.12, `docs/DATABASE_SCHEMA.md` 10, `docs/RBAC_MATRIX.md` 3.1 and 7.2, `docs/FRONTEND_STATUS.md`.

## Test results (real runs, local test database `127.0.0.1:5432/joro_test`)

| Check | Result |
|---|---|
| Backend `pytest` (full suite, fresh database) | 1,179 passed, 0 failed, 0 skipped |
| Backend `ruff check`, `ruff format --check`, `mypy app` | Pass |
| Frontend Vitest (full suite) | 490 passed in 41 files, 0 failed, 0 skipped |
| Frontend Prettier, `tsc`, ESLint | Pass |
| `vite build`, `check:no-demo` | Pass. The flag-off build has no demo code |
| Playwright demo walk and design screenshots (1440 px, 390 px) | 3 passed |
| Playwright integration flow `core-flow-live.spec.ts` | 1 passed (4.2 min) |
| After the two Team and sidebar layout fixes | `team.test.tsx` and `app-shell.test.tsx` 22 passed, `tsc` and ESLint pass |

The integration flow covers these steps against the real API: society signup, guided form, Platform Administrator approval in the UI, create and publish an event, guest registration from Explore, ticket shown from the private link, Check-in Staff invitation and scan, duplicate scan rejected, Check-in Staff refused (403) on event edit and the member list, and another society getting 404 on the registrations list, the direct path, and the export.

New backend tests cover:
- cross-organization 404 on every new route
- Check-in Staff and Manager limits
- last-owner protection
- capacity with simultaneous registrations
- duplicate email, case-insensitive (one and concurrent)
- rate limits by IP and by email
- draft, cancelled, completed, archived, members-only, and past events
- paid event rejected with no row created
- wrong, tampered, and malformed tokens (one 404)
- ticket token and email absent from logs
- duplicate and simultaneous check-in of guest tickets
- foreign QR token
- CSV formula injection
- the export audit row
- query count on the public list and the dashboard (fixed number of statements, no N+1)
- paging stability

## Design check

| Screen | Compared with | Result |
|---|---|---|
| Explore events (1440 px) | `discover_organizations_desktop` | Close. Same grid hero, filter card and card grid. No photos, browse chips, or city filter (see deviations) |
| Team (1440 px) | `members_desktop` | Close after one fix: the role select and Remove button now sit in one row |
| Explore 390 px, Event registration, Ticket page, Dashboard, Team 390 px, Registrations list (search and export) | | Not compared side by side. The project owner will check them |

## Fixed during this spec

- The approval queue is paginated. In a database full of test organizations, the new society was not on the first page, so the integration flow is run on a freshly rebuilt test database.
- The sidebar "Overview" link stayed highlighted on child pages. It now matches its path exactly.
- The "already real" flows had no registrations CSV export and no name search. Both were added.

## Deviations and known limitations

- **No city filter on Explore.** The schema has no city field. Search and organization category remain (`DESIGN_DEVIATIONS.md`, requirements D-1 and D-2).
- **Guest registration has no email verification.** An email registered for an event gets 409 `already_registered` the second time, with the same body whether or not the email has an account.
- **Invitation email is simulated.** The link is shown once, labelled "Development simulation".
- Full list: `docs/KNOWN_LIMITATIONS.md`.

## Open issues

No Critical or High issue is open. No test was skipped. Not compared side by side yet: the screens listed in the design check above.

## Verdict

PASS
