# Requirements Document

## Introduction

Stage 7 adds an auditable organization cashbook and manual payment verification for paid events to Joro. It builds on the Stage 5 to 7 code: organizations, memberships, `require_permission`, `audit_logs`, events, ticket types, `event_registrations`, QR tickets, the shared UI components and the Official Blue theme.

The cashbook is bookkeeping, not accounting software. The total it reports is labelled "Recorded cashbook total" and is never called a bank balance. Payments are verified manually by authorized staff from a reference number and an optional proof file. No payment gateway is integrated, simulated or implied. A `PaymentProvider` interface exists with one implementation, `manual`, so a gateway can be added later.

This spec also delivers one reusable private-file storage service for receipts and payment proofs. Stage 9 documents will reuse it.

Out of scope: charts, financial reports, PDF statements, multi-step approval workflows, budgets, recurring entries, bank reconciliation, real or simulated gateways, refund automation, platform subscriptions, the documents UI and announcements.

Permission codes: the existing catalog already contains `finance.view`, `finance.record`, `finance.approve_expense`, `finance.adjust`, `payments.verify` and `org.settings.manage`. No new code is added. This stage sets `is_enforced = true` for those six codes.

## Glossary

- **Joro_Backend**: The FastAPI service, including its `app.*` PostgreSQL functions.
- **Joro_Database**: The PostgreSQL database with Row Level Security (RLS), constraints and triggers.
- **Joro_Frontend**: The React application.
- **Organization**: The tenant. `organization_id` is the tenant boundary.
- **Caller**: The authenticated user making a request, resolved from the verified JWT.
- **Cashbook**: The set of Finance_Transactions of one Organization.
- **Finance_Transaction**: One row of the Cashbook. Its entry type is `income`, `expense`, `adjustment` or `reversal`.
- **Posted_Entry**: An income entry, an adjustment or a reversal, or an expense whose status is `paid`.
- **Recorded_Cashbook_Total**: The sum of Posted_Entries, shown as income, expenses and difference. It is not a bank balance.
- **Finance_Category**: A named income or expense category of one Organization.
- **Expense_Request**: A Finance_Transaction of kind `expense` that moves through `requested`, `approved` or `rejected`, and then `paid`.
- **Requester**: The Caller who created an Expense_Request.
- **Adjustment**: A new Finance_Transaction that references an original Finance_Transaction and changes the Recorded_Cashbook_Total by a positive amount in a stated direction.
- **Reversal**: An Adjustment that cancels the full amount of its original.
- **Minor_Units**: An integer amount in the smallest currency unit, with a three-letter currency code.
- **Maximum_Amount**: 10,000,000,000 Minor_Units (PKR 100,000,000).
- **Payment_Instructions**: Free text set by the Organization that tells registrants where to send money.
- **Payment_Intent**: A server-created record of the exact amount a Registrant must pay for one pending-payment registration.
- **Payment_Proof**: The reference number and optional file a Registrant submits for a Payment_Intent.
- **Registrant**: The user who owns an `event_registrations` row.
- **Verifier**: A Caller who holds `payments.verify` and decides a Payment_Intent.
- **Payment_Provider**: The backend interface that creates and verifies payments. Only `ManualProvider` implements it.
- **Refund_Flag**: A record that a confirmed paid registration was cancelled and money may need to be returned. No money moves.
- **Storage_Service**: The reusable backend component that validates, stores and serves private files.
- **Storage_Adapter**: The interface the Storage_Service uses to reach object storage. The real adapter uses Supabase Storage. Tests use a fake adapter.
- **Stored_File**: A metadata row for one private object.
- **Signed_URL**: A short-lived URL for one private object, issued only after an authorization check.
- **Audit_Log**: The append-only `audit_logs` table.
- **Permission_Catalog**: The fixed set of permission codes in `app.rbac.catalog`.

## Requirements

### Requirement 1: Finance categories

**User Story:** As a finance staff member, I want income and expense categories ready in my organization, so that I can classify entries without setup.

#### Acceptance Criteria

