# Implementation Plan

## Overview

This plan builds the organization cashbook, manual payment verification and the reusable private-file storage service. There are 28 tasks. Each task includes the tests for its own code, and every task is required. Backend work follows the events-stage pattern: SQL functions first, then repositories, services and routes. Tests use the local test database and a fake storage adapter. Property tests use Hypothesis (backend) and fast-check (frontend) with at least 100 examples.

## Tasks

- [ ] 1. Prepare the branch, test database and baseline
  - Confirm with the user which base to branch from, because Stage 7 (`feature/06-events-registration-attendance`) is not merged into `main` and has uncommitted edits to `tasks.md`, `tasks.meta.json` and `supabase/config.toml`. Do not discard those edits.
  - Create branch `feature/07-finance-payments` from the agreed base.
  - Check `JORO_TEST_DATABASE_URL` points to `127.0.0.1`, run `setup_test_db.py --recreate`, and run the existing backend and frontend suites once to record the baseline counts.
  - _Requirements: 22.2_

- [ ] 2. Write migration part A: tables, constraints, triggers, RLS and seeds
  - Create `supabase/migrations/20250101000500_finance_payments.sql` with a rollback note header.
  - Create `finance_categories`, `finance_transactions`, `stored_files`, `organization_payment_settings`, `payment_intents`, `refund_flags` with composite foreign keys, CHECK constraints, partial unique indexes and indexes from the design.
  - Add insert and update guard triggers, delete and truncate guards, the currency trigger, the category seed trigger on `organizations` and the backfill.
  - Replace `app.registrations_status_guard()` as described in D-4.
  - Enable and force RLS, add SELECT policies, grant SELECT only, and set `is_enforced = true` for the six permission codes.
  - Tests (`tests/db/test_finance_migration.py`, `test_finance_constraints.py`, `test_finance_rls.py`): fresh apply and apply on a populated Stage 7 database, earlier migration files unchanged, `check-migrations.py`, FORCE RLS and no write grants on every new table, amount CHECK boundaries, status and direction CHECKs, immutability of posted entries by column, delete and truncate rejected, one reversal per original, one income per payment intent, decider differs from creator, paid registration not confirmable without a verified intent, proof key prefix CHECK, provider only `manual`.
  - _Requirements: 1.1, 1.2, 1.3, 1.5, 2.5, 3.5, 5.3, 5.5, 8.1, 8.2, 8.8, 11.5, 13.4, 13.7, 14.5, 15.4, 16.6, 18.4_

- [ ] 3. Write migration part B: finance functions
  - Add `app.create_income`, `app.create_expense`, `app.attach_receipt`, `app.decide_expense`, `app.mark_expense_paid`, `app.create_adjustment`, `app.reverse_transaction`, `app.finance_summary`, `app.list_transactions`, each with permission check, locks, transition checks and audit rows.
  - Grant EXECUTE to `app_authenticated` only.
  - Tests (`tests/db/test_finance_functions.py`): each function with and without the permission, requester refused on approve and reject, illegal transitions refused, double mark-paid counts once, adjustment against unposted or adjusted originals refused, second reversal refused, foreign category and event refused, one audit row per action with allowed metadata keys.
  - _Requirements: 2.1, 3.1, 3.2, 3.3, 3.4, 3.6, 4.1, 4.2, 4.4, 5.1, 5.2, 8.3, 8.4, 8.5, 8.6, 8.7, 19.1_

- [ ] 4. Write migration part C: payment and file functions
  - Add `app.set_payment_instructions`, `app.create_payment_intent`, `app.record_stored_file`, `app.attach_proof_file`, `app.submit_payment_proof`, `app.decide_payment_intent`, `app.list_payment_intents`, `app.authorize_file_access`, `app.list_refund_flags`.
  - Replace `app.cancel_registration` to cancel open intents and create the Refund_Flag.
  - `decide_payment_intent('verify')` runs in one transaction: lock intent, refuse a second run, refuse the creator, refuse a cancelled event, set intent verified, confirm registration with the supplied token hash, insert the income row, append audit rows.
  - Tests (`tests/db/test_payment_functions.py`): full verify flow, reject keeps registration pending, creator refused, wrong status refused, rollback leaves nothing when a step fails, refund flag on cancel of a confirmed paid registration, open intent cancelled on cancel, instructions required for an intent, intent amount equals the snapshot, file access allowed only for creator or `payments.verify` and for `finance.view` on receipts, audit rows and metadata keys.
  - _Requirements: 10.1, 10.3, 10.4, 10.5, 11.1, 11.3, 11.4, 11.6, 12.1, 12.3, 13.1, 13.2, 13.5, 13.7, 13.8, 13.11, 14.1, 14.2, 14.4, 17.2, 17.3, 19.2_

