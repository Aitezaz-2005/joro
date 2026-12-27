# Organization Status Access

Status: delivered by spec `04-organization-tenancy`. The matrix below is the single source of truth for what each caller can do per organization status. It mirrors `evaluate_access` in `backend/app/organizations/access.py`, and a test parses this file and compares it with that function (Property 5).

Related: `API_PLAN.md`, `DATABASE_SCHEMA.md`, `SECURITY_BASELINE.md`, `RBAC_MATRIX.md`.

## 1. Statuses

| Status | Meaning |
|---|---|
| `pending` | Application submitted, awaiting Platform Administrator review. |
| `approved` | Operational. The only status that allows operational routes and public pages. |
| `rejected` | Terminal. The application was declined, with a reason. |
| `suspended` | Platform Administrator stopped operation. Data is kept. `reinstate` returns to `approved`. |

Transitions: `approve` (`pending` to `approved`), `reject` (`pending` to `rejected`), `suspend` (`approved` to `suspended`), `reinstate` (`suspended` to `approved`). Every other pair is rejected with 409 `invalid_transition`. `reject` and `suspend` require a reason of 1 to 500 characters.

## 2. Route kinds

| Kind (`access_kind`) | Used by | Rule |
|---|---|---|
| `status_readable` | `GET /organizations/{organization_id}` | Active member or owner of any status. Shows the status and, for the owner, the reason. |
| `active_only` | Future operational member routes | Active member, organization `approved`. |
| `owner_active_only` | `PATCH /organizations/{organization_id}`, `POST .../ownership-transfer` | Active owner, organization `approved`. The Operational_Guard runs before the owner check (D-8). |
| `platform` | `/api/v1/platform/...` | `profiles.is_platform_admin` read from the database on every request. Independent of organization status. |
| `public` | `/api/v1/public/...` | No caller. Approved organizations only. |

## 3. Matrix

Cell values are the HTTP result. "allow" means 200 (or 201 for creation). `404` is the uniform `not_found` body. `403 not_operational` is `organization_not_operational`. `403` is `forbidden`.

Relations: **Owner** and **Member** are active members of that organization. **Pending member** and **Non-member** (including suspended or removed members) cannot resolve the organization. **Platform Administrator** is an administrator who is not a member of that organization (D-12).

### 3.1 `status_readable` (organization detail)

| Status | Owner | Member | Pending member | Non-member | Platform Administrator | Anonymous |
|---|---|---|---|---|---|---|
| `pending` | allow | allow | 404 | 404 | 404 | 401 |
| `approved` | allow | allow | 404 | 404 | 404 | 401 |
| `rejected` | allow | allow | 404 | 404 | 404 | 401 |
| `suspended` | allow | allow | 404 | 404 | 404 | 401 |

### 3.2 `active_only`

| Status | Owner | Member | Pending member | Non-member | Platform Administrator | Anonymous |
|---|---|---|---|---|---|---|
| `pending` | 403 not_operational | 403 not_operational | 404 | 404 | 404 | 401 |
| `approved` | allow | allow | 404 | 404 | 404 | 401 |
| `rejected` | 403 not_operational | 403 not_operational | 404 | 404 | 404 | 401 |
| `suspended` | 403 not_operational | 403 not_operational | 404 | 404 | 404 | 401 |

### 3.3 `owner_active_only` (settings update, ownership transfer)

| Status | Owner | Member | Pending member | Non-member | Platform Administrator | Anonymous |
|---|---|---|---|---|---|---|
| `pending` | 403 not_operational | 403 not_operational | 404 | 404 | 404 | 401 |
| `approved` | allow | 403 forbidden | 404 | 404 | 404 | 401 |
| `rejected` | 403 not_operational | 403 not_operational | 404 | 404 | 404 | 401 |
| `suspended` | 403 not_operational | 403 not_operational | 404 | 404 | 404 | 401 |

### 3.4 `platform`

Organization status has no effect. Every row is the same.

| Status | Owner (not admin) | Member | Non-member | Platform Administrator | Anonymous |
|---|---|---|---|---|---|
| any | 403 forbidden | 403 forbidden | 403 forbidden | allow | 401 |

### 3.5 `public`

The caller relation has no effect.

| Status | Any caller, including anonymous |
|---|---|
| `pending` | 404 |
| `approved` | allow |
| `rejected` | 404 |
| `suspended` | 404 |

## 4. Public routes

| Route | Behavior |
|---|---|
| `GET /api/v1/public/organizations` | Approved organizations only, ordered by `name, slug`, `limit` at most 50. |
| `GET /api/v1/public/organizations/{slug}` | One approved organization. Slug is normalized with ASCII-only lowercasing. Any other status or an unknown slug returns the same 404. |

Public responses contain only the Public_Fields: `slug`, `name`, `description`, `category_code`, `category_label`, `logo_path`. They never contain `id`, `status`, `status_reason`, `currency`, `created_by`, or `decided_by`.

Role (D-10): public routes run `SET LOCAL ROLE app_authenticated` with empty claims and read `public.public_organizations` only. With no claims, RLS returns no rows from any table. If a dedicated `app_public` role is preferred later, update `docs/AUTHENTICATION.md`.

## 5. Behavior notes

- A suspended or rejected organization keeps all its rows. Reinstating restores operation with no data change.
- Platform Administrators use `/platform` routes. They get 404 on organization-scoped routes unless they are members.
- Status and reason changes happen only through the decision route. No other route writes `status`, `status_reason`, `slug`, or `is_platform_admin`.
