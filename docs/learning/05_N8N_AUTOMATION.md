# 05 — n8n Automation Deep Dive

> **Transparency Note:** The `n8n-mcp-docker` MCP server is not mounted in the current session toolset. Every detail below is verified directly from the exported workflow JSON files in `n8n/workflows/`, the backend integration in `backend/app/services/escalation_notifier.py`, and the automated CI validator in `backend/tests/unit/test_n8n_workflows.py` (without modifying any live host n8n workflow).

---

## 1. Architectural Boundary: Why n8n Complements FastAPI (Rather Than Replacing It)

A clean separation of responsibilities prevents fragile "no-code spaghetti":
- **FastAPI Backend (`backend/app/`) owns Core AI & Data Integrity:** Hybrid RAG (`pgvector` + BM25 + RRF + Reranker), Arabic normalization, prompt-injection guardrails, multi-tenant SQLAlchemy transactions, DB idempotency, cryptographic webhook verification, and `pytest`/`mypy` quality gates.
- **n8n (`n8n/workflows/`) owns External Glue & Operational Automation:** Routing human-escalation alerts to Slack/Teams/Email/CRM, syncing updated store policies from external docs into the Knowledge Base, and handling third-party retry/backoff policies without redeploying Python code.

---

## 2. Node Archetypes & Design Choices in This Project

| n8n Node Type | Role | Usage in OmniSupport AI |
| :--- | :--- | :--- |
| **Webhook Trigger** (`n8n-nodes-base.webhook`) | Event-driven HTTP listener | Trigger for all 3 workflows (`rawBody: true` when forwarding signatures) |
| **HTTP Request** (`n8n-nodes-base.httpRequest`) | Outbound REST integration with retry/timeout | Calls FastAPI (`host.docker.internal:8000`) and external alert targets (`retryOnFail: true`, `maxTries: 3`) |
| **IF Condition** (`n8n-nodes-base.if`) | Deterministic branching | Checks `Boolean($json.turns?.[0]?.trace?.escalated)` |
| **Set / Edit Fields** (`n8n-nodes-base.set`) | Schema normalization & message formatting | Builds clean `alert_text` from either `$json.body` or top-level `$json` |
| **Respond to Webhook** (`respondToWebhook`) | Synchronous HTTP reply to caller | Returns structured `200`/`201` summaries |
| **n8n AI Agent / LangChain Nodes** | Visual LLM orchestration | **Intentionally NOT used**—all AI logic stays in typed, testable Python |
| **Error Logging Setting** | `saveDataErrorExecution: "all"` | Enabled on every exported workflow for post-mortem debugging |

---

## 3. Node-by-Node Walkthrough of All 3 Exported Workflows

```mermaid
flowchart LR
    subgraph WF1["01_omnichannel_webhook_router.json"]
        W1A["Webhook POST /omnisupport-inbound/:channel"] --> W1B["HTTP Forward to FastAPI /api/v1/webhooks/:channel"]
        W1B --> W1C{"trace.escalated == true?"}
        W1C -->|"Yes"| W1D["POST /webhook/omnisupport-escalation"]
        W1C -->|"No"| W1E["Respond 200 OK"]
    end

    subgraph WF2["02_human_escalation_notifier.json"]
        W2A["Webhook POST /webhook/omnisupport-escalation"] --> W2B["Set: Format Human Handoff Alert"]
        W2B --> W2C["HTTP POST -> SUPPORT_ALERT_WEBHOOK_URL (Slack/Teams)"]
    end

    subgraph WF3["03_kb_ingestion_sync.json"]
        W3A["Webhook POST /webhook/omnisupport-kb-upsert"] --> W3B["HTTP POST -> FastAPI /api/v1/knowledge/documents"]
        W3B --> W3C["Respond 201 Indexed Summary"]
    end

    W1D --> W2A
    BE["FastAPI EscalationWebhookNotifier"] -.->|"Direct Non-Blocking Push"| W2A
```

### Workflow 01 — `n8n/workflows/01_omnichannel_webhook_router.json`
- **Purpose:** Optional n8n ingress router that accepts channel webhooks, preserves security headers, forwards them to FastAPI, and chains escalated turns to Workflow 02.
- **Safety Defaults:** `active: false` (never auto-activates unreviewed imports), `timezone: "Africa/Cairo"`.
- **Nodes:**
  1. **`Inbound Channel Webhook` (`webhook` v2):** Listens on `POST /omnisupport-inbound/:channel` with `rawBody: true` and `responseMode: "responseNode"`.
  2. **`Forward to OmniSupport FastAPI` (`httpRequest` v4.2):**
     - URL Expression: `={{ ($env.OMNISUPPORT_API_URL || 'http://host.docker.internal:8000') + '/api/v1/webhooks/' + $json.params.channel }}`
     - Query param: `tenant_slug=nile-mart`.
     - **Security Header Forwarding:** Passes `apikey`, `x-hub-signature-256`, and `x-telegram-bot-api-secret-token` untouched so FastAPI still enforces cryptographic authentication.
     - **Reliability:** `retryOnFail: true`, `maxTries: 3`, `waitBetweenTries: 1000ms`, `timeout: 20000ms`.
  3. **`Requires Human Escalation?` (`if` v2.2):** Evaluates `={{ Boolean($json.turns?.[0]?.trace?.escalated) }} === true`.
     - **True Branch → `Push Escalation to Notifier Webhook`:** Posts `conversation_id`, `escalation_id`, `dialect`, `intent`, and `confidence` to `http://localhost:5678/webhook/omnisupport-escalation` (3 retries).
     - **False Branch → `Respond Webhook OK`:** Returns `200 OK` with `{"status": "processed", "channel": "...", "processed_count": 1}`.