- [ ] 5. Add pure modules with property tests
  - Create `app/finance/money.py` (`MAX_AMOUNT_MINOR`, strict amount type), `app/finance/csv_export.py` (`neutralize_cell`, `rows_to_csv`), `app/storage/detect.py`, `app/storage/keys.py` (`build_key`, `clamp_ttl`, `sanitize_display_name`), and the reference number validator.
  - Property tests with Hypothesis: Property 1 (amount validation), Property 8 (CSV neutralization), Property 9 (CSV round trip), Property 11 (reference validation), Property 12 (file type detection), Property 13 (object key format), Property 14 (TTL clamp).
  - Unit tests for boundary values (0, 1, maximum, maximum plus one, booleans, floats).
  - _Requirements: 2.3, 9.3, 9.4, 12.1, 16.1, 16.2, 16.4, 17.1, 17.7_

- [ ] 6. Build the storage service and adapters
  - Create `StorageAdapter`, `SupabaseStorageAdapter` (httpx, service-role key from settings only), `StorageService` (size-limited streaming read, magic-byte check, claimed-type check, checksum, key, metadata record, signed URL, compensation delete) and the `get_storage_service` dependency.
  - Add settings `SUPABASE_SERVICE_ROLE_KEY` (secret, optional), `STORAGE_BUCKET` (default `payment-proofs`), `SIGNED_URL_TTL_SECONDS` (default 60); update `.env.example` with placeholders only; add the private bucket to `supabase/config.toml` without touching the user's other edits.
  - Create `FakeStorageAdapter` in `tests/` with fault injection (fail on put, delete, sign).
  - Tests: invalid type, claimed-type mismatch, empty file, oversize stops reading at the limit, path tricks in content type and display name, key never contains the filename, checksum correct, compensation deletes after a DB failure, orphan log carries the file ID only, no network call in tests, service-role key read only in the real adapter (source scan), no gateway names or simulated provider text anywhere in `app/` (source scan).
  - _Requirements: 12.4, 15.5, 16.1, 16.2, 16.3, 16.4, 16.5, 16.7, 16.8, 16.9, 17.5, 17.7_

- [ ] 7. Add permission dependencies and catalog sync
  - Update `ENFORCED_CODES` in `app/rbac/catalog.py` to include the six codes, add `FINANCE_VIEW`, `FINANCE_RECORD`, `FINANCE_APPROVE`, `FINANCE_ADJUST`, `PAYMENTS_VERIFY`, `ORG_SETTINGS_MANAGE` in `app/auth/tenancy.py`, and update the RBAC route table test.
  - Tests: catalog, migration seed and `RBAC_MATRIX.md` agree on enforced codes; the route-table unit test lists every new route with its permission once routes exist.
  - _Requirements: 18.3_

- [ ] 8. Build the finance backend layer
  - Create `app/finance/schemas.py` (`extra="forbid"`, strict amounts, response models without storage fields), `errors.py`, `repository.py`, `service.py`, and register the routers in `app/factory.py`.
  - Tests: schema unit tests for each input (extra fields, bad amounts, bad dates, reason length), Property 2 (extra fields forbidden) for every finance and payment input schema, error mapping table test, response models contain no `object_key`, `bucket` or `storage_path` field.
  - _Requirements: 2.2, 2.3, 2.4, 2.6, 6.5, 18.5_

