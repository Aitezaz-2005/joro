# Requirements

Terms follow `GLOSSARY.md`. Scope boundaries follow `SCOPE.md`. Journeys are in `USER_JOURNEYS.md`. The EARS-format version used for the spec is `.kiro/specs/00-product-scope/requirements.md`.

Priority: **Must** = needed to prove the MVP claims. **Should** = in approved scope, cut first if time runs short. **Could** = only after everything else passes.

## 1. Product problem and MVP claim

Small community organizations manage members, events, money, and documents in chat groups and spreadsheets, with no role control, no payment evidence trail, and no reliable attendance check. Joro is one platform where each organization has an isolated workspace.

The MVP must prove seven things: multi-tenant organization isolation, organization-specific roles, membership management, event registration with QR attendance, basic financial records, secure document management, and auditability. Everything else is secondary.

## 2. Reduction decisions (why the MVP is feasible for one student)

1. `SCOPE.md` lists 16 in-scope items. They are ranked below. Must items form a vertical slice that demonstrates all seven claims. Should items are cut first.
2. Payments are manual proof plus administrator verification. No provider integration.
3. Finance is a cashbook, not accounting.
4. Dashboards are basic lists and counts, with Recharts used for one or two summary charts at most.
5. Public pages are read-only and minimal.
6. Every Must requirement has tests for the positive case, the negative case, authorization, and tenant isolation.

| # | `SCOPE.md` item | Priority | Claim proved |
|---|---|---|---|
| 1 | Authentication and profiles | Must | Foundation |
| 2 | Organization registration and approval | Must | Isolation, platform control |
| 3 | Multi-tenant workspaces | Must | Isolation |
| 4 | Organization Memberships | Must | Membership |
| 5 | Core-team invitations | Should | Roles |
| 6 | Permission catalog and roles | Must | Roles |
| 7 | Backend-enforced authorization | Must | Isolation, roles |
| 8 | Event creation, publication, registration | Must | Events |
| 9 | Free and manually verified paid registration | Must (free), Should (paid) | Events, finance |
| 10 | QR tickets and attendance | Must | Attendance |
| 11 | Cashbook with expense approval | Must | Finance |
| 12 | Secure documents | Must | Documents |
| 13 | Announcements | Could | None |
| 14 | Public organization and event pages | Should | Discovery |
| 15 | Basic dashboards | Should | Demonstration |
| 16 | Append-only audit logs | Must | Auditability |

Claim labels: Isolation = tenant isolation. Roles = organization-specific roles. Membership = membership management. Events and Attendance together = event registration with QR attendance. Finance = basic financial records. Documents = secure document management. Auditability = auditability. Foundation and Platform control are prerequisites, not claims.

Note for review: this ranking does not change the approved scope. It only orders delivery inside it. Moving paid registration and invitations to Should affects the stage order in `DEVELOPMENT_PLAN.md` (Stages 3 and 5). That is a proposal, not an applied change.

## 3. Functional requirements

IDs: R-ORG, R-MEM, R-ROLE, R-AUTH, R-EVT, R-PAY, R-ATT, R-FIN, R-DOC, R-ANN, R-PUB, R-DASH, R-AUD, R-ISO, R-TERM.

