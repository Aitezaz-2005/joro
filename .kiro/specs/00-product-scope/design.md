# Design Document

## Overview

Spec `00-product-scope` produces documentation only. No application code, schema, or dependency is added. The deliverable is a consistent set of four documents in `docs/` that reduce the Joro product vision to an MVP one student can finish and demonstrate:

| Document | Purpose |
|---|---|
| `docs/SCOPE.md` | Approved scope, exclusions, boundaries, delivery priority |
| `docs/REQUIREMENTS.md` | Prioritized functional and non-functional requirements, exclusions risk table, acceptance and evaluation criteria |
| `docs/GLOSSARY.md` | Single source of terms and naming rules |
| `docs/USER_JOURNEYS.md` | Problem statement, personas, roles, journeys J1 to J11, demonstration order |

This design describes how those documents are structured, who owns each fact, how requirements trace to MVP claims, journeys, and development stages, and how a reader or script verifies that the set is consistent. The EARS-form requirements for this spec are in `.kiro/specs/00-product-scope/requirements.md`. They are a summary of `docs/REQUIREMENTS.md`, which holds the detail.

### Design decisions

| Decision | Rationale |
|---|---|
| Priorities (Must, Should, Could) are added to `SCOPE.md` as an appended section, not by editing the approved list. | Requirement 1.3 requires the earlier approved content to be preserved. Priorities only order delivery. |
| Each fact has one owning document. Other documents link to it. | Prevents drift between copies of the same table. |
| Requirement IDs (`R-<AREA>-<n>`) are the join key between requirements, journeys, stages, and later specs. | Traceability can be checked by text search. |
| Conflicts with existing documents are listed in a flags table and never resolved by editing the other document. | Approved architectural decisions in `ARCHITECTURE_DECISIONS.md` stay unchanged (Requirement 1.5). |
| Verification is by repository search and table parsing. | The deliverable is Markdown, so checks need no application runtime. |

### Research summary

No external research is needed. The design draws only on the existing repository documents: `SCOPE.md`, `REQUIREMENTS.md`, `GLOSSARY.md`, `USER_JOURNEYS.md`, `DEVELOPMENT_PLAN.md`, `ARCHITECTURE_DECISIONS.md`, `SECURITY_BASELINE.md`, and the workspace rules (terminology, tech, security, product).

## Architecture

### Document ownership and dependency

Arrows mean "relies on and links to".

```mermaid
flowchart TD
    G[GLOSSARY.md<br/>terms and naming rules]
    S[SCOPE.md<br/>scope, exclusions, priority]
    R[REQUIREMENTS.md<br/>R-IDs, NFRs, acceptance, risks]
    J[USER_JOURNEYS.md<br/>personas, roles, J1-J11]
    D[DEVELOPMENT_PLAN.md<br/>Stages 0-9, not edited]
    A[ARCHITECTURE_DECISIONS.md<br/>not edited]
    B[SECURITY_BASELINE.md<br/>not edited]
    E[specs/00-product-scope/requirements.md<br/>EARS summary]

    R --> G
    R --> S
    J --> G
    J --> R
    S --> G
    E --> R
    R -. flags only .-> D
    R -. flags only .-> A
    R --> B
```

Rule: documents above the dotted lines are edited by this spec. `DEVELOPMENT_PLAN.md`, `ARCHITECTURE_DECISIONS.md`, and `SECURITY_BASELINE.md` are read-only inputs. Where a requirement conflicts with them, the conflict goes into the flags table in `REQUIREMENTS.md` section 9.

### Ownership of facts

| Fact | Owner | Others may |
|---|---|---|
| Term definitions, naming rules | `GLOSSARY.md` | Reference only |
| In-scope list, out-of-scope list, boundaries | `SCOPE.md` | Reference only |
| Priority per scope item, MVP claims | `REQUIREMENTS.md` section 2 (mirrored in `SCOPE.md` "MVP reduction") | Mirror, never diverge |
| R-IDs and EARS text | `REQUIREMENTS.md` section 3 | Cite by ID |
| Exclusions with reason and safe alternative | `REQUIREMENTS.md` section 6 | Summarize |
| Personas, roles, journeys, demo order | `USER_JOURNEYS.md` | Cite by `J<n>` |
| Stage order | `DEVELOPMENT_PLAN.md` | Map to it, never edit it |

