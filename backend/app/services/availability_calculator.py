"""Pure slot-generation and timezone helper extracted from AppointmentService for SRP."""

from datetime import UTC, date, datetime, time, timedelta, tzinfo

from app.models.appointment import Appointment
from app.models.business import Service, StaffAvailability, StaffMember
from app.schemas.clinic import AvailableSlotDTO


class AvailabilitySlotCalculator:
    """Computes bookable local time slots for a doctor respecting active bookings."""

    @classmethod
    def build_staff_day_slots(
        cls,
        *,
        member: StaffMember,
        service: Service,
        rule: StaffAvailability,
        target_date: date,
        tz: tzinfo,
        tz_name: str,
        active_bookings: list[Appointment],
    ) -> list[AvailableSlotDTO]:
        """Return conflict-free slots for one doctor on target_date."""
        step = max(15, rule.slot_duration_minutes)
        cursor_local = datetime.combine(target_date, cls.parse_hhmm(rule.start_time), tzinfo=tz)
        limit_local = datetime.combine(target_date, cls.parse_hhmm(rule.end_time), tzinfo=tz)
        staff_bookings = [b for b in active_bookings if b.staff_id == member.id]
        result: list[AvailableSlotDTO] = []

        while cursor_local + timedelta(minutes=service.duration_minutes) <= limit_local:
            slot_end_local = cursor_local + timedelta(minutes=service.duration_minutes)
            start_utc = cursor_local.astimezone(UTC)
            end_utc = slot_end_local.astimezone(UTC)
            overlaps = any(
                cls.ensure_utc(b.start_time) < end_utc and cls.ensure_utc(b.end_time) > start_utc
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

    @staticmethod
    def parse_hhmm(raw: str) -> time:
        """Parse HH:MM string into a time instance."""
        hour_str, minute_str = raw.split(":")
        return time(hour=int(hour_str), minute=int(minute_str))

    @staticmethod
    def ensure_utc(dt: datetime) -> datetime:
        """Normalize naive or tz-aware datetimes to UTC."""
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
