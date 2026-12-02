"""AI pipeline structured schemas and X-Ray telemetry DTOs."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import DialectCode, IntentType, UrgencyLevel


class GuardrailResult(BaseModel):
    """Outcome of inbound safety and prompt-injection checks."""

    allowed: bool
    flagged: bool = False
    reason: str | None = None
    sanitized_text: str
    pii_redacted: bool = False


class ClassificationResult(BaseModel):
    """Structured dialect, intent, urgency, and extracted entity signals."""

    dialect: DialectCode
    intent: IntentType
    urgency: UrgencyLevel
    confidence: float = Field(ge=0.0, le=1.0)
    extracted_order_number: str | None = None
    requires_human: bool = False


class ToolCallRecord(BaseModel):
    """Auditable record of a support tool invocation."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    success: bool
    output: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float = Field(ge=0.0)


class StageTiming(BaseModel):
    """Execution duration of a single AI pipeline stage."""

    stage: str
    latency_ms: float = Field(ge=0.0)


class AITraceDTO(BaseModel):
    """Full AI X-Ray trace exposed to the API and Admin Dashboard."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID | None = None
    provider: str
    model: str
    dialect: DialectCode
    intent: IntentType
    urgency: UrgencyLevel
    confidence: float
    guardrail_flagged: bool
    escalated: bool
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    total_latency_ms: float
    stage_timings: list[StageTiming] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    created_at: datetime | None = None