1. WHEN an Organization is created, THE Joro_Database SHALL create the default income and expense Finance_Categories for that Organization.
2. THE Joro_Database SHALL contain the default Finance_Categories for every Organization that existed before this migration.
3. THE Joro_Database SHALL enforce a unique category name per Organization and kind, ignoring case and surrounding spaces.
4. WHEN a Caller with `finance.view` requests the category list, THE Joro_Backend SHALL return the active categories of the path Organization only.
5. IF a Finance_Transaction names a category from another Organization or of the wrong kind, THEN THE Joro_Database SHALL reject the row.

### Requirement 2: Income entries

**User Story:** As a treasurer, I want to record income, so that the cashbook shows money received.

#### Acceptance Criteria

1. WHEN a Caller with `finance.record` submits a valid income entry, THE Joro_Backend SHALL create a Posted_Entry of kind `income` with the Caller as recorder.
2. THE Joro_Backend SHALL take the currency from the Organization and ignore any currency in the request.
3. IF the amount is zero, negative, not an integer, or above the Maximum_Amount, THEN THE Joro_Backend SHALL reject the request with a 422 error.
4. IF the request contains a field that is not in the input schema, THEN THE Joro_Backend SHALL reject it with a 422 error.
5. THE Joro_Database SHALL enforce the same amount limits with CHECK constraints.
6. IF the occurrence date is more than one day in the future, THEN THE Joro_Backend SHALL reject the request with a 422 error.

### Requirement 3: Expense requests and one-step approval

**User Story:** As a core team member, I want to submit an expense and have a different person approve it, so that spending is checked.

#### Acceptance Criteria

1. WHEN a Caller with `finance.record` submits a valid expense, THE Joro_Backend SHALL create an Expense_Request with status `requested`.
2. WHEN a Caller with `finance.approve_expense` approves a `requested` Expense_Request, THE Joro_Backend SHALL set its status to `approved` and record the decider and time.
3. WHEN a Caller with `finance.approve_expense` rejects a `requested` Expense_Request with a reason of 3 to 500 characters, THE Joro_Backend SHALL set its status to `rejected` and store the reason.
4. IF the Caller is the Requester, THEN THE Joro_Backend SHALL refuse to approve or reject the Expense_Request with a 403 error.
5. THE Joro_Database SHALL refuse a decision made by the Requester, even when the SQL is run directly.
6. IF an Expense_Request is not `requested`, THEN THE Joro_Backend SHALL refuse to approve or reject it with a 409 error.
7. WHILE an Expense_Request is `requested`, `approved` or `rejected`, THE Joro_Backend SHALL exclude it from the Recorded_Cashbook_Total.

### Requirement 4: Marking an approved expense as paid

**User Story:** As a treasurer, I want to mark an approved expense as paid, so that the cashbook shows money spent.

#### Acceptance Criteria

1. WHEN a Caller with `finance.record` marks an `approved` Expense_Request as paid, THE Joro_Backend SHALL set its status to `paid` and record the payer and time.
2. IF the Expense_Request is not `approved`, THEN THE Joro_Backend SHALL refuse the request with a 409 error.
3. WHEN an Expense_Request becomes `paid`, THE Joro_Backend SHALL include its amount in the Recorded_Cashbook_Total.
4. WHEN a Caller marks the same Expense_Request as paid twice, THE Joro_Database SHALL count its amount once.

### Requirement 5: Receipts and event links

**User Story:** As a treasurer, I want to attach a receipt and link a transaction to an event, so that records are traceable.

#### Acceptance Criteria

1. WHEN the Requester attaches a receipt file to a `requested` Expense_Request, THE Storage_Service SHALL store it and link its Stored_File to the Expense_Request.
2. IF a receipt is already attached or the Expense_Request is not `requested`, THEN THE Joro_Backend SHALL refuse the upload with a 409 error.
3. WHERE a request names an event, THE Joro_Database SHALL accept it only when the event belongs to the same Organization.
4. IF the named event belongs to another Organization or does not exist, THEN THE Joro_Backend SHALL return the standard 404 error.
5. THE Joro_Database SHALL prevent changing the event link of a Finance_Transaction after it is created.

### Requirement 6: Transaction list and filters

**User Story:** As a finance viewer, I want to filter and page through transactions, so that I can find entries.

#### Acceptance Criteria