### Traceability chain

```mermaid
flowchart LR
    C[MVP claim<br/>7 claims] --> I[Scope item<br/>1-16]
    I --> RID[R-ID<br/>functional requirement]
    RID --> JN[Journey J1-J11]
    RID --> ST[Stage 0-9]
    RID --> T[Test scenarios<br/>positive, negative,<br/>authorization, isolation]
    RID --> AC[Acceptance criterion 1-10]
```

Every Must scope item maps to at least one claim. Every R-ID maps to a scope item (by area prefix), a priority, and a stage. Journeys cite R-IDs by area prefix (for example J5 cites R-PAY).

### Stage mapping (proposed, no edit to the plan)

| R-ID area | Stage in `DEVELOPMENT_PLAN.md` | Note |
|---|---|---|
| R-AUTH | 0 and 1 | JWT verification dependency in Stage 0, profiles in Stage 1 |
| R-ISO, R-AUD, R-ROLE-1 to 3 | 1 | Tenancy core, permission catalog, append-only audit log |
| R-ORG, R-PUB (organization page) | 2 | |
| R-MEM, R-ROLE-4, R-DASH (member) | 3 | R-ROLE-4 is Should |
| R-EVT, R-PUB (event pages) | 4 | |
| R-PAY, R-ATT-1 | 5 | See flag 7 for R-EVT-3 and R-ATT-1 |
| R-ATT-2 to 4 | 6 | |
| R-FIN | 7 | |
| R-DOC, R-ANN | 8 | R-ANN is Could |
| R-DASH (organization, platform), NFR checks | 2 and 9 | Basic lists in earlier stages, polish in Stage 9 |
| R-TERM | all | Checked at every stage review |

### Flags this design adds

These extend the flags table in `REQUIREMENTS.md` section 9. They are observations, not changes.

| # | Observation | Action |
|---|---|---|
| 7 | R-EVT-3 (Stage 4) requires a Ticket on free registration, while the plan places "QR ticket issuance after confirmation" in Stage 5. | Not changed. Confirm whether ticket issuance for free events moves into Stage 4 or the Stage 4 registration is `confirmed` without a Ticket until Stage 5. |
| 8 | `REQUIREMENTS.md` uses `payments.verify`, `attendance.scan`, `finance.approve_expense` as permission names. ADR-002 gives only examples. | The final catalog is a Stage 1 deliverable. |
| 9 | Priority Should for R-ROLE-4 (invitations) and R-PAY (paid registration) means Stage 3 and Stage 5 contain cuttable work. | Confirm with the supervisor before Stage 3. |
| 10 | The simulated payment provider, labeled "development simulation" (R-PAY-3), is Could, yet `USER_JOURNEYS.md` J5 mentions it as an alternate. | Journey wording stays "alternate". It is not a demonstration step. |

## Components and Interfaces

Components are documents and the sections other documents rely on. The interface is the set of stable anchors (headings, table columns, IDs) that cross-references use.

### C1. `GLOSSARY.md`

Interface:
- Core terms table (Term, Definition).
- Comparison table for Platform Subscription, Organization Membership, Event Registration.
- Naming rules 1 to 6 (code, UI, API paths, docs).
- "Other naming rules": organization, cashbook balance, development simulation.

Responsibilities: be the only place that defines a term. Satisfies Requirements 2.1 to 2.5.

### C2. `SCOPE.md`

Interface:
- Approved sections: Product, FYP goal, In scope (16 items), Out of scope, Boundaries, Terminology, Definition of done. These are preserved verbatim.
- Appended section "MVP reduction": problem statement, MVP claims, priority table, target users, additional exclusions, terminology resolution, related documents.

