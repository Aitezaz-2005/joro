# Design Deviations

Accessibility fixes and other intentional differences from the Official Blue designs.

## Accessibility fixes (spec 08-frontend-first)

| Screen | Design | Change | Reason |
|---|---|---|---|
| Explore events | Search, category select | Visible labels "Search" and "Category" above the fields ("City" removed in spec 09). | Placeholders alone are not labels. |
| Explore events | Card "View" link | `aria-label="View <event title>"`. | Several identical "View" links need distinct names. |
| My tickets | "Show ticket" and "Remove" buttons | Accessible names include the event title. | Distinct names for repeated actions. |
| Ticket page | Small QR in the stub | QR drawn at 160 px with a quiet zone, centered below the text on narrow phones. | Reliable scanning in poor light. |
| All public screens | Card headings | Heading levels follow the page outline (h1, h2, h3). | axe heading-order rule. |
| Event page | Disabled "Register" | The reason (full, closed) is linked with `aria-describedby`. | Explains why the control is disabled. |
| Team | Role picker | Native `select` with a label. | Keyboard and screen reader support without custom code. |

## Data-driven differences (spec 09-core-flow-live)

| Screen | Design | Change | Reason |
|---|---|---|---|
| Explore events | City filter and city on cards | Removed. Search and Category stay. | The schema has no city field (requirements D-1). Category is the organization's category (D-2). |
| Explore events | All results on one screen | A "Show more events" button loads the next page. | The list is paginated on the server. |
| Dashboard | Four tiles | Three tiles: upcoming events, registrations this week, check-in rate. | These are the three numbers the dashboard endpoint returns. |
| Team | Role picker with Owner | Invitations offer Manager and Check-in Staff only. Owner is shown on the owner's row. | Ownership is never invited or assigned. It changes only through ownership transfer. |
| Team | Static role badges | Owners and Managers see a role select and a Remove button on each other member's row. | Change role and remove member are real actions now. They use the existing select and button styles. |
| Ticket page | No actions below the ticket | A "Cancel my registration" button with an inline confirmation. | Attendees cancel through the private link, which gives the place back. |
| Registrations list | Filter chips only | Name search field and an "Export CSV" button for Owner and Manager. | The search and export are required by the core flow. |

## Other intentional differences

- No photos on event cards and the ticket header: the project has no image assets or upload yet. The card layout, date line and "View" action follow `discover_organizations_*`.
- Navigation, footer and dashboard tiles show only version 1 features. Finance, documents and announcement tiles and links are hidden (paused).
- Seat, floor and hall fields on the ticket are left out: version 1 events have no seating.