1. WHEN a Caller with `finance.view` lists transactions, THE Joro_Backend SHALL return a page of the path Organization's Finance_Transactions, newest first, with a cursor.
2. WHERE the request has a date range, type, category, event or status filter, THE Joro_Backend SHALL return only matching rows.
3. IF a filter value is malformed, THEN THE Joro_Backend SHALL reject the request with a 422 error.
4. THE Joro_Backend SHALL cap the page size at 100 and default it to 20.
5. THE Joro_Backend SHALL not include storage paths or bucket names in any transaction response.

### Requirement 7: Recorded cashbook totals

**User Story:** As a finance viewer, I want to see income, expenses and the difference, so that I know the recorded position.

#### Acceptance Criteria

1. WHEN a Caller with `finance.view` requests the summary, THE Joro_Backend SHALL return total income, total expenses and their difference computed from Posted_Entries.
2. THE Joro_Backend SHALL count an income Adjustment as income and an expense Adjustment as expenses.
3. WHERE the request has a date range or event filter, THE Joro_Backend SHALL compute the totals over matching Posted_Entries only.
4. THE Joro_Backend SHALL name the difference "Recorded cashbook total" and SHALL NOT use the words "bank balance".
5. THE Joro_Backend SHALL return the summary as integer Minor_Units with the currency code.

### Requirement 8: Posted entries are immutable

**User Story:** As an auditor, I want posted entries to stay unchanged, so that history can be trusted.

#### Acceptance Criteria

1. THE Joro_Database SHALL reject any UPDATE that changes the amount, currency, kind, entry type, category, date, event link or Organization of a Finance_Transaction.
2. THE Joro_Database SHALL reject DELETE and TRUNCATE on Finance_Transactions.
3. WHEN a Caller with `finance.adjust` submits an Adjustment with a valid amount, direction and reason against a Posted_Entry, THE Joro_Backend SHALL create a new Finance_Transaction that references the original and leave the original unchanged.
4. WHEN a Caller with `finance.adjust` reverses a Posted_Entry, THE Joro_Backend SHALL create one Reversal of the full amount in the opposite direction.
5. IF a Posted_Entry already has a Reversal, THEN THE Joro_Backend SHALL refuse a second Reversal with a 409 error.
6. IF the original is itself an Adjustment or a Reversal, THEN THE Joro_Backend SHALL refuse the request with a 409 error.
7. IF the original is not a Posted_Entry, THEN THE Joro_Backend SHALL refuse the request with a 409 error.
8. THE Joro_Database SHALL require that every Adjustment and Reversal references an original in the same Organization.

### Requirement 9: CSV export

**User Story:** As a treasurer, I want to export transactions as CSV, so that I can share records safely.

#### Acceptance Criteria

1. WHEN a Caller with `finance.view` requests the export, THE Joro_Backend SHALL return a CSV file of matching transactions with the same filters as the list.
2. IF the Caller lacks `finance.view`, THEN THE Joro_Backend SHALL return a 403 error.
3. WHEN a text cell starts with `=`, `+`, `-`, `@`, a tab or a carriage return, THE Joro_Backend SHALL prefix it with a single quote.
4. THE Joro_Backend SHALL quote cells that contain commas, quotes or line breaks.
5. THE Joro_Backend SHALL limit one export to 10,000 rows and add a header that states whether rows were cut.
6. THE Joro_Backend SHALL write an Audit_Log row for each export without the exported data.
7. THE Joro_Backend SHALL set `Cache-Control: no-store` and `Content-Disposition: attachment` on the response.

### Requirement 10: Payment instructions

**User Story:** As an organization owner or administrator, I want to set payment instructions, so that registrants know where to pay.

#### Acceptance Criteria

1. WHEN a Caller with `org.settings.manage` saves Payment_Instructions of 0 to 1000 characters, THE Joro_Backend SHALL store them for the path Organization.
2. IF the Caller lacks `org.settings.manage`, THEN THE Joro_Backend SHALL return a 403 error.
3. WHEN a Registrant creates a Payment_Intent, THE Joro_Backend SHALL return the current Payment_Instructions with it.
4. IF the Organization has no Payment_Instructions, THEN THE Joro_Backend SHALL refuse to create a Payment_Intent with a 409 error.
5. THE Joro_Backend SHALL write an Audit_Log row when Payment_Instructions change, containing the length and not the text.