Responsibilities: scope boundary and delivery priority. Satisfies Requirements 1.1 to 1.4.

### C3. `REQUIREMENTS.md`

Interface (section numbers are the anchor):

| Section | Content | Satisfies |
|---|---|---|
| 1 | Problem and MVP claim | 1.1, 1.4 |
| 2 | Reduction decisions and 16-row priority table | 1.2, 1.4 |
| 3 | Functional requirements (R-ID, EARS text, priority) | 3 to 11 |
| 4 | Non-functional requirements (ID, requirement, measure) | 13 |
| 5, 6 | Exclusions and risk table | 12.1 to 12.3 |
| 7, 8 | Assumptions and constraints | 14.4 |
| 9 | Conflicts and flags | 1.5 |
| 10 | Ten acceptance criteria | 14.1 |
| 11 | Evaluation criteria with evidence | 14.2 |
| 12 | Known limits | 12.4 |

### C4. `USER_JOURNEYS.md`

Interface:
- Problem statement, target users, personas table, roles table.
- Journeys `J1` to `J11`, each with a heading of the form `### J<n>. <title> (R-<AREA>)`.
- "Demonstration order" paragraph listing journey IDs.

Satisfies Requirements 1.1 and 14.3.

### C5. Spec `requirements.md`

An EARS summary of C3. It points to the four documents for detail and carries Requirements 1 to 14 used in the Correctness Properties below. It is the only file in this spec that uses the "Requirement N" numbering.

### C6. Verification interface (documentation checks)

Each check is a text query over the repository. Checks are defined in the Testing Strategy. A check takes file paths and a pattern, and returns a list of violations. An empty list means pass. Checks are run manually or by a small script added in a later stage (Stage 0 CI). No script is part of this spec.

### Cross-reference conventions

| Convention | Form | Example |
|---|---|---|
| Functional requirement | `R-<AREA>-<n>` | `R-FIN-2` |
| Non-functional requirement | `NFR-<AREA>-<n>` | `NFR-CONC-1` |
| Journey | `J<n>` | `J6` |
| Stage | `Stage <n>` | `Stage 5` |
| MVP acceptance criterion | `AC <n>` (section 10 item) | `AC 4` |
| Spec requirement | `Requirement <n>.<m>` | `Requirement 8.4` |
| Document link | backticked relative path | `GLOSSARY.md` |

## Data Models

Documentation "data" is the set of tables and identifiers the documents carry. These are schemas for tables in Markdown, not database schemas.

### Identifier schemas

| Identifier | Pattern | Uniqueness | Defined in |
|---|---|---|---|
| Functional requirement | `R-(AUTH\|ORG\|MEM\|ROLE\|EVT\|PAY\|ATT\|FIN\|DOC\|ANN\|PUB\|DASH\|AUD\|ISO\|TERM)-[1-9][0-9]*` | Unique in `REQUIREMENTS.md` section 3 | C3 |
| Non-functional requirement | `NFR-(SEC\|PERF\|CONC\|A11Y\|UX\|QUAL\|DATA\|DOC)-[1-9][0-9]*` | Unique in section 4 | C3 |
| Journey | `J([1-9]\|1[01])` | Unique in C4 | C4 |
| Scope item | integer 1 to 16 | Unique in `SCOPE.md` and in `REQUIREMENTS.md` section 2 | C2, C3 |
| Priority | one of `Must`, `Should`, `Could` | n/a | C3 |
| Reason category | one of `Large`, `Legal`, `Provider`, `Unsuitable` (one or more per row) | n/a | C3 |
| MVP claim | one of the seven names below | n/a | C2, C3 |

The seven MVP claims: tenant isolation, organization-specific roles, membership management, event registration with QR attendance, basic financial records, secure document management, auditability.

### Table schemas