| ID | Requirement (EARS) | Priority |
|---|---|---|
| R-AUTH-1 | WHEN a user presents a request to a protected endpoint, THE API SHALL verify the Supabase JWT signature, expiry, audience, and issuer and reject failures with 401. | Must |
| R-AUTH-2 | THE API SHALL derive the user ID, organization, role, price, and payment status from the verified JWT, URL, and database only. | Must |
| R-AUTH-3 | WHEN a registered user edits a profile, THE API SHALL change only the caller's own profile. | Must |
| R-ORG-1 | WHEN a registered user submits an organization registration, THE API SHALL create an organization with status `pending` and make the submitter the Organization Owner. | Must |
| R-ORG-2 | WHEN a Platform Administrator approves, rejects, or suspends an organization, THE API SHALL record the status change and an Audit Log entry. | Must |
| R-ORG-3 | WHILE an organization is `pending`, `rejected`, or `suspended`, THE API SHALL deny operational actions and hide the public page. | Must |
| R-MEM-1 | WHEN a user requests to join an approved organization, THE API SHALL create an Organization Membership with status `pending`. | Must |
| R-MEM-2 | WHEN a user with `members.manage` approves, suspends, or removes a membership, THE API SHALL change status and write a membership history row and an Audit Log entry. | Must |
| R-MEM-3 | THE API SHALL allow one user to hold Organization Memberships in many organizations with separate roles. | Must |
| R-ROLE-1 | THE API SHALL define permissions in a fixed catalog and allow organizations to build roles only from it. | Must |
| R-ROLE-2 | WHEN a request lacks the required permission in the organization named in the URL, THE API SHALL deny it. | Must |
| R-ROLE-3 | THE API SHALL prevent anyone other than the Organization Owner from removing the Organization Owner. | Must |
| R-ROLE-4 | WHEN a user with `team.invite` sends a core-team invitation, THE API SHALL store only a hash of a single-use token with an expiry. | Should |
| R-EVT-1 | WHEN a user with `events.manage` creates an event, THE API SHALL store it as a draft within the URL's organization. | Must |
| R-EVT-2 | WHEN a user with `events.publish` publishes an event, THE API SHALL make it registrable and write an Audit Log entry. | Must |
| R-EVT-3 | WHEN an active member registers for a free published event with remaining capacity, THE API SHALL create a `confirmed` Event Registration and issue a Ticket. | Must |
| R-EVT-4 | IF an event is at capacity, THEN THE API SHALL reject new registrations, including concurrent ones, without exceeding capacity. | Must |
| R-EVT-5 | THE API SHALL allow at most one active Event Registration per user per event. | Must |
| R-PAY-1 | WHEN a user registers for a paid event, THE API SHALL read the price from the event, snapshot it, and set status `pending_payment`. | Should |
| R-PAY-2 | WHEN a user with `payments.verify` approves or rejects Payment Proof, THE API SHALL change status through a guarded transition and make repeat calls return the same result. | Should |
| R-PAY-3 | WHERE a development simulation provider is enabled, THE UI SHALL label every simulated payment "development simulation". | Could |
| R-ATT-1 | WHEN a Ticket is issued, THE API SHALL generate a 32-byte `secrets` token, store only its SHA-256 hash, and encode only the token in the QR code. | Must |
| R-ATT-2 | WHEN a user with `attendance.scan` scans a valid Ticket of that organization's event, THE API SHALL check in atomically and record history. | Must |
| R-ATT-3 | IF a Ticket was already used, is unknown, or belongs to another organization, THEN THE API SHALL reject the scan without a second check-in. | Must |
| R-ATT-4 | WHEN a user with `attendance.reverse` reverses a check-in, THE API SHALL record the reversal and an Audit Log entry. | Should |
| R-FIN-1 | WHEN a user with `finance.record` creates an income or expense, THE API SHALL store the amount as integer minor units with a currency code. | Must |
| R-FIN-2 | WHEN a user with `finance.approve_expense` approves an expense, THE API SHALL require that the approver differs from the creator. | Must |
| R-FIN-3 | WHEN a financial record needs correction, THE API SHALL create an Adjustment that references the original record. | Must |
| R-FIN-4 | THE UI SHALL label the calculated figure "cashbook balance". | Must |
| R-DOC-1 | WHEN a user uploads a document, THE API SHALL enforce a size cap, a MIME allowlist, a magic-byte check, and a random object key under `org/{organization_id}/`. | Must |
| R-DOC-2 | WHEN an authorized user requests a document, THE API SHALL return a signed URL that expires within 5 minutes. | Must |
| R-DOC-3 | IF a user lacks access to a document, THEN THE API SHALL return 404. | Must |
| R-ANN-1 | WHEN a user with `announcements.manage` posts an announcement, THE API SHALL store it for the organization and render it as plain text or sanitized Markdown. | Could |
| R-PUB-1 | THE API SHALL expose public pages only for approved organizations and published events. | Should |
| R-DASH-1 | THE UI SHALL provide a member, an organization, and a platform-administrator dashboard showing counts and recent items only. | Should |
| R-AUD-1 | WHEN a sensitive action listed in `SECURITY_BASELINE.md` section 4 completes, THE API SHALL append an Audit Log entry with actor, organization, action, target, time, and request ID. | Must |
| R-AUD-2 | IF an UPDATE or DELETE targets an Audit Log or financial record, THEN THE database SHALL reject it. | Must |
| R-ISO-1 | IF a request references an object in an organization other than the caller's resolved organization, THEN THE API SHALL return 404. | Must |
| R-ISO-2 | THE database SHALL enable and force Row Level Security on every tenant table. | Must |
| R-TERM-1 | THE System SHALL use the names in `GLOSSARY.md` for Platform Subscription, Organization Membership, and Event Registration in code, UI, and docs. | Must |

