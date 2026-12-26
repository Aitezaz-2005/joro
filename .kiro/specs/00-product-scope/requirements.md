# Requirements Document

## Introduction

Joro is a multi-tenant community operations platform. This specification reduces the master product vision to a secure MVP that one student can complete for a final-year project and demonstrate end to end. The MVP must prove seven claims: tenant isolation, organization-specific roles, membership management, event registration with QR attendance, basic financial records, secure document management, and auditability.

This specification produces documentation only. No application code is in scope. Full detail, tables, and rationale are in `docs/REQUIREMENTS.md`, `docs/SCOPE.md`, `docs/GLOSSARY.md`, and `docs/USER_JOURNEYS.md`.

## Glossary

- **Joro_Platform**: The complete system made of the API, the web frontend, and the database.
- **API**: The FastAPI backend that authorizes every protected operation.
- **Web_App**: The React frontend.
- **Database**: The Supabase PostgreSQL database with Row Level Security.
- **Organization**: A tenant, identified by `organization_id`.
- **Platform_Subscription**: An organization pays Joro. Out of the MVP.
- **Organization_Membership**: A user belongs to an organization.
- **Event_Registration**: A user registers for an event.
- **Platform_Administrator**: A user flagged in the `platform_admins` table.
- **Organization_Owner**: The person controlling an organization workspace, holding all permissions.
- **Organization_Administrator**: A person managing daily operations through a role.
- **Core_Team**: Organization members with operational roles.
- **Permission_Catalog**: The fixed list of permissions defined by Joro.
- **Role**: A set of Permission_Catalog entries configured per organization.
- **Ticket**: A QR credential for a confirmed Event_Registration.
- **Cashbook**: An auditable record of income, expenses, and adjustments for one organization.
- **Cashbook_Balance**: Approved income minus approved expenses, including adjustments.
- **Adjustment**: An append-only entry correcting an earlier financial record by reference.
- **Audit_Log**: An append-only record of sensitive actions.
- **Development_Simulation**: A simulated payment provider, labeled as such.
- **MVP**: The deliverable made of all Must-priority requirements.
- **Scope_Documents**: The files `SCOPE.md`, `REQUIREMENTS.md`, `GLOSSARY.md`, and `USER_JOURNEYS.md` in `docs/`.

## Requirements

### Requirement 1: Documented MVP scope

**User Story:** As a student developer, I want a reduced and prioritized scope, so that I can finish a demonstrable MVP alone.

#### Acceptance Criteria

1. THE Scope_Documents SHALL state the product problem, the initial target users, the personas, and the user roles.
2. THE Scope_Documents SHALL rank each approved in-scope item as Must, Should, or Could.
3. THE Scope_Documents SHALL preserve the content of `SCOPE.md` that existed before this specification.
4. THE Scope_Documents SHALL state the seven MVP claims and map each Must item to at least one claim.
5. WHEN a scope document conflicts with an approved architectural decision, THE Scope_Documents SHALL list the conflict in a flags table without changing the decision.

### Requirement 2: Terminology resolution

**User Story:** As a developer, I want unambiguous terms for subscription, membership, and registration, so that code and UI never mix them.

#### Acceptance Criteria

1. THE Scope_Documents SHALL define Platform_Subscription, Organization_Membership, and Event_Registration and state that the three are distinct entities.
2. THE Scope_Documents SHALL give naming rules for code, UI, API paths, and docs for each of the three terms.
3. THE Scope_Documents SHALL use "organization" instead of "society" or "club" outside Demo Seed Data.
4. THE Scope_Documents SHALL use "cashbook balance" instead of "bank balance".
5. THE Scope_Documents SHALL use "development simulation" for every simulated payment provider.

### Requirement 3: Tenant isolation

**User Story:** As an organization owner, I want my organization's data separated from every other organization, so that no one outside can read or change it.

#### Acceptance Criteria

