"""Conversation and escalation response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import ChannelType, ConversationStatus, DialectCode, EscalationStatus
from app.schemas.ai import AITraceDTO
from app.schemas.message import MessageDTO


class EscalationDTO(BaseModel):
    """Serialized human escalation ticket."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    reason: str
    confidence_score: float
    summary: str
    status: EscalationStatus
    created_at: datetime


class ConversationSummaryDTO(BaseModel):
    """Compact conversation item for list endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    channel: ChannelType
    status: ConversationStatus
    detected_dialect: DialectCode
    last_intent: str | None
    created_at: datetime
    updated_at: datetime


class ConversationDetailDTO(ConversationSummaryDTO):
    """Full conversation thread with messages, escalations, and AI traces."""

    messages: list[MessageDTO] = Field(default_factory=list)
    escalations: list[EscalationDTO] = Field(default_factory=list)
    traces: list[AITraceDTO] = Field(default_factory=list)
