"""Omnichannel webhook ingestion and channel discovery endpoints."""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse

from app.api.dependencies import get_channel_registry, get_message_engine
from app.channels.registry import ChannelAdapterRegistry
from app.core.constants import ChannelType
from app.schemas.message import ChatTurnResponse
from app.schemas.webhook import ChannelInfoDTO, DeliveryResultDTO, WebhookProcessResponse
from app.services.message_engine import UnifiedMessageEngine

router = APIRouter(tags=["Channels & Webhooks"])


@router.get("/channels", response_model=list[ChannelInfoDTO])
async def list_channels(
    registry: ChannelAdapterRegistry = Depends(get_channel_registry),
) -> list[ChannelInfoDTO]:
    """List registered omnichannel adapters and their delivery mode."""
    items: list[ChannelInfoDTO] = [
        ChannelInfoDTO(
            channel=ChannelType.WEB_CHAT,
            webhook_path="/api/v1/chat/messages",
            live_outbound_enabled=True,
            signature_enforced=False,
            missing_config=[],
            mode="synchronous_web_chat",
        )
    ]
    for adapter in registry.list_all():
        items.append(
            ChannelInfoDTO(
                channel=adapter.channel_type,
                webhook_path=f"/api/v1/webhooks/{adapter.channel_type.value}",
                live_outbound_enabled=adapter.is_live_configured,
                signature_enforced=adapter.signature_enforced,
                missing_config=adapter.missing_config(),
                mode="live" if adapter.is_live_configured else "simulated",
            )
        )
    return items


@router.get("/webhooks/messenger", response_class=PlainTextResponse)
async def verify_messenger_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
    registry: ChannelAdapterRegistry = Depends(get_channel_registry),
) -> PlainTextResponse:
    """Respond to Meta Graph API webhook verification handshake."""
    messenger = registry.get_messenger()
    if not messenger.verify_challenge(hub_mode, hub_verify_token) or not hub_challenge:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Meta webhook verification token.",
        )
    return PlainTextResponse(content=hub_challenge)


@router.post("/webhooks/{channel}", response_model=WebhookProcessResponse)
async def receive_channel_webhook(
    channel: ChannelType,
    request: Request,
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    registry: ChannelAdapterRegistry = Depends(get_channel_registry),
    engine: UnifiedMessageEngine = Depends(get_message_engine),
) -> WebhookProcessResponse:
    """Verify signature, normalize inbound payload, run AI pipeline, and deliver reply."""
    adapter = registry.get(channel)
    raw_body = await request.body()
    normalized_headers = {k.lower(): v for k, v in request.headers.items()}

    if not adapter.verify_signature(normalized_headers, raw_body):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid webhook signature for channel '{channel.value}'.",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed JSON webhook body: {exc}",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload must be a JSON object.",
        )

    normalized_messages = adapter.parse_inbound(payload, tenant_slug=tenant_slug)
    if not normalized_messages:
        return WebhookProcessResponse(
            channel=channel,
            processed_count=0,
            ignored_events=1,
        )

    turns: list[ChatTurnResponse] = []
    deliveries: list[DeliveryResultDTO] = []
    for inbound in normalized_messages:
        turn = await engine.process_inbound(inbound)
        turns.append(turn)
        if not turn.duplicate:
            result = await adapter.send_reply(
                recipient_id=inbound.external_user_id,
                text=turn.reply_message.content,
            )
            deliveries.append(
                DeliveryResultDTO(
                    channel=result.channel,
                    recipient_id=result.recipient_id,
                    delivered=result.delivered,
                    simulated=result.simulated,
                    external_id=result.external_id,
                    detail=result.detail,
                )
            )

    return WebhookProcessResponse(
        channel=channel,
        processed_count=len(turns),
        ignored_events=0,
        turns=turns,
        deliveries=deliveries,
    )