## 4. Non-functional requirements

| ID | Requirement | Measure |
|---|---|---|
| NFR-SEC-1 | Tenant isolation | 0 cross-organization reads or writes across the isolation test suite, which covers every endpoint |
| NFR-SEC-2 | Authorization on every route | A test fails if any route lacks an authorization dependency |
| NFR-SEC-3 | Secrets handling | gitleaks reports 0 findings. Service-role key absent from the frontend bundle |
| NFR-SEC-4 | Input validation | Every input schema uses `extra="forbid"`. Tests send `role`, `organization_id`, `status`, and each request fails with a 422 rejection |
| NFR-SEC-5 | Logging | Log capture tests find 0 tokens, passwords, or Authorization headers |
| NFR-PERF-1 | API response time | 95th percentile under 500 ms for list and detail endpoints at demo scale (about 5 organizations, 300 members each, local or demo hosting) |
| NFR-PERF-2 | Check-in time | Scan to result under 2 seconds on a typical mobile connection |
| NFR-CONC-1 | Concurrency | 50 parallel registrations on a capacity-10 event yield exactly 10 confirmed. 20 parallel scans of one ticket yield exactly 1 check-in |
| NFR-A11Y-1 | Accessibility | Keyboard operable primary flows. Automated accessibility checks show 0 critical violations on key pages |
| NFR-UX-1 | Responsive design | Event discovery, ticket view, and scan page usable at 360 px width |
| NFR-UX-2 | UI states | Each screen renders all 4 states (loading, empty, error, permission-denied), and a component test passes for each state |
| NFR-QUAL-1 | Quality gates | Frontend lint, TypeScript check, tests. Backend lint, type check, tests. Migration validation. CI green before stage review |
| NFR-QUAL-2 | Test coverage by scenario | Each Must requirement has at least 4 tests: 1 positive, 1 negative, 1 authorization, and 1 tenant-isolation. A traceability check fails if any kind is missing |
| NFR-DATA-1 | Data conventions | UUID external keys, UTC timestamps, money as integer minor units plus currency code, constraints and transactions for invariants. A schema review passes only if every table follows these conventions |
| NFR-DOC-1 | Documentation | Setup, architecture, security, and demonstration steps are reproducible from the repository. A fresh clone passes setup and the demonstration using only the documented steps |

## 5. Explicit exclusions

AI assistant, recommendation engine, multi-branch organizations, real-time chat, donations, fundraising, marketplace payment settlement, custom domains, merchandise, advanced accounting, offline QR synchronization, native mobile applications, real payment provider integration, Platform Subscription billing, bank reconciliation, identity or document verification, and formal privacy-law compliance certification. See the table in section 6.

## 6. Risk table: too large, legally sensitive, provider-dependent, or unsuitable

Reason categories: **Large** (too much work for one student), **Legal** (legally or regulatorily sensitive), **Provider** (depends on an external provider or credentials), **Unsuitable** (poor fit for an FYP or outside the product boundary).

| Item | Reason | Why | Recommended safe alternative |
|---|---|---|---|
| Real Easypaisa or other payment integration | Provider, Legal | Needs merchant credentials, provider approval, server verification, settlement, and financial regulation compliance | Manual Payment Proof plus verification. Optional development simulation, labeled as such. Document a future integration design only |
| Platform Subscription billing | Provider, Legal, Large | Needs payment provider, invoicing, taxes, dunning | Optional `platform_subscriptions` table placeholder with a manual status set by a Platform Administrator. No billing |
| Donations and fundraising | Legal, Provider | Charity and money-handling rules, payment provider, fraud risk | Exclude. Record external donations as plain income entries in the cashbook if needed |
| Accounting and bank reconciliation | Large, Unsuitable | Double-entry ledgers, reports, audit-grade controls, bank feeds | Cashbook with approvals and adjustments. Label "cashbook balance". State the limit in the report |
| AI assistant, recommendation engine | Large, Unsuitable | Data, evaluation, privacy, cost, and no link to the seven claims | Exclude. Mention as future work |
| Real-time chat | Large, Unsuitable | Messaging infrastructure, moderation, retention | Announcements only (Could) |
| Native mobile apps | Large | Separate toolchains and store review | Responsive web pages, mobile-first for tickets and scanning |
| Offline QR synchronization | Large | Conflict resolution and replay risk against the single-use guarantee | Online-only atomic check-in. Document the limit |
| Multi-branch organizations | Large | Hierarchical tenancy changes every policy and key | One organization is one tenant. Separate organizations for branches |
| Custom domains | Provider, Large | DNS, TLS certificates, per-tenant routing | Path-based public pages such as `/o/{slug}` |
| Merchandise | Large, Unsuitable | Inventory, shipping, payments | Exclude. A paid event can carry a price, nothing more |
| Personal-data and privacy-law compliance | Legal | Formal compliance needs legal review, retention, consent, and data-subject processes | Data minimization, no sensitive personal data, access controls, redacted logs, a short privacy notice, and a stated limit in the report. Claim no certification |
| ID or document verification (KYC, identity documents) | Legal, Provider | Sensitive data, third-party verification services | Platform Administrator reviews organization registration details manually. No identity documents are collected |
| Marketplace payment settlement | Provider, Legal | Money transmission rules, provider approval | Exclude |
| Email and SMS delivery | Provider | Deliverability, provider accounts, cost | In-app notifications and copyable invitation links. Supabase Auth email only where Auth requires it |
| Production-grade scale and uptime guarantees | Large, Unsuitable | Load testing, redundancy, operations | Demo-scale targets in NFR-PERF-1 |
| Full multilingual support | Large | Translation, right-to-left layout | English only. Keep strings centralized for later work |

