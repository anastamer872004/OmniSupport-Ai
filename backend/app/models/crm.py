"""CRM notes, automated follow-ups, post-visit reviews, and owner notifications."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import FollowUpStatus, FollowUpType, NotificationSeverity
from app.database.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class CustomerNote(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Structured CRM note attached to a customer profile."""

    __tablename__ = "customer_notes"

    customer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    author_name: Mapped[str] = mapped_column(String(128), default="AI Agent", nullable=False)
    category: Mapped[str] = mapped_column(String(48), default="general", nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)


class FollowUp(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Scheduled automated reminder, lead follow-up, or post-visit feedback task."""

    __tablename__ = "followups"

    customer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    appointment_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    followup_type: Mapped[str] = mapped_column(
        String(32), default=FollowUpType.APPOINTMENT_REMINDER.value, nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(32), default="whatsapp", nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default=FollowUpStatus.SCHEDULED.value, nullable=False, index=True
    )
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    message_content: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(256), nullable=True)


class Review(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Post-visit customer satisfaction rating and Google Review routing state."""

    __tablename__ = "reviews"

    customer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    appointment_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    google_review_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    staff_notified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Notification(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Business owner and staff operational notifications."""

    __tablename__ = "notifications"

    category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(
        String(16), default=NotificationSeverity.INFO.value, nullable=False
    )
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