- [ ] 9. Add income, expense, approval and payment routes
  - Implement `GET /finance/categories`, `POST /finance/income`, `POST /finance/expenses`, `POST .../approve`, `.../reject`, `.../pay` with rate limits and permission dependencies.
  - Tests (`tests/api/test_finance_entries_*.py`): RBAC matrix for every route across personas (owner, administrator, treasurer, event manager, member, pending, suspended, non-member, platform admin), cross-organization access returns the standard 404 for every ID, requester cannot approve or reject own expense, event link from another organization returns 404, currency taken from the organization, audit rows exist.
  - _Requirements: 1.4, 2.1, 2.2, 3.1, 3.2, 3.3, 3.4, 3.6, 4.1, 4.2, 5.3, 5.4, 18.1, 18.2, 18.3, 19.1_

- [ ] 10. Add adjustment, listing, summary and export routes
  - Implement `POST .../adjustments`, `POST .../reverse`, `GET /finance/transactions`, `GET /finance/transactions/{id}`, `GET /finance/summary`, `GET /finance/export.csv` with cursor paging, filters, row cap and audit.
  - Tests (`tests/api/test_finance_reports_*.py`): RBAC matrix, cross-organization 404s, adjustment keeps the original untouched and sums correctly, one reversal only, filter combinations, malformed filters give 422, page size cap, CSV export permission, formula injection neutralized in the response body, `Cache-Control: no-store` and attachment headers, row cap header, export audit row has no data, summary label wording.
  - _Requirements: 6.1, 6.2, 6.3, 6.4, 7.1, 7.2, 7.3, 7.4, 7.5, 8.3, 8.4, 8.5, 9.1, 9.2, 9.5, 9.6, 9.7, 18.2, 18.3_

- [ ] 11. Add receipt upload and receipt access routes
  - Implement `PUT /finance/transactions/{id}/receipt` (raw body, Requester only, status `requested`, one receipt) and `POST .../receipt-url`.
  - Tests (`tests/api/test_finance_receipts.py`): valid upload with the fake adapter, invalid type 415, oversize 413, second receipt 409, non-requester refused, foreign organization receipt 404, user without `finance.view` gets 404, TTL at most 60 seconds, no key or bucket in response, logs or audit metadata, audit rows for store and access.
  - _Requirements: 5.1, 5.2, 16.1, 16.3, 17.1, 17.3, 17.4, 17.5, 17.6, 19.3, 19.5_

- [ ] 12. Build the payments backend layer
  - Create `app/payments/schemas.py`, `errors.py`, `repository.py`, `service.py` and `provider.py` (`PaymentProvider`, `ManualProvider`).
  - The verify service generates a ticket token, passes only its hash and discards the token.
  - Tests: provider unit tests (manual create returns instructions, manual verify without a staff decision stays pending), provider name stored as `manual`, error mapping table, schemas reject amount, currency, status and user ID fields.
  - _Requirements: 11.2, 13.1, 15.1, 15.2, 15.3, 18.6_

- [ ] 13. Add payment settings, intent and proof routes
  - Implement `GET` and `PUT /payment-settings`, `POST /registrations/{id}/payment-intents`, `GET /payment-intents/mine`, `PUT /payment-intents/{id}/proof-file`, `POST /payment-intents/{id}/proof`.
  - Tests (`tests/api/test_payments_intents_*.py`): RBAC matrix, cross-organization 404s, only the owner or an administrator can set instructions, intent refused without instructions, amount tampering ignored and extra fields rejected, only the registrant can create and submit, members see only their own intents, wrong status gives 409, proof file stored and linked, DB failure after upload removes the object, audit rows exist.
  - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 11.1, 11.2, 11.3, 11.4, 11.6, 12.1, 12.2, 12.3, 12.4, 12.5, 18.1, 18.2, 18.6, 19.2_

