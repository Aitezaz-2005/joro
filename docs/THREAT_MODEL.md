# Threat Model

Status: design. Extends the checklist in `SECURITY_BASELINE.md`. Terms follow `GLOSSARY.md`.

Related: `ARCHITECTURE.md`, `API_PLAN.md`, `RBAC_MATRIX.md`, `STORAGE_SECURITY.md`.

## 1. Assets

| Asset | Why it matters |
|---|---|
| Organization data (members, events, finance, documents) | Tenant isolation is the central claim |
| Supabase service-role key and database credentials | Bypass RLS |
| JWT validation settings | Authentication integrity |
| Ticket tokens | Entry fraud |
| Payment proofs and cashbook records | Money evidence |
| Audit logs | Accountability |
| Platform Administrator flag | Platform control |

## 2. Actors

| Actor | Capability assumed |
|---|---|
| Anonymous visitor | Public routes, can send arbitrary requests |
| Registered User, not a member | Valid JWT, no organization rights |
| Member of Organization A | Valid JWT, baseline rights in A |
| Core Team member in A with limited permissions | Some A permissions |
| Organization Owner of A | All A permissions, hostile in tests against B |
| Malicious member editing client code | Can send any body and any header |
| Platform Administrator | Trusted, still audited |
| Network attacker | Can replay captured traffic if TLS is broken (out of scope), can replay captured QR images |
| Insider with repository access | Can leak secrets by mistake |

## 3. Trust boundaries

```mermaid
graph LR
    subgraph Untrusted
        B[Browser and client code]
        QR[QR image on a phone or screenshot]
    end
    subgraph Semi-trusted
        SA[Supabase Auth]
    end
    subgraph Trusted
        API[FastAPI]
        DB[(PostgreSQL with RLS)]
        ST[Storage private buckets]
    end
    B -->|Bearer JWT, any body| API
    B -->|sign-in| SA
    SA -->|JWT| B
    QR -->|token| B
    API -->|limited role, RLS context| DB
    API -->|service-role key| ST
    B -->|signed URL, TTL 60 s| ST
```

Boundary rules: everything arriving from the browser is untrusted input. The JWT is trusted only after signature, issuer, audience, and expiry checks. Claims other than `sub`, `role`, and the verified email are ignored.

## 4. Threats and controls

STRIDE category in brackets: S spoofing, T tampering, R repudiation, I information disclosure, D denial of service, E elevation of privilege.

| ID | Threat | Controls | Residual risk |
|---|---|---|---|
| T-01 [S] | Forged, expired, or algorithm-confused JWT | Algorithm allowlist, key from JWKS or configured secret, `iss`, `aud`, `exp`, `sub` checks | Compromise of Supabase signing keys |
| T-02 [I] | Cross-organization read through a foreign ID | Tenant from URL, scoped repositories, 404, composite FKs, RLS | Developer omits the filter. RLS limits the damage |
| T-03 [T] | Mass assignment of `role`, `organization_id`, `status`, `price`, `payment_status` | `extra="forbid"` input models, separate response models | None known |
| T-04 [E] | Member grants themselves permissions | Escalation rules, no self role change, Owner role not assignable | Owner account takeover |
| T-05 [E] | Setting `is_platform_admin` | No API route, column privileges revoked, flag read from the database | Operator error with SQL access |
| T-06 [T] | Replay of a QR token | Single-use partial unique index, atomic insert | Screenshot shared before first scan (first scanner wins). Rotation on "show ticket" invalidates older tokens |
| T-07 [S] | Guessing a QR token | 256-bit random token, hashed at rest, scan rate limit | None practical |
| T-08 [T] | Double verification of a payment | Guarded UPDATE, one open attempt, unique income link | None known |
| T-09 [T] | Client-supplied price or amount | Price from ticket type on the server, snapshotted | Administrator errs on manual verification (known limit) |
| T-10 [I] | Unauthorized file access | Private buckets, API authorization, 404, signed URLs with 60 s TTL | URL leaked within its TTL |
| T-11 [T] | Malicious upload (spoofed type, oversize, path traversal) | Magic-byte check, allowlist, size cap, random keys | No malware scan (stated limit) |
| T-12 [R] | Deny having performed an action | Append-only audit logs in the same transaction | Superuser tampering |
| T-13 [T] | Edit or delete a financial record | Triggers, revoked privileges, adjustments | Superuser tampering |
| T-14 [E] | Approve own expense or verify own payment | Triggers and service checks | Collusion of two accounts (known limit) |
| T-15 [I] | Secrets in logs or git | Redaction, no body logging, gitleaks, `.env.example` | Misconfigured host |
| T-16 [I] | Service-role key exposed to the browser | Backend only, bundle scan in CI | Developer mistake. Rotate on suspicion |
| T-17 [D] | Request flooding, scan flooding | Body-size limit, pagination caps, rate limit (APPROVED P-4) | Host-level DDoS out of scope |
| T-18 [D] | Capacity race (overselling) | Row lock on ticket type, constraint trigger | None known |
| T-19 [I] | XSS through announcement, event text, display name | React escaping, plain text or sanitized Markdown, CSP | Third-party dependency flaw |
| T-20 [I] | Token theft from browser storage | CSP, no inline scripts, short access-token life | XSS defeats it (stated limit) |
| T-21 [I] | Organization existence probing | 404 for non-members and foreign IDs, same body | Timing differences are minor |
| T-22 [E] | Suspended organization continues operating | `organization_not_operational` check in the context dependency | None known |
| T-23 [I] | Invitation token reuse or theft | Hashed token, single use, expiry, email must match JWT | Link shared by the invitee |
| T-24 [T] | SQL injection | Parameterized SQLAlchemy only, bound `set_config` values | None known |
| T-25 [E] | RLS bypass through the wrong database role | `app_authenticated` has no `BYPASSRLS`, `FORCE ROW LEVEL SECURITY`, role test in CI | Misconfigured connection string pointing at the owner role |
| T-26 [I] | Enumeration of ticket tokens by scanner staff | Scan returns only name-free status (valid, used, invalid) plus the attendee display name only on success | Staff see display names (needed for entry) |