| Table | Location | Columns | Row rule |
|---|---|---|---|
| Scope priority table | `REQUIREMENTS.md` section 2; `SCOPE.md` "Delivery priority" | `#`, scope item, Priority, Claim proved | 16 rows. Priority is exactly one value, or `Must (x), Should (y)` for item 9 only |
| Functional requirements | `REQUIREMENTS.md` section 3 | ID, Requirement (EARS), Priority | EARS text contains `THE <actor> SHALL`; Priority non-empty |
| Non-functional requirements | `REQUIREMENTS.md` section 4 | ID, Requirement, Measure | Measure contains a number, a count of zero findings, or a pass condition |
| Risk table | `REQUIREMENTS.md` section 6 | Item, Reason, Why, Recommended safe alternative | Reason uses only the four categories; alternative non-empty |
| Flags table | `REQUIREMENTS.md` section 9 | #, Observation, Action | Action never says "edit" an approved decision |
| Personas | `USER_JOURNEYS.md` | Persona, Description, Goal, Pain today | Non-empty cells |
| Roles | `USER_JOURNEYS.md` | Role, Scope, Notes | Includes the seven roles |
| Core terms | `GLOSSARY.md` | Term, Definition | Each term unique |

### Traceability record (logical)

This record is not stored as a file. It is what the checks derive from the tables.

```
TraceRecord {
  r_id:        string        # R-FIN-2
  area:        string        # FIN
  scope_item:  int           # 11
  priority:    Must|Should|Could
  claim:       string        # basic financial records
  journeys:    list<J-id>    # J7
  stage:       int           # 7
  test_kinds:  list<positive|negative|authorization|isolation>
}
```

Area to scope item mapping: AUTH 1, ORG 2, MEM 4, ROLE 5 and 6, ISO 3 and 7, EVT 8 and 9, PAY 9, ATT 10, FIN 11, DOC 12, ANN 13, PUB 14, DASH 15, AUD 16. TERM has no scope item and applies to all.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Here the "system" is the set of Markdown documents and "executions" are the rows, identifiers, and lines the checks parse. These properties are checked by table parsing and repository search. Behavioral requirements such as isolation, check-in atomicity, and RLS are verified in later stages, where each R-ID gets its own tests. This design only requires that those requirements are documented, prioritized, and traceable.

### Reflection

Prework items about structure of single headings (1.1, 1.3, 1.5, 2.1, 2.2, 12.2, 12.4, 14.1, 14.2, 14.4) are fixed-document checks with no input variation, so they stay as example-based checks. Properties about "all rows of a table" were merged where one check covers several criteria: the priority and claim mapping checks share one table walk but assert different things and stay separate. The "no society or club" and "no bank balance" checks are merged into one banned-term property. The "development simulation" label and "no Easypaisa claim" checks are merged into one honesty property.

### Property 1: Every scope item has exactly one valid priority

*For any* row of the 16-row scope priority table in `REQUIREMENTS.md` section 2, the Priority cell SHALL be exactly one of `Must`, `Should`, or `Could`, except item 9, which may be `Must (free), Should (paid)`. The priority of each item in `SCOPE.md` "Delivery priority" SHALL equal the priority in `REQUIREMENTS.md`.

**Validates: Requirements 1.2**

### Property 2: Every Must item maps to an MVP claim

*For any* row in the scope priority table whose Priority contains `Must`, the Claim proved cell SHALL be non-empty and SHALL name at least one of the seven MVP claims, or `Foundation` or `Platform control` where the row is a prerequisite for a claim. The union of claims named by Must rows SHALL cover all seven MVP claims.

**Validates: Requirements 1.4**

### Property 3: Functional requirements are well-formed and traceable

*For any* row in `REQUIREMENTS.md` section 3, the ID SHALL match the R-ID pattern and be unique, the text SHALL contain `SHALL`, the Priority SHALL be one of the three values, and the area prefix SHALL map to a scope item and a stage in the stage mapping. *For any* R-ID cited in `USER_JOURNEYS.md`, an R-ID or area with that prefix SHALL exist in section 3.

