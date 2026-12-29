# Design Deviations

Accessibility fixes and other intentional differences from the Official Blue designs.

## Accessibility fixes (spec 08-frontend-first)

| Screen | Design | Change | Reason |
|---|---|---|---|
| Explore events | Search, category select | Visible labels "Search", "City", "Category" above the fields. | Placeholders alone are not labels. |
| Explore events | Card "View" link | `aria-label="View <event title>"`. | Several identical "View" links need distinct names. |
| My tickets | "Show ticket" and "Remove" buttons | Accessible names include the event title. | Distinct names for repeated actions. |
| Ticket page | Small QR in the stub | QR drawn at 160 px with a quiet zone, centered below the text on narrow phones. | Reliable scanning in poor light. |
| All public screens | Card headings | Heading levels follow the page outline (h1, h2, h3). | axe heading-order rule. |
| Event page | Disabled "Register" | The reason (full, closed) is linked with `aria-describedby`. | Explains why the control is disabled. |
| Team | Role picker | Native `select` with a label. | Keyboard and screen reader support without custom code. |

## Other intentional differences

- No photos on event cards and the ticket header: the project has no image assets or upload yet. The card layout, date line and "View" action follow `discover_organizations_*`.
- Navigation, footer and dashboard tiles show only version 1 features. Finance, documents and announcement tiles and links are hidden (paused).
- Seat, floor and hall fields on the ticket are left out: version 1 events have no seating.