1. THE Database SHALL enable and force Row Level Security on every tenant table.
2. IF a request references an object that belongs to an organization other than the caller's resolved organization, THEN THE API SHALL return 404.
3. THE API SHALL derive organization, role, user ID, price, and payment status from the verified JWT, the URL, and the Database only.
4. WHEN a two-organization isolation test suite runs, THE Joro_Platform SHALL show zero cross-organization reads and writes across all endpoints.

### Requirement 4: Organization registration and platform approval

**User Story:** As a Platform_Administrator, I want to approve organizations, so that only legitimate organizations operate.

#### Acceptance Criteria

1. WHEN a registered user submits an organization registration, THE API SHALL create an Organization with status `pending` and assign the submitter as Organization_Owner.
2. WHEN a Platform_Administrator approves, rejects, or suspends an Organization, THE API SHALL record the status change and append an Audit_Log entry.
3. WHILE an Organization is `pending`, `rejected`, or `suspended`, THE API SHALL deny operational actions for that Organization.
4. WHILE an Organization is not `approved`, THE API SHALL hide its public page.

### Requirement 5: Organization-specific roles

**User Story:** As an Organization_Owner, I want to configure roles from a fixed catalog, so that team members have only the access they need.

#### Acceptance Criteria

1. THE API SHALL define permissions only in the Permission_Catalog.
2. WHEN an Organization_Owner or authorized user creates a Role, THE API SHALL accept only Permission_Catalog entries.
3. IF a request lacks the required permission in the organization named in the URL, THEN THE API SHALL deny the request.
4. THE API SHALL prevent every user except the Organization_Owner from removing the Organization_Owner.
5. WHERE core-team invitations are enabled, THE API SHALL store only a hash of a single-use invitation token with an expiry time.

### Requirement 6: Membership management

**User Story:** As an Organization_Administrator, I want to manage memberships, so that I know who belongs to the organization.

#### Acceptance Criteria

1. WHEN a user requests to join an approved Organization, THE API SHALL create an Organization_Membership with status `pending`.
2. WHEN an authorized user approves, suspends, or removes an Organization_Membership, THE API SHALL change its status and write a history row and an Audit_Log entry.
3. THE API SHALL allow one user to hold Organization_Memberships in many organizations with separate roles.

### Requirement 7: Event registration

**User Story:** As a member, I want to register for events, so that I can attend them.

#### Acceptance Criteria

1. WHEN an authorized user publishes an event, THE API SHALL make the event registrable and append an Audit_Log entry.
2. WHEN an active member registers for a free published event with remaining capacity, THE API SHALL create a confirmed Event_Registration and issue a Ticket.
3. IF an event is at capacity, THEN THE API SHALL reject new registrations and keep confirmed registrations at or below capacity under 50 concurrent requests.
4. THE API SHALL allow at most one active Event_Registration per user per event.
5. WHERE an event has a price, THE API SHALL read the price from the event, snapshot it, and set status `pending_payment`.
6. WHEN an authorized user approves or rejects Payment Proof, THE API SHALL apply a guarded status transition and return the same result on repeated calls.

### Requirement 8: QR attendance

**User Story:** As a scanner operator, I want single-use QR tickets, so that attendance is reliable.

#### Acceptance Criteria

1. WHEN a Ticket is issued, THE API SHALL generate a 32-byte random token, store only its SHA-256 hash, and encode only the token in the QR code.
2. WHEN a user with scan permission scans a valid Ticket of that organization's event, THE API SHALL check in the Ticket atomically and record history.
3. IF a scanned Ticket is already used, unknown, or belongs to another organization, THEN THE API SHALL reject the scan without a second check-in.
4. WHEN 20 parallel scans of one Ticket occur, THE API SHALL produce exactly one check-in.

### Requirement 9: Cashbook

**User Story:** As a treasurer, I want basic financial records with approvals, so that the organization can trace its money.

#### Acceptance Criteria

