# Design Map

Source: `design/stitch_remix_of_joro_community_operations_platform - Official Blue theme/stitch_remix_of_joro_community_operations_platform/<folder>/{screen.png,code.html}`. Folder names below are relative to that path.

Status: **exact** = a design exists for this screen. **adapted** = built from a close design with small changes. **gap** = no design; composed from the closest screen and listed in `DESIGN_GAPS.md`.

| # | Screen | Audience | Design folder | Status | Notes |
|---|---|---|---|---|---|
| 1 | Landing | Public | `public_landing_page_official_blue` | exact | Copy limited to version 1 features. |
| 2 | Explore events (search, category) | Public | `discover_organizations_desktop`, `_mobile` | adapted | Card grid and filter bar reused with event cards. No city filter (spec 09, D-1). |
| 3 | Event page | Public | `organization_public_profile_mobile` | gap | G-1. |
| 4 | Society public page | Public | `organization_public_profile_desktop`, `_mobile` | exact | |
| 5 | Register for an event | Public | `sign_up_mobile` | adapted | Name and email form in the sign-up layout. |
| 6 | Ticket page (QR) | Attendee | `mobile_qr_ticket` | exact | |
| 7 | My tickets (this device) | Attendee | `mobile_qr_ticket` | gap | G-2. |
| 8 | Simple profile | Attendee | `sign_up_desktop` | gap | G-3. |
| 9 | Society signup (guided) | Organizer | `sign_up_desktop`, `_mobile` | adapted | Stepper added. |
| 10 | Dashboard (few numbers) | Organizer | `organization_dashboard` | adapted | Finance and announcement tiles removed. |
| 11 | Events list | Organizer | `events_desktop` | exact | |
| 12 | Event create and edit | Organizer | `events_desktop` | gap | G-4. |
| 13 | Registrations list | Organizer | `attendance_desktop`, `members_desktop` | adapted | Member table pattern with attendance columns. |
| 14 | QR check-in | Organizer | `attendance_mobile`, `attendance_desktop` | exact | |
| 15 | Team (invite, roles) | Organizer | `members_desktop`, `members_mobile` | adapted | Three fixed roles, no custom roles editor. |
| 16 | Societies waiting for approval | Platform admin | `members_desktop` | gap | G-5. |

Not used in version 1 (paused): `finances_desktop`, `finances_mobile`.