### Requirement 11: Payment intents

**User Story:** As a registrant of a paid event, I want a payment record for the exact price, so that I know what to pay.

#### Acceptance Criteria

1. WHEN the Registrant of a `pending_payment` registration creates a Payment_Intent, THE Joro_Backend SHALL set the amount to the registration's price snapshot and the currency to the registration's currency.
2. THE Joro_Backend SHALL ignore any amount or currency sent by the client and reject a request body that contains one.
3. IF the Caller is not the Registrant, THEN THE Joro_Backend SHALL return the standard 404 error.
4. IF the registration is not `pending_payment`, THEN THE Joro_Backend SHALL refuse the request with a 409 error.
5. IF the registration already has an open or verified Payment_Intent, THEN THE Joro_Database SHALL refuse a second one.
6. WHEN a Registrant lists Payment_Intents, THE Joro_Backend SHALL return only the Caller's own.

### Requirement 12: Payment proof

**User Story:** As a registrant, I want to submit a reference number and proof, so that staff can verify my payment.

#### Acceptance Criteria

1. WHEN the creator of a Payment_Intent in status `awaiting_proof` submits a reference number of 3 to 64 allowed characters, THE Joro_Backend SHALL set the status to `submitted`.
2. WHERE a proof file is sent, THE Storage_Service SHALL validate and store it and THE Joro_Backend SHALL link its Stored_File to the Payment_Intent.
3. IF the Payment_Intent is not `awaiting_proof`, THEN THE Joro_Backend SHALL refuse the submission with a 409 error.
4. IF the database write fails after the file was stored, THEN THE Joro_Backend SHALL delete the stored object.
5. THE Joro_Backend SHALL never return a proof file to any user other than the creator and Callers with `payments.verify` in the same Organization.

### Requirement 13: Payment verification and rejection

**User Story:** As a verifier, I want to confirm or reject a payment proof, so that only paid registrations get tickets.

#### Acceptance Criteria

1. WHEN a Caller with `payments.verify` verifies a `submitted` Payment_Intent, THE Joro_Backend SHALL set it to `verified`, set the registration to `confirmed`, store the hash of a new ticket token and create exactly one income Finance_Transaction for the exact intent amount.
2. THE Joro_Backend SHALL perform the steps in 13.1 in one database transaction.
3. WHEN two verifications of the same Payment_Intent run at the same time, THE Joro_Database SHALL complete one and refuse the other with a 409 error.
4. THE Joro_Database SHALL enforce at most one income Finance_Transaction per Payment_Intent with a unique constraint.
5. IF the Caller created the Payment_Intent, THEN THE Joro_Backend SHALL refuse to verify or reject it with a 403 error.
6. IF the Caller lacks `payments.verify`, THEN THE Joro_Backend SHALL return a 403 error.
7. THE Joro_Database SHALL refuse to set a paid registration to `confirmed` unless a verified Payment_Intent for the same registration and price exists.
8. WHEN a Caller with `payments.verify` rejects a `submitted` Payment_Intent with a reason of 3 to 500 characters, THE Joro_Backend SHALL set it to `rejected`, store the reason and leave the registration `pending_payment`.
9. WHILE a registration is `pending_payment` and its last Payment_Intent is `rejected`, THE Joro_Backend SHALL let the Registrant create a new Payment_Intent.
10. WHEN a Registrant opens a confirmed registration, THE Joro_Backend SHALL issue the QR ticket through the existing Stage 7 ticket function.
11. IF the event is cancelled, THEN THE Joro_Backend SHALL refuse verification with a 409 error.

### Requirement 14: Refund needed

**User Story:** As a treasurer, I want to see cancelled paid registrations, so that I can return money outside Joro.

#### Acceptance Criteria