## 7. Assumptions

1. One student delivers the MVP on a fixed academic timeline, with one supervisor review per stage.
2. Demo uses seeded organizations, with university-style names only in Demo Seed Data.
3. Users have a modern mobile or desktop browser and an internet connection.
4. Supabase hosted or local stack is available. The local stack needs Docker, which is not installed yet (`TECH_STACK_AUDIT.md`).
5. Event prices use one currency per organization, stored as minor units with a currency code.
6. Payments occur outside Joro (cash, bank transfer, wallet app). Joro stores proof and a verification decision only.
7. Platform Administrators are trusted and few.
8. Open decisions in `ARCHITECTURE_DECISIONS.md` are resolved before Stage 0 completes.

## 8. Constraints

1. Approved stack in the workspace rules. Items marked pending need approval before use.
2. Security rules in `SECURITY_BASELINE.md` apply to every change.
3. `ARCHITECTURE_DECISIONS.md` decisions are not changed here. Conflicts are listed in section 9.
4. No dependency is added without a stated purpose.
5. No application code is part of this specification.
6. Local Python 3.15 and Node 26 are not pinned versions. Pinning is an open decision.

## 9. Conflicts and flags with existing documents

| # | Observation | Action | Decision |
|---|---|---|---|
| 1 | `SCOPE.md` lists all 16 items as in scope. The workload is high for one student. | This document adds priorities only. No scope item is removed. Confirm the priorities | Confirmed by user. Priorities and Should-cut order (Could first, then Should) unchanged |
| 2 | `DEVELOPMENT_PLAN.md` places invitations in Stage 3 and paid registration in Stage 5. Priorities here mark both Should. | Stage order unchanged. Confirm whether Should items may slip | Confirmed by user. Should items may slip. Supervisor confirmation of cuttable Stage 3 and Stage 5 work is pending (external follow-up) |
| 3 | `SCOPE.md` allows a Platform Subscription "data model placeholder, if any". | Kept. This document recommends including only a minimal table or none | Confirmed by user (note only) |
| 4 | `ARCHITECTURE_DECISIONS.md` leaves seven decisions open (ADR-003, ADR-004, versions, library, host, layout). | Not changed. Requirements here assume Supabase SQL migrations and RLS-aware access only as proposed | Open. Needs ARCHITECTURE_DECISIONS.md decisions, which are not edited here |
| 5 | The permission names used here (for example `members.manage`, `team.invite`, `attendance.reverse`) extend the examples in ADR-002. | Final catalog is a Stage 1 deliverable and needs review | Confirmed by user (note only). Catalog is final in Stage 1 |
| 6 | `SECURITY_BASELINE.md` requires audit of "document access grant". Exact events audited for document reads are not defined. | Define in Stage 8 | Open. Resolved in Stage 8 and may need SECURITY_BASELINE.md or ARCHITECTURE_DECISIONS.md follow-up; no edit here |
| 7 | R-EVT-3 (Stage 4) requires a Ticket on free registration, while the plan places "QR ticket issuance after confirmation" in Stage 5. | Not changed. Confirm whether ticket issuance for free events moves into Stage 4, or the Stage 4 registration is `confirmed` without a Ticket until Stage 5 | Confirmed by user. Free registration is `confirmed` in Stage 4 and the Ticket is issued in Stage 5. DEVELOPMENT_PLAN.md is not edited. R-EVT-3 text is unchanged and still says a Ticket on free registration. Read it as satisfied when Stage 5 issues the Ticket |
| 8 | This document uses `payments.verify`, `attendance.scan`, `finance.approve_expense` as permission names. ADR-002 gives only examples. | Not changed. The final catalog is a Stage 1 deliverable | Confirmed by user (note only). Names stay provisional until the Stage 1 catalog |
| 9 | Priority Should for R-ROLE-4 (invitations) and R-PAY (paid registration) means Stage 3 and Stage 5 contain cuttable work. | Confirm with the supervisor before Stage 3 | Confirmed by user. Supervisor confirmation pending (external follow-up) |
| 10 | The simulated payment provider, labeled "development simulation" (R-PAY-3), is Could, yet `USER_JOURNEYS.md` J5 mentions it as an alternate. | Not changed. Journey wording stays "alternate". It is not a demonstration step | Confirmed by user (note only) |
| 11 | `SECURITY_BASELINE.md` line 58 contains "bank balance" in the sentence "The cashbook figure is not a verified bank balance." It is a prohibition, consistent with the naming rules. | Not changed. Protected document | Open. Would need a SECURITY_BASELINE.md edit, which is protected and not made |
| 12 | `SCOPE.md` Product section (approved text) and `.kiro/steering/product.md` list "society, club" as organization types in descriptive text. | Not changed. Approved text preserved. Treated as allowed descriptive use, not code or schema | Confirmed by user (note only) |
| 13 | `ARCHITECTURE_DECISIONS.md` ADR-007 says "Any simulated provider is flagged `development_simulation` and shown as such." The identifier uses an underscore, so the literal phrase "development simulation" is absent on that line. The meaning is consistent with the naming rules. | Not changed. Protected document | Open. Would need an ARCHITECTURE_DECISIONS.md edit, which is protected and not made |