**Validates: Requirements 3.1, 3.2, 3.3, 4.1, 5.3, 6.2, 7.2, 8.2, 9.1, 10.1, 11.1**

### Property 4: Risk table rows are complete

*For any* row of the risk table in `REQUIREMENTS.md` section 6, the Reason cell SHALL contain only the categories `Large`, `Legal`, `Provider`, `Unsuitable`, with at least one present, and the Recommended safe alternative cell SHALL be non-empty. The table SHALL include a row for each item named in Requirement 12.2.

**Validates: Requirements 12.1, 12.2**

### Property 5: Banned terms do not appear outside allowed contexts

*For any* file in the repository that is code, schema, a migration, or a UI string, the words `society`, `club` (case-insensitive, whole word), and `bank balance` SHALL NOT appear. *For any* file in `docs/` or `.kiro/`, each occurrence SHALL be in an allowed context: a quoted prohibition in a naming rule, a Demo Seed Data description, the persona or journey text describing the first demo market, or a title of a source document. The allowlist is a fixed list of file and line patterns kept with the check.

**Validates: Requirements 2.3, 2.4**

### Property 6: Simulation and provider claims are honest

*For any* line in the repository that mentions a simulated payment provider, the same line or its heading SHALL contain `development simulation` (case-insensitive). *For any* occurrence of `Easypaisa`, the surrounding sentence SHALL be a negation, a limitation, or a future-work statement, and SHALL NOT claim an integration. *For any* occurrence of `compliance` or `certification` with `privacy`, the sentence SHALL state that no compliance or certification is claimed.

**Validates: Requirements 2.5, 12.3**

### Property 7: Non-functional requirements are measurable

*For any* row in `REQUIREMENTS.md` section 4, the Measure cell SHALL contain at least one digit, the phrase `0` findings or violations, or an explicit pass condition word (`green`, `passes`, `fails`, `yields`, `exactly`). Vague words (`fast`, `user-friendly`, `robust`) alone SHALL NOT satisfy the check.

**Validates: Requirements 13.1, 13.2, 13.3, 13.4, 13.5, 13.6**

### Property 8: Journeys and demonstration order are consistent

*For any* journey ID listed in the "Demonstration order" paragraph of `USER_JOURNEYS.md`, a heading for that journey SHALL exist. *For any* journey heading, the cited area prefix SHALL exist in section 3 of `REQUIREMENTS.md`. The demonstration order SHALL list `J11` first.

**Validates: Requirements 14.3**

### Property 9: Terminology definitions are single-sourced

*For any* term in the `GLOSSARY.md` core terms table, the term SHALL be unique in the table. *For any* of Platform Subscription, Organization Membership, and Event Registration, the term SHALL have a definition only in `GLOSSARY.md`; other documents SHALL use the same spelling and SHALL NOT use `subscription` to mean membership or registration.

**Validates: Requirements 2.1, 2.2**

## Error Handling

Errors here are documentation defects. Each has a detection method and a fix rule.

| Defect | Detection | Fix rule |
|---|---|---|
| Priority missing or invalid | Property 1 | Add the priority to the owning table. Mirror it in `SCOPE.md`. |
| Must item without a claim | Property 2 | Add the claim, or demote the item only after the user approves. |
| Duplicate or malformed R-ID | Property 3 | Renumber new IDs only. Never reuse a retired ID. |
| Journey cites missing R-area | Property 8 | Fix the journey citation, or add the requirement with approval. |
| Banned term in code or schema | Property 5 | Rename to "organization" or "cashbook balance". |
| Simulated provider without label | Property 6 | Add "development simulation". |
| Easypaisa integration claimed | Property 6 | Remove the claim. State the limit. |
| Vague NFR measure | Property 7 | Replace with a number or a pass condition. |
| Conflict with `ARCHITECTURE_DECISIONS.md`, `DEVELOPMENT_PLAN.md`, or `SECURITY_BASELINE.md` | Review | Add a row to the flags table. Do not edit the other document. Ask the user. |
| Approved `SCOPE.md` text altered | Diff against the commit before this spec (example check) | Revert the edit. Put new content in "MVP reduction". |
| Same fact stated differently in two documents | Review at stage gate | Keep the owner's text. Replace the copy with a link. |

