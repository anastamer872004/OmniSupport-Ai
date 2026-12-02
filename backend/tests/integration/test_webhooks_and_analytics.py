"""Integration tests for omnichannel webhooks, signature security, analytics, and escalations."""

import hashlib
import hmac
import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.database.session import DatabaseSessionManager
from app.main import create_app


@pytest.mark.asyncio
async def test_channels_list_and_whatsapp_webhook_with_idempotency(
    api_client: AsyncClient,
) -> None:
    """Verify /channels discovery and WhatsApp webhook end-to-end with duplicate protection."""
    ch_resp = await api_client.get("/api/v1/channels")
    assert ch_resp.status_code == 200
    channels = {item["channel"] for item in ch_resp.json()}
    assert {"web_chat", "whatsapp", "messenger", "telegram", "api"}.issubset(channels)

    wa_payload = {
        "event": "messages.upsert",
        "instance": "nilemart",
        "data": {
            "key": {
                "remoteJid": "201099887766@s.whatsapp.net",
                "fromMe": False,
                "id": "WA-IDEMP-01",
            },
            "pushName": "Salma",
            "message": {"conversation": "لو سمحت فين الأوردر رقم ١٠٠١؟"},
        },
    }
    first = await api_client.post(
        "/api/v1/webhooks/whatsapp?tenant_slug=nile-mart", json=wa_payload
    )
    assert first.status_code == 200
    first_data = first.json()
    assert first_data["processed_count"] == 1
    assert first_data["turns"][0]["duplicate"] is False
    assert "EGY-EXP-88412" in first_data["turns"][0]["reply_message"]["content"]
    assert first_data["deliveries"][0]["simulated"] is True

    # Replay identical webhook event — must be deduplicated without second outbound send
    replay = await api_client.post(
        "/api/v1/webhooks/whatsapp?tenant_slug=nile-mart", json=wa_payload
    )
    assert replay.status_code == 200
    replay_data = replay.json()
    assert replay_data["turns"][0]["duplicate"] is True
    assert replay_data["deliveries"] == []


@pytest.mark.asyncio
async def test_messenger_challenge_and_hmac_signature_enforcement(
    db_manager: DatabaseSessionManager,
) -> None:
    """Verify Meta challenge handshake and strict 401 rejection on invalid HMAC signature."""
    secret = "super-meta-secret"
    settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        llm_provider="mock",
        meta_app_secret=secret,
        meta_verify_token="nilemart-verify-token",
    )
    app = create_app(settings=settings, db_manager=db_manager, seed_on_startup=False)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ok_handshake = await client.get(
            "/api/v1/webhooks/messenger",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "nilemart-verify-token",
                "hub.challenge": "CHALLENGE_999",
            },
        )
        assert ok_handshake.status_code == 200
        assert ok_handshake.text == "CHALLENGE_999"

        bad_handshake = await client.get(
            "/api/v1/webhooks/messenger",
            params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "X"},
        )
        assert bad_handshake.status_code == 403

        payload_bytes = json.dumps(
            {
                "object": "page",
                "entry": [
                    {
                        "messaging": [
                            {
                                "sender": {"id": "fb-user-1"},
                                "message": {
                                    "mid": "fb-mid-1",
                                    "text": "Can I pay with ValU installments?",
                                },
                            }
                        ]
                    }
                ],
            }
        ).encode("utf-8")

        unsigned = await client.post(
            "/api/v1/webhooks/messenger?tenant_slug=nile-mart",
            content=payload_bytes,
            headers={"Content-Type": "application/json"},
        )
        assert unsigned.status_code == 401

        signature = "sha256=" + hmac.new(secret.encode(), payload_bytes, hashlib.sha256).hexdigest()
        signed = await client.post(
            "/api/v1/webhooks/messenger?tenant_slug=nile-mart",
            content=payload_bytes,
            headers={"Content-Type": "application/json", "X-Hub-Signature-256": signature},
        )
        assert signed.status_code == 200
        body = signed.json()
        assert "[source:payment-methods]" in body["turns"][0]["reply_message"]["content"]


@pytest.mark.asyncio
async def test_telegram_escalation_analytics_and_ticket_resolution(
    api_client: AsyncClient,
) -> None:
    """Verify Telegram escalation flows into analytics overview and can be resolved."""
    tg_payload = {
        "update_id": 1001,
        "message": {
            "message_id": 501,
            "from": {"id": 888, "is_bot": False, "first_name": "Hossam"},
            "chat": {"id": 888},
            "text": "عايز اكلم موظف خدمة العملاء فوراً",
        },
    }
    resp = await api_client.post("/api/v1/webhooks/telegram?tenant_slug=nile-mart", json=tg_payload)
    assert resp.status_code == 200
    esc_id = resp.json()["turns"][0]["escalation_id"]
    assert esc_id is not None

    overview = await api_client.get("/api/v1/analytics/overview?tenant_slug=nile-mart")
    assert overview.status_code == 200
    kpi = overview.json()
    assert kpi["total_conversations"] >= 1
    assert kpi["open_escalations"] >= 1
    assert kpi["channel_breakdown"].get("telegram", 0) >= 1

    escalations = await api_client.get("/api/v1/escalations?tenant_slug=nile-mart&status=pending")
    assert escalations.status_code == 200
    assert any(item["id"] == esc_id for item in escalations.json())

    resolved = await api_client.patch(
        f"/api/v1/escalations/{esc_id}?tenant_slug=nile-mart",
        json={"status": "resolved"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
