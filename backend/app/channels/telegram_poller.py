"""Async Telegram Bot API long-polling worker for zero-tunnel local live chat."""

import asyncio
import contextlib
import logging
from typing import Any

import httpx

from app.ai.pipeline import SupportAIPipeline
from app.channels.telegram_adapter import TelegramBotAdapter
from app.database.session import DatabaseSessionManager
from app.services.escalation_notifier import EscalationWebhookNotifier
from app.services.message_engine import UnifiedMessageEngine

logger = logging.getLogger(__name__)


class TelegramPollingWorker:
    """Polls Telegram getUpdates so bots work live locally without a public HTTPS tunnel."""

    def __init__(
        self,
        bot_token: str,
        tenant_slug: str,
        adapter: TelegramBotAdapter,
        db_manager: DatabaseSessionManager,
        pipeline: SupportAIPipeline,
        escalation_notifier: EscalationWebhookNotifier,
    ) -> None:
        self._bot_token = bot_token.strip()
        self._tenant_slug = tenant_slug
        self._adapter = adapter
        self._db_manager = db_manager
        self._pipeline = pipeline
        self._escalation_notifier = escalation_notifier
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._offset = 0

    def start(self) -> None:
        """Spawn the background polling coroutine."""
        if not self._bot_token or self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._poll_loop(), name="telegram-polling-worker")
        logger.info("Telegram long-polling worker started.")

    async def stop(self) -> None:
        """Gracefully cancel and await the background polling task."""
        if self._task is None:
            return
        self._stop_event.set()
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None
        logger.info("Telegram long-polling worker stopped.")

    async def _poll_loop(self) -> None:
        """Continuously fetch Telegram updates and route them into UnifiedMessageEngine."""
        base_url = f"https://api.telegram.org/bot{self._bot_token}"
        async with httpx.AsyncClient(timeout=35.0) as client:
            await self._clear_stale_webhook(client, base_url)
            while not self._stop_event.is_set():
                try:
                    updates = await self._fetch_updates(client, base_url)
                    for update in updates:
                        update_id = int(update.get("update_id", 0))
                        self._offset = max(self._offset, update_id + 1)
                        await self.handle_update(update)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Telegram poll iteration error: %s", exc)
                    await asyncio.sleep(3.0)

    async def handle_update(self, update: dict[str, Any]) -> int:
        """Parse one Telegram Update, run AI pipeline, and send reply if non-duplicate."""
        messages = self._adapter.parse_inbound(update, tenant_slug=self._tenant_slug)
        if not messages:
            return 0

        processed = 0
        async with self._db_manager.create_session() as session:
            engine = UnifiedMessageEngine(
                session=session,
                pipeline=self._pipeline,
                escalation_notifier=self._escalation_notifier,
            )
            for inbound in messages:
                turn = await engine.process_inbound(inbound)
                processed += 1
                if not turn.duplicate:
                    await self._adapter.send_reply(
                        recipient_id=inbound.external_user_id,
                        text=turn.reply_message.content,
                    )
        return processed

    async def _fetch_updates(
        self, client: httpx.AsyncClient, base_url: str
    ) -> list[dict[str, Any]]:
        """Invoke Telegram getUpdates long-polling endpoint."""
        resp = await client.get(
            f"{base_url}/getUpdates",
            params={
                "offset": self._offset,
                "timeout": 20,
                "allowed_updates": '["message"]',
            },
        )
        resp.raise_for_status()
        body = resp.json()
        if not body.get("ok"):
            return []
        result = body.get("result")
        return result if isinstance(result, list) else []

    @staticmethod
    async def _clear_stale_webhook(client: httpx.AsyncClient, base_url: str) -> None:
        """Ensure webhook mode is cleared before starting getUpdates long-polling."""
        with contextlib.suppress(Exception):
            await client.post(f"{base_url}/deleteWebhook", json={"drop_pending_updates": False})
