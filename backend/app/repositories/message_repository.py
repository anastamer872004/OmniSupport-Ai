"""Repository for tenant-scoped Messages and AI execution traces."""

from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ChannelType, MessageRole
from app.models.conversation import Message
from app.models.telemetry import AITrace
from app.schemas.ai import AITraceDTO


class MessageRepository:
    """Handles message persistence, idempotency lookups, and AI trace storage."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_by_external_id(
        self, tenant_id: UUID, channel: ChannelType, external_message_id: str
    ) -> Message | None:
        """Look up an existing message by channel-scoped external idempotency key."""
        stmt = select(Message).where(
            Message.tenant_id == tenant_id,
            Message.channel == channel.value,
            Message.external_message_id == external_message_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def find_reply_after(
        self, tenant_id: UUID, conversation_id: UUID, inbound_message: Message
    ) -> Message | None:
        """Locate the assistant reply generated immediately after an inbound turn."""
        stmt = (
            select(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.conversation_id == conversation_id,
                Message.role == MessageRole.ASSISTANT.value,
                Message.created_at >= inbound_message.created_at,
            )
            .order_by(Message.created_at)
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_message(
        self,
        tenant_id: UUID,
        conversation_id: UUID,
        role: MessageRole,
        channel: ChannelType,
        content: str,
        external_message_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Message:
        """Persist a single conversation message turn."""
        message = Message(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            role=role.value,
            channel=channel.value,
            external_message_id=external_message_id,
            content=content,
            metadata_json=metadata or {},
        )
        self._session.add(message)
        await self._session.flush()
        return message

    async def list_recent(
        self, tenant_id: UUID, conversation_id: UUID, limit: int = 20
    ) -> list[Message]:
        """Return recent messages in chronological order."""
        stmt = (
            select(Message)
            .where(
                Message.tenant_id == tenant_id,
                Message.conversation_id == conversation_id,
            )
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        items = list(result.scalars().all())
        items.reverse()
        return items

    async def save_trace(
        self, tenant_id: UUID, conversation_id: UUID, message_id: UUID, trace: AITraceDTO
    ) -> AITrace:
        """Persist an AI pipeline execution trace linked to a reply message."""
        record = AITrace(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            message_id=message_id,
            provider=trace.provider,
            model=trace.model,
            dialect=trace.dialect.value,
            intent=trace.intent.value,
            urgency=trace.urgency.value,
            confidence=trace.confidence,
            guardrail_flagged=trace.guardrail_flagged,
            escalated=trace.escalated,
            prompt_tokens=trace.prompt_tokens,
            completion_tokens=trace.completion_tokens,
            estimated_cost_usd=trace.estimated_cost_usd,
            total_latency_ms=trace.total_latency_ms,
            rewritten_query=trace.rewritten_query,
            stage_timings_json=[item.model_dump() for item in trace.stage_timings],
            tool_calls_json=[item.model_dump() for item in trace.tool_calls],
            citations_json=[item.model_dump(mode="json") for item in trace.citations],
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def list_traces(self, tenant_id: UUID, conversation_id: UUID) -> list[AITrace]:
        """Return all AI X-Ray traces for a tenant-owned conversation."""
        stmt = (
            select(AITrace)
            .where(
                AITrace.tenant_id == tenant_id,
                AITrace.conversation_id == conversation_id,
            )
            .order_by(AITrace.created_at)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_trace_for_message(self, tenant_id: UUID, message_id: UUID) -> AITrace | None:
        """Fetch the AI trace associated with a specific assistant message."""
        stmt = select(AITrace).where(
            AITrace.tenant_id == tenant_id,
            AITrace.message_id == message_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()
