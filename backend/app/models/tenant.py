"""Tenant and Customer ORM models."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import BusinessType, CustomerLifecycleStatus, DialectCode
from app.database.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Multi-tenant workspace owning clinics/businesses, customers, and knowledge."""

    __tablename__ = "tenants"

    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    business_type: Mapped[str] = mapped_column(
        String(32), default=BusinessType.DENTAL_CLINIC.value, nullable=False
    )
    default_dialect: Mapped[str] = mapped_column(
        String(16), default=DialectCode.EGYPTIAN_ARABIC.value, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Customer(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Channel-scoped customer/patient CRM identity isolated per tenant."""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "channel",
            "external_user_id",
            name="uq_customer_tenant_channel_external_id",
        ),
    )

    channel: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    external_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    display_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    preferred_dialect: Mapped[str] = mapped_column(
        String(16), default=DialectCode.ENGLISH.value, nullable=False
    )
    lifecycle_status: Mapped[str] = mapped_column(
        String(24), default=CustomerLifecycleStatus.LEAD.value, nullable=False, index=True
    )
    preferences_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    opt_out_followups: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_contacted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
