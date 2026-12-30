"""Non-blocking, SSRF-validated, retry-hardened escalation webhook notifier for n8n."""

import logging
from typing import Any
from uuid import UUID

import httpx

from app.core.resilience import (
    AsyncRetryPolicy,
    BackgroundTaskSupervisor,
    CircuitBreaker,
    SSRFUrlValidator,
)
from app.observability.tracing import safe_span_attributes, traced_span

logger = logging.getLogger(__name__)


class EscalationWebhookNotifier:
    """Dispatches human handoff events to n8n with SSRF checks, retries, and circuit breaker."""

    def __init__(
        self,
        webhook_url: str = "",
        timeout_seconds: float = 5.0,
        *,
        http_client: httpx.AsyncClient | None = None,
        task_supervisor: BackgroundTaskSupervisor | None = None,
        allow_private_urls: bool = True,
        retry_policy: AsyncRetryPolicy | None = None,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> None:
        self._webhook_url = webhook_url.strip()
        self._timeout_seconds = timeout_seconds
        self._http_client = http_client
        self._task_supervisor = task_supervisor
        self._allow_private_urls = allow_private_urls
        self._retry = retry_policy or AsyncRetryPolicy(max_retries=2, base_delay_seconds=0.2)
        self._breaker = circuit_breaker or CircuitBreaker(
            name="n8n_escalation_webhook",
            failure_threshold=5,
            recovery_timeout_seconds=30.0,
        )

    @property
    def is_enabled(self) -> bool:
        """Return True when an n8n escalation webhook URL is configured."""
        return bool(self._webhook_url)

    def dispatch_background(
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
        """Schedule escalation webhook off the chat critical path when a supervisor exists."""
        if not self._webhook_url or self._task_supervisor is None:
            return False
        self._task_supervisor.spawn(
            self.notify(
                tenant_slug=tenant_slug,
                channel=channel,
                conversation_id=conversation_id,
                escalation_id=escalation_id,
                dialect=dialect,
                intent=intent,
                confidence=confidence,
                reason=reason,
                summary=summary,
            ),
            name=f"escalation-webhook-{escalation_id}",
        )
        return True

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
        """POST escalation payload to n8n with SSRF guard, retries, and circuit breaking."""
        if not self._webhook_url:
            return False

        is_safe, safety_reason = SSRFUrlValidator.validate(
            self._webhook_url, allow_private=self._allow_private_urls
        )
        if not is_safe:
            logger.warning("Escalation webhook blocked by SSRF policy (%s).", safety_reason)
            return False

        if not self._breaker.allow_request():
            logger.warning("Escalation webhook skipped: circuit breaker open.")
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
        headers = {"X-Idempotency-Key": f"escalation-{escalation_id}"}

        with traced_span(
            "webhook.escalation.dispatch",
            tracer_name="omniclinic.webhooks",
            attributes=safe_span_attributes(
                tenant_slug=tenant_slug,
                channel=channel,
                intent=intent,
            ),
        ):
            try:
                await self._retry.execute(
                    lambda: self._post_once(payload, headers),
                    is_retryable=self._is_retryable_http_error,
                )
                self._breaker.record_success()
                return True
            except Exception as exc:
                self._breaker.record_failure()
                logger.warning("n8n escalation webhook delivery failed (%s)", type(exc).__name__)
                return False

    async def _post_once(self, payload: dict[str, Any], headers: dict[str, str]) -> None:
        if self._http_client is not None:
            response = await self._http_client.post(
                self._webhook_url,
                json=payload,
                headers=headers,
                timeout=self._timeout_seconds,
            )
            response.raise_for_status()
            return

        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            response = await client.post(self._webhook_url, json=payload, headers=headers)
            response.raise_for_status()

    @staticmethod
    def _is_retryable_http_error(exc: Exception) -> bool:
        if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
            return True
        if isinstance(exc, httpx.HTTPStatusError):
            return exc.response.status_code in {408, 429, 500, 502, 503, 504}
        return False
