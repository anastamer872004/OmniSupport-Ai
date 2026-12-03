"""Pydantic schemas for omnichannel webhooks, delivery telemetry, and analytics."""

from pydantic import BaseModel, Field

from app.core.constants import ChannelType, EscalationStatus
from app.schemas.message import ChatTurnResponse


class ChannelInfoDTO(BaseModel):
    """Operational metadata and activation readiness for a messaging channel."""

    channel: ChannelType
    webhook_path: str
    live_outbound_enabled: bool
    signature_enforced: bool = False
    missing_config: list[str] = Field(default_factory=list)
    mode: str


class DeliveryResultDTO(BaseModel):
    """Serialized result of outbound channel reply delivery."""

    channel: ChannelType
    recipient_id: str
    delivered: bool
    simulated: bool
    external_id: str | None = None
    detail: str = ""


class WebhookProcessResponse(BaseModel):
    """Summary returned after ingesting a channel webhook event."""

    channel: ChannelType
    processed_count: int
    ignored_events: int
    turns: list[ChatTurnResponse] = Field(default_factory=list)
    deliveries: list[DeliveryResultDTO] = Field(default_factory=list)


class EscalationUpdateRequest(BaseModel):
    """Request body for updating a human escalation ticket status."""

    status: EscalationStatus


class AnalyticsOverviewDTO(BaseModel):
    """Real-time FinOps, AI reliability, and omnichannel operational metrics."""

    tenant_slug: str
    total_conversations: int
    total_messages: int
    total_ai_traces: int
    open_escalations: int
    escalation_rate: float
    guardrail_blocks: int
    avg_latency_ms: float
    total_tokens: int
    total_cost_usd: float
    dialect_breakdown: dict[str, int] = Field(default_factory=dict)
    intent_breakdown: dict[str, int] = Field(default_factory=dict)
    channel_breakdown: dict[str, int] = Field(default_factory=dict)
