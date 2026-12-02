"""Repository for tenant-scoped Conversations and Escalations."""

from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ChannelType, ConversationStatus, DialectCode
from app.models.conversation import Conversation, Escalation


class ConversationRepository:
    """Manages persistence for support conversations and human escalations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, tenant_id: UUID, conversation_id: UUID) -> Conversation | None:
        """Fetch a conversation strictly within the caller's tenant."""
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.tenant_id == tenant_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_latest_open(
        self, tenant_id: UUID, customer_id: UUID, channel: ChannelType
    ) -> Conversation | None:
        """Return the most recent non-resolved conversation for a customer."""
        stmt = (
            select(Conversation)
            .where(
                Conversation.tenant_id == tenant_id,
                Conversation.customer_id == customer_id,
                Conversation.channel == channel.value,
                Conversation.status != ConversationStatus.RESOLVED.value,
            )
            .order_by(desc(Conversation.updated_at))
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        tenant_id: UUID,
        customer_id: UUID,
        channel: ChannelType,
        dialect: DialectCode = DialectCode.ENGLISH,
    ) -> Conversation:
        """Create a new open conversation thread."""
        conversation = Conversation(
            tenant_id=tenant_id,
            customer_id=customer_id,
            channel=channel.value,
            status=ConversationStatus.OPEN.value,
            detected_dialect=dialect.value,
        )
        self._session.add(conversation)
        await self._session.flush()
        return conversation

    async def list_by_tenant(
        self, tenant_id: UUID, limit: int = 50, offset: int = 0
    ) -> list[Conversation]:
        """List conversations ordered by most recently updated."""
        stmt = (
            select(Conversation)
            .where(Conversation.tenant_id == tenant_id)
            .order_by(desc(Conversation.updated_at))
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def create_escalation(
        self,
        tenant_id: UUID,
        conversation_id: UUID,
        reason: str,
        confidence_score: float,
        summary: str,
    ) -> Escalation:
        """Record a human handoff ticket for a conversation."""
        escalation = Escalation(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            reason=reason,
            confidence_score=confidence_score,
            summary=summary,
        )
        self._session.add(escalation)
        await self._session.flush()
        return escalation

    async def list_escalations(self, tenant_id: UUID, conversation_id: UUID) -> list[Escalation]:
        """List escalations attached to a tenant-owned conversation."""
        stmt = (
            select(Escalation)
            .where(
                Escalation.tenant_id == tenant_id,
                Escalation.conversation_id == conversation_id,
            )
            .order_by(Escalation.created_at)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
