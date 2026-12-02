"""Unified web-chat and channel-simulator messaging endpoint."""

from fastapi import APIRouter, Depends, status

from app.api.dependencies import get_message_engine
from app.schemas.message import ChatTurnResponse, NormalizedInboundMessage
from app.services.message_engine import UnifiedMessageEngine

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post(
    "/messages",
    response_model=ChatTurnResponse,
    status_code=status.HTTP_201_CREATED,
)
async def send_chat_message(
    payload: NormalizedInboundMessage,
    engine: UnifiedMessageEngine = Depends(get_message_engine),
) -> ChatTurnResponse:
    """Process an inbound customer message through the AI support pipeline."""
    return await engine.process_inbound(payload)