1. WHEN a confirmed paid registration is cancelled, THE Joro_Database SHALL create one Refund_Flag with the verified amount.
2. WHEN a `pending_payment` registration with an open Payment_Intent is cancelled, THE Joro_Database SHALL set that Payment_Intent to `cancelled`.
3. WHEN a Caller with `payments.verify` lists Refund_Flags, THE Joro_Backend SHALL return those of the path Organization.
4. THE Joro_Backend SHALL not move money, reverse the income entry or issue a refund automatically.
5. THE Joro_Database SHALL allow at most one Refund_Flag per registration.

### Requirement 15: Payment provider interface

**User Story:** As a developer, I want a provider interface, so that a gateway can be added later.

#### Acceptance Criteria

1. THE Joro_Backend SHALL define a `PaymentProvider` interface with operations to create a payment for an intent and to verify a payment.
2. THE Joro_Backend SHALL provide `ManualProvider` as the only implementation, whose verification requires a staff decision.
3. THE Joro_Backend SHALL store the provider name `manual` on every Payment_Intent.
4. THE Joro_Database SHALL accept only the provider value `manual`.
5. THE Joro_Backend SHALL not contain code, settings or text that implements, simulates or names a payment gateway as supported.

### Requirement 16: Reusable storage service

**User Story:** As a developer, I want one storage service, so that Stage 9 documents reuse it.

#### Acceptance Criteria

1. THE Storage_Service SHALL accept only PDF, PNG, JPEG and WebP content, detected from magic bytes.
2. IF the claimed content type differs from the detected type, THEN THE Storage_Service SHALL reject the file with a 415 error.
3. IF the content is empty or above 5,242,880 bytes, THEN THE Storage_Service SHALL reject the file with a 413 error, and SHALL stop reading at the limit.
4. THE Storage_Service SHALL generate every object key as `org/{organization_id}/{purpose}/{random_hex}` and never use the user filename in a key.
5. THE Storage_Service SHALL compute a SHA-256 checksum and store it with the size, detected type and a sanitized display name in a Stored_File row.
6. THE Joro_Database SHALL require that a Stored_File key starts with its own Organization prefix.
7. THE Storage_Service SHALL reach storage only through the Storage_Adapter, and the service-role key SHALL exist only in the real adapter.
8. THE Joro_Backend SHALL use a private bucket with no public access.
9. WHEN tests run, THE Joro_Backend SHALL use a fake Storage_Adapter and make no network call to Supabase.

### Requirement 17: Authorized file access

**User Story:** As an authorized user, I want to open a receipt or proof, so that I can check it.

#### Acceptance Criteria

1. WHEN an authorized Caller requests access to a file, THE Joro_Backend SHALL return a Signed_URL with a lifetime of at most 60 seconds, after the authorization check.
2. THE Joro_Backend SHALL allow proof access only to the Payment_Intent creator and Callers with `payments.verify` in the same Organization.
3. THE Joro_Backend SHALL allow receipt access only to Callers with `finance.view` in the same Organization.
4. IF the Caller is not allowed, or the file belongs to another Organization or does not exist, THEN THE Joro_Backend SHALL return the same standard 404 error.
5. THE Joro_Backend SHALL not return a storage path, bucket name or object key in any response, log or Audit_Log row.
6. THE Joro_Backend SHALL write an Audit_Log row for each Signed_URL issued and SHALL set `Cache-Control: no-store`.
7. THE Joro_Backend SHALL set the Signed_URL lifetime from configuration and never above 300 seconds.

### Requirement 18: Authorization and tenant isolation

**User Story:** As an organization owner, I want my finance data isolated, so that other organizations cannot reach it.

#### Acceptance Criteria

1. THE Joro_Backend SHALL resolve the Organization from the URL path and check it in the Joro_Database for every new endpoint.
2. IF an Organization ID or object ID is unknown, malformed or belongs to another Organization, THEN THE Joro_Backend SHALL return the same 404 response as existing endpoints.
3. THE Joro_Backend SHALL check the required permission on every request and never cache it.
4. THE Joro_Database SHALL create every new table with `organization_id`, composite foreign keys, indexes, CHECK constraints, ENABLE and FORCE ROW LEVEL SECURITY, and no INSERT, UPDATE or DELETE grant to API roles.
5. THE Joro_Backend SHALL reject extra request fields on every new input schema.
6. THE Joro_Backend SHALL ignore any user ID, role, price, amount or status supplied by the client where the server derives it.
7. THE Joro_Backend SHALL apply an `app.*` function for each write so that status transitions are enforced in one place in the Joro_Database.

