"""Non-blocking webhook notifier pushing human escalations to n8n."""

import logging
from typing import Any
from uuid import UUID

import httpx

logger = logging.getLogger(__name__)


class EscalationWebhookNotifier:
    """Dispatches structured human handoff events to an n8n webhook without failing replies."""

    def __init__(self, webhook_url: str = "", timeout_seconds: float = 5.0) -> None:
        self._webhook_url = webhook_url.strip()
        self._timeout_seconds = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        """Return True when an n8n escalation webhook URL is configured."""
        return bool(self._webhook_url)

    async def notify(
        self,
        *,
        tenant_slug: str,
        channel: str,
        conversation_id: UUID,
        escalation_id: UUID,
        dialect: str,
        intent: str,
        confidence: float,
        reason: str,
        summary: str,
    ) -> bool:
        """POST escalation payload to n8n; returns True on 2xx and never raises."""
        if not self._webhook_url:
            return False

        payload: dict[str, Any] = {
            "event": "omnisupport.escalation.created",
            "tenant_slug": tenant_slug,
            "channel": channel,
            "conversation_id": str(conversation_id),
            "escalation_id": str(escalation_id),
            "dialect": dialect,
            "intent": intent,
            "confidence": confidence,
            "reason": reason,
            "summary": summary,
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(self._webhook_url, json=payload)
                response.raise_for_status()
            return True
        except Exception as exc:
            logger.warning("n8n escalation webhook delivery skipped (%s)", exc)
            return False
