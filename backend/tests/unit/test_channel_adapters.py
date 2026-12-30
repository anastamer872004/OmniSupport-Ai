"""Unit tests for WhatsApp, Messenger, Telegram, and Generic channel adapters."""

import hashlib
import hmac

from app.channels.generic_adapter import GenericWebhookAdapter
from app.channels.messenger_adapter import MessengerMetaAdapter
from app.channels.telegram_adapter import TelegramBotAdapter
from app.channels.whatsapp_adapter import WhatsAppEvolutionAdapter
from app.core.constants import ChannelType


def test_whatsapp_adapter_parses_customer_message_and_ignores_echoes() -> None:
    """Verify Evolution API parser extracts customer text and skips fromMe echoes."""
    adapter = WhatsAppEvolutionAdapter(api_key="evo-secret-123")
    assert adapter.verify_signature({"apikey": "evo-secret-123"}, b"{}") is True
    assert adapter.verify_signature({"apikey": "wrong-key"}, b"{}") is False

    valid_payload = {
        "event": "messages.upsert",
        "instance": "nilemart-wa",
        "data": {
            "key": {
                "remoteJid": "201001234567@s.whatsapp.net",
                "fromMe": False,
                "id": "WA-MSG-1",
            },
            "pushName": "Tarek",
            "message": {"conversation": "فين الأوردر NM-1001؟"},
        },
    }
    parsed = adapter.parse_inbound(valid_payload, tenant_slug="nile-mart")
    assert len(parsed) == 1
    assert parsed[0].channel == ChannelType.WHATSAPP
    assert parsed[0].external_user_id == "201001234567"
    assert parsed[0].external_message_id == "WA-MSG-1"

    echo_payload = {
        "event": "messages.upsert",
        "data": {
            "key": {"remoteJid": "201001234567@s.whatsapp.net", "fromMe": True, "id": "WA-ECHO"},
            "message": {"conversation": "Bot reply echo"},
        },
    }
    assert adapter.parse_inbound(echo_payload, tenant_slug="nile-mart") == []


def test_messenger_adapter_verifies_hmac_sha256_and_parses_page_events() -> None:
    """Verify Meta HMAC-SHA256 validation, challenge handshake, and echo skipping."""
    secret = "meta-test-secret"
    adapter = MessengerMetaAdapter(app_secret=secret, verify_token="verify-xyz")
    assert adapter.verify_challenge("subscribe", "verify-xyz") is True
    assert adapter.verify_challenge("subscribe", "wrong") is False

    raw = b'{"object":"page","entry":[]}'
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    assert adapter.verify_signature({"x-hub-signature-256": sig}, raw) is True
    assert adapter.verify_signature({"x-hub-signature-256": "sha256=deadbeef"}, raw) is False

    payload = {
        "object": "page",
        "entry": [
            {
                "messaging": [
                    {
                        "sender": {"id": "psid-55"},
                        "message": {"mid": "m_1", "text": "What are shipping fees?"},
                    },
                    {
                        "sender": {"id": "page-1"},
                        "message": {"mid": "m_echo", "text": "Echo", "is_echo": True},
                    },
                ]
            }
        ],
    }
    parsed = adapter.parse_inbound(payload, tenant_slug="nile-mart")
    assert len(parsed) == 1
    assert parsed[0].external_user_id == "psid-55"
    assert parsed[0].external_message_id == "m_1"


def test_telegram_and_generic_adapters_verify_tokens_and_parse_messages() -> None:
    """Verify Telegram Update parsing, bot filtering, and generic HMAC webhook."""
    tg = TelegramBotAdapter(webhook_secret="tg-sec")
    assert tg.verify_signature({"x-telegram-bot-api-secret-token": "tg-sec"}, b"{}") is True
    assert tg.verify_signature({"x-telegram-bot-api-secret-token": "bad"}, b"{}") is False

    tg_payload = {
        "update_id": 9001,
        "message": {
            "message_id": 77,
            "from": {"id": 42, "is_bot": False, "first_name": "Nour"},
            "chat": {"id": 42},
            "text": "أرغب في استرجاع الطلب NM-1002",
        },
    }
    tg_parsed = tg.parse_inbound(tg_payload, tenant_slug="nile-mart")
    assert len(tg_parsed) == 1
    assert tg_parsed[0].customer_name == "Nour"

    gen = GenericWebhookAdapter(webhook_secret="gen-sec")
    raw = b'{"external_user_id":"api-1","text":"Hello"}'
    sig = "sha256=" + hmac.new(b"gen-sec", raw, hashlib.sha256).hexdigest()
    assert gen.verify_signature({"x-webhook-signature": sig}, raw) is True
    assert gen.verify_signature({}, raw) is False
    assert gen.signature_enforced is True
    assert gen.missing_config() == []

    unconfigured_wa = WhatsAppEvolutionAdapter()
    assert "EVOLUTION_API_KEY" in unconfigured_wa.missing_config()
    assert "OUTBOUND_DELIVERY_ENABLED=true" in unconfigured_wa.missing_config()

    from app.core.logging import LogRedactor

    redacted = LogRedactor.redact(
        "GET https://api.telegram.org/bot123456789:SECRET_TOKEN_XYZ/getMe"
    )
    assert "SECRET_TOKEN_XYZ" not in redacted
    assert "/bot[REDACTED_TOKEN]" in redacted
