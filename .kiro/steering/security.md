# Joro Security Rules

Full detail: `docs/SECURITY_BASELINE.md`. These rules apply to every change.

## Tenant isolation
- `organization_id` is the tenant boundary. Every tenant-owned record references an organization. Child tables use composite foreign keys so they cannot point at another organization's parent.
- A user can belong to many organizations. Roles and permissions are scoped per organization.
- Foreign-organization objects return 404. Test cross-organization access for every endpoint.

## Authorization
- FastAPI enforces authorization on every protected operation. React visibility is not authorization.
- PostgreSQL RLS is defense in depth. It is enabled and forced on tenant tables.
- Permissions come from a fixed catalog. Organizations configure roles only from it. Deny by default.
- Never trust frontend-supplied `organization_id`, role, price, payment status, or user ID. Derive from the verified JWT, URL, and database.
- Use explicit Pydantic input schemas with `extra="forbid"` to prevent mass assignment.
- Platform Administrator status is a database flag, never a user-editable JWT claim.
- Never expose the Supabase service-role key to the frontend.

## Payments
- Manual proof plus administrator verification. Payment success is verified server-side only.
- External callbacks and verification actions are idempotent. Guard status transitions and prevent duplicate processing.
- Mark any simulated provider "development simulation".

## QR tickets
- Opaque random tokens (`secrets`), stored hashed, containing no personal data. Check-in is atomic and single-use.

## Files
- Confidential files go in private storage. Allowlist MIME types, check magic bytes, cap size, use random object keys.
- Generate short-lived signed URLs only after authorization.

## Audit and records
- Audit logs are append-only. Never hard-delete financial transactions or audit records. Use adjustments.
- Audit sensitive actions (membership, roles, invitations, events publish, payments, check-ins, finance, documents, admin actions).
- Keep history for membership and roles, registrations, check-ins, and financial adjustments.
- Never log passwords, tokens, provider secrets, or unnecessary personal data.

## Secrets
- Never commit secrets. Use `.env.example` with placeholders only. Real values live in host and GitHub secret stores.
