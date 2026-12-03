"""Generic HMAC-signed REST webhook adapter for custom integrations and n8n."""

import hashlib
import hmac
from collections.abc import Mapping
from typing import Any

from app.channels.protocols import OutboundDeliveryResult
from app.core.constants import ChannelType
from app.schemas.message import NormalizedInboundMessage


class GenericWebhookAdapter:
    """Handles standardized generic webhook events with optional HMAC-SHA256 signing."""

    def __init__(self, webhook_secret: str = "") -> None:
        self._webhook_secret = webhook_secret.strip()

    @property
    def channel_type(self) -> ChannelType:
        """Return generic API channel identifier."""
        return ChannelType.API

    @property
    def is_live_configured(self) -> bool:
        """Generic webhooks return replies synchronously in HTTP responses."""
        return True

    @property
    def signature_enforced(self) -> bool:
        """Return True when HMAC signature header is enforced."""
        return bool(self._webhook_secret)

    def missing_config(self) -> list[str]:
        """Generic webhook needs no mandatory credentials (optional secret)."""
        return []

    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        """Verify X-Webhook-Signature HMAC-SHA256 header when configured."""
        if not self._webhook_secret:
            return True
        provided = headers.get("x-webhook-signature", "").strip()
        if not provided.startswith("sha256="):
            return False
        expected = (
            "sha256="
            + hmac.new(self._webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        )
        return hmac.compare_digest(provided, expected)

    def parse_inbound(
        self, payload: dict[str, Any], tenant_slug: str
    ) -> list[NormalizedInboundMessage]:
        """Parse standardized JSON payload into a NormalizedInboundMessage."""
        user_id = str(payload.get("external_user_id", "")).strip()
        text = str(payload.get("text", "")).strip()
        if not user_id or not text:
            return []

        return [
            NormalizedInboundMessage(
                tenant_slug=str(payload.get("tenant_slug") or tenant_slug),
                channel=ChannelType.API,
                external_user_id=user_id,
                external_message_id=str(payload.get("external_message_id", "")).strip() or None,
                customer_name=str(payload.get("customer_name", "")).strip() or None,
                text=text,
                metadata=dict(payload.get("metadata") or {}),
            )
        ]

    async def send_reply(self, recipient_id: str, text: str) -> OutboundDeliveryResult:
        """Generic webhook replies are delivered directly in the HTTP response body."""
        _ = text
        return OutboundDeliveryResult(
            channel=ChannelType.API,
            recipient_id=recipient_id,
            delivered=True,
            simulated=False,
            detail="synchronous_http_response",
        )
