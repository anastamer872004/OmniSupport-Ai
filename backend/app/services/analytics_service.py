"""Tenant-scoped operational analytics and human escalation queue service."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ConversationStatus, EscalationStatus
from app.core.exceptions import ResourceNotFoundError
from app.models.conversation import Conversation, Escalation, Message
from app.models.telemetry import AITrace
from app.schemas.webhook import AnalyticsOverviewDTO


class AnalyticsService:
    """Computes live FinOps, latency, dialect, intent, and escalation analytics."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_overview(self, tenant_id: UUID, tenant_slug: str) -> AnalyticsOverviewDTO:
        """Aggregate real-time tenant KPIs from persisted conversations and AI traces."""
        total_convs = await self._count_rows(Conversation, tenant_id)
        total_msgs = await self._count_rows(Message, tenant_id)

        traces_result = await self._session.execute(
            select(AITrace).where(AITrace.tenant_id == tenant_id)
        )
        traces = list(traces_result.scalars().all())

        open_esc_result = await self._session.execute(
            select(func.count(Escalation.id)).where(
                Escalation.tenant_id == tenant_id,
                Escalation.status != EscalationStatus.RESOLVED.value,
            )
        )
        open_escalations = int(open_esc_result.scalar_one() or 0)

        convs_result = await self._session.execute(
            select(Conversation.channel).where(Conversation.tenant_id == tenant_id)
        )
        channel_breakdown: dict[str, int] = {}
        for (channel,) in convs_result.all():
            channel_breakdown[str(channel)] = channel_breakdown.get(str(channel), 0) + 1

        dialect_breakdown: dict[str, int] = {}
        intent_breakdown: dict[str, int] = {}
        escalated_traces = 0
        guardrail_blocks = 0
        total_latency = 0.0
        total_tokens = 0
        total_cost = 0.0

        for trace in traces:
            dialect_breakdown[trace.dialect] = dialect_breakdown.get(trace.dialect, 0) + 1
            intent_breakdown[trace.intent] = intent_breakdown.get(trace.intent, 0) + 1
            if trace.escalated:
                escalated_traces += 1
            if trace.guardrail_flagged:
                guardrail_blocks += 1
            total_latency += trace.total_latency_ms
            total_tokens += trace.prompt_tokens + trace.completion_tokens
            total_cost += trace.estimated_cost_usd

        trace_count = len(traces)
        return AnalyticsOverviewDTO(
            tenant_slug=tenant_slug,
            total_conversations=total_convs,
            total_messages=total_msgs,
            total_ai_traces=trace_count,
            open_escalations=open_escalations,
            escalation_rate=round(escalated_traces / trace_count, 4) if trace_count else 0.0,
            guardrail_blocks=guardrail_blocks,
            avg_latency_ms=round(total_latency / trace_count, 2) if trace_count else 0.0,
            total_tokens=total_tokens,
            total_cost_usd=round(total_cost, 6),
            dialect_breakdown=dialect_breakdown,
            intent_breakdown=intent_breakdown,
            channel_breakdown=channel_breakdown,
        )

    async def list_escalations(
        self, tenant_id: UUID, status_filter: EscalationStatus | None = None
    ) -> list[Escalation]:
        """List human handoff tickets scoped to a tenant."""
        stmt = select(Escalation).where(Escalation.tenant_id == tenant_id)
        if status_filter is not None:
            stmt = stmt.where(Escalation.status == status_filter.value)
        stmt = stmt.order_by(Escalation.created_at.desc())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def update_escalation_status(
        self,
        tenant_id: UUID,
        escalation_id: UUID,
        new_status: EscalationStatus,
    ) -> Escalation:
        """Update an escalation ticket status and sync its parent conversation."""
        stmt = select(Escalation).where(
            Escalation.tenant_id == tenant_id,
            Escalation.id == escalation_id,
        )
        result = await self._session.execute(stmt)
        escalation = result.scalar_one_or_none()
        if escalation is None:
            raise ResourceNotFoundError(f"Escalation '{escalation_id}' was not found.")

        escalation.status = new_status.value
        if new_status == EscalationStatus.RESOLVED:
            conv_stmt = select(Conversation).where(
                Conversation.tenant_id == tenant_id,
                Conversation.id == escalation.conversation_id,
            )
            conv_res = await self._session.execute(conv_stmt)
            conversation = conv_res.scalar_one_or_none()
            if conversation is not None:
                conversation.status = ConversationStatus.RESOLVED.value

        await self._session.commit()
        return escalation

    async def _count_rows(self, model: type[Conversation] | type[Message], tenant_id: UUID) -> int:
        """Count tenant-scoped rows for a given ORM model."""
        stmt = select(func.count(model.id)).where(model.tenant_id == tenant_id)
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)
