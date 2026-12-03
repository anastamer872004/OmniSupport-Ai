"""Facebook Messenger channel adapter for official Meta Graph API webhooks."""

import hashlib
import hmac
import logging
from collections.abc import Mapping
from typing import Any

import httpx

from app.channels.protocols import OutboundDeliveryResult
from app.core.constants import ChannelType
from app.schemas.message import NormalizedInboundMessage

logger = logging.getLogger(__name__)
META_GRAPH_SEND_URL = "https://graph.facebook.com/v21.0/me/messages"


class MessengerMetaAdapter:
    """Verifies Meta HMAC-SHA256 signatures, parses Page events, and sends replies."""

    def __init__(
        self,
        app_secret: str = "",
        access_token: str = "",
        verify_token: str = "",
        outbound_enabled: bool = False,
    ) -> None:
        self._app_secret = app_secret.strip()
        self._access_token = access_token.strip()
        self._verify_token = verify_token.strip()
        self._outbound_enabled = outbound_enabled

    @property
    def channel_type(self) -> ChannelType:
        """Return Messenger channel identifier."""
        return ChannelType.MESSENGER

    @property
    def is_live_configured(self) -> bool:
        """Return True when Meta access token is configured and outbound mode enabled."""
        return bool(self._outbound_enabled and self._access_token)

    @property
    def signature_enforced(self) -> bool:
        """Return True when Meta X-Hub-Signature-256 HMAC verification is active."""
        return bool(self._app_secret)

    def missing_config(self) -> list[str]:
        """List missing env vars required for live Messenger delivery."""
        missing: list[str] = []
        if not self._app_secret:
            missing.append("META_APP_SECRET")
        if not self._access_token:
            missing.append("META_ACCESS_TOKEN")
        if not self._outbound_enabled:
            missing.append("OUTBOUND_DELIVERY_ENABLED=true")
        return missing

    def verify_challenge(self, mode: str | None, token: str | None) -> bool:
        """Validate Meta webhook subscription handshake token."""
        if mode != "subscribe" or not self._verify_token or not token:
            return False
        return hmac.compare_digest(token.strip(), self._verify_token)

    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        """Verify X-Hub-Signature-256 HMAC-SHA256 digest when app_secret is configured."""
        if not self._app_secret:
            return True
        signature = headers.get("x-hub-signature-256", "").strip()
        if not signature.startswith("sha256="):
            return False
        expected = (
            "sha256="
            + hmac.new(self._app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        )
        return hmac.compare_digest(signature, expected)

    def parse_inbound(
        self, payload: dict[str, Any], tenant_slug: str
    ) -> list[NormalizedInboundMessage]:
        """Parse Meta Page messaging entries while ignoring echo messages."""
        if payload.get("object") != "page":
            return []

        messages: list[NormalizedInboundMessage] = []
        for entry in payload.get("entry") or []:
            if not isinstance(entry, dict):
                continue
            for event in entry.get("messaging") or []:
                parsed = self._parse_event(event, tenant_slug)
                if parsed is not None:
                    messages.append(parsed)
        return messages

    async def send_reply(self, recipient_id: str, text: str) -> OutboundDeliveryResult:
        """Deliver Messenger reply via Meta Graph API or simulate safely."""
        if not self.is_live_configured:
            return OutboundDeliveryResult(
                channel=ChannelType.MESSENGER,
                recipient_id=recipient_id,
                delivered=True,
                simulated=True,
                detail="simulated_meta_graph_delivery",
            )

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    META_GRAPH_SEND_URL,
                    params={"access_token": self._access_token},
                    json={
                        "messaging_type": "RESPONSE",
                        "recipient": {"id": recipient_id},
                        "message": {"text": text},
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                return OutboundDeliveryResult(
                    channel=ChannelType.MESSENGER,
                    recipient_id=recipient_id,
                    delivered=True,
                    simulated=False,
                    external_id=str(body.get("message_id", "")) or None,
                    detail="sent_via_meta_graph_api",
                )
        except Exception as exc:
            logger.warning("Messenger outbound delivery failed: %s", exc)
            return OutboundDeliveryResult(
                channel=ChannelType.MESSENGER,
                recipient_id=recipient_id,
                delivered=False,
                simulated=False,
                detail=f"delivery_error: {exc}",
            )

    @staticmethod
    def _parse_event(event: Any, tenant_slug: str) -> NormalizedInboundMessage | None:
        """Convert one Meta messaging event dict to NormalizedInboundMessage."""
        if not isinstance(event, dict):
            return None
        msg = event.get("message")
        sender = event.get("sender")
        if not isinstance(msg, dict) or not isinstance(sender, dict):
            return None
        if msg.get("is_echo") is True:
            return None

        text = str(msg.get("text", "")).strip()
        sender_id = str(sender.get("id", "")).strip()
        if not text or not sender_id:
            return None

        return NormalizedInboundMessage(
            tenant_slug=tenant_slug,
            channel=ChannelType.MESSENGER,
            external_user_id=sender_id,
            external_message_id=str(msg.get("mid", "")).strip() or None,
            text=text,
            metadata={"timestamp": event.get("timestamp")},
        )
