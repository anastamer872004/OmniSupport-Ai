"""n8n workflow registry, execution history, and channel integration config models."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import WorkflowExecutionStatus
from app.database.base import (
    Base,
    TenantScopedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    utc_now,
)


class WorkflowRegistry(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Catalog of modular n8n automation workflows linked to a tenant."""

    __tablename__ = "workflow_registry"
    __table_args__ = (UniqueConstraint("tenant_id", "workflow_key", name="uq_workflow_tenant_key"),)

    workflow_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(48), default="automation", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    n8n_workflow_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    webhook_path: Mapped[str | None] = mapped_column(String(160), nullable=True)
    json_filename: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class WorkflowExecution(UUIDPrimaryKeyMixin, TenantScopedMixin, Base):
    """Persisted execution telemetry and error record for an n8n workflow run."""

    __tablename__ = "workflow_executions"

    workflow_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflow_registry.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(24), default=WorkflowExecutionStatus.SUCCESS.value, nullable=False, index=True
    )
    trigger_source: Mapped[str] = mapped_column(String(48), default="webhook", nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IntegrationConfig(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Tenant-scoped non-secret integration status and configuration."""

    __tablename__ = "integrations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "provider", name="uq_integration_tenant_provider"),
    )

    provider: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(48), default="channel", nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="not_configured", nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
