"""Tenant-scoped Appointment repository with overlap conflict checks."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ACTIVE_APPOINTMENT_STATUSES
from app.models.appointment import Appointment


class AppointmentRepository:
    """Data access layer for appointments and concurrency-safe conflict detection."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, tenant_id: UUID, appointment_id: UUID) -> Appointment | None:
        """Fetch an appointment strictly within tenant scope."""
        stmt = select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.id == appointment_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_booking_code(self, tenant_id: UUID, booking_code: str) -> Appointment | None:
        """Fetch an appointment by human-readable booking code (e.g. APT-1001)."""
        stmt = select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.booking_code == booking_code.strip().upper(),
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_idempotency_key(
        self, tenant_id: UUID, idempotency_key: str
    ) -> Appointment | None:
        """Fetch an existing appointment created with the same idempotency key."""
        stmt = select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.idempotency_key == idempotency_key,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_appointments(
        self,
        tenant_id: UUID,
        staff_id: UUID | None = None,
        service_id: UUID | None = None,
        customer_id: UUID | None = None,
        status: str | None = None,
        start_after: datetime | None = None,
        start_before: datetime | None = None,
        limit: int = 200,
    ) -> list[Appointment]:
        """List filtered appointments ordered chronologically."""
        stmt = select(Appointment).where(Appointment.tenant_id == tenant_id)
        if staff_id is not None:
            stmt = stmt.where(Appointment.staff_id == staff_id)
        if service_id is not None:
            stmt = stmt.where(Appointment.service_id == service_id)
        if customer_id is not None:
            stmt = stmt.where(Appointment.customer_id == customer_id)
        if status is not None:
            stmt = stmt.where(Appointment.status == status)
        if start_after is not None:
            stmt = stmt.where(Appointment.start_time >= start_after)
        if start_before is not None:
            stmt = stmt.where(Appointment.start_time <= start_before)
        stmt = stmt.order_by(Appointment.start_time.asc()).limit(limit)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def find_overlapping_active(
        self,
        tenant_id: UUID,
        staff_id: UUID,
        start_time: datetime,
        end_time: datetime,
        exclude_appointment_id: UUID | None = None,
    ) -> list[Appointment]:
        """Return active bookings for a staff member overlapping [start_time, end_time)."""
        stmt = select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.staff_id == staff_id,
            Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
            Appointment.start_time < end_time,
            Appointment.end_time > start_time,
        )
        if exclude_appointment_id is not None:
            stmt = stmt.where(Appointment.id != exclude_appointment_id)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def create(self, appointment: Appointment) -> Appointment:
        """Persist a new appointment record."""
        self._session.add(appointment)
        await self._session.flush()
        return appointment
