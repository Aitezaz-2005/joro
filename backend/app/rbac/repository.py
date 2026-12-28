"""Membership, role, and invitation persistence.

Every write calls an ``app.*`` function (``SECURITY DEFINER``) with bound parameters
through the caller's RLS-aware session. Database errors are translated to ``AppError``
by ``translate_db_errors``. Reads run under RLS, and the invitation read never selects
``token_hash`` (the column is not granted to ``app_authenticated``).

Rows are returned as plain dicts whose keys match what ``app.rbac.schemas`` mappers read.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.types import Text

from app.rbac.errors import translate_db_errors

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import TextClause
    from sqlalchemy.ext.asyncio import AsyncSession

Row = dict[str, Any]

_UUID_ARRAY = ARRAY(PG_UUID(as_uuid=True))
_TEXT_ARRAY = ARRAY(Text())

# ---------------------------------------------------------------- statements

_APPLY = text("SELECT membership_id, status FROM app.apply_for_membership(:slug, :request_id)")

_DECIDE = text("SELECT app.decide_membership(:org, :membership, :decision, :request_id) AS status")

_LEAVE = text("SELECT app.leave_organization(:org, :request_id)")

_SET_ROLES = text(
    "SELECT app.set_membership_roles(:org, :membership, :role_ids, :request_id)"
).bindparams(bindparam("role_ids", type_=_UUID_ARRAY))

_CREATE_ROLE = text(
    "SELECT app.create_role(:org, :name, :description, :codes, :request_id) AS id"
).bindparams(bindparam("codes", type_=_TEXT_ARRAY))

_UPDATE_ROLE = text(
    "SELECT app.update_role(:org, :role_id, :name, :description, :codes, :request_id)"
).bindparams(bindparam("codes", type_=_TEXT_ARRAY))

_DELETE_ROLE = text("SELECT app.delete_role(:org, :role_id, :request_id)")

_CREATE_INVITATION = text(
    "SELECT id, created_at, expires_at "
    "FROM app.create_invitation(:org, :email, :role_ids, :token_hash, :request_id)"
).bindparams(bindparam("role_ids", type_=_UUID_ARRAY))

_REVOKE_INVITATION = text("SELECT app.revoke_invitation(:org, :invitation_id, :request_id)")

_ACCEPT_INVITATION = text(
    "SELECT organization_id, membership_id FROM app.accept_invitation(:token_hash, :request_id)"
)

_LIST_MEMBERS = text(
    "SELECT membership_id, user_id, display_name, email, status, is_owner, requested_at, "
    "joined_at, status_changed_at, roles, total_count "
    "FROM app.list_members(:org, :status_filter, :core_team, :limit, :offset)"
)

_DIRECTORY = text(
    "SELECT display_name, total_count FROM app.member_directory(:org, :limit, :offset)"
)

_MY_APPLICATIONS = text(
    "SELECT membership_id, organization_slug, organization_name, status, requested_at, "
    "status_changed_at FROM app.my_applications()"
)

_MY_PERMISSION_CODES = text("SELECT app.my_permission_codes(:org)")

_PERMISSIONS = text(
    "SELECT code, description, area, is_enforced FROM public.permissions ORDER BY sort_order"
)

_ROLE_SELECT = """
SELECT r.id, r.name, r.description, r.template_key, r.is_owner_role AS is_locked,
       COALESCE((SELECT array_agg(p.code ORDER BY p.sort_order)
                   FROM public.role_permissions rp
                   JOIN public.permissions p ON p.id = rp.permission_id
                  WHERE rp.organization_id = r.organization_id AND rp.role_id = r.id),
                ARRAY[]::text[]) AS permission_codes,
       (SELECT count(*) FROM public.membership_roles mr
         WHERE mr.organization_id = r.organization_id AND mr.role_id = r.id) AS member_count,
       r.created_at, r.updated_at
  FROM public.organization_roles r
 WHERE r.organization_id = :org
