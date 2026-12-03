"""Telegram Bot API channel adapter for webhook updates and sendMessage."""

import hmac
import logging
from collections.abc import Mapping
from typing import Any

import httpx

from app.channels.protocols import OutboundDeliveryResult
from app.core.constants import ChannelType
from app.schemas.message import NormalizedInboundMessage

logger = logging.getLogger(__name__)


class TelegramBotAdapter:
    """Validates Telegram secret tokens, parses Update payloads, and sends replies."""

    def __init__(
        self,
        bot_token: str = "",
        webhook_secret: str = "",
        outbound_enabled: bool = False,
    ) -> None:
        self._bot_token = bot_token.strip()
        self._webhook_secret = webhook_secret.strip()
        self._outbound_enabled = outbound_enabled

    @property
    def channel_type(self) -> ChannelType:
        """Return Telegram channel identifier."""
        return ChannelType.TELEGRAM

    @property
    def is_live_configured(self) -> bool:
        """Return True when Telegram bot token is present and outbound mode enabled."""
        return bool(self._outbound_enabled and self._bot_token)

    @property
    def signature_enforced(self) -> bool:
        """Return True when Telegram secret-token header verification is active."""
        return bool(self._webhook_secret)

    def missing_config(self) -> list[str]:
        """List missing env vars required for live Telegram delivery."""
        missing: list[str] = []
        if not self._bot_token:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not self._webhook_secret:
            missing.append("TELEGRAM_WEBHOOK_SECRET")
        if not self._outbound_enabled:
            missing.append("OUTBOUND_DELIVERY_ENABLED=true")
        return missing

    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        """Verify X-Telegram-Bot-Api-Secret-Token header when configured."""
        _ = raw_body
        if not self._webhook_secret:
            return True
        provided = headers.get("x-telegram-bot-api-secret-token", "").strip()
        return hmac.compare_digest(provided, self._webhook_secret)

    def parse_inbound(
        self, payload: dict[str, Any], tenant_slug: str
    ) -> list[NormalizedInboundMessage]:
        """Extract human customer text message from a Telegram Update object."""
        message = payload.get("message")
        if not isinstance(message, dict):
            return []

        sender = message.get("from") or {}
        if isinstance(sender, dict) and sender.get("is_bot") is True:
            return []

        chat = message.get("chat") or {}
        chat_id = str(chat.get("id", "")).strip() if isinstance(chat, dict) else ""
        text = str(message.get("text", "")).strip()
        if not chat_id or not text:
            return []

        first_name = str(sender.get("first_name", "")).strip() if isinstance(sender, dict) else ""
        last_name = str(sender.get("last_name", "")).strip() if isinstance(sender, dict) else ""
        full_name = f"{first_name} {last_name}".strip() or None
        msg_id = message.get("message_id")

        return [
            NormalizedInboundMessage(
                tenant_slug=tenant_slug,
                channel=ChannelType.TELEGRAM,
                external_user_id=chat_id,
                external_message_id=str(msg_id) if msg_id is not None else None,
                customer_name=full_name,
                text=text,
                metadata={"update_id": payload.get("update_id")},
            )
        ]

    async def send_reply(self, recipient_id: str, text: str) -> OutboundDeliveryResult:
        """Send reply via Telegram Bot API sendMessage or simulate safely."""
        if not self.is_live_configured:
            return OutboundDeliveryResult(
                channel=ChannelType.TELEGRAM,
                recipient_id=recipient_id,
                delivered=True,
                simulated=True,
                detail="simulated_telegram_delivery",
            )

        url = f"https://api.telegram.org/bot{self._bot_token}/sendMessage"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json={"chat_id": recipient_id, "text": text})
                resp.raise_for_status()
                body = resp.json()
                ext_id = str((body.get("result") or {}).get("message_id", "")) or None
                return OutboundDeliveryResult(
                    channel=ChannelType.TELEGRAM,
                    recipient_id=recipient_id,
                    delivered=True,
                    simulated=False,
                    external_id=ext_id,
                    detail="sent_via_telegram_bot_api",
                )
        except Exception as exc:
            logger.warning("Telegram outbound delivery failed: %s", exc)
            return OutboundDeliveryResult(
                channel=ChannelType.TELEGRAM,
                recipient_id=recipient_id,
                delivered=False,
                simulated=False,
                detail=f"delivery_error: {exc}",
            )
