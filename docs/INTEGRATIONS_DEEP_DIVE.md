# 8. Integrations & Omnichannel Deep Dive — `INTEGRATIONS_DEEP_DIVE.md`

OmniClinic AI ingests and replies across **5 communication channels** without duplicating a single line of AI, RAG, or database logic by enforcing a strict **Adapter Pattern** (`backend/app/channels/`).

---

## 1. Adapter Protocol & Message Normalization

Every external channel implements `ChannelAdapter` (`backend/app/channels/protocols.py`):
1. `verify_signature(headers, raw_body) -> bool` — Constant-time (`hmac.compare_digest`) cryptographic or secret-token verification.
2. `parse_inbound(payload, tenant_slug) -> list[NormalizedInboundMessage]` — Translates vendor-specific webhook JSON into the canonical `NormalizedInboundMessage` contract (`schemas/message.py`).
3. `send_reply(recipient_id, text) -> OutboundDeliveryResult` — Sends live replies via `httpx.AsyncClient` (`10s` timeout) or safely simulates delivery when unconfigured.
4. `is_live_configured` / `missing_config()` — Exposes live readiness diagnostics at `GET /api/v1/webhooks/channels/status`.

All adapters are wired once during startup in `ChannelAdapterRegistry.from_settings()` (`backend/app/channels/registry.py`).

```mermaid
flowchart LR
    WA["WhatsApp\n(Evolution API)"] --> WAA["WhatsAppEvolutionAdapter"]
    TG["Telegram\n(Webhook / Poller)"] --> TGA["TelegramBotAdapter"]
    MS["Messenger\n(Meta Graph)"] --> MSA["MessengerMetaAdapter"]
    GA["Generic / n8n\n(REST)"] --> GAA["GenericWebhookAdapter"]
    WC["Web Chat\n(/chat/messages)"] --> ENG

    WAA & TGA & MSA & GAA -- "NormalizedInboundMessage" --> WR["WebhookRouter\n(/api/v1/webhooks/*)"]
    WR --> ENG["UnifiedMessageEngine"]
    ENG -- "ChatTurnResponse" --> WR
    WR -- "send_reply()" --> WAA & TGA & MSA
```

---

## 2. Channel-by-Channel Technical Reference

### A. WhatsApp — Evolution API (`backend/app/channels/whatsapp_adapter.py`)
- **Webhook Endpoint:** `POST /api/v1/webhooks/whatsapp?tenant_slug=nile-dental`
- **Authentication:** Compares header `apikey` or `x-evolution-apikey` against `EVOLUTION_API_KEY` (passes when unset for local dev simulation).
- **Inbound Parsing (`parse_inbound`):**
  - Accepts only `messages.upsert` events and ignores bot echoes (`key.fromMe == True`).
  - Strips `@s.whatsapp.net` / `@lid` from `remoteJid` as `external_user_id`; extracts text from `message.conversation`, `extendedTextMessage.text`, or `imageMessage.caption`; uses `key.id` as `external_message_id` for DB idempotency.
- **Outbound Delivery (`send_reply`):** `POST {EVOLUTION_API_URL}/message/sendText/{EVOLUTION_INSTANCE}` with header `apikey` and body `{"number": recipient_id, "text": text}`. Inside Docker, set `EVOLUTION_API_URL=http://host.docker.internal:8080` to reach the protected host `evolution_api` container.
- **Required Env Vars for Live Mode:** `EVOLUTION_API_URL`, `EVOLUTION_API_KEY`, `EVOLUTION_INSTANCE`, `OUTBOUND_DELIVERY_ENABLED=true`.

### B. Telegram — Webhook & Zero-Tunnel Long-Polling (`telegram_adapter.py`, `telegram_poller.py`)
Supports two operating modes sharing the exact same `TelegramBotAdapter`:
1. **Webhook Mode (`POST /api/v1/webhooks/telegram?tenant_slug=nile-dental`):**
   - Verifies `X-Telegram-Bot-Api-Secret-Token` against `TELEGRAM_WEBHOOK_SECRET`.
   - Extracts `message.chat.id`, `message.text`, sender full name, and `message.message_id`; ignores messages where `from.is_bot == True`.
