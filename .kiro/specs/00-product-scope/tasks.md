# Implementation Plan: 00-product-scope

## Overview

This spec is documentation only. The tasks verify the four scope documents (`docs/SCOPE.md`, `docs/REQUIREMENTS.md`, `docs/GLOSSARY.md`, `docs/USER_JOURNEYS.md`) against the CHK-* checks defined in `design.md`, fix any violations in those four documents, add design flags 7 to 10 to `docs/REQUIREMENTS.md` section 9, record the user's confirmation of priorities and flags, and finish with a consistency review.

Constraints for every task:
- No application code, scripts, or dependencies are added.
- `docs/ARCHITECTURE_DECISIONS.md`, `docs/DEVELOPMENT_PLAN.md`, and `docs/SECURITY_BASELINE.md` are not edited. Conflicts with them go into the flags table.
- Approved text in `docs/SCOPE.md` is preserved. New content goes in the "MVP reduction" section.
- Checks run as repository searches and table reads (for example `git diff` and ripgrep). Each check passes when its violation list is empty. Fixes follow the Error Handling table in `design.md`.
- When a defect needs a scope or architectural decision, stop and ask the user.

## Tasks

- [x] 1. Verify the baseline and record design flags
  - [x] 1.1 Run CHK-BASELINE and CHK-SECTIONS
    - Use `git diff` to confirm `docs/SCOPE.md` changed only by appended text, and that `docs/ARCHITECTURE_DECISIONS.md`, `docs/DEVELOPMENT_PLAN.md`, and `docs/SECURITY_BASELINE.md` are unchanged.
    - Confirm required headings exist: problem statement, target users, personas, roles (`docs/USER_JOURNEYS.md`); naming rules (`docs/GLOSSARY.md`); sections 1 to 12 (`docs/REQUIREMENTS.md`); "MVP reduction" (`docs/SCOPE.md`).
    - Confirm `docs/GLOSSARY.md` has the comparison table for Platform Subscription, Organization Membership, and Event Registration, and `docs/REQUIREMENTS.md` has the known-limits section 12.
    - Fix any missing section or any altered approved text per the Error Handling table.
    - _Requirements: 1.1, 1.3, 1.5, 2.1, 2.2, 12.4, 14.1, 14.2, 14.4_

  - [x] 1.2 Add flags 7 to 10 to `docs/REQUIREMENTS.md` section 9
    - Append rows 7 to 10 from `design.md` ("Flags this design adds") to the flags table, keeping the `#`, Observation, Action columns.
    - Flag 7: R-EVT-3 ticket on free registration (Stage 4) versus ticket issuance in Stage 5.
    - Flag 8: permission names `payments.verify`, `attendance.scan`, `finance.approve_expense` are provisional until the Stage 1 catalog.
    - Flag 9: Should priority for R-ROLE-4 and paid registration makes Stage 3 and Stage 5 work cuttable.
    - Flag 10: the development simulation provider (R-PAY-3) is Could and stays an alternate in J5, not a demonstration step.
    - Each Action must say "confirm" or "not changed". It must not say to edit an approved decision.
    - _Requirements: 1.5, 2.5_

- [x] 2. Verify the requirements tables in `docs/REQUIREMENTS.md`
  - [x] 2.1 Run CHK-PRIORITY
    - **Property 1: Every scope item has exactly one valid priority**
    - Parse the 16-row priority table in section 2 and the "Delivery priority" table in `docs/SCOPE.md`.
    - Each Priority is one of Must, Should, Could (item 9 may read `Must (free), Should (paid)`), and both documents agree.
    - Fix mismatches in `docs/SCOPE.md` to mirror `docs/REQUIREMENTS.md`.
    - **Validates: Requirements 1.2**

  - [x] 2.2 Run CHK-CLAIM
    - **Property 2: Every Must item maps to an MVP claim**
    - For each Must row, the Claim proved cell names one of the seven MVP claims, or `Foundation` or `Platform control`.
    - The union of claims over Must rows covers all seven MVP claims.
    - Do not demote an item without user approval.
    - **Validates: Requirements 1.4**

  - [x] 2.3 Run CHK-RID
    - **Property 3: Functional requirements are well-formed and traceable**
    - In section 3, each ID matches `R-(AUTH|ORG|MEM|ROLE|EVT|PAY|ATT|FIN|DOC|ANN|PUB|DASH|AUD|ISO|TERM)-n`, is unique, has `SHALL` in its text, and has a priority.
    - Each area prefix maps to a scope item and a stage in the design stage mapping.
    - Each R-ID or area cited in `docs/USER_JOURNEYS.md` exists in section 3.
    - Renumber only new IDs. Never reuse a retired ID.
    - **Validates: Requirements 3.1, 3.2, 3.3, 4.1, 5.3, 6.2, 7.2, 8.2, 9.1, 10.1, 11.1**

  - [x] 2.4 Run CHK-RISK
    - **Property 4: Risk table rows are complete**
    - In section 6, each Reason cell uses only Large, Legal, Provider, Unsuitable (at least one), and each safe alternative is non-empty.
    - The table has a row for each item in Requirement 12.2: real payment integration, Platform Subscription billing, donations and fundraising, accounting and bank reconciliation, AI, chat, native apps, offline QR synchronization, multi-branch organizations, custom domains, merchandise, personal-data and privacy compliance, ID or document verification.
    - **Validates: Requirements 12.1, 12.2**

  - [x] 2.5 Run CHK-NFR
    - **Property 7: Non-functional requirements are measurable**
    - In section 4, each Measure cell contains a digit, a zero-findings statement, or a pass-condition word (`green`, `passes`, `fails`, `yields`, `exactly`).
    - Replace vague measures such as "fast" or "robust" with a number or pass condition.
    - Confirm the measures cover performance, scan time, 360 px width, four screen states, CI gates, and the four test kinds per Must requirement.
    - **Validates: Requirements 13.1, 13.2, 13.3, 13.4, 13.5, 13.6**

