"""Appointment availability, booking, listing, reschedule, and cancel AI tools (4-8)."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ChannelType
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.business_repository import BusinessRepository
from app.repositories.crm_repository import CRMRepository
from app.services.appointment_service import AppointmentService


class CheckAvailabilityArgs(BaseModel):
    """Validated arguments for real-time slot lookup."""

    target_date: str | None = Field(default=None, description="ISO date YYYY-MM-DD")
    service_id: UUID | None = None
    service_query: str | None = Field(default=None, max_length=100)
    staff_id: UUID | None = None
    staff_query: str | None = Field(default=None, max_length=100)


class CreateAppointmentArgs(BaseModel):
    """Validated arguments for creating a verified appointment."""

    staff_id: UUID | None = None
    service_id: UUID | None = None
    start_time: datetime
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=128)


class GetAppointmentsArgs(BaseModel):
    """Validated arguments for listing customer appointments."""

    booking_code: str | None = Field(default=None, max_length=32)
    status: str | None = Field(default=None, max_length=24)


class RescheduleAppointmentArgs(BaseModel):
    """Validated arguments for rescheduling an appointment with reason."""

    appointment_id: UUID | None = None
    booking_code: str | None = Field(default=None, max_length=32)
    new_start_time: datetime
    reason: str = Field(
        default="Requested by patient via AI assistant", min_length=3, max_length=256
    )
    new_staff_id: UUID | None = None


class CancelAppointmentArgs(BaseModel):
    """Validated arguments for cancelling an appointment with reason."""

    appointment_id: UUID | None = None
    booking_code: str | None = Field(default=None, max_length=32)
    reason: str = Field(
        default="Cancelled by patient via AI assistant", min_length=3, max_length=256
    )


class CheckAvailabilityTool:
    """Tool 4: Check real-time open slots for a date, doctor, and service."""

    def __init__(self, session: AsyncSession) -> None:
        self._service = AppointmentService(session)
        self._business = BusinessRepository(session)

    @property
    def name(self) -> str:
        return "check_availability"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = CheckAvailabilityArgs.model_validate(arguments)
        day = self._resolve_date(parsed.target_date)
        service_id = parsed.service_id or await self._match_service_id(
            tenant_id, parsed.service_query
        )
        staff_id = parsed.staff_id or await self._match_staff_id(tenant_id, parsed.staff_query)
        slots = await self._service.check_availability(
            tenant_id=tenant_id,
            target_date=day,
            service_id=service_id,
            staff_id=staff_id,
        )
        return {
            "date": day.isoformat(),
            "available_count": len(slots),
            "slots": [
                {
                    "staff_id": str(s.staff_id),
                    "staff_name": s.staff_name,
                    "service_id": str(s.service_id),
                    "service_name": s.service_name,
                    "start_time_utc": s.start_time_utc.isoformat(),
                    "local_start_time": s.local_start_time,
                    "local_end_time": s.local_end_time,
                    "timezone": s.timezone,
                }
                for s in slots[:8]
            ],
        }

    async def _match_service_id(self, tenant_id: UUID, query: str | None) -> UUID | None:
        if not query:
            return None
        needle = query.lower()
        for svc in await self._business.list_services(tenant_id, active_only=True):
            if needle in svc.name.lower() or (svc.name_ar and needle in svc.name_ar.lower()):
                return svc.id
        return None

    async def _match_staff_id(self, tenant_id: UUID, query: str | None) -> UUID | None:
        if not query:
            return None
        needle = query.lower()
        for doc in await self._business.list_staff(tenant_id, active_only=True):
            if needle in doc.name.lower() or (doc.name_ar and needle in doc.name_ar.lower()):
                return doc.id
        return None

    @staticmethod
    def _resolve_date(raw: str | None) -> date:
        if raw:
            return date.fromisoformat(raw[:10])
        tomorrow = (datetime.now(UTC) + timedelta(days=1)).date()
        return tomorrow + timedelta(days=1) if tomorrow.weekday() == 4 else tomorrow


class CreateAppointmentTool:
    """Tool 5: Book a real appointment in PostgreSQL with double-booking prevention."""

    def __init__(self, session: AsyncSession) -> None:
        self._service = AppointmentService(session)
        self._business = BusinessRepository(session)
        self._crm = CRMRepository(session)

    @property
    def name(self) -> str:
        return "create_appointment"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = CreateAppointmentArgs.model_validate(arguments)
        customer = await self._crm.get_customer_by_external_id(tenant_id, customer_external_id)
        if customer is None:
            return {"created": False, "error": "customer_not_found"}

        staff_id = parsed.staff_id
        if staff_id is None:
            staff = await self._business.list_staff(tenant_id, active_only=True)
            if not staff:
                return {"created": False, "error": "no_active_staff"}
            staff_id = staff[0].id

        service_id = parsed.service_id
        if service_id is None:
            services = await self._business.list_services(tenant_id, active_only=True)
            if not services:
                return {"created": False, "error": "no_active_services"}
            service_id = services[0].id

        dto = await self._service.create_appointment(
            tenant_id=tenant_id,
            customer_id=customer.id,
            staff_id=staff_id,
            service_id=service_id,
            start_time=parsed.start_time,
            source_channel=ChannelType(customer.channel),
            notes=parsed.notes,
            idempotency_key=parsed.idempotency_key,
        )
        return {
            "created": True,
            "appointment_id": str(dto.id),
            "booking_code": dto.booking_code,
            "staff_name": dto.staff_name,
            "service_name": dto.service_name,
            "start_time": dto.start_time.isoformat(),
            "status": dto.status.value,
            "price_egp": dto.price_egp,
        }


class GetAppointmentsTool:
    """Tool 6: Retrieve a customer's appointments or look up a specific booking code."""

    def __init__(self, session: AsyncSession) -> None:
        self._service = AppointmentService(session)
        self._repo = AppointmentRepository(session)
        self._crm = CRMRepository(session)

    @property
    def name(self) -> str:
        return "get_appointments"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = GetAppointmentsArgs.model_validate(arguments)
        if parsed.booking_code:
            row = await self._repo.get_by_booking_code(tenant_id, parsed.booking_code)
            if row is None:
                return {"count": 0, "appointments": [], "booking_code": parsed.booking_code}
            dto = await self._service.to_dto(tenant_id, row)
            return {"count": 1, "appointments": [dto.model_dump(mode="json")]}

        customer = await self._crm.get_customer_by_external_id(tenant_id, customer_external_id)
        if customer is None:
            return {"count": 0, "appointments": []}
        items = await self._service.list_enriched(
            tenant_id=tenant_id, customer_id=customer.id, status=parsed.status
        )
        return {
            "count": len(items),
            "appointments": [item.model_dump(mode="json") for item in items[:10]],
        }


