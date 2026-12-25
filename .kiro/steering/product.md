# Joro Product

Joro is a universal, multi-tenant community operations platform for final-year project (FYP) demonstration. Organizations (societies, clubs, NGOs, volunteer groups, sports and creative communities, professional bodies) manage members, core teams, roles, events, attendance, basic finances, documents, and announcements.

- Keep everything organization-based. No university-specific terms or logic in code or schema. University societies are the first demo market only.
- Goal: show independent organizations operating securely on one platform with isolated data, through real end-to-end workflows, not many incomplete screens.
- Full detail: `docs/SCOPE.md`, `docs/ARCHITECTURE_DECISIONS.md`, `docs/DEVELOPMENT_PLAN.md`.

## In scope
Authentication and profiles. Organization registration and platform approval. Multi-tenant workspaces. Organization memberships. Core-team invitations. Fixed permission catalog with configurable organization roles. Backend-enforced authorization. Event creation, publication, registration. Free events and manually verified paid registrations. Secure QR tickets and attendance. Basic income and expense records with one-step expense approval. Secure document upload and access. Announcements. Public organization and event pages. Basic member, organization, and platform-admin dashboards. Append-only audit logs.

## Out of scope (unless a later approved spec adds them)
AI assistant, recommendation engine, multi-branch organizations, real-time chat, donations, fundraising, marketplace payment settlement, custom domains, merchandise, advanced accounting, offline QR synchronization, native mobile apps.

## Boundaries
- Finance is an auditable cashbook, not accounting software. Never call the figure a verified bank balance.
- Payments are manual proof plus administrator verification. Label any simulated provider "development simulation". Never claim an Easypaisa integration.

## UI
Simple, clean, memorable, responsive, accessible, consistent for members and admins, mobile-friendly for event discovery, tickets, and QR attendance. Avoid crowded dashboards, excess cards, gradients, ERP styling, large animations, hidden primary actions, inconsistent navigation.

## Process
Inspect the repo before changing code. Do not overwrite working functionality. Ask before changing an approved architectural decision. For each feature: requirements, authorization and isolation rules, constraints and migrations, backend, frontend (loading, empty, error, permission-denied states), positive and negative tests, docs, validation. Stop when approved scope is complete. Do not add dependencies without explaining their purpose.
