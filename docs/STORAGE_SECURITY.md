# Storage Security

Status: design only. Follows `SECURITY_BASELINE.md`, ADR-009. Terms follow `GLOSSARY.md`.

Related: `ARCHITECTURE.md` section 9, `DATABASE_SCHEMA.md` (`documents`, `payment_attempts`, `financial_transactions`), `THREAT_MODEL.md`.

## 1. Buckets

| Bucket | Visibility | Contents | Who writes | Who reads |
|---|---|---|---|---|
| `documents` | Private | Organization documents | FastAPI (service-role adapter) | Browser, through a signed URL issued after an authorization check |
| `payment-proofs` | Private | Payment Proof files, financial receipts (under `receipts/`) | FastAPI | Submitter, `payments.verify` holders (proofs), `finance.view` holders (receipts), through signed URLs |
| `public-assets` | Public | Organization logos, event cover images | FastAPI | Anyone, by public URL |

Rules:
1. Private buckets have `public = false`. No storage policy grants any privilege on them to `anon` or `authenticated`. With no policy, RLS denies by default. A migration test lists `storage.objects` policies and fails if one names a private bucket for those roles.
2. The browser never uploads directly to Storage and never receives the anon-key upload path. Uploads pass through FastAPI.
3. Listing is disabled for the browser. The API never returns storage paths or bucket names (response models omit them).
4. `public-assets` holds only data intended for the public. It never holds documents, proofs, receipts, or tickets.

## 2. Object keys

```
org/{organization_id}/documents/{uuid4_hex}
org/{organization_id}/payment-proofs/{uuid4_hex}
org/{organization_id}/receipts/{uuid4_hex}
org/{organization_id}/public/{logo|cover}/{uuid4_hex}.{ext}
```

1. The random part comes from `uuid.uuid4().hex` or `secrets.token_hex(16)`. The user's filename is never part of the key.
2. The extension for public assets is derived from the detected type, not from the filename.
3. Database check constraints require the key prefix `org/{organization_id}/...` to match the row's `organization_id`.
4. Keys are not secrets. Authorization always applies.

## 3. Upload pipeline

```pascal
PROCEDURE upload(ctx, purpose, stream, claimed_mime, original_filename)
  REQUIRE permission(ctx, purpose.required_permission)          // else 403
  REQUIRE content_length <= purpose.max_bytes                     // else 413, checked from header and while streaming
  head <- read first 16 bytes
  detected <- detect_type_from_magic(head)
  REQUIRE detected IN purpose.allowlist                           // else 415
  REQUIRE claimed_mime = detected OR claimed_mime IS NULL         // mismatch -> 415
  stream_to_buffer_with_limit(stream, purpose.max_bytes)          // abort at limit, never trust header only
  sha256 <- hash(buffer)
  key <- build_key(ctx.organization_id, purpose)
  BEGIN TRANSACTION
    insert metadata row (path, mime = detected, size, sha256, sanitized_name)
    insert audit row
    storage.put(bucket, key, buffer, content_type = detected, upsert = false)
  COMMIT                                                           // on storage failure: rollback; on commit failure: delete object
END PROCEDURE
```

Error codes: content that fails the magic-byte check or the allowlist returns 415 `unsupported_media_type`. A file over the cap for its purpose returns 413 `payload_too_large`. Both use the Error_Envelope from `ARCHITECTURE.md` section 15.

Size caps below are the values of APPROVED decision S-1.

| Purpose | Required permission | Max size (S-1, APPROVED) | Allowlist (detected by magic bytes) |
|---|---|---|---|
| Document | `documents.upload` | 10 MB | PDF, PNG, JPEG, WebP |
| Payment proof | Registrant for own pending payment intent | 5 MB | PDF, PNG, JPEG, WebP |
| Receipt | `finance.record` | 5 MB | PDF, PNG, JPEG, WebP |
| Logo or cover | `org.settings.manage` or `events.manage` | 2 MB | PNG, JPEG, WebP |