## 10. Measurable acceptance criteria for the MVP

The MVP is accepted when all of these hold.

1. **Isolation.** With two seeded organizations, 100 percent of cross-organization requests in the isolation suite return 404 or 403 as specified, and RLS tests run as each role show no cross-organization rows.
2. **Roles.** A custom role with a subset of permissions can perform exactly the allowed actions. Each catalog permission has an allow test and a deny test.
3. **Membership.** Join, approve, suspend, and remove each work and each writes history and an Audit Log entry.
4. **Events and attendance.** NFR-CONC-1 passes. A ticket cannot be checked in twice. QR payload contains no personal data.
5. **Finance.** Money is stored as integer minor units. Creator cannot approve their own expense. UPDATE and DELETE on financial records fail at the database. The UI never says "bank balance".
6. **Documents.** Spoofed type, oversize file, and foreign-organization access are rejected. Signed URLs expire within 5 minutes.
7. **Audit.** Every action in `SECURITY_BASELINE.md` section 4 that is in the MVP produces an Audit Log entry. Audit UPDATE and DELETE fail.
8. **Quality.** All gates in NFR-QUAL-1 are green. gitleaks reports 0 findings. `npm audit` and `pip-audit` results are reviewed with exceptions documented.
9. **Demonstration.** The 15-minute script in `USER_JOURNEYS.md` runs end to end from seeded data.
10. **Terminology.** A repository search finds no "society", "club", or "bank balance" in code or schema outside Demo Seed Data. Simulated payments are labeled "development simulation".

## 11. FYP evaluation criteria

| Criterion | Evidence | Weight guide |
|---|---|---|
| Problem and scope clarity | This document set, exclusions table | 10 percent |
| Security and tenant isolation | Isolation and RLS tests, threat checklist results | 25 percent |
| Functional completeness of Must flows | Demonstration script, journey tests | 25 percent |
| Engineering quality | CI gates, test suite, migrations, code review | 20 percent |
| Auditability and data integrity | Audit log, append-only tests, adjustments | 10 percent |
| Documentation and honest limits | Setup guide, known limits, future work | 10 percent |

Weights are proposed guidance for self-assessment. The university's actual rubric takes precedence.

## 12. Known limits to state in the report

The cashbook balance is not a verified bank balance. Manual payment verification depends on administrator diligence. Development simulation is not a payment integration. No formal privacy-law compliance is claimed. Check-in requires connectivity.
