"""Tenant-scoped conversation inspection and AI X-Ray trace endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    authorize_tenant_access,
    get_app_settings,
    get_db_session,
    get_optional_principal,
)
from app.core.config import Settings
from app.core.constants import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    ChannelType,
    ConversationStatus,
    MessageRole,
)
from app.core.exceptions import ResourceNotFoundError
from app.core.security import AuthenticatedPrincipal
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.schemas.ai import AITraceDTO
from app.schemas.conversation import (
    ConversationDetailDTO,
    ConversationSummaryDTO,
    EscalationDTO,
)
from app.schemas.message import MessageDTO
from app.services.message_engine import UnifiedMessageEngine

router = APIRouter(prefix="/conversations", tags=["Conversations"])


class HumanAgentReplyRequest(BaseModel):
    """Reply sent directly by clinic reception or human agent during takeover."""

    content: str = Field(min_length=1, max_length=4000)
    agent_name: str = Field(default="Clinic Reception", max_length=128)


@router.get("", response_model=list[ConversationSummaryDTO])
async def list_conversations(
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[ConversationSummaryDTO]:
    """List support conversations scoped strictly to a tenant."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:read",
    )
    items = await ConversationRepository(session).list_by_tenant(
        tenant_id=tenant_id, limit=limit, offset=offset
    )
    return [ConversationSummaryDTO.model_validate(item) for item in items]


@router.get("/{conversation_id}", response_model=ConversationDetailDTO)
async def get_conversation_detail(
    conversation_id: UUID,
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationDetailDTO:
    """Return full conversation thread, escalations, and AI X-Ray traces."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:read",
    )
    conv_repo = ConversationRepository(session)
    conversation = await conv_repo.get_by_id(tenant_id, conversation_id)
    if conversation is None:
        raise ResourceNotFoundError(f"Conversation '{conversation_id}' not found.")

    msg_repo = MessageRepository(session)
    messages = await msg_repo.list_recent(tenant_id, conversation.id, limit=100)
    escalations = await conv_repo.list_escalations(tenant_id, conversation.id)
    traces = await msg_repo.list_traces(tenant_id, conversation.id)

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
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[AITraceDTO]:
    """Return ordered AI X-Ray execution traces for a conversation."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:read",
    )
    conversation = await ConversationRepository(session).get_by_id(tenant_id, conversation_id)
    if conversation is None:
        raise ResourceNotFoundError(f"Conversation '{conversation_id}' not found.")

    traces = await MessageRepository(session).list_traces(tenant_id, conversation.id)
    return [UnifiedMessageEngine.trace_to_dto(t) for t in traces]


@router.post(
    "/{conversation_id}/reply",
    response_model=MessageDTO,
    status_code=status.HTTP_201_CREATED,
)
async def send_human_reply(
    conversation_id: UUID,
    payload: HumanAgentReplyRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> MessageDTO:
    """Send a manual reply from a clinic human agent inside a live conversation."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="conversations:write",
    )
    conversation = await ConversationRepository(session).get_by_id(tenant_id, conversation_id)
    if conversation is None:
        raise ResourceNotFoundError(f"Conversation '{conversation_id}' not found.")

    msg = await MessageRepository(session).create_message(
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        role=MessageRole.HUMAN_AGENT,
        channel=ChannelType(conversation.channel),
        content=payload.content.strip(),
        metadata={"agent_name": payload.agent_name},
    )
    await session.commit()
    return MessageDTO.model_validate(msg)


@router.post("/{conversation_id}/takeover", response_model=ConversationSummaryDTO)
async def takeover_conversation(
    conversation_id: UUID,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationSummaryDTO:
    """Switch a conversation to human takeover (escalated) mode."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="conversations:write",
    )
    conversation = await ConversationRepository(session).get_by_id(tenant_id, conversation_id)
    if conversation is None:
        raise ResourceNotFoundError(f"Conversation '{conversation_id}' not found.")

    conversation.status = ConversationStatus.ESCALATED.value
    await session.commit()
    return ConversationSummaryDTO.model_validate(conversation)


@router.post("/{conversation_id}/release", response_model=ConversationSummaryDTO)
async def release_conversation_to_ai(
    conversation_id: UUID,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationSummaryDTO:
    """Release a conversation back to active AI handling."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="conversations:write",
    )
    conversation = await ConversationRepository(session).get_by_id(tenant_id, conversation_id)
    if conversation is None:
        raise ResourceNotFoundError(f"Conversation '{conversation_id}' not found.")

    conversation.status = ConversationStatus.OPEN.value
    await session.commit()
    return ConversationSummaryDTO.model_validate(conversation)
