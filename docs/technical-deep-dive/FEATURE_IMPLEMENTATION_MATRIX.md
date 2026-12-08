# Feature Implementation Matrix — `FEATURE_IMPLEMENTATION_MATRIX.md`

Strict audit classifying every feature in **ClinicFlow / OmniClinic AI** based on direct source-code inspection, live n8n MCP inspection, and live test execution (`pytest`: 29 passed in 18.31s; `ruff`: clean; `mypy`: 0 issues across 113 files).

---

## Status Legend
- **Fully Implemented & Verified:** Real code exists AND verified via live `pytest` / live Docker / live n8n execution.
- **Implemented (Not Live-Verified Externally):** Real code exists and is unit/mock tested, but live third-party external credentials/delivery were not triggered end-to-end.
- **Partially Implemented:** Core foundation works, but specific production pieces or edge cases are explicitly missing or simplified.
- **Not Implemented:** Not built in the current codebase (documented honestly as future work).

---

## 1. Core Backend, Database & Multi-Tenancy

| Feature | Classification | Exact Verification Evidence / Technical Notes |
|---|---|---|
| FastAPI App Factory, Lifespan, 11 v1 Routers & Global Error Handlers | **Fully Implemented & Verified** | `main.py`, `api/v1/router.py`; verified by 29 passing `pytest` tests + live `:8000`. |
| PostgreSQL 16 + `pgvector` + 23 ORM Models + 3 Alembic Migrations | **Fully Implemented & Verified** | `models/__init__.py`, `migrations/versions/0001–0003`; running live on `omnisupport_postgres:5433`. |
| Logical Multi-Tenancy (`TenantScopedMixin`, `tenant_id` in all 10 Repos) | **Fully Implemented & Verified** | Verified in `test_clinic_manager_e2e.py` (cross-tenant isolation) & live `nile-dental` vs `nile-mart`. |
| Double-Booking Prevention (App Overlap Check + Partial Unique Index) | **Fully Implemented & Verified** | `AppointmentService` + `uq_appointments_active_staff_slot`; verified `409 Conflict` in E2E tests. |
| Booking/Message Idempotency (`idempotency_key` & `external_message_id`) | **Fully Implemented & Verified** | DB unique constraints + `UnifiedMessageEngine._check_idempotency` verified in `test_api_vertical_slice.py`. |
| PostgreSQL `EXCLUDE USING gist` Partial-Overlap Concurrency Lock | **Not Implemented** | Current partial unique index guards exact `start_time` races; partial-overlap races rely on app check. |
| PostgreSQL Row-Level Security (RLS) | **Not Implemented** | Isolation currently lives in application repositories only. |

---

## 2. AI Agent Pipeline, Tools, RAG & Memory

| Feature | Classification | Exact Verification Evidence / Technical Notes |
|---|---|---|
| 7-Stage Observable AI Pipeline + X-Ray `ai_traces` Persistence | **Fully Implemented & Verified** | `SupportAIPipeline.process()` (`ai/pipeline.py`); verified in `test_ai_pipeline.py` & E2E tests. |
| Prompt-Injection Guardrail & Pre-LLM PII Redaction | **Fully Implemented & Verified** | `InputGuardrail` (`ai/guardrails.py`); verified in `test_nlp_and_guardrails.py`. |
| Dialect (`ar-EG`/`ar-MSA`/`en`), 19 Intents & Pre-LLM Clinical Safety Gate | **Fully Implemented & Verified** | `DialectAndIntentClassifier` + `pipeline.py:128` short-circuit; verified in unit & E2E tests. |
| `google-genai` Gemini Provider + Model Fallback Chain + `MockLLMProvider` | **Implemented (Fallback Verified; Live Gemini Requires Key)** | `GeminiLLMProvider` (`gemini_provider.py`) verified structurally & via fallback tests; live Gemini API responses require active `GEMINI_API_KEY` quota. |
| 16 Clinic AI Tools + 2 Legacy Tools with Pydantic Validation | **Fully Implemented & Verified** | `ai/clinic_tools/*` + `POST /api/v1/clinic/tools/{name}/execute` tested in `test_clinic_manager_e2e.py`. |
| **Autonomous Native LLM Function-Calling (ReAct Write Loop in Chat)** | **Partially Implemented** | 6 read-only tools auto-run deterministically by intent in `SupportAIPipeline._execute_tools()`; 10 write tools run via `/clinic/tools/{name}/execute` and n8n, NOT autonomously triggered by Gemini function calls inside `/chat/messages`. |
| Hybrid RAG (Chunking, Arabic Norm, 256d Embeddings, Cosine, BM25, RRF, Rerank) | **Partially Implemented (Works; Python-Side Scoring)** | Verified in `test_rag_components.py` & `test_rag_and_eval_gates.py`. Scoring runs in Python over loaded tenant chunks rather than SQL `pgvector` HNSW `<=>` / GIN `ts_rank_cd`. |
| Binary PDF / DOCX File Parsing in `/knowledge/upload-text` | **Not Implemented** | `knowledge.py:95-96` decodes UTF-8 text bytes only (`.txt`/`.md`). |
| Bounded Sliding-Window Memory (`12` msgs / `6000` chars) + Query Rewriting | **Fully Implemented & Verified** | `ConversationMemoryManager` + `ContextualQueryRewriter`; verified in unit tests. |
| Persistent Long-Term CRM Patient Notes (`customer_notes`) | **Fully Implemented & Verified** | `SaveCustomerNoteTool` + `GetCustomerProfileTool` + `/customers/{id}/notes`. |
| Auto LLM Conversation Summarization (`conversations.summary`) | **Not Implemented** | Column exists in `conversations` table, never auto-populated yet. |

