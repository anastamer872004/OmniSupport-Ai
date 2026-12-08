"""Unified omnichannel message and conversation orchestration service."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.clinic_tools import ClinicToolRegistryFactory
from app.ai.pipeline import SupportAIPipeline
from app.core.constants import (
    ChannelType,
    ConversationStatus,
    DialectCode,
    IntentType,
    MessageRole,
    UrgencyLevel,
)
from app.core.exceptions import ResourceNotFoundError
from app.models.conversation import Conversation
from app.models.telemetry import AITrace
from app.repositories.business_repository import BusinessRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.customer_repository import CustomerRepository
from app.repositories.knowledge_repository import KnowledgeRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.tenant_repository import TenantRepository
from app.schemas.ai import AITraceDTO, CitationDTO, StageTiming, ToolCallRecord
from app.schemas.message import ChatTurnResponse, MessageDTO, NormalizedInboundMessage
from app.services.escalation_notifier import EscalationWebhookNotifier


class UnifiedMessageEngine:
    """Processes normalized messages across all channels with strict idempotency."""

    def __init__(
        self,
        session: AsyncSession,
        pipeline: SupportAIPipeline,
        escalation_notifier: EscalationWebhookNotifier | None = None,
    ) -> None:
        self._session = session
        self._pipeline = pipeline
        self._escalation_notifier = escalation_notifier
        self._tenants = TenantRepository(session)
        self._customers = CustomerRepository(session)
        self._conversations = ConversationRepository(session)
        self._messages = MessageRepository(session)
        self._business = BusinessRepository(session)
        self._knowledge = KnowledgeRepository(session)

    async def process_inbound(self, payload: NormalizedInboundMessage) -> ChatTurnResponse:
        """Persist inbound message, invoke AI pipeline, and store reply & trace."""
        tenant = await self._tenants.get_by_slug(payload.tenant_slug)
        if tenant is None:
            raise ResourceNotFoundError(f"Tenant '{payload.tenant_slug}' was not found.")

        duplicate_response = await self._check_idempotency(tenant.id, payload)
        if duplicate_response is not None:
            return duplicate_response

        customer = await self._customers.get_or_create(
            tenant_id=tenant.id,
            channel=payload.channel,
            external_user_id=payload.external_user_id,
            display_name=payload.customer_name,
        )
        conversation = await self._resolve_conversation(
            tenant_id=tenant.id,
            customer_id=customer.id,
            channel=payload.channel,
            conversation_id=payload.conversation_id,
        )
        prior_messages = await self._messages.list_recent(tenant.id, conversation.id)

        inbound_msg = await self._messages.create_message(
            tenant_id=tenant.id,
            conversation_id=conversation.id,
            role=MessageRole.CUSTOMER,
            channel=payload.channel,
            content=payload.text,
            external_message_id=payload.external_message_id,
            metadata=payload.metadata,
        )

        profile = await self._business.get_profile(tenant.id)
        ai_config = profile.ai_config_json if profile else {}
        enabled_tools_raw = ai_config.get("enabled_tools")
        enabled_tools = set(enabled_tools_raw) if isinstance(enabled_tools_raw, list) else None
        tool_registry = ClinicToolRegistryFactory.build(
            session=self._session,
            rag_retriever=self._pipeline._rag_retriever,
            enabled_tools=enabled_tools,
        )
        ai_result = await self._pipeline.process(
            tenant_id=tenant.id,
            customer_external_id=payload.external_user_id,
            user_text=payload.text,
            history_messages=prior_messages,
            tool_registry=tool_registry,
            knowledge_repo=self._knowledge,
            ai_config=ai_config,
        )

        reply_msg = await self._messages.create_message(
            tenant_id=tenant.id,
            conversation_id=conversation.id,
            role=MessageRole.ASSISTANT,
            channel=payload.channel,
            content=ai_result.reply_text,
            metadata={"intent": ai_result.classification.intent.value},
        )
        saved_trace = await self._messages.save_trace(
            tenant_id=tenant.id,
            conversation_id=conversation.id,
            message_id=reply_msg.id,
            trace=ai_result.trace,
        )

        conversation.detected_dialect = ai_result.classification.dialect.value
        conversation.last_intent = ai_result.classification.intent.value
        customer.preferred_dialect = ai_result.classification.dialect.value
        customer.last_contacted_at = datetime.now(UTC)

        escalation_id: UUID | None = None
        if ai_result.escalated:
            conversation.status = ConversationStatus.ESCALATED.value
            escalation = await self._conversations.create_escalation(
                tenant_id=tenant.id,
                conversation_id=conversation.id,
                reason=ai_result.escalation_reason or "ai_escalation",
                confidence_score=ai_result.trace.confidence,
                summary=self._build_escalation_summary(
                    payload.text, ai_result.classification.intent
                ),
            )
            escalation_id = escalation.id

        await self._session.commit()
        if escalation_id is not None and self._escalation_notifier is not None:
            await self._escalation_notifier.notify(
                tenant_slug=payload.tenant_slug,
                channel=payload.channel.value,
                conversation_id=conversation.id,
                escalation_id=escalation_id,
                dialect=ai_result.classification.dialect.value,
                intent=ai_result.classification.intent.value,
                confidence=ai_result.trace.confidence,
                reason=ai_result.escalation_reason or "ai_escalation",
                summary=self._build_escalation_summary(
                    payload.text, ai_result.classification.intent
                ),
            )
        return ChatTurnResponse(
            conversation_id=conversation.id,
            conversation_status=ConversationStatus(conversation.status),
            duplicate=False,
            inbound_message=MessageDTO.model_validate(inbound_msg),
            reply_message=MessageDTO.model_validate(reply_msg),
            trace=self.trace_to_dto(saved_trace),
            escalation_id=escalation_id,
        )

    async def _check_idempotency(
        self, tenant_id: UUID, payload: NormalizedInboundMessage
    ) -> ChatTurnResponse | None:
        """Return previously persisted turn if external_message_id already exists."""
        if not payload.external_message_id:
            return None

        existing_inbound = await self._messages.find_by_external_id(
            tenant_id=tenant_id,
            channel=payload.channel,
            external_message_id=payload.external_message_id,
        )
        if existing_inbound is None:
            return None

        conversation = await self._conversations.get_by_id(
            tenant_id, existing_inbound.conversation_id
        )
        reply = await self._messages.find_reply_after(
            tenant_id, existing_inbound.conversation_id, existing_inbound
        )
        if conversation is None or reply is None:
            return None

        saved_trace = await self._messages.get_trace_for_message(tenant_id, reply.id)
        return ChatTurnResponse(
            conversation_id=conversation.id,
            conversation_status=ConversationStatus(conversation.status),
            duplicate=True,
            inbound_message=MessageDTO.model_validate(existing_inbound),
            reply_message=MessageDTO.model_validate(reply),
            trace=self.trace_to_dto(saved_trace) if saved_trace else None,
        )

    async def _resolve_conversation(
        self,
        tenant_id: UUID,
        customer_id: UUID,
        channel: ChannelType,
        conversation_id: UUID | None,
    ) -> Conversation:
        """Resolve an existing tenant-owned conversation or open a new thread."""
        if conversation_id is not None:
            existing = await self._conversations.get_by_id(tenant_id, conversation_id)
            if existing is None:
                raise ResourceNotFoundError(f"Conversation '{conversation_id}' not found.")
            return existing

        latest = await self._conversations.get_latest_open(tenant_id, customer_id, channel)
        if latest is not None:
            return latest
        return await self._conversations.create(tenant_id, customer_id, channel)

    @staticmethod
    def _build_escalation_summary(customer_text: str, intent: IntentType) -> str:
        """Build concise context summary for human support agents."""
        snippet = customer_text[:200]
        return f"Intent={intent.value} | Latest message: {snippet}"

    @staticmethod
    def trace_to_dto(trace: AITrace) -> AITraceDTO:
        """Convert persisted AITrace ORM row to API DTO."""
        return AITraceDTO(
            id=trace.id,
            provider=trace.provider,
            model=trace.model,
            dialect=DialectCode(trace.dialect),
            intent=IntentType(trace.intent),
            urgency=UrgencyLevel(trace.urgency),
            confidence=trace.confidence,
            guardrail_flagged=trace.guardrail_flagged,
            escalated=trace.escalated,
            prompt_tokens=trace.prompt_tokens,
            completion_tokens=trace.completion_tokens,
            estimated_cost_usd=trace.estimated_cost_usd,
            total_latency_ms=trace.total_latency_ms,
            rewritten_query=trace.rewritten_query,
            stage_timings=[StageTiming.model_validate(item) for item in trace.stage_timings_json],
            tool_calls=[ToolCallRecord.model_validate(item) for item in trace.tool_calls_json],
            citations=[CitationDTO.model_validate(item) for item in trace.citations_json],
            created_at=trace.created_at,
        )