1. SVG, HTML, executables, archives, and Office macros formats are not allowed. Office formats are excluded in the MVP to avoid macro and parser risk.
2. The original filename is sanitized (strip path parts, control characters, length 120) and stored for display only. It is never used in a path.
3. Files are stored with the detected content type, not the claimed one. Downloads set `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff` where Storage allows it. Otherwise the frontend downloads with the `download` attribute and does not render files inline.
4. Image re-encoding and malware scanning are out of scope. State this limit in the report.
5. The Storage_Adapter (the FastAPI storage component) is the only component that holds the Supabase service-role key and the only one that writes objects or creates signed URLs. The key lives only in backend environment variables. No router, service, or repository reads it directly.

## 4. Signed URL issuance

```pascal
PROCEDURE issue_access_url(ctx, object_ref)
  row <- scoped lookup by id AND organization_id = ctx.organization_id AND archived_at IS NULL
  IF row IS NULL THEN RAISE NotFound                               // 404, also for foreign organization
  REQUIRE access_allowed(ctx, row)                                  // access level, permission, or ownership
        ELSE RAISE NotFound                                         // 404 not 403, no existence leak
  ttl <- MIN(SIGNED_URL_TTL_SECONDS, 300)
  url <- storage.create_signed_url(bucket, row.path, ttl)           // service-role adapter
  audit.append(action_for(object_ref.kind), target = row.id)        // document, proof, and receipt each have an action; no URL in metadata
  RETURN {url, expires_at = now + ttl}
END PROCEDURE
```

| Rule | Value |
|---|---|
| Default TTL | 60 seconds |
| Hard maximum | 300 seconds (R-DOC-2) |
| Issued by | `POST .../access-url`, `.../proof-url`, `.../receipt-url` (POST because each call is audited) |
| Stored | Never. Not in the database, not in logs (the log redactor removes `signed_url` keys and URL query strings) |
| Cacheable | Response sets `Cache-Control: no-store` |
| Rate limit | Issuance endpoints are rate limited (decision P-4, APPROVED). Limited requests return 429 |
| Reuse after expiry | Storage returns an error. The frontend asks for a new URL. No server state needed |
| Revocation | A signed URL cannot be revoked before expiry. The short TTL is the control. Archiving a document stops new URLs only |

Access rules by object:

| Object | Who may get a URL |
|---|---|
| Document, level `members` | Active member of the organization |
| Document, level `restricted` | `documents.view_restricted` or `documents.manage` |
| Payment proof | The submitter, or `payments.verify` in the organization |
| Receipt | `finance.view` in the organization |
| Public asset | Everyone (public URL, no signing) |

A suspended or removed member resolves to no permissions, so URL issuance fails with 404.

## 5. Expired and unauthorized access

| Case | Expected result |
|---|---|
| Signed URL used after TTL | Storage denies. Test with a short TTL fixture and a clock advance |
| Signed URL for object path tampered | Storage denies (signature mismatch) |
| Member of Organization A requests a document of Organization B by ID | 404 from the API. No URL |
| Member without `documents.view_restricted` requests a restricted document | 404 |
| Direct request to the bucket path without a token | Denied (private bucket) |
| Direct PostgREST or Storage API call with anon key | Denied (no policy) |
| Removed member reuses an unexpired URL issued earlier | Works until expiry. Accepted residual risk, bounded by 300 seconds |

## 6. Retention and deletion

1. Documents are archived logically. The object is kept. A manual, audited purge procedure may remove objects. Payment proofs and receipts are retained because they back financial and payment records, which are never hard-deleted.
2. Backups of Storage objects are separate from database backups (`ARCHITECTURE.md` section 17).
3. No personal data other than what the file contains is stored. Users should not upload identity documents. The upload screen says so.

## 7. Tests

| ID | Test |
|---|---|
| ST-01 | Upload with a PDF extension and executable bytes returns 415 |
| ST-02 | Oversize upload returns 413 and no object or row exists |
| ST-03 | Storage failure leaves no metadata row. Commit failure removes the object |
| ST-04 | Filename `../../x.pdf` never appears in the key |
| ST-05 | Signed URL TTL never exceeds 300 seconds even if configured higher |
| ST-06 | Expired URL is rejected by Storage |
| ST-07 | Cross-organization and restricted-level requests return 404 |
| ST-08 | Policy audit: no `anon` or `authenticated` policy on private buckets |
| ST-09 | Log capture contains no signed URL |
| ST-10 | API responses contain no `storage_path` or bucket name |