1. WHEN an authorized user records income or an expense, THE API SHALL store the amount as integer minor units with a currency code.
2. WHEN an authorized user approves an expense, THE API SHALL require that the approver differs from the creator.
3. WHEN a financial record needs correction, THE API SHALL create an Adjustment that references the original record.
4. IF an UPDATE or DELETE targets a financial record, THEN THE Database SHALL reject it.
5. THE Web_App SHALL label the calculated figure "cashbook balance".

### Requirement 10: Secure documents

**User Story:** As a core team member, I want documents shared only with authorized people, so that confidential files stay private.

#### Acceptance Criteria

1. WHEN a user uploads a document, THE API SHALL enforce a size cap, a MIME allowlist, a magic-byte check, and a random object key under `org/{organization_id}/`.
2. WHEN an authorized user requests a document, THE API SHALL return a signed URL that expires within 5 minutes.
3. IF a user lacks access to a document, THEN THE API SHALL return 404.
4. IF an upload has a spoofed file type or exceeds the size cap, THEN THE API SHALL reject it.

### Requirement 11: Auditability

**User Story:** As an Organization_Owner, I want a tamper-evident history, so that I can see who did what.

#### Acceptance Criteria

1. WHEN a sensitive action listed in `SECURITY_BASELINE.md` section 4 completes, THE API SHALL append an Audit_Log entry with actor, organization, action, target, time, and request ID.
2. IF an UPDATE or DELETE targets an Audit_Log entry, THEN THE Database SHALL reject it.
3. THE API SHALL keep secrets, tokens, and unnecessary personal data out of Audit_Log metadata and application logs.

### Requirement 12: Explicit exclusions and risk table

**User Story:** As a supervisor, I want unsafe or oversized features excluded with safe alternatives, so that the project stays feasible and honest.

#### Acceptance Criteria

1. THE Scope_Documents SHALL list each excluded item with a reason category of Large, Legal, Provider, or Unsuitable and a recommended safe alternative.
2. THE Scope_Documents SHALL cover real payment integration, Platform_Subscription billing, donations and fundraising, accounting and bank reconciliation, AI, chat, native apps, offline QR synchronization, multi-branch organizations, custom domains, merchandise, personal-data and privacy compliance, and ID or document verification.
3. THE Scope_Documents SHALL NOT claim an Easypaisa integration or a privacy-law compliance certification.
4. THE Scope_Documents SHALL state the known limits of the cashbook, manual verification, and Development_Simulation.

### Requirement 13: Non-functional requirements

**User Story:** As an examiner, I want measurable quality targets, so that I can verify the MVP objectively.

#### Acceptance Criteria

1. THE API SHALL respond at the 95th percentile within 500 ms for list and detail endpoints at demo scale.
2. WHEN a scan is submitted, THE API SHALL return the result within 2 seconds on a typical mobile connection.
3. THE Web_App SHALL support event discovery, ticket view, and scanning at 360 px width.
4. THE Web_App SHALL provide loading, empty, error, and permission-denied states on every screen.
5. WHEN the continuous integration pipeline runs, THE Joro_Platform SHALL pass lint, type check, tests, migration validation, and secret scanning before a stage review.
6. THE Joro_Platform SHALL include at least one positive, one negative, one authorization, and one tenant-isolation test for each Must requirement.

### Requirement 14: Acceptance and evaluation criteria

**User Story:** As an examiner, I want defined acceptance and evaluation criteria, so that the FYP is assessed consistently.

#### Acceptance Criteria

1. THE Scope_Documents SHALL list measurable acceptance criteria for isolation, roles, membership, attendance, finance, documents, audit, quality, demonstration, and terminology.
2. THE Scope_Documents SHALL list FYP evaluation criteria with the evidence for each.
3. THE Scope_Documents SHALL provide a demonstration script that runs from seeded data in about 15 minutes.
4. THE Scope_Documents SHALL list assumptions and constraints, including the open decisions in `ARCHITECTURE_DECISIONS.md`.