- [x] 3. Checkpoint - Review table checks
  - Ensure all checks so far return an empty violation list, ask the user if questions arise.

- [x] 4. Verify cross-document consistency
  - [x] 4.1 Run CHK-JOURNEY
    - **Property 8: Journeys and demonstration order are consistent**
    - Each journey ID in the "Demonstration order" paragraph of `docs/USER_JOURNEYS.md` has a heading `### J<n>. <title> (R-<AREA>)`.
    - Each cited area prefix exists in `docs/REQUIREMENTS.md` section 3.
    - The order starts with J11 and names J11, J1, J3, J4, J5, J6, J7, J8, J10.
    - **Validates: Requirements 14.3**

  - [x] 4.2 Run CHK-GLOSSARY
    - **Property 9: Terminology definitions are single-sourced**
    - Each term in the `docs/GLOSSARY.md` core terms table appears once.
    - Platform Subscription, Organization Membership, and Event Registration are defined only in `docs/GLOSSARY.md`.
    - Search the four documents for `subscription` used to mean membership or registration, and fix each hit by linking to the glossary term.
    - **Validates: Requirements 2.1, 2.2**

  - [x] 4.3 Run CHK-TERMS
    - **Property 5: Banned terms do not appear outside allowed contexts**
    - Search for `\b(society|club)\b` and `bank balance` (case-insensitive) in the repository.
    - Allowed hits: quoted prohibitions in naming rules, Demo Seed Data, first-demo-market persona or journey text, and source document titles. Record the allowlist as a short list in the review notes.
    - Replace other hits with "organization" or "cashbook balance". Do not edit the three protected documents. Report any hit in them as a flag.
    - **Validates: Requirements 2.3, 2.4**

  - [x] 4.4 Run CHK-HONEST
    - **Property 6: Simulation and provider claims are honest**
    - Search for `simulat`, `Easypaisa`, and `certif`. Each simulated provider mention carries "development simulation" on the same line or heading.
    - Each `Easypaisa` mention is a negation, limitation, or future-work statement. Any privacy mention states that no compliance or certification is claimed.
    - **Validates: Requirements 2.5, 12.3**

- [x] 5. Confirm priorities and flags with the user
  - [x] 5.1 Record the user's decisions on priorities and flags 1 to 10
    - Present the 16-row priority table, the Should-cut order, and flags 1 to 10 to the user, and ask for approval or changes.
    - Record the outcome in `docs/REQUIREMENTS.md` section 9 as a "Decision" note per flag (confirmed, changed, or still open), and mirror any priority change in `docs/SCOPE.md`.
    - If the user changes a priority, rerun CHK-PRIORITY and CHK-CLAIM.
    - If a flag needs a change to `docs/ARCHITECTURE_DECISIONS.md` or `docs/DEVELOPMENT_PLAN.md`, record it as open and do not edit those files.
    - _Requirements: 1.2, 1.4, 1.5, 12.1_

- [x] 6. Final consistency review
  - [x] 6.1 Review the four documents against the exit criteria
    - Rerun every CHK-* check once more after the fixes. All violation lists must be empty.
    - Confirm `git status` shows changes only in `docs/SCOPE.md`, `docs/REQUIREMENTS.md`, `docs/GLOSSARY.md`, `docs/USER_JOURNEYS.md`, and `.kiro/specs/00-product-scope/`.
    - Confirm `.kiro/specs/00-product-scope/requirements.md` still summarizes `docs/REQUIREMENTS.md` with no divergent priority or term.
    - Confirm each fact has one owner per the Ownership of facts table, and replace any duplicate copy with a link.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 2.2, 2.3, 2.4, 2.5, 12.1, 12.2, 12.3, 12.4, 13.1, 14.1, 14.2, 14.3, 14.4_

- [x] 7. Final checkpoint - Ensure all checks pass
  - Ensure all checks pass and the user has reviewed the flags table, ask the user if questions arise.

## Notes

- All tasks are documentation work. No task adds code, scripts, or dependencies.
- The checks are exhaustive table and repository searches, not randomized property tests, as described in the Testing Strategy of `design.md`.
- Behavioral requirements (isolation, atomic check-in, RLS, concurrency) are tested in later feature specs, where each R-ID gets positive, negative, authorization, and isolation tests.
- Tasks that may edit the same document are placed in separate waves.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["2.1", "4.2"] },
    { "id": 3, "tasks": ["2.2"] },
    { "id": 4, "tasks": ["2.3"] },
    { "id": 5, "tasks": ["2.4"] },
    { "id": 6, "tasks": ["2.5"] },
    { "id": 7, "tasks": ["4.1"] },
    { "id": 8, "tasks": ["4.3"] },
    { "id": 9, "tasks": ["4.4"] },
    { "id": 10, "tasks": ["5.1"] },
    { "id": 11, "tasks": ["6.1"] }
  ]
}
```