---

## 3. n8n Automation & Omnichannel Integrations

| Feature | Classification | Exact Verification Evidence / Technical Notes |
|---|---|---|
| 6 Live n8n Clinic Workflows (`sGgyFQd8Pnyi7MAT`, `nxV2kF09vZcbMsRq`, `qrZ3hzdIb14ulHNz`, `dgUGjHaO4kNgNq0Y`, `S8Llv3tT9cLzFp9J`, `3da3ePNJJvdH4xqE`) | **Fully Implemented & Verified** | Published (`active: true`), verified via `Exec #619–#624` + hourly live cron `Exec #625–#630` (`status: success`). |
| 2 Live n8n Alert/Error Workflows (`XcrfvANdaN5NlVP9` Escalation, `7PHtSj5cqLretPnm` Global Error Handler) | **Implemented (Published; Not Manually Fired Yet)** | Both `active: true` & wired (`settings.errorWorkflow="7PHtSj5cqLretPnm"` on all 7); `errorTrigger` fires automatically on failures. |
| Automatic Logging from Live n8n into `workflow_executions` Table | **Not Implemented** | Endpoint `POST /api/v1/workflows/{id}/execute` exists in FastAPI, but live n8n workflows currently log alerts to `notifications` via `notify_business_owner` instead. |
| Channel Adapters (WhatsApp, Telegram, Messenger, Generic, Web Chat) | **Implemented (Simulation Verified; Live Outbound Needs Credentials)** | Signature verification & parsing verified in `test_channel_adapters.py` & `test_webhooks_and_analytics.py`; live outbound gated by `OUTBOUND_DELIVERY_ENABLED=true` + vendor tokens. |
| Telegram Zero-Tunnel Long-Polling Worker (`TelegramPollingWorker`) | **Implemented (Not Live-Verified Without Bot Token)** | Wired in `main.py` lifespan; activates when `TELEGRAM_BOT_TOKEN` is supplied. |
| Outbound Delivery Retry Queue / Dead Letter Queue (DLQ) | **Not Implemented** | Failed `send_reply()` calls log warnings and return `delivered=False` without background retries. |

---

## 4. Security, Infrastructure & Operations

| Feature | Classification | Exact Verification Evidence / Technical Notes |
|---|---|---|
| `scrypt` Password Hashing, HS256 JWT, 5 RBAC Roles & `audit_logs` | **Fully Implemented & Verified** | Verified in `test_clinic_manager_e2e.py` (`/auth/login`, `/auth/me`, RBAC `403`). |
| **Route-Level JWT/RBAC Protection Across All Operational Endpoints** | **Partially Implemented** | Enforced on `/auth/me` and `PATCH /auth/users/{id}`; `/clinic/*`, `/appointments/*`, `/customers/*`, `/workflows/*`, `/analytics/*` remain open via `tenant_slug` for n8n/demo ergonomics. |
| **Rate Limiting (`SlidingWindowRateLimiter` — 180 req/min/IP)** | **Partially Implemented** | Active on all non-test HTTP routes in `main.py:157`, but process-local in-memory (`deque`), not Redis-backed. |
| **Redis Infrastructure (`omnisupport_redis:6380`)** | **Partially Implemented** | Container running and checked in `GET /api/v1/ready`, but **not** yet used for caching, sessions, or rate limiting. |
| Token Revocation / `/auth/logout` / Refresh Tokens | **Not Implemented** | Stateless 12-hour JWTs only. |
| Isolated Docker Compose Stack + Nginx `/api/` Proxy + Health Checks | **Fully Implemented & Verified** | `docker-compose.yml`, `backend/Dockerfile`, `frontend/nginx.conf`; running live without disturbing host `n8n` or `evolution_api`. |
| Automated CI/Quality Gates (`pytest`, `ruff`, `mypy`) | **Fully Implemented & Verified** | Live run confirmed: `29 passed`, `ruff` clean, `mypy` 0 errors across 113 files. |
