"""WhatsApp channel adapter for Evolution API v2 webhooks and outbound text."""

import hmac
import logging
from collections.abc import Mapping
from typing import Any

import httpx

from app.channels.protocols import OutboundDeliveryResult
from app.core.constants import ChannelType
from app.schemas.message import NormalizedInboundMessage

logger = logging.getLogger(__name__)


class WhatsAppEvolutionAdapter:
    """Normalizes Evolution API WhatsApp events and delivers outbound replies."""

    def __init__(
        self,
        api_url: str = "",
        api_key: str = "",
        instance: str = "",
        outbound_enabled: bool = False,
    ) -> None:
        self._api_url = api_url.rstrip("/")
        self._api_key = api_key.strip()
        self._instance = instance.strip()
        self._outbound_enabled = outbound_enabled

    @property
    def channel_type(self) -> ChannelType:
        """Return WhatsApp channel identifier."""
        return ChannelType.WHATSAPP

    @property
    def is_live_configured(self) -> bool:
        """Return True only when Evolution credentials exist and outbound mode is enabled."""
        return bool(
            self._outbound_enabled and self._api_url and self._api_key and self._instance
        )

    @property
    def signature_enforced(self) -> bool:
        """Return True when Evolution API key header verification is active."""
        return bool(self._api_key)

    def missing_config(self) -> list[str]:
        """List missing env vars required for live WhatsApp delivery."""
        missing: list[str] = []
        if not self._api_url:
            missing.append("EVOLUTION_API_URL")
        if not self._api_key:
            missing.append("EVOLUTION_API_KEY")
        if not self._instance:
            missing.append("EVOLUTION_INSTANCE")
        if not self._outbound_enabled:
            missing.append("OUTBOUND_DELIVERY_ENABLED=true")
        return missing

    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        """Verify Evolution API key header with constant-time comparison when configured."""
        _ = raw_body
        if not self._api_key:
            return True
        provided = headers.get("apikey") or headers.get("x-evolution-apikey") or ""
        return hmac.compare_digest(provided.strip(), self._api_key)

    def parse_inbound(
        self, payload: dict[str, Any], tenant_slug: str
    ) -> list[NormalizedInboundMessage]:
        """Extract customer text messages from Evolution API messages.upsert webhooks."""
        event = str(payload.get("event", "messages.upsert")).lower()
        if event != "messages.upsert":
            return []

        data = payload.get("data")
        if not isinstance(data, dict):
            return []

        key = data.get("key") or {}
        if not isinstance(key, dict) or key.get("fromMe") is True:
            return []

        remote_jid = str(key.get("remoteJid", "")).strip()
        if not remote_jid or remote_jid.endswith("@g.us"):
            return []

        text = self._extract_text(data.get("message") or {})
        if not text:
            return []

        external_user_id = remote_jid.split("@", 1)[0]
        message_id = str(key.get("id", "")).strip() or None
        push_name = str(data.get("pushName", "")).strip() or None

        return [
            NormalizedInboundMessage(
                tenant_slug=tenant_slug,
                channel=ChannelType.WHATSAPP,
                external_user_id=external_user_id,
                external_message_id=message_id,
                customer_name=push_name,
                text=text,
                metadata={"remote_jid": remote_jid, "instance": payload.get("instance")},
            )
        ]

    async def send_reply(self, recipient_id: str, text: str) -> OutboundDeliveryResult:
        """Send WhatsApp reply via Evolution API or simulate safely in dev mode."""
        if not self.is_live_configured:
            return OutboundDeliveryResult(
                channel=ChannelType.WHATSAPP,
                recipient_id=recipient_id,
                delivered=True,
                simulated=True,
                detail="simulated_evolution_delivery",
            )

        url = f"{self._api_url}/message/sendText/{self._instance}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    url,
                    headers={"apikey": self._api_key},
                    json={"number": recipient_id, "text": text},
                )
                resp.raise_for_status()
                body = resp.json()
                ext_id = str((body.get("key") or {}).get("id", "")) or None
                return OutboundDeliveryResult(
                    channel=ChannelType.WHATSAPP,
                    recipient_id=recipient_id,
                    delivered=True,
                    simulated=False,
                    external_id=ext_id,
                    detail="sent_via_evolution_api",
                )
        except Exception as exc:
            logger.warning("WhatsApp outbound delivery failed: %s", exc)
            return OutboundDeliveryResult(
                channel=ChannelType.WHATSAPP,
                recipient_id=recipient_id,
                delivered=False,
                simulated=False,
                detail=f"delivery_error: {exc}",
            )

    @staticmethod
    def _extract_text(message_obj: Any) -> str:
        """Extract plain or extended text body from WhatsApp message payload."""
        if not isinstance(message_obj, dict):
            return ""
        direct = message_obj.get("conversation")
        if isinstance(direct, str) and direct.strip():
            return direct.strip()
        extended = message_obj.get("extendedTextMessage")
        if isinstance(extended, dict):
            ext_text = extended.get("text")
            if isinstance(ext_text, str) and ext_text.strip():
                return ext_text.strip()
        return ""
