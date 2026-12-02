"""Conversation, Message, and Escalation ORM models."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import ConversationStatus, DialectCode, EscalationStatus
from app.database.base import (
    Base,
    TenantScopedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    utc_now,
)


class Conversation(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Persistent customer support thread surviving service restarts."""

    __tablename__ = "conversations"

    customer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), default=ConversationStatus.OPEN.value, nullable=False, index=True
    )
    detected_dialect: Mapped[str] = mapped_column(
        String(16), default=DialectCode.ENGLISH.value, nullable=False
    )
    last_intent: Mapped[str | None] = mapped_column(String(48), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class Message(UUIDPrimaryKeyMixin, TenantScopedMixin, Base):
    """Individual message turn with channel-scoped idempotency constraint."""

    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "channel",
            "external_message_id",
            name="uq_message_tenant_channel_external_id",
        ),
    )

    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    external_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )


class Escalation(UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin, Base):
    """Human handoff record preserving reason, confidence, and context summary."""

    __tablename__ = "escalations"

    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(String(256), nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default=EscalationStatus.PENDING.value, nullable=False, index=True
    )
