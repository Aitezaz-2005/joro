# User Journeys

Terms follow `GLOSSARY.md`. Requirement IDs refer to `REQUIREMENTS.md`.

## Problem statement

Small community organizations run members, events, attendance, money, and documents through chat groups, spreadsheets, and paper. Consequences: unclear who may do what, lost payment evidence, duplicate or fake entry at events, untraceable cash changes, and documents shared too widely. Existing enterprise tools are too heavy and expensive for them. Joro gives each organization an isolated workspace with role-based control, event registration and QR attendance, a basic cashbook, private documents, and an audit trail.

## Initial target users

First demo market: organizations run by volunteers with roughly 10 to 300 members and a core team of 3 to 15 people, running a few events per term. The platform stays organization-generic.

## Personas

| Persona | Description | Goal | Pain today |
|---|---|---|---|
| Amina, Organization Owner | Founder of an arts organization, registers it on Joro | Run the organization with a trusted core team | No record of who approved what |
| Bilal, Organization Administrator | Core Team member handling events and membership | Publish events, verify payments, scan tickets | Manual lists, screenshots of payments |
| Sara, Treasurer (Core Team) | Handles money | Record income and expenses with approvals | Spreadsheet edits without history |
| Hamza, Member | Joins organizations and attends events | Find events, register, get a ticket on his phone | Unclear event details, queue at the door |
| Zainab, Platform Administrator | Operates Joro | Approve legitimate organizations, suspend abusers | No visibility |
| Examiner (non-user) | Assesses the FYP | See isolation, roles, and audit working | Needs a short, repeatable demonstration |

## User roles

| Role | Scope | Notes |
|---|---|---|
| Visitor | Public | Sees public organization and event pages of approved organizations |
| Registered User | Platform | Has a profile. May hold many Organization Memberships |
| Member | One organization | Active Organization Membership. Permissions from assigned role |
| Core Team member | One organization | Member with an operational role |
| Organization Administrator | One organization | Role with broad operational permissions |
| Organization Owner | One organization | All permissions. Cannot be removed by others |
| Platform Administrator | Platform | Database flag. Approves and suspends organizations |

Roles are organization-specific. A user can be Owner in one organization and Member in another.

## Core journeys

### J1. Register and approve an organization (R-ORG)
1. Amina signs up and submits an organization registration. Status is `pending`.
2. Zainab reviews the pending list, approves, and an audit entry is written.
3. Amina becomes Organization Owner. Public page appears.
Alternate: Zainab rejects with a reason, or later suspends. Suspended organizations stop operating and disappear from public pages.

### J2. Join an organization and manage membership (R-MEM)
1. Hamza opens a public organization page and requests to join.
2. Bilal approves. Membership becomes `active` and history is recorded.
3. Bilal may suspend or remove the membership later, with history.
Alternate: Hamza belongs to a second organization. Each membership and role is separate.

### J3. Invite a core team member and assign roles (R-ROLE)
1. Amina creates a role from the permission catalog and sends an invitation.
2. The invitee accepts using a single-use link. Role is assigned. Audited.
3. Amina revokes or changes the role. History keeps the previous role.

### J4. Publish an event and register for it (R-EVT)
1. Bilal creates a draft, sets capacity and price (zero for a free event), and publishes. Audited.
2. Hamza sees it on the public page, registers. Free event: registration is confirmed and a ticket is issued.
Alternate: capacity full is rejected. Cancellation keeps history.

### J5. Paid registration with manual verification (R-PAY)
1. Hamza registers for a paid event. The server snapshots the price. Status is `pending_payment`.
2. Hamza uploads Payment Proof to private storage.
3. A user with `payments.verify` approves or rejects. Approval is idempotent, confirms the registration, and issues a ticket.
Alternate: a development simulation provider may mark payment for demonstration, labeled "development simulation".

### J6. QR attendance (R-ATT)
1. Hamza opens his ticket on his phone and shows the QR code.
2. A scanner (`attendance.scan`) scans. The server checks in atomically.
3. A second scan of the same ticket is rejected and shown as already used.
Alternate: a ticket for a different organization's event returns not found. An administrator may reverse a check-in, audited.

### J7. Cashbook (R-FIN)
1. Sara records income and an expense with a receipt. Expense is `pending`.
2. A different user with `finance.approve_expense` approves. The cashbook balance updates.
3. A mistake is corrected by an adjustment entry. Nothing is edited or deleted.

### J8. Documents (R-DOC)
1. Bilal uploads a document and chooses an access level.
2. Hamza requests it. The server checks authorization and returns a short-lived signed URL.
Alternate: spoofed file type or oversize file is rejected. A non-member gets not found.

### J9. Announcements (R-ANN)
Bilal posts an announcement for members. Hamza reads it as plain text or sanitized Markdown.

### J10. Audit review (R-AUD)
Amina opens the audit log, filters by action and date, and sees actor, target, and time. Entries cannot be edited or deleted.

### J11. Two-organization isolation demonstration (R-ISO)
1. Seed two organizations, each with an owner, an administrator, and a member.
2. Using organization A's credentials, request organization B's members, events, finance, and documents by ID.
3. Every request returns 404. Row Level Security tests show the same at database level.
This journey is the central evaluation demonstration.

## Demonstration order (about 15 minutes)
J11 first (isolation), then J1, J3, J4, J5, J6, J7, J8, J10.
