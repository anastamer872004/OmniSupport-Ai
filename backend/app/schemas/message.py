"""Normalized omnichannel message and web-chat API schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import (
    MAX_MESSAGE_LENGTH,
    ChannelType,
    ConversationStatus,
    MessageRole,
)
from app.schemas.ai import AITraceDTO


class NormalizedInboundMessage(BaseModel):
    """Channel-agnostic inbound message contract shared by all adapters."""

    tenant_slug: str = Field(min_length=2, max_length=64)
    channel: ChannelType = Field(default=ChannelType.WEB_CHAT)
    external_user_id: str = Field(min_length=1, max_length=128)
    external_message_id: str | None = Field(default=None, max_length=128)
    conversation_id: UUID | None = None
    customer_name: str | None = Field(default=None, max_length=128)
    text: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("text")
    @classmethod
    def strip_and_validate_text(cls, value: str) -> str:
        """Ensure inbound messages are non-empty after stripping whitespace."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message text cannot be empty or whitespace only.")
        return cleaned


class MessageDTO(BaseModel):
    """Serialized conversation message returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: MessageRole
    channel: ChannelType
    external_message_id: str | None
    content: str
    created_at: datetime


class ChatTurnResponse(BaseModel):
    """Full response returned after processing a customer message turn."""

    conversation_id: UUID
    conversation_status: ConversationStatus
    duplicate: bool = False
    inbound_message: MessageDTO
    reply_message: MessageDTO
    trace: AITraceDTO | None = None
    escalation_id: UUID | None = None
