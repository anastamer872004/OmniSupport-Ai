# PART 7 — Complete Communication Integrations (`08_COMMUNICATION_INTEGRATIONS.md`)

**OmniClinic AI** supports **5 communication channels** (`Web Chat`, `WhatsApp`, `Telegram`, `Facebook Messenger`, `Generic REST API`) using a clean **Adapter Pattern** (`backend/app/channels/`) so the AI pipeline and database never branch on vendor JSON formats.

---

## 1. Adapter Protocol, Normalization & Dynamic Webhook Ingress

Every external adapter implements `ChannelAdapter` (`backend/app/channels/protocols.py`):
1. `verify_signature(headers, raw_body) -> bool` — Constant-time (`hmac.compare_digest`) cryptographic or secret-token check on raw bytes.
2. `parse_inbound(payload, tenant_slug) -> list[NormalizedInboundMessage]` — Extracts user ID, message ID (idempotency key), and text while filtering echoes/bot loops.
3. `send_reply(recipient_id, text) -> OutboundDeliveryResult` — Delivers live replies via `httpx.AsyncClient(timeout=10.0)` or safely simulates when disabled/unconfigured.
4. `is_live_configured` / `missing_config()` — Powers `GET /api/v1/channels` diagnostics.

All webhooks enter a single dynamic route `POST /api/v1/webhooks/{channel}` (`backend/app/api/v1/webhooks.py:64-132`):
1. Resolves adapter via `ChannelAdapterRegistry.get(channel)`.
2. Reads `raw_body = await request.body()` **before** JSON parsing (essential for HMAC-SHA256 verification).
3. Validates signature → `401` on failure.
4. Normalizes payload → returns `ignored_events=1` for read receipts/echoes.
5. Processes each message via `UnifiedMessageEngine.process_inbound(inbound)`.
6. **Calls `adapter.send_reply()` ONLY when `not turn.duplicate` (`webhooks.py:110`)**, preventing duplicate patient messages during vendor webhook retries.

> **Important Code Detail (`webhooks.py:68`):** The default `tenant_slug` query param on `POST /api/v1/webhooks/{channel}` is `"nile-mart"`. Always pass `?tenant_slug=nile-dental` in clinic webhook URLs (already enforced in n8n workflow `sGgyFQd8Pnyi7MAT`).

---

## 2. Channel-by-Channel Implementation Reference

| Channel & Adapter | Inbound & Auth | Outbound Delivery | Live Env Vars |
|---|---|---|---|
| **WhatsApp** (`whatsapp_adapter.py`) | `POST /api/v1/webhooks/whatsapp?tenant_slug=nile-dental`; verifies `apikey`/`x-evolution-apikey`; accepts `messages.upsert` only; ignores `key.fromMe`; strips `@s.whatsapp.net`/`@lid`; uses `key.id` for idempotency | `POST {EVOLUTION_API_URL}/message/sendText/{EVOLUTION_INSTANCE}` (use `http://host.docker.internal:8080` from Docker) | `EVOLUTION_API_URL`, `EVOLUTION_API_KEY`, `EVOLUTION_INSTANCE`, `OUTBOUND_DELIVERY_ENABLED=true` |
| **Telegram** (`telegram_adapter.py`, `telegram_poller.py`) | **Mode 1 (Webhook):** `POST /api/v1/webhooks/telegram` + `X-Telegram-Bot-Api-Secret-Token`; ignores `from.is_bot`. **Mode 2 (Local Polling):** `TelegramPollingWorker` calls `/deleteWebhook` and long-polls `/getUpdates?timeout=20` in `lifespan` (zero ngrok/HTTPS tunnel needed!) | `POST https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage` | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` (webhook) or `TELEGRAM_POLLING_ENABLED=true` (local), `OUTBOUND_DELIVERY_ENABLED=true` |
| **Messenger** (`messenger_adapter.py`) | **Handshake:** `GET /api/v1/webhooks/messenger` (`hub.verify_token == META_VERIFY_TOKEN` → returns `hub.challenge`). **Events:** `POST /api/v1/webhooks/messenger` verifying `X-Hub-Signature-256` (`HMAC-SHA256(META_APP_SECRET, raw_body)`); ignores `is_echo`; uses `message.mid` | `POST https://graph.facebook.com/v21.0/me/messages?access_token={META_ACCESS_TOKEN}` (`messaging_type: RESPONSE`) | `META_APP_SECRET`, `META_ACCESS_TOKEN`, `META_VERIFY_TOKEN`, `OUTBOUND_DELIVERY_ENABLED=true` |
| **Generic API** (`generic_adapter.py`) | `POST /api/v1/webhooks/api?tenant_slug=nile-dental`; optional `X-Webhook-Signature` (`HMAC-SHA256`) | Synchronous HTTP JSON response (`detail: "synchronous_http_response"`) | Optional `GENERIC_WEBHOOK_SECRET` |
| **Web Chat** (`api/v1/chat.py`) | `POST /api/v1/chat/messages` accepting `NormalizedInboundMessage` directly | Synchronous `ChatTurnResponse` (reply + full `AITraceDTO`) | None |

---

## 3. Simulation Mode, Delivery Errors & Practical Testing

- **Safe Simulation Default:** While `OUTBOUND_DELIVERY_ENABLED=false` or credentials are blank, `send_reply()` makes zero external network calls and returns `OutboundDeliveryResult(delivered=True, simulated=True)`.
- **Non-Fatal Delivery Errors:** `httpx` exceptions are caught, logged via `logger.warning()`, and returned as `delivered=False` without rolling back persisted messages or traces. *Limitation:* No Dead Letter Queue (DLQ) exists yet for automatic outbound retries.

```powershell
# 1. Inspect channel readiness (actual endpoint: /api/v1/channels)
Invoke-RestMethod "http://localhost:8000/api/v1/channels" | ConvertTo-Json -Depth 4

# 2. Simulate an inbound WhatsApp Evolution API message (run twice to verify duplicate: true)
$wa = @{
  event = "messages.upsert"
  data = @{
    key = @{ remoteJid = "201055551234@s.whatsapp.net"; fromMe = $false; id = "wa-demo-101" }
    pushName = "Youssef Samir"
    message = @{ conversation = "How much is teeth whitening?" }
  }
} | ConvertTo-Json -Depth 5
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/webhooks/whatsapp?tenant_slug=nile-dental" -ContentType "application/json" -Body $wa | ConvertTo-Json -Depth 5
```
