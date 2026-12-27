# Scope

## Product

Joro is a universal, multi-tenant community operations platform. An organization (society, club, NGO, volunteer group, sports or creative community, professional body) manages members, core teams, roles, events, attendance, basic finances, documents, and announcements. Universities are the first demonstration market, not a platform assumption. No university-specific terminology or logic in code or schema.

## FYP goal

Show that multiple independent organizations operate securely on one platform with isolated data, through real end-to-end workflows rather than many incomplete screens.

## In scope

1. User authentication and profiles
2. Organization registration and platform approval
3. Multi-tenant organization workspaces
4. Organization memberships (a user may belong to many organizations)
5. Core-team invitations
6. Fixed permission catalog and configurable organization roles
7. Backend-enforced authorization
8. Event creation, publication, and registration
9. Free events and manually verified paid registrations
10. Secure QR tickets and attendance
11. Basic income and expense records (cashbook) with one-step expense approval
12. Secure document upload and access
13. Announcements
14. Public organization and event pages
15. Basic member, organization, and platform-administrator dashboards
16. Append-only audit logs for sensitive actions

## Out of scope (needs a later approved spec)

AI assistant, recommendation engine, multi-branch organizations, real-time chat, donations, fundraising, marketplace payment settlement, custom domains, merchandise, advanced accounting, offline QR synchronization, native mobile applications.

## Boundaries

- **Finance:** an auditable organization cashbook, not accounting software. Supports income, expenses, receipts, approvals, adjustments. The calculated figure is labeled "cashbook balance" and never "bank balance" because no bank reconciliation exists.
- **Payments:** manual payment proof plus administrator verification. Any simulated provider is labeled "Development simulation" in UI and code. No Easypaisa integration is claimed. Real integration needs official merchant credentials, server-side verification, and provider-approved settlement.
- **Platform Subscription** (organization pays Joro) is a distinct concept from event payments. Only its data model placeholder, if any, is in scope. Billing is not.

## Terminology

| Term | Meaning |
|---|---|
| Platform Subscription | An organization pays Joro |
| Organization Membership | A user belongs to an organization |
| Event Registration | A user registers for an event |
| Core Team | Organization members with operational roles |
| Platform Administrator | Administrator of the SaaS platform |
| Organization Owner | Person controlling the organization workspace |
| Organization Administrator | Person managing daily operations |

## Definition of done for the FYP

Every in-scope item works end to end for a member, an organization administrator, and a platform administrator. Each has positive, negative, authorization, and tenant-isolation tests. A two-organization demonstration shows that neither can read or change the other's data.

## MVP reduction (added by spec 00-product-scope)

The approved content above is unchanged. The sections below add priorities, users, and exclusions detail.

### Problem statement
Small community organizations manage members, events, money, and documents in chat groups and spreadsheets, with no role control, no payment evidence trail, and no reliable attendance check. See `USER_JOURNEYS.md`.

### MVP claims
The MVP must prove: multi-tenant organization isolation, organization-specific roles, membership management, event registration with QR attendance, basic financial records, secure document management, and auditability.

### Delivery priority inside the approved scope
| Priority | In-scope items (numbers from the list above) |
|---|---|
| Must | 1, 2, 3, 4, 6, 7, 8, 9 (free registration), 10, 11, 12, 16 |
| Should | 5, 9 (paid registration), 14, 15 |
| Could | 13 |

Should items are cut before Must items. Could items start only after all Must items pass their tests. This ordering does not remove any approved scope item. Confirmation needed because it affects stage order in `DEVELOPMENT_PLAN.md`.

### Initial target users
Volunteer-run organizations of roughly 10 to 300 members with a core team of 3 to 15 people. University societies are the first demo market only. Personas and roles are in `USER_JOURNEYS.md`.

### Additional exclusions (beyond the out-of-scope list above)
Real payment provider integration, Platform Subscription billing, bank reconciliation, identity or document verification, formal privacy-law compliance certification, email and SMS delivery, multilingual support, production-scale uptime guarantees. Reasons and safe alternatives are in `REQUIREMENTS.md` section 6.

### Terminology resolution
Platform Subscription, Organization Membership, and Event Registration are three distinct entities and are never interchangeable. Definitions and naming rules for code, UI, and docs are in `GLOSSARY.md`.

### Related documents
`REQUIREMENTS.md` (functional and non-functional requirements, acceptance criteria, evaluation criteria), `GLOSSARY.md`, `USER_JOURNEYS.md`.
