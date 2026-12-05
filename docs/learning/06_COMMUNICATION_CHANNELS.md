# 06 — Communication Channels & Webhooks Deep Dive

> How OmniSupport AI integrates **WhatsApp (Evolution API)**, **Facebook Messenger (Meta Graph API)**, **Telegram Bot API**, **Web Chat**, and **Generic Webhooks** behind one `ChannelAdapter` Protocol—so `SupportAIPipeline` remains 100% channel-agnostic.

---

## 1. Unified Adapter Pattern (`backend/app/channels/protocols.py` & `registry.py`)

Every messaging platform speaks a different JSON dialect, authentication scheme, and delivery API. Rather than scattering `if channel == "whatsapp"` branches across the core engine, every platform implements the **`ChannelAdapter` Protocol**:

```python
class ChannelAdapter(Protocol):
    channel_type: ChannelType
    @property
    def is_live_configured(self) -> bool: ...
    @property
    def signature_enforced(self) -> bool: ...
    def missing_config(self) -> list[str]: ...
    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool: ...
    def parse_inbound(self, payload: dict[str, Any], tenant_slug: str) -> list[NormalizedInboundMessage]: ...
    async def send_reply(self, recipient_id: str, text: str) -> OutboundDeliveryResult: ...
```

```mermaid
flowchart LR
    WA["WhatsApp (Evolution API)"] --> WAA["WhatsAppEvolutionAdapter"]
    FB["Messenger (Meta Graph)"] --> FBA["MessengerMetaAdapter"]
    TG["Telegram (Webhook / Poller)"] --> TGA["TelegramBotAdapter"]
    GEN["Generic / n8n Webhook"] --> GENA["GenericWebhookAdapter"]
    WAA & FBA & TGA & GENA -->|"verify_signature() + parse_inbound()"| Norm["NormalizedInboundMessage"]
    Norm --> Engine["UnifiedMessageEngine"]
    Engine -->|"reply_text (if not duplicate)"| Out["adapter.send_reply() -> OutboundDeliveryResult"]
```

### Built-In Safety Guarantees Across All Adapters
1. **Two-Switch Live Delivery Guard (`is_live_configured`):** Returns `True` **only** when platform credentials exist **AND** `OUTBOUND_DELIVERY_ENABLED=true`. Otherwise `send_reply()` safely returns `OutboundDeliveryResult(delivered=False, simulated=True)`—preventing accidental live messages during tests or local demos.
2. **Constant-Time Signature Verification:** Every adapter uses `hmac.compare_digest(...)` instead of `==` to prevent timing side-channel attacks.
3. **Self-Diagnostics (`missing_config()`):** Surfaces exact missing environment variable names in `GET /api/v1/channels` and the React Operations dashboard (never exposing secret values).

---

## 2. Channel-by-Channel Implementation Breakdown

### A) WhatsApp via Evolution API (`backend/app/channels/whatsapp_adapter.py`)
- **Why Evolution API (Baileys) over Official Meta Cloud API locally?** Meta Cloud API requires Business Verification and a public HTTPS domain, whereas **Evolution API** runs locally in Docker (`:8080`) and links via WhatsApp QR Code—ideal for local live demos while preserving clean webhook architecture.
- **Inbound Webhook (`POST /api/v1/webhooks/whatsapp`):**
  - Evolution dispatches `messages.upsert` events with an `apikey` (or `x-evolution-apikey`) header.
  - `verify_signature`: Constant-time comparison against `EVOLUTION_API_KEY`.
  - **Echo-Loop & Group-Spam Prevention:** `parse_inbound` immediately ignores events where `key.fromMe == True` (prevents the bot replying infinitely to itself!) and group chats where `remoteJid.endswith("@g.us")`.
  - **Text Extraction:** Reads `message.conversation` or `message.extendedTextMessage.text`.
  - **Identity & Idempotency Mapping:** `external_user_id = remoteJid.split("@")[0]` (phone number), `external_message_id = key.id`.
- **Outbound Delivery (`send_reply`):** `POST {EVOLUTION_API_URL}/message/sendText/{EVOLUTION_INSTANCE}` with header `apikey` and body `{"number": recipient_id, "text": text}`.
- **Verified Status:** **Implemented & Verified Live** on instance `omnisupport` (registered via `python -m app.channels.setup_cli --register-evolution`).
- **Known Edge Case:** Modern WhatsApp clients occasionally send `@lid` identifiers in `remoteJid` with the phone JID in `key.remoteJidAlt` (tracked in [13_TECHNICAL_REVIEW.md](./13_TECHNICAL_REVIEW.md)).

### B) Facebook Messenger via Meta Graph API (`backend/app/channels/messenger_adapter.py`)
- **Webhook Challenge Handshake (`GET /api/v1/webhooks/messenger`):** Meta verifies webhook ownership by sending `hub.mode=subscribe`, `hub.verify_token`, and `hub.challenge`. FastAPI compares `hub.verify_token` to `META_VERIFY_TOKEN` via `hmac.compare_digest` and returns `PlainTextResponse(hub.challenge)` (`200`) or `403`.
- **Cryptographic Signature (`X-Hub-Signature-256`):**
  - Meta computes `sha256=<hex>` using `HMAC-SHA256(META_APP_SECRET, raw_body_bytes)`.
  - `webhooks.py` verifies the signature against the **exact raw request bytes** before calling `json.loads`—rejecting tampered or unsigned payloads immediately with `401 Unauthorized`.