- [ ] 14. Add verification, rejection, refund and proof access routes
  - Implement `GET /payment-intents`, `GET /payment-intents/{id}`, `POST .../verify`, `POST .../reject`, `POST .../proof-url`, `GET /payment-refunds`.
  - Tests (`tests/api/test_payments_verify_*.py`): RBAC matrix, cross-organization 404s, creator cannot verify or reject own intent, verification confirms the registration, income row exists with the exact amount, ticket issuance through the Stage 7 route works afterwards, rejected proof keeps registration pending and records a reason, new intent allowed after rejection, paid registration cannot be confirmed without verification, cancelled event refuses verification, cancel of a confirmed paid registration creates one refund flag and leaves the income row unchanged, a member cannot read another member's proof, Organization A cannot read Organization B's proof, TTL and audit checks.
  - _Requirements: 12.5, 13.1, 13.2, 13.5, 13.6, 13.7, 13.8, 13.9, 13.10, 13.11, 14.1, 14.2, 14.3, 14.4, 17.2, 17.4, 17.6, 19.2_

- [ ] 15. Add concurrency and stateful property tests
  - Concurrency tests (`tests/concurrency/test_payments_concurrency.py`): two simultaneous verifications create one income row and one confirmation and one gets 409; two simultaneous mark-paid calls count once.
  - Property tests: Property 3 (expense state machine), Property 4 (payment intent state machine), Property 5 (totals equal a reference model), Property 6 (adjustments leave the original untouched, reversal nets zero), Property 7 (paging and filters partition), Property 10 (intent amount equals the server price).
  - _Requirements: 3.6, 3.7, 4.2, 4.3, 4.4, 6.1, 6.2, 7.1, 7.2, 7.3, 8.3, 8.4, 11.1, 12.3, 13.3, 13.5_

- [ ] 16. Checkpoint: full backend suite
  - Run `ruff`, `mypy`, the full `pytest` suite against the local test database, and `scripts/check-migrations.py`. All tests must pass and none may be skipped. Record counts for the review.
  - Fix failures (at most three attempts per failing test, then stop and report).
  - _Requirements: 22.2, 22.3_

- [ ] 17. Add frontend API clients and money helpers
  - Create `src/lib/api/finance.ts`, `src/lib/api/payments.ts` (Zod response schemas, TanStack Query hooks, raw file upload helper), `src/lib/finance/money.ts` (format minor units with currency), labels for statuses.
  - Tests: Vitest for schemas and client calls, fast-check for money formatting round trip, a test that no response schema accepts storage fields.
  - _Requirements: 7.4, 7.5, 20.10_

- [ ] 18. Add navigation gating and routes
  - Add "Finance" (with `finance.view`) and "Payments" (with `payments.verify`) to `app-shell.tsx`, add path helpers in `src/lib/org/paths.ts`, register routes in `src/router.tsx` with permission-denied handling.
  - Tests: navigation shows each item only with the code, routes render permission-denied without it, 320 px layout classes present.
  - _Requirements: 20.1, 20.8, 20.9_

- [ ] 19. Build finance overview and transactions list
  - Create the overview (Recorded cashbook total, income, expenses, recent transactions) and the transactions list with date range, type, category, event and status filters, paging, status badges and the CSV export button gated by `finance.view`.
  - Tests: loading, empty, error and permission-denied states, filter changes call the API with the right query, export button triggers the download request, wording "Recorded cashbook total" present and "bank balance" absent, axe checks, stacked rows at 320 px.
  - _Requirements: 20.2, 20.3, 20.7, 20.8, 20.9, 20.10_

- [ ] 20. Build add income and submit expense forms
  - Create dialogs with React Hook Form and Zod, category and event pickers, amount input in major units converted to minor units, optional receipt upload after the expense is created.
  - Tests: validation messages, amount conversion, submit calls, receipt type and size messages, forms hidden without `finance.record`, error and loading states, axe checks.
  - _Requirements: 20.4, 20.8, 20.9_

- [ ] 21. Build expense approvals and the adjustment dialog
  - Create the approvals view (approve, reject with reason, mark paid, hide actions the caller lacks, disable approve on own requests) and the adjustment and reversal dialog.
  - Tests: actions by permission, own-request actions disabled, reason required, adjustment amount and direction validation, states, axe checks.
  - _Requirements: 20.5, 20.6, 20.8, 20.9_