class RescheduleAppointmentTool:
    """Tool 7: Safely reschedule an existing appointment with conflict check and reason."""

    def __init__(self, session: AsyncSession) -> None:
        self._service = AppointmentService(session)
        self._repo = AppointmentRepository(session)

    @property
    def name(self) -> str:
        return "reschedule_appointment"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = RescheduleAppointmentArgs.model_validate(arguments)
        appt_id = parsed.appointment_id
        if appt_id is None and parsed.booking_code:
            found = await self._repo.get_by_booking_code(tenant_id, parsed.booking_code)
            if found is not None:
                appt_id = found.id
        if appt_id is None:
            return {"rescheduled": False, "error": "appointment_identifier_required"}

        dto = await self._service.reschedule_appointment(
            tenant_id=tenant_id,
            appointment_id=appt_id,
            new_start_time=parsed.new_start_time,
            reason=parsed.reason,
            new_staff_id=parsed.new_staff_id,
        )
        return {
            "rescheduled": True,
            "appointment_id": str(dto.id),
            "booking_code": dto.booking_code,
            "new_start_time": dto.start_time.isoformat(),
            "staff_name": dto.staff_name,
            "reason": dto.reschedule_reason,
        }


class CancelAppointmentTool:
    """Tool 8: Cancel an existing appointment and record the cancellation reason."""

    def __init__(self, session: AsyncSession) -> None:
        self._service = AppointmentService(session)
        self._repo = AppointmentRepository(session)

    @property
    def name(self) -> str:
        return "cancel_appointment"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = CancelAppointmentArgs.model_validate(arguments)
        appt_id = parsed.appointment_id
        if appt_id is None and parsed.booking_code:
            found = await self._repo.get_by_booking_code(tenant_id, parsed.booking_code)
            if found is not None:
                appt_id = found.id
        if appt_id is None:
            return {"cancelled": False, "error": "appointment_identifier_required"}

        dto = await self._service.cancel_appointment(
            tenant_id=tenant_id, appointment_id=appt_id, reason=parsed.reason
        )
        return {
            "cancelled": True,
            "appointment_id": str(dto.id),
            "booking_code": dto.booking_code,
            "status": dto.status.value,
            "reason": dto.cancellation_reason,
        }