2. **Local Long-Polling Mode (`TelegramPollingWorker` in `telegram_poller.py`):**
   - Activated by `TELEGRAM_POLLING_ENABLED=true` + `TELEGRAM_BOT_TOKEN` in `.env`—allows live local testing with zero `ngrok`/HTTPS tunnel.
   - Calls `/deleteWebhook` on startup, polls `/getUpdates?timeout=20` in a background `asyncio.Task`, routes each update through `UnifiedMessageEngine.process_inbound()`, and sends non-duplicate replies via `send_reply()`.
- **Outbound Delivery:** `POST https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage`.

### C. Facebook Messenger — Meta Graph API (`backend/app/channels/messenger_adapter.py`)
- **Subscription Handshake (`GET /api/v1/webhooks/messenger`):** Validates `hub.mode=subscribe` and `hub.verify_token == META_VERIFY_TOKEN`, returning `hub.challenge` as `PlainTextResponse`.
- **Inbound Events (`POST /api/v1/webhooks/messenger`):**
  - Verifies `X-Hub-Signature-256` (`sha256=` + HMAC-SHA256 over raw request bytes using `META_APP_SECRET`).
  - Parses `object == "page"` → `entry[].messaging[]`, ignoring `is_echo == True`; uses `message.mid` as idempotency key.
- **Outbound Delivery:** `POST https://graph.facebook.com/v21.0/me/messages?access_token={META_ACCESS_TOKEN}` with `messaging_type: "RESPONSE"`.

### D. Generic REST / n8n Webhook (`backend/app/channels/generic_adapter.py`)
- **Endpoint:** `POST /api/v1/webhooks/generic?tenant_slug=nile-dental`
- **Authentication:** Optional `X-Webhook-Signature` (`sha256=` + HMAC-SHA256 using `GENERIC_WEBHOOK_SECRET`).
- **Delivery Mode:** Synchronous (`detail: "synchronous_http_response"`). Returns the AI reply and trace directly inside the HTTP response body (consumed by n8n workflow `Route Clinic Omnichannel Messages`).

### E. Web Chat (`backend/app/api/chat.py`)
- **Endpoint:** `POST /api/v1/chat/messages`
- Accepts `NormalizedInboundMessage` directly and returns `ChatTurnResponse` (including `inbound_message`, `reply_message`, `trace`, `escalation_id`, `duplicate`).

---

## 3. Simulation Mode & Delivery Failure Handling

- **Safe Simulation Default:** Whenever `OUTBOUND_DELIVERY_ENABLED=false` or channel credentials are missing, `send_reply()` skips all external HTTP calls and returns `OutboundDeliveryResult(delivered=True, simulated=True)`.
- **Non-Fatal Delivery Errors:** Network timeouts or non-2xx responses from Meta/Telegram/Evolution are caught inside `send_reply()`, logged with `logger.warning()`, and returned as `delivered=False, detail="delivery_error: ..."` without rolling back saved messages or traces.
- **Missing Capability:** There is currently no persistent outbound retry queue / Dead Letter Queue (DLQ) for automatically retrying failed outbound channel deliveries.

---

## 4. Verification & Local Testing Commands (PowerShell)

```powershell
# 1. Inspect live vs. simulation readiness for every channel
Invoke-RestMethod "http://localhost:8000/api/v1/webhooks/channels/status" | ConvertTo-Json -Depth 4

# 2. Simulate an inbound WhatsApp Evolution API message
$waPayload = @{
  event = "messages.upsert"
  data = @{
    key = @{ remoteJid = "201099887766@s.whatsapp.net"; fromMe = $false; id = "wa-test-001" }
    pushName = "Ahmed Tarek"
    message = @{ conversation = "How much is dental cleaning?" }
  }
} | ConvertTo-Json -Depth 5
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/webhooks/whatsapp?tenant_slug=nile-dental" -ContentType "application/json" -Body $waPayload | ConvertTo-Json -Depth 5

# 3. Simulate a Generic / n8n Webhook message (send twice to verify idempotency -> duplicate: true)
$genPayload = @{
  external_user_id = "n8n-patient-1"
  external_message_id = "gen-msg-001"
  customer_name = "Mona Adel"
  text = "What are your clinic hours on Thursday?"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/webhooks/generic?tenant_slug=nile-dental" -ContentType "application/json" -Body $genPayload | ConvertTo-Json -Depth 5
```
