"""Appointment booking, availability calculation, rescheduling, and cancellation service."""

from datetime import UTC, date, datetime, time, timedelta, tzinfo
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    ACTIVE_APPOINTMENT_STATUSES,
    AppointmentStatus,
    ChannelType,
    CustomerLifecycleStatus,
    FollowUpStatus,
    FollowUpType,
    NotificationSeverity,
)
from app.core.exceptions import ConflictError, ResourceNotFoundError, ValidationError
from app.core.timezone import TimezoneResolver
from app.models.appointment import Appointment
from app.models.business import BusinessProfile, Service, StaffAvailability, StaffMember
from app.models.crm import FollowUp, Notification
from app.models.tenant import Customer
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.business_repository import BusinessRepository
from app.repositories.crm_repository import CRMRepository
from app.schemas.clinic import AppointmentDTO, AvailableSlotDTO


class AppointmentService:
    """Owns all booking rules, timezone conversion, and double-booking prevention."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._appointments = AppointmentRepository(session)
        self._business = BusinessRepository(session)
        self._crm = CRMRepository(session)

    async def check_availability(
        self,
        tenant_id: UUID,
        target_date: date,
        service_id: UUID | None = None,
        staff_id: UUID | None = None,
    ) -> list[AvailableSlotDTO]:
        """Compute real-time bookable slots respecting staff hours, duration, and bookings."""
        profile = await self._business.get_profile(tenant_id)
        tz_name = profile.timezone if profile else "Africa/Cairo"
        tz = TimezoneResolver.resolve(tz_name)

        service = await self._resolve_service(tenant_id, service_id)
        staff_list = await self._resolve_staff_list(tenant_id, staff_id)
        if service is None or not staff_list:
            return []

        day_start_utc = datetime.combine(target_date, time.min, tzinfo=tz).astimezone(UTC)
        day_end_utc = datetime.combine(target_date, time.max, tzinfo=tz).astimezone(UTC)
        day_bookings = await self._appointments.list_appointments(
            tenant_id=tenant_id,
            start_after=day_start_utc - timedelta(hours=4),
            start_before=day_end_utc + timedelta(hours=4),
        )
        active_bookings = [b for b in day_bookings if b.status in ACTIVE_APPOINTMENT_STATUSES]

        slots: list[AvailableSlotDTO] = []
        weekday = target_date.weekday()
        for member in staff_list:
            rules = await self._business.list_staff_availability(tenant_id, member.id)
            day_rule = next((r for r in rules if r.day_of_week == weekday and r.is_active), None)
            if day_rule is None:
                continue
            slots.extend(
                self._build_staff_day_slots(
                    member=member,
                    service=service,
                    rule=day_rule,
                    target_date=target_date,
                    tz=tz,
                    tz_name=tz_name,
                    active_bookings=active_bookings,
                )
            )
        return slots

    async def create_appointment(
        self,
        tenant_id: UUID,
        customer_id: UUID,
        staff_id: UUID,
        service_id: UUID,
        start_time: datetime,
        source_channel: ChannelType = ChannelType.WEB_CHAT,
        conversation_id: UUID | None = None,
        notes: str | None = None,
        idempotency_key: str | None = None,
    ) -> AppointmentDTO:
        """Validate rules, prevent double booking, create appointment, reminder & alert."""
        if idempotency_key:
            existing = await self._appointments.get_by_idempotency_key(tenant_id, idempotency_key)
            if existing is not None:
                return await self.to_dto(tenant_id, existing)

        customer, staff, service, profile = await self._load_booking_entities(
            tenant_id, customer_id, staff_id, service_id
        )
        start_utc = self._ensure_utc(start_time)
        end_utc = start_utc + timedelta(minutes=service.duration_minutes)

        await self._validate_schedule_and_conflicts(
            tenant_id=tenant_id,
            staff=staff,
            profile=profile,
            start_utc=start_utc,
            end_utc=end_utc,
        )

        booking_code = self._generate_booking_code(start_utc)
        appointment = Appointment(
            tenant_id=tenant_id,
            booking_code=booking_code,
            customer_id=customer.id,
            staff_id=staff.id,
            service_id=service.id,
            conversation_id=conversation_id,
            start_time=start_utc,
            end_time=end_utc,
            status=AppointmentStatus.CONFIRMED.value,
            price_egp=service.price_egp,
            source_channel=source_channel.value,
            notes=notes,
            idempotency_key=idempotency_key,
        )
        try:
            await self._appointments.create(appointment)
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("Requested slot is already booked for this doctor.") from exc

        if customer.lifecycle_status in {
            CustomerLifecycleStatus.LEAD.value,
            CustomerLifecycleStatus.PROSPECT.value,
        }:
            customer.lifecycle_status = CustomerLifecycleStatus.PATIENT.value

        await self._schedule_reminder_and_notify(
            tenant_id=tenant_id,
            appointment=appointment,
            customer=customer,
            staff=staff,
            service=service,
            channel=source_channel.value,
        )
        await self._session.commit()
        return await self.to_dto(tenant_id, appointment)

    async def reschedule_appointment(
        self,
        tenant_id: UUID,
        appointment_id: UUID,
        new_start_time: datetime,
        reason: str,
        new_staff_id: UUID | None = None,
    ) -> AppointmentDTO:
        """Move an appointment safely after checking availability and storing reason."""
        appt = await self._appointments.get_by_id(tenant_id, appointment_id)
        if appt is None:
            raise ResourceNotFoundError(f"Appointment '{appointment_id}' was not found.")
        if appt.status in {AppointmentStatus.CANCELLED.value, AppointmentStatus.COMPLETED.value}:
            raise ValidationError(f"Cannot reschedule an appointment with status '{appt.status}'.")

        target_staff_id = new_staff_id or appt.staff_id
        staff = await self._business.get_staff_by_id(tenant_id, target_staff_id)
        service = await self._business.get_service_by_id(tenant_id, appt.service_id)
        if staff is None or service is None:
            raise ResourceNotFoundError("Associated doctor or service was not found.")

        profile = await self._business.get_profile(tenant_id)
        start_utc = self._ensure_utc(new_start_time)
        end_utc = start_utc + timedelta(minutes=service.duration_minutes)

        await self._validate_schedule_and_conflicts(
            tenant_id=tenant_id,
            staff=staff,
            profile=profile,
            start_utc=start_utc,
            end_utc=end_utc,
            exclude_appointment_id=appt.id,
        )

        appt.staff_id = staff.id
        appt.start_time = start_utc
        appt.end_time = end_utc
        appt.reschedule_reason = reason.strip()
        appt.reminder_sent = False

        await self._crm.create_notification(
            Notification(
                tenant_id=tenant_id,
                category="appointment_rescheduled",
                title=f"Appointment {appt.booking_code} Rescheduled",
                message=f"Moved to {start_utc.strftime('%Y-%m-%d %H:%M UTC')} — Reason: {reason}",
                severity=NotificationSeverity.INFO.value,
                metadata_json={"appointment_id": str(appt.id), "booking_code": appt.booking_code},
            )
        )
        await self._session.commit()
        return await self.to_dto(tenant_id, appt)

    async def cancel_appointment(
        self,
        tenant_id: UUID,
        appointment_id: UUID,
        reason: str,
    ) -> AppointmentDTO:
        """Cancel an appointment, record cancellation reason, and notify clinic owner."""
        appt = await self._appointments.get_by_id(tenant_id, appointment_id)
        if appt is None:
            raise ResourceNotFoundError(f"Appointment '{appointment_id}' was not found.")
        if appt.status == AppointmentStatus.CANCELLED.value:
            return await self.to_dto(tenant_id, appt)

        appt.status = AppointmentStatus.CANCELLED.value
        appt.cancellation_reason = reason.strip()

        await self._crm.create_notification(
            Notification(
                tenant_id=tenant_id,
                category="appointment_cancelled",
                title=f"Appointment {appt.booking_code} Cancelled",
                message=f"Cancellation reason: {reason}",
                severity=NotificationSeverity.WARNING.value,
                metadata_json={"appointment_id": str(appt.id), "booking_code": appt.booking_code},
            )
        )
        await self._session.commit()
        return await self.to_dto(tenant_id, appt)

    async def update_status(
        self,
        tenant_id: UUID,
        appointment_id: UUID,
        new_status: AppointmentStatus,
        notes: str | None = None,
    ) -> AppointmentDTO:
        """Update appointment status and auto-schedule post-visit feedback on completion."""
        appt = await self._appointments.get_by_id(tenant_id, appointment_id)
        if appt is None:
            raise ResourceNotFoundError(f"Appointment '{appointment_id}' was not found.")

        appt.status = new_status.value
        if notes is not None:
            appt.notes = notes

        if new_status == AppointmentStatus.COMPLETED and not appt.feedback_requested:
            appt.feedback_requested = True
            await self._crm.create_followup(
                FollowUp(
                    tenant_id=tenant_id,
                    customer_id=appt.customer_id,
                    appointment_id=appt.id,
                    followup_type=FollowUpType.POST_VISIT_FEEDBACK.value,
                    channel=appt.source_channel,
                    status=FollowUpStatus.SCHEDULED.value,
                    scheduled_at=datetime.now(UTC) + timedelta(hours=2),
                    message_content=(
                        f"شكراً لزيارتك لعيادتنا! نتمنى تكون تجربتك في موعد {appt.booking_code} "
                        "ممتازة. ممكن تقيّم زيارتك من 1 لـ 5؟"
                    ),
                )
            )
        await self._session.commit()
        return await self.to_dto(tenant_id, appt)

    async def list_enriched(
        self,
        tenant_id: UUID,
        staff_id: UUID | None = None,
        service_id: UUID | None = None,
        customer_id: UUID | None = None,
        status: str | None = None,
        start_after: datetime | None = None,
        start_before: datetime | None = None,
    ) -> list[AppointmentDTO]:
        """Return enriched appointment DTOs joined with patient, doctor, and service names."""
        rows = await self._appointments.list_appointments(
            tenant_id=tenant_id,
            staff_id=staff_id,
            service_id=service_id,
            customer_id=customer_id,
            status=status,
            start_after=start_after,
            start_before=start_before,
        )
        return [await self.to_dto(tenant_id, row) for row in rows]

    async def to_dto(self, tenant_id: UUID, appt: Appointment) -> AppointmentDTO:
        """Hydrate an Appointment ORM row with customer, staff, and service metadata."""
        customer = await self._crm.get_customer_by_id(tenant_id, appt.customer_id)
        staff = await self._business.get_staff_by_id(tenant_id, appt.staff_id)
        service = await self._business.get_service_by_id(tenant_id, appt.service_id)
        duration = service.duration_minutes if service else 30
        return AppointmentDTO(
            id=appt.id,
            booking_code=appt.booking_code,
            customer_id=appt.customer_id,
            customer_name=(customer.display_name or customer.external_user_id)
            if customer
            else "N/A",
            customer_phone=customer.phone if customer else None,
            staff_id=appt.staff_id,
            staff_name=staff.name if staff else "Unknown Doctor",
            service_id=appt.service_id,
            service_name=service.name if service else "Dental Service",
            duration_minutes=duration,
            start_time=self._ensure_utc(appt.start_time),
            end_time=self._ensure_utc(appt.end_time),
            status=AppointmentStatus(appt.status),
            price_egp=appt.price_egp,
            source_channel=appt.source_channel,
            notes=appt.notes,
            cancellation_reason=appt.cancellation_reason,
            reschedule_reason=appt.reschedule_reason,
            reminder_sent=appt.reminder_sent,
            feedback_requested=appt.feedback_requested,
            created_at=self._ensure_utc(appt.created_at),
        )

    async def _load_booking_entities(
        self, tenant_id: UUID, customer_id: UUID, staff_id: UUID, service_id: UUID
    ) -> tuple[Customer, StaffMember, Service, BusinessProfile | None]:
        customer = await self._crm.get_customer_by_id(tenant_id, customer_id)
        if customer is None:
            raise ResourceNotFoundError(f"Customer '{customer_id}' was not found.")
        staff = await self._business.get_staff_by_id(tenant_id, staff_id)
        if staff is None or not staff.is_active:
            raise ResourceNotFoundError(f"Active doctor/staff '{staff_id}' was not found.")
        service = await self._business.get_service_by_id(tenant_id, service_id)
        if service is None or not service.is_active:
            raise ResourceNotFoundError(f"Active service '{service_id}' was not found.")
        profile = await self._business.get_profile(tenant_id)
        return customer, staff, service, profile

    async def _validate_schedule_and_conflicts(
        self,
        tenant_id: UUID,
        staff: StaffMember,
        profile: BusinessProfile | None,
        start_utc: datetime,
        end_utc: datetime,
        exclude_appointment_id: UUID | None = None,
    ) -> None:
        tz_name = profile.timezone if profile else "Africa/Cairo"
        tz = TimezoneResolver.resolve(tz_name)
        local_start = start_utc.astimezone(tz)
        local_end = end_utc.astimezone(tz)
        rules = await self._business.list_staff_availability(tenant_id, staff.id)
        if rules:
            day_rule = next(
                (r for r in rules if r.day_of_week == local_start.weekday() and r.is_active),
                None,
            )
            if day_rule is None:
                raise ValidationError(
                    f"{staff.name} is not available on {local_start.strftime('%A')}."
                )
            win_start = self._parse_hhmm(day_rule.start_time)
            win_end = self._parse_hhmm(day_rule.end_time)
            if local_start.time() < win_start or local_end.time() > win_end:
                raise ValidationError(
                    f"{staff.name} works {day_rule.start_time}-{day_rule.end_time} "
                    f"({tz_name}) on {local_start.strftime('%A')}."
                )

        conflicts = await self._appointments.find_overlapping_active(
            tenant_id=tenant_id,
            staff_id=staff.id,
            start_time=start_utc,
            end_time=end_utc,
            exclude_appointment_id=exclude_appointment_id,
        )
        if conflicts:
            raise ConflictError(
                f"Double booking prevented: {staff.name} already has booking "
                f"{conflicts[0].booking_code} overlapping this time slot."
            )

    async def _schedule_reminder_and_notify(
        self,
        tenant_id: UUID,
        appointment: Appointment,
        customer: Customer,
        staff: StaffMember,
        service: Service,
        channel: str,
    ) -> None:
        reminder_at = max(datetime.now(UTC), appointment.start_time - timedelta(hours=24))
        if not customer.opt_out_followups:
            await self._crm.create_followup(
                FollowUp(
                    tenant_id=tenant_id,
                    customer_id=customer.id,
                    appointment_id=appointment.id,
                    followup_type=FollowUpType.APPOINTMENT_REMINDER.value,
                    channel=channel,
                    status=FollowUpStatus.SCHEDULED.value,
                    scheduled_at=reminder_at,
                    message_content=(
                        f"تذكير بموعدك ({appointment.booking_code}) لخدمة {service.name} "
                        f"مع {staff.name} يوم "
                        f"{appointment.start_time.strftime('%Y-%m-%d %H:%M UTC')}."
                    ),
                )
            )
        await self._crm.create_notification(
            Notification(
                tenant_id=tenant_id,
                category="new_booking",
                title=f"New Booking {appointment.booking_code} — {service.name}",
                message=(
                    f"{customer.display_name or customer.external_user_id} booked {service.name} "
                    f"with {staff.name} ({appointment.price_egp:.0f} EGP)."
                ),
                severity=NotificationSeverity.INFO.value,
                metadata_json={"appointment_id": str(appointment.id)},
            )
        )

    def _build_staff_day_slots(
        self,
        member: StaffMember,
        service: Service,
        rule: StaffAvailability,
        target_date: date,
        tz: tzinfo,
        tz_name: str,
        active_bookings: list[Appointment],
    ) -> list[AvailableSlotDTO]:
        step = max(15, rule.slot_duration_minutes)
        cursor_local = datetime.combine(target_date, self._parse_hhmm(rule.start_time), tzinfo=tz)
        limit_local = datetime.combine(target_date, self._parse_hhmm(rule.end_time), tzinfo=tz)
        staff_bookings = [b for b in active_bookings if b.staff_id == member.id]
        result: list[AvailableSlotDTO] = []

        while cursor_local + timedelta(minutes=service.duration_minutes) <= limit_local:
            slot_end_local = cursor_local + timedelta(minutes=service.duration_minutes)
            start_utc = cursor_local.astimezone(UTC)
            end_utc = slot_end_local.astimezone(UTC)
            overlaps = any(
                self._ensure_utc(b.start_time) < end_utc
                and self._ensure_utc(b.end_time) > start_utc
                for b in staff_bookings
            )
            if not overlaps:
                result.append(
                    AvailableSlotDTO(
                        staff_id=member.id,
                        staff_name=member.name,
                        service_id=service.id,
                        service_name=service.name,
                        start_time_utc=start_utc,
                        end_time_utc=end_utc,
                        local_date=target_date.isoformat(),
                        local_start_time=cursor_local.strftime("%H:%M"),
                        local_end_time=slot_end_local.strftime("%H:%M"),
                        timezone=tz_name,
                    )
                )
            cursor_local += timedelta(minutes=step)
        return result

    async def _resolve_service(self, tenant_id: UUID, service_id: UUID | None) -> Service | None:
        if service_id is not None:
            return await self._business.get_service_by_id(tenant_id, service_id)
        services = await self._business.list_services(tenant_id, active_only=True)
        return services[0] if services else None

    async def _resolve_staff_list(
        self, tenant_id: UUID, staff_id: UUID | None
    ) -> list[StaffMember]:
        if staff_id is not None:
            member = await self._business.get_staff_by_id(tenant_id, staff_id)
            return [member] if (member and member.is_active) else []
        return await self._business.list_staff(tenant_id, active_only=True)

    @staticmethod
    def _parse_hhmm(raw: str) -> time:
        hour_str, minute_str = raw.split(":")
        return time(hour=int(hour_str), minute=int(minute_str))

    @staticmethod
    def _ensure_utc(dt: datetime) -> datetime:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)

    @staticmethod
    def _generate_booking_code(start_utc: datetime) -> str:
        from secrets import token_hex

        return f"APT-{start_utc.strftime('%m%d')}-{token_hex(2).upper()}"