### Workflow 02 — `n8n/workflows/02_human_escalation_notifier.json`
- **Purpose:** Delivers real-time human handoff alerts whether triggered by Workflow 01 or pushed directly from FastAPI's `EscalationWebhookNotifier` (e.g., from Web Chat, Telegram polling, or direct WhatsApp webhooks).
- **Exact Input Payload (sent by `backend/app/services/escalation_notifier.py`):**
  ```json
  {
    "event": "omnisupport.escalation.created",
    "tenant_slug": "nile-mart",
    "channel": "telegram",
    "conversation_id": "3c6f020d-...",
    "escalation_id": "a91b2201-...",
    "dialect": "ar-EG",
    "intent": "human_escalation",
    "confidence": 0.86,
    "reason": "customer_requested_human",
    "summary": "Intent=human_escalation | Latest message: عايز اكلم موظف"
  }
  ```
- **Nodes:**
  1. **`OmniSupport Escalation Webhook` (`webhook`):** Receives `POST /webhook/omnisupport-escalation`.
  2. **`Format Human Handoff Alert` (`set` v3.4):** Safely reads fields from `$json.body` or top-level `$json` and constructs a human-readable `alert_text` banner.
  3. **`Dispatch Support Team Alert` (`httpRequest`):** Sends formatted JSON to `={{ $env.SUPPORT_ALERT_WEBHOOK_URL }}` (Slack / Teams / Discord) with `retryOnFail: true`, `maxTries: 3`, `waitBetweenTries: 1500ms`.

### Workflow 03 — `n8n/workflows/03_kb_ingestion_sync.json`
- **Purpose:** Automates Knowledge Base re-indexing (chunking + 256-dim embedding + atomic chunk replacement) whenever an external system pushes updated policy text.
- **Nodes:**
  1. **`KB Update Webhook` (`webhook`):** Receives `POST /webhook/omnisupport-kb-upsert` with `{slug, title, category, content}`.
  2. **`Upsert & Re-Embed Document` (`httpRequest`):** Calls `POST http://host.docker.internal:8000/api/v1/knowledge/documents` (`timeout: 20000ms`, 3 retries).
  3. **`Respond Ingestion Summary` (`respondToWebhook`):** Returns `201` with `{"status": "indexed", "slug": "...", "chunks_indexed": 2, "embedding_provider": "gemini"}`.

---

## 4. Backend Integration & CI Quality Verification

### Non-Blocking Push (`backend/app/services/escalation_notifier.py`)
`EscalationWebhookNotifier.notify(...)` runs inside `UnifiedMessageEngine.process_inbound` **strictly after `await session.commit()`**:
- If `N8N_ESCALATION_WEBHOOK_URL` is unset → returns `False` immediately (zero overhead).
- If configured → executes an async `httpx.AsyncClient(timeout=5.0)` `POST` wrapped in `try/except`. If n8n is stopped or returns a non-2xx status, it logs a structured warning and returns `False` **without rolling back the DB transaction or failing the customer's reply**.

### Automated Workflow Governance (`backend/tests/unit/test_n8n_workflows.py`)
Every CI run automatically validates all JSON files in `n8n/workflows/` for:
- **Zero hardcoded secrets:** Scans against patterns (`AIza...`, `sk-...`, `Bearer ...`).
- **Safe import state:** Enforces `active: false` on every exported workflow.
- **Structural integrity:** Verifies unique `node.id` values, valid `connections` targets, and `retryOnFail: true` on every `httpRequest` node.

---

## 5. Interview Defense Notes

- **"Why fire the n8n escalation webhook AFTER `session.commit()` instead of before?"**
  Two reasons: (1) If n8n is slow or unreachable, it must never hold open a PostgreSQL transaction or roll back a saved customer reply; (2) If an agent clicks the escalation link immediately upon receiving the Slack alert, the `escalation_id` is guaranteed to be committed and visible in PostgreSQL.
- **"Why forward raw webhook headers in Workflow 01 instead of stripping auth?"**
  Because HMAC-SHA256 signatures (like Meta's `X-Hub-Signature-256`) authenticate the exact raw payload bytes. Preserving headers + `rawBody: true` enforces defense-in-depth at the FastAPI boundary even when traffic traverses n8n.
