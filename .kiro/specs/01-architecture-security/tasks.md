# Implementation Plan: Architecture and Security (01-architecture-security)

## Overview

This spec is design and documentation only. These tasks review, verify, and correct the six documents in `d:\fyp\docs` against `requirements.md`. They record every pending decision for the user to confirm, add a traceability table, and add an implementation-handoff checklist. No task creates application code, migrations, tests, or dependencies. The work stops when the documents are consistent and the handoff checklist exists.

Documents under review: `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `RBAC_MATRIX.md`, `API_PLAN.md`, `THREAT_MODEL.md`, `STORAGE_SECURITY.md`. Property tests and unit tests from the design are not tasks here. They belong to the implementation specs listed in task 7.

## Tasks

- [x] 1. Verify permission codes and fix Requirement 8.8
  - [x] 1.1 Extract the permission catalog from `docs/RBAC_MATRIX.md`
    - List every code once in a scratch list (for example in the task notes), including `audit.view`
    - _Requirements: 17.1, 6.1_

  - [x] 1.2 Check permission codes named in `requirements.md` and `design.md` against the catalog
    - Codes to check: `attendance.scan`, `payments.verify`, `finance.adjust`, `events.manage`
    - Record each code that is missing or spelled differently, then correct the spec file or `RBAC_MATRIX.md`
    - _Requirements: 17.1, 17.5, 17.6_

  - [x] 1.3 Add the exact audit-view permission code to Requirement 8.8
    - Edit `requirements.md` criterion 8.8 to read "holding `audit.view`" in place of "the audit-view permission"
    - Confirm `audit.view` is granted to Owner and Administrator templates only, as in the matrix
    - _Requirements: 8.8_

  - [x] 1.4 Check every permission code in `API_PLAN.md` against the catalog
    - Each endpoint row must use a code that exists in `RBAC_MATRIX.md`
    - Fix mismatches in `API_PLAN.md`
    - _Requirements: 17.5, 4.11_

- [x] 2. Verify `ARCHITECTURE.md` against the requirements
  - [x] 2.1 Check topics 1 to 4 (authentication, JWT, tenant resolution, authorization)
    - Confirm bearer-only auth, no cookies, exact CORS, JWT checks and 401 rules, path-only organization, 404 versus 403 rules, `extra="forbid"` field list
    - Fix wording differences with Requirements 1 to 4
    - _Requirements: 1.1-1.7, 2.1-2.8, 3.1-3.9, 4.1-4.11_

  - [x] 2.2 Check topics 5 to 7 (RLS, role resolution, private files)
    - Confirm the four `app.*` helper functions, `SET LOCAL ROLE` approach, no grants to `anon` and `authenticated`, escalation rules, 300 second signed URL cap
    - _Requirements: 5.1-5.10, 6.1-6.12, 7.1-7.13_

  - [x] 2.3 Check topics 8 to 11 (audit, adjustment, QR, payments)
    - Confirm same-transaction audit with fail closed, metadata allowlist, cashbook balance formula, token generation and hashing, status codes `ticket_already_used`, `ticket_not_valid`, `payment_already_decided`, `self_approval_not_allowed`, `event_full`, `already_registered`
    - _Requirements: 8.1-8.8, 9.1-9.11, 10.1-10.14, 11.1-11.15_

  - [x] 2.4 Check topics 12 to 15 (environments, errors, logging, backup)
    - Confirm the section 15 status table lists 401, 403, 404, 409, 413, 415, 422, 429, 500, 503, the envelope includes the request ID, redaction list matches Requirement 14.3, backup assumptions and restore drill are stated
    - Confirm design references such as "ARCHITECTURE s3 to s17" point to the right section numbers; correct `design.md` if section numbers differ
    - _Requirements: 12.1-12.7, 13.1-13.8, 14.1-14.7, 15.1-15.5_

  - [x] 2.5 Check terminology and scope statements across all six documents
    - Search for "society", "club", "bank balance", and "Easypaisa" and confirm each is absent or used only as a demo-data note or a disclaimer
    - Confirm simulated payment text says "development simulation"
    - Confirm new dependencies are listed with purpose and approval status
    - _Requirements: 19.3, 19.5, 19.6, 11.15, 16.4_

- [x] 3. Verify `DATABASE_SCHEMA.md`
  - [x] 3.1 Confirm the table list matches Requirement 16.1
    - Exactly 21 tables with the names given, no extra and no missing
    - _Requirements: 16.1_

  - [x] 3.2 Confirm each table has the nine required attributes
    - Purpose, primary key, organization ownership, foreign keys, constraints, indexes, deletion policy, RLS intent, audit
    - Add missing entries
    - _Requirements: 16.2_

  - [x] 3.3 Confirm invariants are specified
    - UUID keys, UTC timestamps, `bigint` money plus currency, composite foreign keys, single owner, one active registration per user and event, partial unique index on check-ins, capacity under row lock, unique `source_payment_intent_id`, hashed single-use invitation token, immutable ledger and audit tables, `seq` column on `audit_logs`, price and capacity lock after registrations exist, no hard delete of financial or audit rows
    - _Requirements: 5.5, 5.9, 6.10, 8.6, 9.1, 9.2, 10.9, 11.3, 16.3, 16.5, 16.6, 16.11, 16.12_

  - [x] 3.4 Confirm seed policy
    - `permissions` and `organization_categories` seeded by migration, demo data in a separate command
    - _Requirements: 16.10, 6.1_

- [x] 4. Verify `API_PLAN.md`, `STORAGE_SECURITY.md`, and `THREAT_MODEL.md`
  - [x] 4.1 Check `API_PLAN.md` structure
    - Each endpoint lists access dependency, permission, errors, and audit action
    - No update or delete endpoint for `financial_transactions` or `audit_logs`
    - Every `/platform` route requires the Platform Administrator flag
    - _Requirements: 4.1, 4.4, 4.10, 4.11_

  - [x] 4.2 Check `STORAGE_SECURITY.md`
    - Private buckets with no `anon` or `authenticated` policy, upload through the adapter, MIME allowlist plus magic bytes, random keys, 413 and 415 codes, 300 second cap, 404 on denial, payment proof access rule, size caps shown as S-1
    - _Requirements: 7.1-7.13_

  - [x] 4.3 Check the negative case catalogue in `THREAT_MODEL.md`
    - Confirm NA-01 to NA-55 are all present, each with setup, request, and expected result, and no number is duplicated or skipped
    - Confirm range groupings match Requirement 18.2 to 18.10
    - Fix any case that sits in the wrong group
    - _Requirements: 18.1-18.10_

  - [x] 4.4 Check threats and residual risks in `THREAT_MODEL.md`
    - Confirm browser token storage and XSS, signed URL lifetime, no malware scanning, manual verification diligence, and superuser bypass of RLS are listed
    - _Requirements: 18.12_

- [x] 5. Checkpoint - Consistency review of documents
  - Ensure every correction made in tasks 1 to 4 is saved in the documents, and ask the user if questions arise.

- [x] 6. Record pending decisions for user confirmation
  - [x] 6.1 Create a decision register section in `docs/ARCHITECTURE_DECISIONS.md` for P-1 to P-9
    - One row per decision: ID, question, recommended option, alternatives, effect if rejected, status `PENDING`
    - Items: P-1 migrations, P-2 `SET LOCAL` RLS context and asyncpg without prepared statements, P-3 JWKS or shared secret, P-4 rate limiting, P-5 error tracking, P-6 check-in window, P-7 confirmed email requirement, P-8 version pins and component library and Python host and monorepo layout, P-9 staging environment
    - Do not mark any item approved
    - _Requirements: 19.2, 2.8, 10.13, 10.14, 12.7, 14.7_

  - [x] 6.2 Add rows for D-01, D-03, D-06, D-07, S-1, S-2 to the same register
    - D-01 platform admin flag on `profiles`, D-03 history through `audit_logs`, D-06 join rejection stored as `removed`, D-07 income counts without approval, S-1 upload size caps, S-2 ticket rotation on each show
    - Add D-02 (ticket hash on `event_registrations`), which Requirement 16.8 marks as pending
    - _Requirements: 19.2, 16.7, 16.8, 16.9, 8.7, 9.10, 7.13, 10.4_

  - [x] 6.3 Reconcile the register with `design.md`
    - The "Pending Decisions" table in `design.md` and the register must list the same IDs
    - Add D-02 to the design table if missing
    - Every document that relies on a pending item must mark it PENDING
    - _Requirements: 19.2_

  - [x] 6.4 Present the register to the user for confirmation
    - Summarize the 16 items in the chat with recommendations and ask which to approve
    - Update status to `APPROVED` or `CHANGED` only after the user answers
    - _Requirements: 19.2_

- [x] 7. Add traceability and the implementation handoff
  - [x] 7.1 Add a traceability table to `docs/THREAT_MODEL.md` (new section) or a new `docs/TRACEABILITY.md`
    - Columns: requirement number, topic, document and section that satisfies it, NA cases that test it
    - One row per requirement group at minimum (1 to 19), with sub-criteria listed where an NA case maps to a specific one
    - Example mappings to confirm: Requirement 3 to NA-01 to NA-04, Requirement 10 to NA-19 to NA-24, Requirement 11 to NA-25 to NA-31, Requirement 7 to NA-32 to NA-40, Requirements 5 and 9 to NA-41 to NA-46 and NA-52 to NA-53
    - _Requirements: 18.1, 18.11, 19.2_

  - [x] 7.2 Check traceability for gaps
    - Every requirement 1 to 19 has at least one document location
    - Every NA case maps to at least one requirement
    - Requirements without an NA case are listed with the reason, for example documentation-only criteria
    - _Requirements: 18.1-18.11_

  - [x] 7.3 Add an implementation-handoff checklist
    - Create `docs/IMPLEMENTATION_HANDOFF.md` with a checklist that maps later specs to the work they will implement
    - Include at least: repository and CI setup (Stage 0, quality gates, `.env.example`, secret scanning, dependency review), database migrations and RLS and seeds, authentication and JWT verification, tenant resolution and authorization dependencies and route-table test, roles and permissions, audit service, events and registrations, payments and ledger, tickets and check-in, documents and storage, logging and error handling, backup runbook
    - For each item: owning later spec (placeholder name allowed), requirements covered, NA cases to automate, blocking pending decisions
    - Each checklist item starts unchecked
    - _Requirements: 19.1, 19.3, 19.4, 18.11_

  - [x] 7.4 Add the quality-gate and performance statements to the handoff
    - List the gates from Requirement 19.3 and the targets NFR-PERF-1 (500 ms p95) and NFR-PERF-2 (2 seconds)
    - State that no code, migration, or dependency is created by this spec
    - _Requirements: 19.1, 19.3, 19.4, 19.5_

- [x] 8. Final checkpoint - Spec complete, stop before implementation
  - Confirm all six documents, the decision register, the traceability table, and the handoff checklist are saved. Run `validate_spec_format` on `requirements.md` and `design.md` after the 8.8 edit. Report open pending decisions to the user and ask if questions arise. Do not begin implementation.

## Notes

- Nothing in this plan writes application code, migrations, or tests. The design's correctness properties (1 to 18) are carried into the handoff checklist for the implementation specs.
- No sub-task is optional, because every task is documentation review or authoring.
- Task 6.4 needs user input. Status values change only after the user answers.
- Each task cites granular criteria for traceability. Adjust the cited criteria if task 1 or 2 changes numbering.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "3.1", "4.3"] },
    { "id": 1, "tasks": ["1.2", "1.3", "1.4", "3.2", "4.2", "4.4"] },
    { "id": 2, "tasks": ["2.1", "3.3", "4.1"] },
    { "id": 3, "tasks": ["2.2", "3.4"] },
    { "id": 4, "tasks": ["2.3"] },
    { "id": 5, "tasks": ["2.4"] },
    { "id": 6, "tasks": ["2.5"] },
    { "id": 7, "tasks": ["6.1"] },
    { "id": 8, "tasks": ["6.2"] },
    { "id": 9, "tasks": ["6.3"] },
    { "id": 10, "tasks": ["6.4", "7.1"] },
    { "id": 11, "tasks": ["7.2", "7.3"] },
    { "id": 12, "tasks": ["7.4"] }
  ]
}
```