### Requirement 19: Audit

**User Story:** As an auditor, I want every sensitive action logged, so that I can trace what happened.

#### Acceptance Criteria

1. WHEN income is recorded, an expense is requested, approved, rejected or paid, or an Adjustment or Reversal is created, THE Joro_Database SHALL append one Audit_Log row in the same transaction.
2. WHEN a Payment_Intent is created, submitted, verified, rejected or cancelled, or a Refund_Flag is created, THE Joro_Database SHALL append one Audit_Log row in the same transaction.
3. WHEN a file is stored or a Signed_URL is issued, THE Joro_Backend SHALL append one Audit_Log row.
4. THE Joro_Backend SHALL limit audit metadata to identifiers, status values, amounts and lengths.
5. THE Joro_Backend SHALL never write secrets, tokens, reasons text, reference numbers, file keys or full paths to logs or audit metadata.

### Requirement 20: Finance screens

**User Story:** As a finance staff member, I want clear finance screens, so that I can do my work on any device.

#### Acceptance Criteria

1. WHERE the Caller holds `finance.view`, THE Joro_Frontend SHALL show the Finance navigation item.
2. THE Joro_Frontend SHALL provide a finance overview with Recorded cashbook total, income, expenses and recent transactions.
3. THE Joro_Frontend SHALL provide a transactions list with date range, type, category, event and status filters and paging.
4. WHERE the Caller holds `finance.record`, THE Joro_Frontend SHALL provide add-income and submit-expense forms.
5. WHERE the Caller holds `finance.approve_expense`, THE Joro_Frontend SHALL provide an expense approvals view with approve and reject actions.
6. WHERE the Caller holds `finance.adjust`, THE Joro_Frontend SHALL provide an adjustment and reversal dialog.
7. WHERE the Caller holds `finance.view`, THE Joro_Frontend SHALL provide a CSV export button.
8. THE Joro_Frontend SHALL show loading, empty, error and permission-denied states on each finance screen.
9. THE Joro_Frontend SHALL remain usable at a width of 320 px.
10. THE Joro_Frontend SHALL show the text "Recorded cashbook total" and never "bank balance".

### Requirement 21: Payment screens

**User Story:** As a registrant and as staff, I want payment screens, so that I can pay and verify.

#### Acceptance Criteria

1. WHEN a Registrant opens a `pending_payment` registration, THE Joro_Frontend SHALL show a "Complete payment" screen with the Payment_Instructions, the exact amount, a proof form and the Payment_Intent status.
2. WHEN a Payment_Intent is `rejected`, THE Joro_Frontend SHALL show the reason and let the Registrant start a new one.
3. WHERE the Caller holds `payments.verify`, THE Joro_Frontend SHALL provide a "Payments to verify" screen with verify and reject actions and a proof viewer.
4. WHERE the Caller holds `org.settings.manage`, THE Joro_Frontend SHALL provide a payment instructions form.
5. THE Joro_Frontend SHALL state that payments are verified manually and that no payment gateway is connected.
6. THE Joro_Frontend SHALL show loading, empty, error and permission-denied states on each payment screen.
7. THE Joro_Frontend SHALL remain usable at a width of 320 px.
8. THE Joro_Frontend SHALL replace the existing "Payment verification is not available yet" messages.

### Requirement 22: Documentation and review

**User Story:** As a project examiner, I want accurate documents, so that I can check what was built.

#### Acceptance Criteria

1. THE Joro_Backend SHALL document the new tables, endpoints, permissions, storage rules and requirement traceability in `DATABASE_SCHEMA.md`, `API_PLAN.md`, `RBAC_MATRIX.md`, `STORAGE_SECURITY.md` and `TRACEABILITY.md`.
2. THE Joro_Backend SHALL provide `docs/reviews/07-finance-payments-REVIEW.md` with real test results and a verdict of PASS or BLOCKED.
3. IF a Critical or High issue remains or any test was skipped, THEN THE review SHALL state BLOCKED.
4. THE review SHALL state that payments are verified manually and that no payment gateway is integrated.