When a defect needs an architectural or scope decision, the author stops and asks the user. The author does not choose silently.

## Testing Strategy

### Why property-based libraries do not apply

The artifacts are Markdown files. There is no function with generated inputs, and no external library is needed. The "for any" properties above are universal over table rows, identifiers, or repository lines, and are checked by exhaustive parsing and search, not by random generation. Each check therefore runs once over all rows. This replaces the 100-iteration rule, which applies only to randomized tests. If a later stage adds a Python check script, it should use Pytest with parametrization over parsed rows. No Hypothesis-style generation is needed.

### Check catalog

| Check | Property | Method |
|---|---|---|
| CHK-PRIORITY | 1 | Parse the section 2 table and the `SCOPE.md` priority table. Compare cell values. |
| CHK-CLAIM | 2 | For Must rows, assert claim cell. Compute the union of claims. |
| CHK-RID | 3 | Regex over section 3. Assert uniqueness, `SHALL`, priority, area map. Regex over `USER_JOURNEYS.md` for citations. |
| CHK-RISK | 4 | Parse section 6. Assert category set and non-empty alternative. Assert the required item list. |
| CHK-TERMS | 5 | Ripgrep for `\b(society|club)\b` and `bank balance`, case-insensitive. Filter by allowlist. Code and schema paths get no allowlist. |
| CHK-HONEST | 6 | Ripgrep for `simulat`, `Easypaisa`, `certif`. Inspect each hit against the rules. |
| CHK-NFR | 7 | Parse section 4. Assert the Measure cell regex. |
| CHK-JOURNEY | 8 | Parse the demonstration order. Assert headings and order. |
| CHK-GLOSSARY | 9 | Parse the core terms table for uniqueness. Search for `subscription` near `member` or `registration`. |
| CHK-BASELINE | Example | `git diff` of `SCOPE.md` against the commit before this spec shows only appended text. `git diff` shows no change to `ARCHITECTURE_DECISIONS.md`, `DEVELOPMENT_PLAN.md`, `SECURITY_BASELINE.md`. |
| CHK-SECTIONS | Example | Assert the required headings exist: problem statement, target users, personas, roles (`USER_JOURNEYS.md`); naming rules (`GLOSSARY.md`); sections 1 to 12 (`REQUIREMENTS.md`); "MVP reduction" (`SCOPE.md`). |

Property tag format for any later automated version: `Feature: 00-product-scope, Property <n>: <title>`.

### Example-based checks

These cover single-instance criteria with no input variation:

- Requirements 1.1, 14.1, 14.2, 14.4: required sections exist (CHK-SECTIONS).
- Requirements 1.3, 1.5: baseline unchanged (CHK-BASELINE).
- Requirements 2.1, 2.2: glossary comparison table and naming rules exist.
- Requirement 12.4 and the known-limits section 12 exist.
- Requirement 14.3: the demonstration order paragraph names J11, J1, J3, J4, J5, J6, J7, J8, J10.

### Manual review

| Review | Who | When |
|---|---|---|
| Priorities and Should-cut order are acceptable | User and supervisor | Before Stage 0 approval |
| Flags 1 to 10 | User | Before Stage 0 approval |
| Evaluation weights | User against the university rubric | Before final report |
| Honest limits read as accurate | User | Stage 9 |

### Relationship to later stages

This spec does not test application behavior. Each R-ID is the contract for later feature specs. For every Must R-ID, the later spec must add a positive, a negative, an authorization, and a tenant-isolation test (NFR-QUAL-2). The `TraceRecord.test_kinds` field is where a later check can verify that coverage.

### Exit criteria for this spec

All checks in the catalog return an empty violation list. The user has reviewed the flags table. No file outside the four documents and this spec folder has changed.
