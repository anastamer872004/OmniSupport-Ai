"""Appointment ORM model with double-booking safety and lifecycle tracking."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import AppointmentStatus
from app.database.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Appointment(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Scheduled appointment stored in UTC with doctor, service, and audit reasons."""

    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "booking_code", name="uq_appointment_tenant_booking_code"),
        UniqueConstraint(
            "tenant_id",
            "idempotency_key",
            name="uq_appointment_tenant_idempotency_key",
        ),
    )

    booking_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    customer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    staff_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    service_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("services.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    conversation_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default=AppointmentStatus.CONFIRMED.value, nullable=False, index=True
    )
    price_egp: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    source_channel: Mapped[str] = mapped_column(String(32), default="web_chat", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    reschedule_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    reminder_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    feedback_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