## 5. Negative authorization cases (test catalogue)

Each case must exist as an automated test before the owning stage is accepted. "Expect" is the required result.

| ID | Case | Setup | Request | Expect |
|---|---|---|---|---|
| NA-01 | Member of A reads B | Member of A | `GET /organizations/{B}/events` | 404 |
| NA-02 | Member of A reads B's member list | Owner of A | `GET /organizations/{B}/memberships` | 404 |
| NA-03 | Foreign child object under own organization path | Admin of A, event in B | `GET /organizations/{A}/events/{eventB}` | 404 |
| NA-04 | Foreign object under foreign path | Admin of A | `GET /organizations/{B}/events/{eventB}` | 404 |
| NA-05 | Forged `organization_id` in body | Admin of A | `POST /organizations/{A}/events` body includes `organization_id: B` | 422 (forbidden field) |
| NA-06 | Forged `organization_id` as header or query | Admin of A | `X-Organization-ID: B` or `?organization_id=B` | Ignored. Result scoped to A |
| NA-07 | Mass assignment of status | Member | `POST registrations` body `{ticket_type_id, status: "confirmed"}` | 422 |
| NA-08 | Mass assignment of price or payment status | Member | body includes `price_minor` or `payment_status` | 422 |
| NA-09 | Mass assignment of role on profile | User | `PATCH /me` body `{is_platform_admin: true}` | 422. Database flag unchanged |
| NA-10 | Member without permission | Member, no roles | `POST /organizations/{A}/events` | 403 |
| NA-11 | Permission of another organization | Admin of B only | `POST /organizations/{A}/events` | 404 |
| NA-12 | Non-admin escalation: assign self a role | Member with `roles.manage` | `PUT /memberships/{self}/roles` | 403 |
| NA-13 | Non-admin escalation: assign a role with permissions the caller lacks | Holder of `roles.manage` only | assign Administrator role to another member | 403 |
| NA-14 | Non-admin escalation: edit a role to add a lacking permission | Holder of `roles.manage` only | `PATCH roles/{id}` adding `finance.approve_expense` | 403 |
| NA-15 | Assign the Owner role | Administrator | assign Owner role | 403 |
| NA-16 | Remove the Owner | Administrator | `POST memberships/{owner}/decision` remove | 403 |
| NA-17 | Platform route as organization owner | Owner of A | `POST /platform/organizations/{id}/decision` | 403 |
| NA-18 | Platform flag via JWT metadata | User with `app_metadata.is_platform_admin = true` in a forged-but-valid-signature test token | `/platform/...` | 403 (flag read from database) |
| NA-19 | Replayed QR token | Ticket checked in | scan same token again | 409 `ticket_already_used`, one `event_checkins` row |
| NA-20 | Concurrent scans of one token | Valid unused ticket | 20 parallel `POST /organizations/{A}/events/{eventA}/check-ins` with the same token | Exactly one 201, others 409, one row (NFR-CONC-1) |
| NA-21 | QR token from another organization's event | Scanner of A, token of B | `POST /organizations/{A}/events/{eventA}/check-ins` | 404 `ticket_not_found` |
| NA-22 | QR token for another event of the same organization | Scanner of A | token of event 2 sent to event 1 | 404 `ticket_not_found` |
| NA-23 | Old token after rotation | User calls show-ticket twice | scan first token | 404 |
| NA-24 | QR payload contents | Any ticket | Decode QR | No user ID, registration ID, name, or event ID |
| NA-25 | Double payment verification, same decision | Verifier | decision approved twice | Both 200, one income transaction, one audit decision entry |
| NA-26 | Double payment verification, conflicting decision | Verifier | approve then reject | Second returns 409 `payment_already_decided` |
| NA-27 | Concurrent verification | Verifier, one pending payment attempt | 10 parallel `POST /organizations/{A}/payment-attempts/{attempt}/decision` approvals | One income row, one confirmed registration |
| NA-28 | Verify own payment | Verifier who is also the submitter | decision | 403 `self_approval_not_allowed` |
| NA-29 | Verify payment of another organization | Verifier of A | `POST /organizations/{A}/payment-attempts/{attemptB}/decision` | 404 |
| NA-30 | Registration capacity race | Event with capacity 10, 50 distinct members | 50 parallel `POST registrations` for the same event | Exactly 10 active registrations |
| NA-31 | Double registration | Member registered | register again | 409 `already_registered` |
| NA-32 | Expired signed URL | Document URL with TTL fixture | use after expiry | Storage denies |
| NA-33 | Signed URL TTL ceiling | Configure TTL 3600 | request URL | `expires_at` at most 300 s ahead |
| NA-34 | Unauthorized file access, other organization | Member of A | `POST /organizations/{B}/documents/{docB}/access-url` | 404 |
| NA-35 | Unauthorized file access, restricted level | Member without `documents.view_restricted` | restricted document | 404 |
| NA-36 | Payment proof of another member | Member M2, proof of M1, no `payments.verify` | proof-url | 404 |
| NA-37 | Direct storage access | Anon key | Storage API on private bucket | Denied |
| NA-38 | Direct PostgREST access | Anon or authenticated token | `GET /rest/v1/events` | Denied (no privileges) |
| NA-39 | Spoofed upload | Uploader | `.pdf` name with executable bytes | 415 |
| NA-40 | Oversize upload | Uploader | file above cap | 413 |
| NA-41 | Edit a financial transaction | Treasurer | `PATCH` or `PUT` or `DELETE` on a transaction | 404 or 405 (no route). Direct SQL UPDATE fails |
| NA-42 | Approve own expense | Treasurer who created it | approval | 403 `self_approval_not_allowed`. Direct SQL insert fails the trigger |
| NA-43 | Adjustment of an adjustment | Treasurer | adjust an adjustment | 409 |
| NA-44 | Over-adjustment | Treasurer | adjustments total above original | 409 |
| NA-45 | Adjust a pending expense | Treasurer | adjustment on an expense with no approval row | 409 |
| NA-46 | Audit tamper | Superuser-less app role | `UPDATE` or `DELETE` on `audit_logs` | Fails |
| NA-47 | Suspended organization operation | Owner of suspended organization | `POST events` | 403 `organization_not_operational` |
| NA-48 | Suspended member | Suspended membership | any organization route with permission | 404 or 403 per section 6 of `RBAC_MATRIX.md` (no permissions) |
| NA-49 | Forged token variants | Test client | missing, expired, wrong audience, wrong issuer, `alg=none`, service-role token | 401 |
| NA-50 | Invitation misuse | Another user with a valid link, expired link, used link, revoked link | accept | 404 one body for all |
| NA-51 | Join request for unapproved organization | User | `POST /organizations/{pendingOrg}/memberships` | 404 |
| NA-52 | Cross-organization composite FK | DB test | insert `membership_roles` linking membership of A with a role of B | Foreign key violation |
| NA-53 | RLS as each role | DB test, two organizations | select as member, admin, owner of A | Zero rows from B |
| NA-54 | Log leakage | Log capture | run requests with tokens and signed URLs | No token, password, Authorization header, signed URL in logs |
| NA-55 | Service-role key in bundle | CI | scan `frontend/dist` | Not found |

## 6. Security tests and gates

NA cases map to the stages in `DEVELOPMENT_PLAN.md`: NA-01 to NA-18, NA-47 to NA-53 in Stage 1 and 2. NA-19 to NA-31 in Stages 4 to 6. NA-41 to NA-45 in Stage 7. NA-32 to NA-40 in Stages 5 and 8. NA-54 and NA-55 run in every stage's CI. A traceability check lists each Must requirement and fails if any case category (positive, negative, authorization, isolation) is missing (NFR-QUAL-2).

## 7. Accepted residual risks (state in the report)

1. Supabase, Vercel, and the Python host are trusted third parties.
2. Access tokens in browser storage are exposed to a successful XSS.
3. A signed URL stays valid until it expires.
4. Manual payment verification relies on administrator diligence. Two colluding accounts can bypass separation of duties.
5. No malware scanning, no rate limiting beyond what is approved, no DDoS protection beyond host defaults.
6. A database superuser or a leaked service-role key bypasses RLS and triggers can be disabled by a superuser.
7. Restoring an old backup drops newer audit entries.
8. Compliance with privacy law is not claimed.
