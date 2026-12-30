"""Appointment availability, booking, rescheduling, and cancellation endpoints."""

from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    authorize_tenant_access,
    get_app_settings,
    get_db_session,
    get_optional_principal,
)
from app.core.config import Settings
from app.core.exceptions import ResourceNotFoundError
from app.core.security import AuthenticatedPrincipal
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.tenant_repository import TenantRepository
from app.schemas.clinic import (
    AppointmentCancelRequest,
    AppointmentCreateRequest,
    AppointmentDTO,
    AppointmentRescheduleRequest,
    AppointmentStatusUpdateRequest,
    AvailableSlotDTO,
)
from app.services.appointment_service import AppointmentService

router = APIRouter(prefix="/appointments", tags=["Appointments & Booking"])


@router.get("/availability", response_model=list[AvailableSlotDTO])
async def check_availability(
    target_date: date = Query(..., alias="date"),
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    service_id: UUID | None = Query(default=None),
    staff_id: UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> list[AvailableSlotDTO]:
    """Return real-time available slots respecting doctor hours and active bookings."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")
    return await AppointmentService(session).check_availability(
        tenant_id=tenant.id,
        target_date=target_date,
        service_id=service_id,
        staff_id=staff_id,
    )


@router.get("", response_model=list[AppointmentDTO])
async def list_appointments(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    staff_id: UUID | None = Query(default=None),
    service_id: UUID | None = Query(default=None),
    customer_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    start_after: datetime | None = Query(default=None),
    start_before: datetime | None = Query(default=None),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[AppointmentDTO]:
    """List appointments with calendar range, doctor, service, and status filters."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="appointments:read",
    )
    return await AppointmentService(session).list_enriched(
        tenant_id=tenant_id,
        staff_id=staff_id,
        service_id=service_id,
        customer_id=customer_id,
        status=status_filter,
        start_after=start_after,
        start_before=start_before,
    )


@router.post("", response_model=AppointmentDTO, status_code=status.HTTP_201_CREATED)
async def create_appointment(
    payload: AppointmentCreateRequest,
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> AppointmentDTO:
    """Create a validated appointment with strict double-booking and idempotency protection."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=payload.tenant_slug,
        principal=principal,
        settings=settings,
        permission="appointments:write",
    )
    effective_idem_key = payload.idempotency_key or (
        x_idempotency_key.strip()[:128] if x_idempotency_key else None
    )
    return await AppointmentService(session).create_appointment(
        tenant_id=tenant_id,
        customer_id=payload.customer_id,
        staff_id=payload.staff_id,
        service_id=payload.service_id,
        start_time=payload.start_time,
        source_channel=payload.source_channel,
        conversation_id=payload.conversation_id,
        notes=payload.notes,
        idempotency_key=effective_idem_key,
    )


@router.get("/{appointment_id}", response_model=AppointmentDTO)
async def get_appointment(
    appointment_id: UUID,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> AppointmentDTO:
    """Retrieve a single appointment inside tenant scope."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="appointments:read",
    )
    row = await AppointmentRepository(session).get_by_id(tenant_id, appointment_id)
    if row is None:
        raise ResourceNotFoundError(f"Appointment '{appointment_id}' was not found.")
    return await AppointmentService(session).to_dto(tenant_id, row)


@router.patch("/{appointment_id}/status", response_model=AppointmentDTO)
async def update_appointment_status(
    appointment_id: UUID,
    payload: AppointmentStatusUpdateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> AppointmentDTO:
    """Transition appointment status (Pending, Confirmed, Completed, No-show, Cancelled)."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="appointments:write",
    )
    return await AppointmentService(session).update_status(
        tenant_id=tenant_id,
        appointment_id=appointment_id,
        new_status=payload.status,
        notes=payload.notes,
    )


@router.post("/{appointment_id}/reschedule", response_model=AppointmentDTO)
async def reschedule_appointment(
    appointment_id: UUID,
    payload: AppointmentRescheduleRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> AppointmentDTO:
    """Reschedule an appointment after checking conflicts and recording reason."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="appointments:write",
    )
    return await AppointmentService(session).reschedule_appointment(
        tenant_id=tenant_id,
        appointment_id=appointment_id,
        new_start_time=payload.new_start_time,
        reason=payload.reason,
        new_staff_id=payload.new_staff_id,
    )


@router.post("/{appointment_id}/cancel", response_model=AppointmentDTO)
async def cancel_appointment(
    appointment_id: UUID,
    payload: AppointmentCancelRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> AppointmentDTO:
    """Cancel an appointment with a required cancellation reason."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="appointments:write",
    )
    return await AppointmentService(session).cancel_appointment(
        tenant_id=tenant_id,
        appointment_id=appointment_id,
        reason=payload.reason,
    )