- [ ] 22. Build payment instructions and the Complete payment screen
  - Create the instructions form under settings, the "Complete payment" screen (instructions, exact amount, proof form with file and reference, status, rejection reason, new attempt), and replace the "Payment verification is not available yet" text in `event-form.tsx` and `public-event.tsx` (update their tests).
  - Tests: each intent status renders correctly, rejected shows the reason and a new-attempt action, the screen states that payments are verified manually and no gateway is connected, states, axe checks, 320 px.
  - _Requirements: 10.1, 10.3, 21.1, 21.2, 21.4, 21.5, 21.6, 21.7, 21.8_

- [ ] 23. Build the Payments to verify screen
  - Create the queue with proof viewer (signed URL opened in a new tab), verify and reject actions, creator rows without actions, and the refund-needed list.
  - Tests: queue states, verify and reject calls, reason required, proof URL requested only on click, refund-needed list, permission-denied state, axe checks, 320 px.
  - _Requirements: 14.3, 21.3, 21.5, 21.6, 21.7_

- [ ] 24. Checkpoint: full frontend suite
  - Run `eslint`, `tsc`, `prettier --check`, the full `vitest` suite and `vite build`. All tests must pass with none skipped. Record counts.
  - _Requirements: 22.2, 22.3_

- [ ] 25. Add the Playwright end-to-end flow
  - Create `frontend/e2e/finance-payments.spec.ts` for the integration config: a member registers for a paid event and submits proof, staff verifies, the ticket appears, the income entry appears, one user submits an expense and a different user approves it.
  - Extend `backend/scripts/seed_e2e_users.py` with the needed personas and a paid event. Run it against a freshly created local test database.
  - _Requirements: 3.2, 13.1, 13.10, 21.1, 21.3_

- [ ] 26. Update documents
  - Update `docs/DATABASE_SCHEMA.md`, `docs/API_PLAN.md`, `docs/RBAC_MATRIX.md`, `docs/STORAGE_SECURITY.md`, `docs/TRACEABILITY.md` and `docs/TEST_DATABASE.md` to match the built tables, routes, permissions and storage rules. State that payments are verified manually and no gateway is integrated.
  - Tests: the existing RBAC doc-versus-catalog test passes with the updated matrix.
  - _Requirements: 22.1, 22.4_

- [ ] 27. Run final validation and write the review
  - Run the full backend and frontend suites, the Playwright integration flow, migration validation, secret scan and dependency audits. Write `docs/reviews/07-finance-payments-REVIEW.md` with real counts and issues, a verdict of PASS or BLOCKED, and the manual-verification statement. State BLOCKED if a Critical or High issue remains or any test was skipped.
  - _Requirements: 22.2, 22.3, 22.4_

- [ ] 28. Commit in logical commits and open a pull request
  - Commit in this order: migration and database tests; storage and pure modules; finance backend; payments backend; frontend; end-to-end and docs; review. Stage files by name, never `.env`. Push the branch and open a pull request that states the verdict and the manual-verification limit.
  - _Requirements: 22.2_

## Notes

- Tasks run in the order of the dependency graph. Tasks in the same wave are independent and may run in parallel.
- During tasks, run only the narrow tests of the changed files. Run the full suites at tasks 16, 24 and 27.
- Never run a long-running dev server from the agent shell.
- Stop only after three failed fix attempts on one test, or when a decision needs the user.

## Task Dependency Graph

```json
{
"waves": [
  { "id": 0, "tasks": ["1"] },
  { "id": 1, "tasks": ["2", "5", "17"] },
  { "id": 2, "tasks": ["3", "6", "7", "18"] },
  { "id": 3, "tasks": ["4", "8", "19", "22", "23"] },
  { "id": 4, "tasks": ["9", "10", "12", "20", "21"] },
  { "id": 5, "tasks": ["11", "13", "24"] },
  { "id": 6, "tasks": ["14"] },
  { "id": 7, "tasks": ["15"] },
  { "id": 8, "tasks": ["16"] },
  { "id": 9, "tasks": ["25", "26"] },
  { "id": 10, "tasks": ["27"] },
  { "id": 11, "tasks": ["28"] }
]
}
```