- **Message Extraction (`parse_inbound`):** Iterates `entry[].messaging[]`, skips echoes (`message.is_echo == True`), and maps `sender.id` (Page-Scoped ID / PSID) → `external_user_id`, `message.mid` → `external_message_id`, and `message.text` → `text`.
- **Outbound Delivery (`send_reply`):** `POST https://graph.facebook.com/v21.0/me/messages` with `messaging_type: "RESPONSE"` and `access_token`.
- **Verified Status:** **Implemented & Unit/Integration Tested** (`401` signature rejection + challenge verified in `pytest`). Live delivery from localhost requires an HTTPS tunnel (`ngrok http 8000`) and a valid **Page Access Token** with `pages_messaging` permission.

### C) Telegram Bot API (`telegram_adapter.py` + `telegram_poller.py`)
Telegram supports **dual ingress modes** so the same bot runs cleanly both locally and in cloud production:
1. **Webhook Mode (`POST /api/v1/webhooks/telegram`):** For HTTPS deployments. Validates `X-Telegram-Bot-Api-Secret-Token` against `TELEGRAM_WEBHOOK_SECRET` and supports one-command registration via `setup_cli.py --register-telegram`.
2. **Zero-Tunnel Long-Polling Mode (`TelegramPollingWorker`):** When `TELEGRAM_POLLING_ENABLED=true`, FastAPI starts a background `asyncio.Task` inside `lifespan`:
   - Calls `deleteWebhook` once so Telegram releases updates for polling.
   - Loops on `GET /getUpdates?offset=<last+1>&timeout=20`, feeding each update through `TelegramBotAdapter.parse_inbound` → `UnifiedMessageEngine.process_inbound` → `TelegramBotAdapter.send_reply`.
   - Survives transient network drops by logging a redacted warning, sleeping 3s, and resuming without affecting FastAPI HTTP traffic.
- **Identity & Filtering:** Ignores bot messages (`from.is_bot == True`); maps `chat.id` → `external_user_id` and `message_id` → `external_message_id`.
- **Token Security:** `LogRedactor` scrubs `/bot<token>` URLs from any log output so `TELEGRAM_BOT_TOKEN` never leaks.
- **Verified Status:** **Implemented & Verified Live** on `@OmniSupport77_bot`.

### D) Web Chat & React UI Channel Simulator (`backend/app/api/v1/chat.py`)
- Accepts `NormalizedInboundMessage` directly at `POST /api/v1/chat/messages` and returns `ChatTurnResponse` (including the full `AITraceDTO` for the AI X-Ray panel).
- **Intentional Security Isolation:** The React UI channel dropdown (`Web Chat`, `WhatsApp`, `Messenger`, `Telegram`) always posts to `/api/v1/chat/messages` with `channel=<selected>` rather than hitting `/api/v1/webhooks/{channel}`. This keeps real webhook endpoints strictly locked behind cryptographic signatures and guarantees simulator clicks never transmit messages to real phone numbers.

---

## 3. Idempotency & Outbound Fault Isolation (`webhooks.py`)

Messaging platforms deliver webhooks with **at-least-once semantics**—if a response takes >3s, WhatsApp or Meta will retry the exact same event:
1. **Database-Enforced Deduplication:** PostgreSQL enforces `UNIQUE (tenant_id, channel, external_message_id)` (`uq_message_tenant_channel_external_id`).
2. **Duplicate Handling in `webhooks.py`:** When `engine.process_inbound()` returns `turn.duplicate == True`, the webhook handler **still returns `200 OK`** (so the platform stops retrying) **but skips `adapter.send_reply()`** so the customer never receives duplicate replies.
3. **Outbound Fault Isolation:** Every `adapter.send_reply()` catches network/HTTP exceptions and returns `OutboundDeliveryResult(delivered=False, detail=...)`—never failing the webhook handler or discarding the persisted database reply.

---

## 4. Interview Defense Notes

- **"Why verify `X-Hub-Signature-256` on `raw_body` bytes instead of re-serializing the parsed JSON?"**
  Re-serializing JSON alters whitespace, key ordering, and Unicode escaping (`\uXXXX`), which produces a completely different HMAC digest and breaks verification.
- **"Why return `200 OK` on a duplicate webhook instead of `409 Conflict`?"**
  Webhook senders treat non-2xx responses as delivery failures and keep retrying with exponential backoff. Returning `200 OK` while skipping outbound delivery cleanly terminates the retry storm.
- **"How do you run Telegram live on localhost without ngrok?"**
  `TelegramPollingWorker` uses outbound HTTPS long-polling (`getUpdates?timeout=20`), so the backend initiates connections to Telegram rather than requiring Telegram to reach an inbound public URL.
