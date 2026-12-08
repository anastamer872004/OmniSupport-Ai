"""Operational FinOps analytics and human escalation queue endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db_session
from app.core.constants import EscalationStatus
from app.core.exceptions import ResourceNotFoundError
from app.repositories.tenant_repository import TenantRepository
from app.schemas.conversation import EscalationDTO
from app.schemas.crm import ClinicAnalyticsDTO
from app.schemas.webhook import AnalyticsOverviewDTO, EscalationUpdateRequest
from app.services.analytics_service import AnalyticsService
from app.services.clinic_analytics_service import ClinicAnalyticsService

router = APIRouter(tags=["Analytics & Escalations"])


@router.get("/analytics/clinic-overview", response_model=ClinicAnalyticsDTO)
async def get_clinic_analytics_overview(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    session: AsyncSession = Depends(get_db_session),
) -> ClinicAnalyticsDTO:
    """Return full Clinic Manager KPIs, conversion funnel, service revenue, and trends."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")
    return await ClinicAnalyticsService(session).get_clinic_overview(tenant.id, tenant.slug)


@router.get("/analytics/overview", response_model=AnalyticsOverviewDTO)
async def get_analytics_overview(
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    session: AsyncSession = Depends(get_db_session),
) -> AnalyticsOverviewDTO:
    """Return live AI latency, token FinOps, escalation, dialect, and channel metrics."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")
    return await AnalyticsService(session).get_overview(tenant.id, tenant.slug)


@router.get("/escalations", response_model=list[EscalationDTO])
async def list_escalations(
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    status_filter: EscalationStatus | None = Query(default=None, alias="status"),
    session: AsyncSession = Depends(get_db_session),
) -> list[EscalationDTO]:
    """List human handoff escalations for a tenant."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")
    items = await AnalyticsService(session).list_escalations(tenant.id, status_filter)
    return [EscalationDTO.model_validate(item) for item in items]


@router.patch("/escalations/{escalation_id}", response_model=EscalationDTO)
async def update_escalation(
    escalation_id: UUID,
    payload: EscalationUpdateRequest,
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    session: AsyncSession = Depends(get_db_session),
) -> EscalationDTO:
    """Update escalation status (e.g., mark in_progress or resolved)."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")
    updated = await AnalyticsService(session).update_escalation_status(
        tenant_id=tenant.id,
        escalation_id=escalation_id,
        new_status=payload.status,
    )
    return EscalationDTO.model_validate(updated)
