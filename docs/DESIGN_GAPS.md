# Design Gaps

Screens with no Stitch design. Each is composed from the closest designed screen using existing tokens and shared components. No new visual style.

| ID | Screen | Composed from | Approach |
|---|---|---|---|
| G-1 | Event page | `organization_public_profile_mobile` | Hero, details list, sticky "Register" button on mobile. |
| G-2 | My tickets (this device) | `mobile_qr_ticket` | Stack of compact ticket cards linking to the ticket page. |
| G-3 | Simple profile | `sign_up_desktop` | Single card with name, email, sign-out. |
| G-4 | Event create and edit | `events_desktop` | Form card sections using existing form components. |
| G-5 | Platform approval queue | `members_desktop` | Table or card list with Approve and Decline actions. |

Adapted screens that changed more than minor details are recorded in `DESIGN_DEVIATIONS.md` when they involve accessibility fixes.
