"""Tenant-scoped conversation inspection and AI X-Ray trace endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db_session
from app.core.constants import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT
from app.core.exceptions import ResourceNotFoundError
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.tenant_repository import TenantRepository
from app.schemas.ai import AITraceDTO
from app.schemas.conversation import (
    ConversationDetailDTO,
    ConversationSummaryDTO,
    EscalationDTO,
)
from app.schemas.message import MessageDTO
from app.services.message_engine import UnifiedMessageEngine

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.get("", response_model=list[ConversationSummaryDTO])
async def list_conversations(
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> list[ConversationSummaryDTO]:
    """List support conversations scoped strictly to a tenant."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")

    items = await ConversationRepository(session).list_by_tenant(
        tenant_id=tenant.id, limit=limit, offset=offset
    )
    return [ConversationSummaryDTO.model_validate(item) for item in items]


@router.get("/{conversation_id}", response_model=ConversationDetailDTO)
async def get_conversation_detail(
    conversation_id: UUID,
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationDetailDTO:
    """Return full conversation thread, escalations, and AI X-Ray traces."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")

    conv_repo = ConversationRepository(session)
    conversation = await conv_repo.get_by_id(tenant.id, conversation_id)
    if conversation is None:
        raise ResourceNotFoundError(f"Conversation '{conversation_id}' not found.")

    msg_repo = MessageRepository(session)
    messages = await msg_repo.list_recent(tenant.id, conversation.id, limit=100)
    escalations = await conv_repo.list_escalations(tenant.id, conversation.id)
    traces = await msg_repo.list_traces(tenant.id, conversation.id)

    summary = ConversationSummaryDTO.model_validate(conversation)
    return ConversationDetailDTO(
        **summary.model_dump(),
        messages=[MessageDTO.model_validate(m) for m in messages],
        escalations=[EscalationDTO.model_validate(e) for e in escalations],
        traces=[UnifiedMessageEngine.trace_to_dto(t) for t in traces],
    )


@router.get("/{conversation_id}/traces", response_model=list[AITraceDTO])
async def list_conversation_traces(
    conversation_id: UUID,
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    session: AsyncSession = Depends(get_db_session),
) -> list[AITraceDTO]:
    """Return ordered AI X-Ray execution traces for a conversation."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")

    conversation = await ConversationRepository(session).get_by_id(tenant.id, conversation_id)
    if conversation is None:
        raise ResourceNotFoundError(f"Conversation '{conversation_id}' not found.")

    traces = await MessageRepository(session).list_traces(tenant.id, conversation.id)
    return [UnifiedMessageEngine.trace_to_dto(t) for t in traces]
