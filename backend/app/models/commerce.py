"""E-Commerce Order ORM model supporting live AI tool calling."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import OrderStatus
from app.database.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Order(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Customer order record queried by AI support tools."""

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "order_number", name="uq_order_tenant_order_number"),
    )

    order_number: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    customer_external_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=OrderStatus.PROCESSING.value, nullable=False
    )
    items_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    total_amount_egp: Mapped[float] = mapped_column(Float, nullable=False)
    shipping_city: Mapped[str] = mapped_column(String(64), nullable=False)
    tracking_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
