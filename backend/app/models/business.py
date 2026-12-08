"""Business profile, services catalog, doctors/staff, and availability models."""

from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import BusinessType
from app.database.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class BusinessProfile(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Configurable business template settings, hours, rules, and AI persona."""

    __tablename__ = "business_profiles"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_business_profile_tenant"),)

    business_type: Mapped[str] = mapped_column(
        String(32), default=BusinessType.DENTAL_CLINIC.value, nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    tagline: Mapped[str | None] = mapped_column(String(240), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(48), nullable=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Africa/Cairo", nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="EGP", nullable=False)
    google_review_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    working_hours_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    booking_rules_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    ai_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    notification_settings_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )


class Service(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Bookable clinic/business service with transparent pricing and duration."""

    __tablename__ = "services"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_service_tenant_code"),)

    code: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    name_ar: Mapped[str | None] = mapped_column(String(160), nullable=True)
    category: Mapped[str] = mapped_column(String(64), default="general", nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    price_egp: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="EGP", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class StaffMember(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Doctor, specialist, or service provider available for bookings."""

    __tablename__ = "staff"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_staff_tenant_code"),)

    code: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    name_ar: Mapped[str | None] = mapped_column(String(140), nullable=True)
    role_title: Mapped[str] = mapped_column(String(96), default="Dentist", nullable=False)
    specialty: Mapped[str] = mapped_column(String(128), default="General Dentistry", nullable=False)
    phone: Mapped[str | None] = mapped_column(String(48), nullable=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class StaffAvailability(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Weekly recurring availability windows per staff member (0=Mon .. 6=Sun)."""

    __tablename__ = "staff_availability"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "staff_id",
            "day_of_week",
            name="uq_staff_availability_day",
        ),
    )

    staff_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[str] = mapped_column(String(5), nullable=False)
    end_time: Mapped[str] = mapped_column(String(5), nullable=False)
    slot_duration_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
