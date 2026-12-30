"""Operational FinOps analytics and human escalation queue endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    authorize_tenant_access,
    get_app_settings,
    get_db_session,
    get_optional_principal,
)
from app.core.config import Settings
from app.core.constants import EscalationStatus
from app.core.security import AuthenticatedPrincipal
from app.schemas.conversation import EscalationDTO
from app.schemas.crm import ClinicAnalyticsDTO
from app.schemas.webhook import AnalyticsOverviewDTO, EscalationUpdateRequest
from app.services.analytics_service import AnalyticsService
from app.services.clinic_analytics_service import ClinicAnalyticsService

router = APIRouter(tags=["Analytics & Escalations"])


@router.get("/analytics/clinic-overview", response_model=ClinicAnalyticsDTO)
async def get_clinic_analytics_overview(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> ClinicAnalyticsDTO:
    """Return full Clinic Manager KPIs, conversion funnel, service revenue, and trends."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="analytics:read",
    )
    return await ClinicAnalyticsService(session).get_clinic_overview(tenant_id, tenant_slug)


@router.get("/analytics/overview", response_model=AnalyticsOverviewDTO)
async def get_analytics_overview(
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> AnalyticsOverviewDTO:
    """Return live AI latency, token FinOps, escalation, dialect, and channel metrics."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="analytics:read",
    )
    return await AnalyticsService(session).get_overview(tenant_id, tenant_slug)


@router.get("/escalations", response_model=list[EscalationDTO])
async def list_escalations(
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    status_filter: EscalationStatus | None = Query(default=None, alias="status"),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[EscalationDTO]:
    """List human handoff escalations for a tenant."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:read",
    )
    items = await AnalyticsService(session).list_escalations(tenant_id, status_filter)
    return [EscalationDTO.model_validate(item) for item in items]


@router.patch("/escalations/{escalation_id}", response_model=EscalationDTO)
async def update_escalation(
    escalation_id: UUID,
    payload: EscalationUpdateRequest,
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> EscalationDTO:
    """Update escalation status (e.g., mark in_progress or resolved)."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="conversations:write",
    )
    updated = await AnalyticsService(session).update_escalation_status(
        tenant_id=tenant_id,
        escalation_id=escalation_id,
        new_status=payload.status,
    )
    return EscalationDTO.model_validate(updated)
