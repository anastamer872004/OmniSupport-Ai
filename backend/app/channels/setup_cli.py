"""CLI utility to audit channel readiness and register Telegram/Evolution webhooks."""

import argparse
import asyncio
import json
import sys
from typing import Any

import httpx

from app.channels.registry import ChannelAdapterRegistry
from app.core.config import Settings, get_settings


class ChannelSetupManager:
    """Audits channel readiness and configures external webhook endpoints safely."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._registry = ChannelAdapterRegistry.from_settings(settings)

    async def audit(self) -> dict[str, Any]:
        """Inspect adapter configuration and verify local Evolution/n8n reachability."""
        channels = [
            {
                "channel": adapter.channel_type.value,
                "live_outbound_enabled": adapter.is_live_configured,
                "signature_enforced": adapter.signature_enforced,
                "missing_config": adapter.missing_config(),
            }
            for adapter in self._registry.list_all()
        ]
        evolution_url = self._settings.evolution_api_url or "http://host.docker.internal:8080"
        return {
            "outbound_delivery_enabled": self._settings.outbound_delivery_enabled,
            "n8n_escalation_webhook_configured": bool(
                self._settings.n8n_escalation_webhook_url.strip()
            ),
            "local_services": {
                "evolution_api": await self._ping(evolution_url),
                "n8n": await self._ping("http://host.docker.internal:80/healthz"),
            },
            "channels": channels,
        }

    async def register_telegram_webhook(self, public_base_url: str) -> dict[str, Any]:
        """Register FastAPI Telegram webhook via official Bot API setWebhook."""
        token = self._settings.telegram_bot_token.strip()
        if not token:
            return {"ok": False, "error": "TELEGRAM_BOT_TOKEN is not set in .env"}

        base = public_base_url.rstrip("/")
        target = f"{base}/api/v1/webhooks/telegram?tenant_slug={self._settings.demo_tenant_slug}"
        body: dict[str, Any] = {"url": target, "allowed_updates": ["message"]}
        if self._settings.telegram_webhook_secret.strip():
            body["secret_token"] = self._settings.telegram_webhook_secret.strip()

        api_url = f"https://api.telegram.org/bot{token}/setWebhook"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(api_url, json=body)
            data: dict[str, Any] = resp.json()
            return {"target_url": target, "telegram_response": data}

    async def register_evolution_webhook(self, webhook_url: str) -> dict[str, Any]:
        """Register Evolution API v2 webhook pointing messages.upsert to OmniSupport."""
        api_url = self._settings.evolution_api_url.rstrip("/")
        api_key = self._settings.evolution_api_key.strip()
        instance = self._settings.evolution_instance.strip()
        if not (api_url and api_key and instance):
            return {
                "ok": False,
                "error": "Set EVOLUTION_API_URL, EVOLUTION_API_KEY, and EVOLUTION_INSTANCE first.",
            }

        payload = {
            "webhook": {
                "enabled": True,
                "url": webhook_url,
                "webhookByEvents": False,
                "headers": {"apikey": api_key},
                "events": ["MESSAGES_UPSERT"],
            }
        }
        endpoint = f"{api_url}/webhook/set/{instance}"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(endpoint, headers={"apikey": api_key}, json=payload)
            return {"status_code": resp.status_code, "target_url": webhook_url}

    @staticmethod
    async def _ping(url: str) -> dict[str, Any]:
        """Perform lightweight read-only HTTP reachability check."""
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(url)
                return {"reachable": True, "status_code": resp.status_code}
        except Exception as exc:
            return {"reachable": False, "detail": str(exc)}


async def _run_cli() -> None:
    """Parse CLI arguments and print structured JSON output."""
    parser = argparse.ArgumentParser(description="OmniSupport AI Channel Setup & Diagnostics")
    parser.add_argument("--check", action="store_true", help="Audit channel config and services")
    parser.add_argument("--register-telegram", metavar="HTTPS_BASE_URL", help="Set Telegram hook")
    parser.add_argument(
        "--register-evolution",
        metavar="WEBHOOK_URL",
        help="Set Evolution API WhatsApp webhook URL",
    )
    args = parser.parse_args()
    manager = ChannelSetupManager(get_settings())

    result: dict[str, Any]
    if args.register_telegram:
        result = await manager.register_telegram_webhook(args.register_telegram)
    elif args.register_evolution:
        result = await manager.register_evolution_webhook(args.register_evolution)
    else:
        result = await manager.audit()

    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    asyncio.run(_run_cli())
