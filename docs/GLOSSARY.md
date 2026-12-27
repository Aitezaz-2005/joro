# Glossary

Single source of terms for code, UI, and docs. If a term here conflicts with another document, this file and `SCOPE.md` win.

## Core terms

| Term | Definition |
|---|---|
| Joro | The multi-tenant community operations platform. |
| Organization | A tenant: an NGO, volunteer group, sports or creative community, or professional body. The tenant boundary is `organization_id`. |
| Platform Subscription | An organization pays Joro for use of the platform. Billing is out of scope. At most a data-model placeholder exists. |
| Organization Membership | A user belongs to an organization, with a status (pending, active, suspended, removed) and history. |
| Event Registration | A user registers for one event. Paid registrations require manual payment verification. |
| Core Team | Organization members who hold operational roles. |
| Organization Owner | The person controlling the organization workspace. Holds all permissions, cannot be removed by others. |
| Organization Administrator | A person managing daily operations through an organization role. |
| Platform Administrator | Administrator of the SaaS platform, identified by a database flag in `platform_admins`. |
| Member | A user with an active Organization Membership. |
| Attendee | A user with a confirmed Event Registration. |
| Role | A named set of catalog permissions, configured per organization. |
| Permission Catalog | The fixed list of permissions defined in code and seeded in the database. Organizations cannot add permissions. |
| Ticket | A QR credential issued for a confirmed Event Registration. |
| Ticket Token | A 32-byte random opaque value (`secrets`), stored only as a SHA-256 hash, carrying no personal data. |
| Check-in | A single atomic, single-use transition of a Ticket to used. |
| Cashbook | An auditable record of income, expenses, receipts, approvals, and adjustments for one organization. |
| Cashbook Balance | Sum of approved income minus approved expenses, with adjustments. Never a verified bank balance. |
| Adjustment | An append-only entry that corrects an earlier financial record by reference. |
| Payment Proof | A file or reference a member submits for manual verification. |
| Development Simulation | A simulated payment provider, labeled as such in UI and code. Not an integration. |
| Audit Log | Append-only record of sensitive actions. |
| Tenant Isolation | Data of one organization cannot be read or changed through another organization's context. |
| MVP | The FYP deliverable defined by the Must-priority requirements in `REQUIREMENTS.md`. |
| Demo Seed Data | Sample data for demonstration. The only place university-specific words may appear. |

## Distinct entities: Platform Subscription, Organization Membership, Event Registration

| Aspect | Platform Subscription | Organization Membership | Event Registration |
|---|---|---|---|
| Who relates to whom | Organization to Joro | User to organization | User to event |
| Money flows | Organization pays Joro | None in the MVP | User pays the organization (manual verification) |
| MVP status | Out of scope (placeholder at most) | In scope | In scope |
| Table name (if present) | `platform_subscriptions` | `organization_memberships` | `event_registrations` |
| Example status values | `trial`, `active`, `lapsed` | `pending`, `active`, `suspended`, `removed` | `pending_payment`, `confirmed`, `cancelled`, `rejected` |

### Naming rules
1. The three terms are never interchangeable. Do not write "subscription" for a membership or "membership" for a registration or subscription.
2. Code: use `platform_subscription`, `organization_membership`, `event_registration` (snake_case in Python and SQL), `PlatformSubscription`, `OrganizationMembership`, `EventRegistration` (PascalCase), and `platformSubscription` and similar in TypeScript variables.
3. Never reuse one table or enum for two of these concepts. Membership fees, if ever added, do not use Platform Subscription tables.
4. UI labels: "Platform Subscription" (organization billing screens only), "Membership" or "Organization Membership", "Registration" or "Event Registration". Do not use "Subscribe" for membership or registration actions. Use "Join organization" and "Register for event".
5. Docs: first use of each term in a document uses the full form. Later uses may use the short UI form.
6. API paths: `/organizations/{organization_id}/memberships`, `/organizations/{organization_id}/events/{event_id}/registrations`. Subscriptions, if added later, live under `/platform/subscriptions`.

## Other naming rules
- Say "organization", not "society" or "club", in code, schema, UI, and docs. University words appear only in Demo Seed Data.
- Say "cashbook balance", never "bank balance".
- Label simulated payments "development simulation". Never claim an Easypaisa integration.