"""

_LIST_ROLES = text(_ROLE_SELECT + " ORDER BY r.is_owner_role DESC, lower(r.name), r.id")
_GET_ROLE = text(_ROLE_SELECT + " AND r.id = :role_id")

# token_hash is deliberately not selected. The inviter name is visible only for the caller's
# own invitations because profiles RLS is own-row only.
_INVITATION_SELECT = """
SELECT i.id, i.email::text AS email, i.status, i.expires_at, i.created_at,
       COALESCE((SELECT array_agg(ir.role_id ORDER BY ir.role_id)
                   FROM public.organization_invitation_roles ir
                  WHERE ir.organization_id = i.organization_id AND ir.invitation_id = i.id),
                ARRAY[]::uuid[]) AS role_ids,
       pr.display_name AS invited_by_display_name
  FROM public.organization_invitations i
  LEFT JOIN public.profiles pr ON pr.id = i.invited_by
 WHERE i.organization_id = :org
"""

_LIST_INVITATIONS = text(
    "SELECT q.*, count(*) OVER () AS total_count FROM ("  # noqa: S608 - constants only
    + _INVITATION_SELECT
    + " AND (CAST(:status AS text) IS NULL OR i.status = CAST(:status AS text))"
    + ") q ORDER BY q.created_at DESC, q.id LIMIT :limit OFFSET :offset"
)
_GET_INVITATION = text(_INVITATION_SELECT + " AND i.id = :invitation_id")


def _rows(result: Any) -> list[Row]:
    return [dict(m) for m in result.mappings()]


def _with_id(row: Row) -> Row:
    """Membership rows expose ``id`` for ``membership_model``."""
    row["id"] = row["membership_id"]
    return row


async def _run(session: AsyncSession, stmt: TextClause, params: dict[str, Any]) -> Any:
    with translate_db_errors():
        return await session.execute(stmt, params)


class RbacRepository:
    # ---- membership -------------------------------------------------------

    async def apply(self, session: AsyncSession, *, slug: str, request_id: UUID | None) -> Row:
        result = await _run(session, _APPLY, {"slug": slug, "request_id": request_id})
        return dict(result.mappings().one())

    async def decide(
        self,
        session: AsyncSession,
        organization_id: UUID,
        membership_id: UUID,
        *,
        decision: str,
        request_id: UUID | None,
    ) -> str:
        result = await _run(
            session,
            _DECIDE,
            {
                "org": organization_id,
                "membership": membership_id,
                "decision": decision,
                "request_id": request_id,
            },
        )
        return str(result.scalar_one())

    async def leave(
        self, session: AsyncSession, organization_id: UUID, *, request_id: UUID | None
    ) -> None:
        await _run(session, _LEAVE, {"org": organization_id, "request_id": request_id})

    async def set_membership_roles(
        self,
        session: AsyncSession,
        organization_id: UUID,
        membership_id: UUID,
        role_ids: Sequence[UUID],
        *,
        request_id: UUID | None,
    ) -> None:
        await _run(
            session,
            _SET_ROLES,
            {
                "org": organization_id,
                "membership": membership_id,
                "role_ids": list(role_ids),
                "request_id": request_id,
            },
        )

    async def list_members(
        self,
        session: AsyncSession,
        organization_id: UUID,
        *,
        status: str | None,
        core_team: bool | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Row], int]:
        result = await _run(
            session,
            _LIST_MEMBERS,
            {
                "org": organization_id,
                "status_filter": status,
                "core_team": core_team,
                "limit": limit,
                "offset": offset,
            },
        )
        rows = [_with_id(r) for r in _rows(result)]
        return rows, int(rows[0]["total_count"]) if rows else 0

    async def member_directory(
        self, session: AsyncSession, organization_id: UUID, *, limit: int, offset: int
    ) -> tuple[list[Row], int]:
        result = await _run(
            session, _DIRECTORY, {"org": organization_id, "limit": limit, "offset": offset}
        )
        rows = _rows(result)
        return rows, int(rows[0]["total_count"]) if rows else 0

    async def my_applications(self, session: AsyncSession) -> list[Row]:
        result = await _run(session, _MY_APPLICATIONS, {})
        rows: list[Row] = []
        for r in _rows(result):
            r["id"] = r["membership_id"]
            r["decided_at"] = r["status_changed_at"] if r["status"] != "pending" else None
            rows.append(r)
        return rows

    async def my_permission_codes(self, session: AsyncSession, organization_id: UUID) -> list[str]:
        result = await _run(session, _MY_PERMISSION_CODES, {"org": organization_id})
        return list(result.scalar_one() or [])

    # ---- roles ------------------------------------------------------------

    async def list_permissions(self, session: AsyncSession) -> list[Row]:
        result = await _run(session, _PERMISSIONS, {})
        return _rows(result)

    async def list_roles(self, session: AsyncSession, organization_id: UUID) -> list[Row]:
        result = await _run(session, _LIST_ROLES, {"org": organization_id})
        return _rows(result)

    async def get_role(
        self, session: AsyncSession, organization_id: UUID, role_id: UUID
    ) -> Row | None:
        result = await _run(session, _GET_ROLE, {"org": organization_id, "role_id": role_id})
        m = result.mappings().first()
        return dict(m) if m is not None else None

    async def create_role(
        self,
        session: AsyncSession,
        organization_id: UUID,
        *,
        name: str,
        description: str,
        permission_codes: Sequence[str],
        request_id: UUID | None,
    ) -> UUID:
        result = await _run(
            session,
            _CREATE_ROLE,
            {
                "org": organization_id,
                "name": name,
                "description": description,
                "codes": list(permission_codes),
                "request_id": request_id,
            },
        )
        return result.scalar_one()  # type: ignore[no-any-return]

    async def update_role(
        self,
        session: AsyncSession,
        organization_id: UUID,
        role_id: UUID,
        *,
        name: str | None,
        description: str | None,
        permission_codes: Sequence[str] | None,
        request_id: UUID | None,
    ) -> None:
        await _run(
            session,
            _UPDATE_ROLE,
            {
                "org": organization_id,
                "role_id": role_id,
                "name": name,
                "description": description,
                "codes": None if permission_codes is None else list(permission_codes),
                "request_id": request_id,
            },
        )

    async def delete_role(
        self,
        session: AsyncSession,
        organization_id: UUID,
        role_id: UUID,
        *,
        request_id: UUID | None,
    ) -> None:
        await _run(
            session,
            _DELETE_ROLE,
            {"org": organization_id, "role_id": role_id, "request_id": request_id},
        )

    # ---- invitations ------------------------------------------------------

    async def create_invitation(
        self,
        session: AsyncSession,
        organization_id: UUID,
        *,
        email: str,
        role_ids: Sequence[UUID],
        token_hash: str,
        request_id: UUID | None,
    ) -> Row:
        result = await _run(
            session,
            _CREATE_INVITATION,
            {
                "org": organization_id,
                "email": email,
                "role_ids": list(role_ids),
                "token_hash": token_hash,
                "request_id": request_id,
            },
        )
        return dict(result.mappings().one())

    async def get_invitation(
        self, session: AsyncSession, organization_id: UUID, invitation_id: UUID
    ) -> Row | None:
        result = await _run(
            session, _GET_INVITATION, {"org": organization_id, "invitation_id": invitation_id}
        )
        m = result.mappings().first()
        return dict(m) if m is not None else None

    async def list_invitations(
        self,
        session: AsyncSession,
        organization_id: UUID,
        *,
        status: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Row], int]:
        result = await _run(
            session,
            _LIST_INVITATIONS,
            {"org": organization_id, "status": status, "limit": limit, "offset": offset},
        )
        rows = _rows(result)
        return rows, int(rows[0]["total_count"]) if rows else 0

    async def revoke_invitation(
        self,
        session: AsyncSession,
        organization_id: UUID,
        invitation_id: UUID,
        *,
        request_id: UUID | None,
    ) -> None:
        await _run(
            session,
            _REVOKE_INVITATION,
            {"org": organization_id, "invitation_id": invitation_id, "request_id": request_id},
        )

    async def accept_invitation(
        self, session: AsyncSession, *, token_hash: str, request_id: UUID | None
    ) -> Row:
        result = await _run(
            session, _ACCEPT_INVITATION, {"token_hash": token_hash, "request_id": request_id}
        )
        return dict(result.mappings().one())
