"""Protocol interfaces and typed DTOs for LLM providers and support tools."""

from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from app.core.constants import DialectCode, IntentType, UrgencyLevel
from app.rag.protocols import RetrievedChunk
from app.schemas.ai import ToolCallRecord


@dataclass(frozen=True)
class LLMMessage:
    """Single prompt message passed to an LLM provider."""

    role: str
    content: str


@dataclass(frozen=True)
class LLMRequest:
    """Provider-agnostic text generation request."""

    system_prompt: str
    user_message: str
    history: list[LLMMessage] = field(default_factory=list)
    dialect: DialectCode = DialectCode.ENGLISH
    intent: IntentType = IntentType.GENERAL_FAQ
    urgency: UrgencyLevel = UrgencyLevel.LOW
    tool_results: list[ToolCallRecord] = field(default_factory=list)
    retrieved_chunks: list[RetrievedChunk] = field(default_factory=list)
    model_override: str | None = None
    max_tokens: int = 512


@dataclass(frozen=True)
class LLMResponse:
    """Provider-agnostic generation response with FinOps telemetry."""

    content: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    confidence: float


class LLMProvider(Protocol):
    """Protocol implemented by all LLM adapters (Gemini, Mock, etc.)."""

    @property
    def provider_name(self) -> str:
        """Return canonical provider identifier."""
        ...

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate an assistant response for the given request."""
        ...


class SupportTool(Protocol):
    """Protocol implemented by deterministic backend tools invoked by the AI pipeline."""

    @property
    def name(self) -> str:
        """Unique snake_case tool identifier."""
        ...

    async def execute(
        self,
        tenant_id: UUID,
        customer_external_id: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute the tool strictly within tenant and customer boundaries."""
        ...
