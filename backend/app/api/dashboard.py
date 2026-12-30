"""Organization dashboard numbers (spec 09).

One route, access kind ``operational_member``: any active member of an approved
organization. A non-member or unknown organization gets the same 404 as every other
organization route. The organization ID comes from the URL path only. The three numbers
come from one database round trip (``app.organization_dashboard``).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_rls_session, rate_limit
from app.auth.tenancy import operational_member
from app.events.guest import DashboardModel, DashboardService
from app.organizations.schemas import OrganizationContext

router = APIRouter(tags=["dashboard"])

_Session = Annotated[AsyncSession, Depends(get_rls_session)]
_Operational = Annotated[OrganizationContext, Depends(operational_member)]


@router.get("/organizations/{organization_id}/dashboard")
async def get_dashboard(
    organization_id: str,
    _limit: Annotated[None, Depends(rate_limit("orgs.dashboard", "read"))],
    ctx: _Operational,
    session: _Session,
) -> DashboardModel:
    return await DashboardService().get(session, ctx.organization_id)
