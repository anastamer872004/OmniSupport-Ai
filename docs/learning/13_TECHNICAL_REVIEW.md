# 13 — Technical Review & Prioritized Engineering Debt Report

> An objective, source-verified engineering audit of OmniSupport AI's real gaps and scaling limits. Being able to state these limitations transparently—and present concrete remediation designs—is one of the strongest signals of seniority in a technical interview.

---

## 1. Critical Priority (Blockers Before Public Internet Production)

### 1.1 Missing Admin Authentication & RBAC (`Security`)
- **Current Reality:** All administrative routes (`GET /conversations`, `POST/DELETE /knowledge/documents`, `GET /analytics/overview`, `PATCH /escalations/{id}`) have **no JWT or API-key authentication**. `JWT_SECRET` exists only as a placeholder in `.env.example` and is unused in `config.py` or `api/`.
- **Risk:** Anyone able to reach port `8000` can read conversations, resolve tickets, or wipe a tenant's knowledge base simply by passing `?tenant_slug=nile-mart`.
- **Remediation Plan:** Add a `get_current_admin` FastAPI dependency verifying signed JWT tokens (with `tenant_id` and `role ∈ {admin, agent}` inside claims) and derive `tenant_id` from the token rather than a user-supplied query parameter.

### 1.2 No Rate Limiting (`Security / FinOps`)
- **Current Reality:** Neither `/api/v1/chat/messages` nor `/api/v1/webhooks/{channel}` enforces per-IP or per-tenant request quotas, even though `omnisupport_redis` is already running.
- **Risk:** Vulnerable to automated request floods that exhaust Gemini API quotas and inflate LLM spend (**LLM DoS**).
- **Remediation Plan:** Implement a Redis sliding-window rate limiter middleware (e.g., 30 requests/min per `external_user_id`, 300/min per tenant) returning `429 Too Many Requests` with `Retry-After`.

---

## 2. High Priority (Scaling, Data Privacy & Live Channel Gaps)

### 2.1 In-Python Vector & BM25 Scoring (`Performance Bottleneck`)
- **Current Reality (`backend/app/rag/retriever.py`):** `HybridRAGRetriever.retrieve` fetches **all** active chunks for the tenant into Python memory (`list_active_chunks_with_docs`) and computes Cosine Similarity + Okapi BM25 in Python—even though migration `0002` already created `ix_doc_chunks_embedding_hnsw` and `ix_doc_chunks_fts` in PostgreSQL.
- **Impact:** Fast (`< 25ms`) and 100% SQLite-compatible up to ~5,000 chunks per tenant, but memory usage and latency degrade linearly past 50,000+ chunks.
- **Remediation Plan:** Add a dialect-aware PostgreSQL retrieval branch executing SQL top-30 dense (`ORDER BY embedding <=> :q LIMIT 30`) and top-30 FTS (`ts_rank_cd(...) LIMIT 30`) before running Python RRF + `CrossSignalReranker`, keeping the current path strictly for SQLite tests.

### 2.2 Redis Underutilized (`Architecture Debt`)
- **Current Reality:** `omnisupport_redis` is provisioned and probed by `HealthService._check_redis()`, but not yet used for semantic FAQ caching, distributed idempotency locks, or background job queues.
- **Remediation Plan:** Use Redis for (a) rate limiting, (b) short-TTL semantic/exact caching of high-frequency policy FAQs (`"سياسة الاسترجاع"`), and (c) decoupling slow outbound retries into a worker queue.

### 2.3 Order Tool Ownership Verification (`Privacy / Authorization`)
- **Current Reality (`backend/app/ai/tools.py`):** `OrderLookupTool.execute` receives `customer_external_id`, but filters `OrderRepository` only by `(tenant_id, order_number)` so any user in the UI Simulator can inspect demo orders `NM-1001..NM-1004`.
- **Production Risk:** A customer guessing another customer's order ID could inspect their delivery status and shipping city.
- **Remediation Plan:** Enforce `order.customer_external_id == customer_external_id` (or require a phone/OTP match) in production mode.

### 2.4 Facebook Messenger Live Delivery Unverified (`External Integration`)
- **Current Reality:** `MessengerMetaAdapter` (HMAC-SHA256 verification, challenge handshake, echo filtering) is **100% covered by unit & integration tests**, but live Meta `/me` verification previously returned `400` due to token type/permissions, and public HTTPS webhook tunneling (`ngrok http 8000`) has not been exercised end-to-end yet.

---

## 3. Medium Priority (Feature & Test Coverage Gaps)

| # | Area | Current Code Reality | Recommended Upgrade |
| :-: | :--- | :--- | :--- |
| 7 | **Intent Classifier (`classifier.py`)** | Rule-based keywords (`0.09ms`, `$0`, `Intent Macro-F1 = 0.8663`); nuanced phrasing outside `INTENT_KEYWORDS` defaults to `GENERAL_FAQ`. | Add optional structured-output LLM fallback classifier only when rule confidence is ambiguous. |
| 8 | **Multimodal & Document Parsing** | Ingestion accepts UTF-8 text/Markdown JSON only; no PDF/DOCX extractor, image inspection, or WhatsApp voice-note transcription. | Add an async ingestion worker (`pypdf`/Docling + Whisper/Gemini Audio for Egyptian Arabic voice notes). |
| 9 | **Long-Conversation Summarization** | `Conversation.summary` column exists in DB but is never populated; memory drops turns beyond 12 messages / 6,000 chars. | Trigger background rolling summarization once a conversation exceeds 12 turns. |
| 10 | **WhatsApp `@lid` JID Edge Case** | `whatsapp_adapter.py` reads `key.remoteJid` only; newer WhatsApp clients sometimes send `@lid` with the real phone JID in `key.remoteJidAlt`. | Fall back to `key.remoteJidAlt` when `remoteJid.endswith("@lid")`. |
| 11 | **Test Coverage Boundaries** | All 25 tests run on SQLite (no live PostgreSQL `pgvector`/GIN CI service container); frontend has `tsc + vite build` only (no Vitest/Playwright). | Add a Postgres `pgvector` service job in CI plus Vitest component tests for `ChatWorkbench` and `TraceXRayPanel`. |

---

## 4. Low Priority (Production Operations & Eval Polish)

- **Observability Stack:** JSON logs + `X-Correlation-ID` + `ai_traces` are strong, but production teams typically add a Prometheus `/metrics` endpoint, OpenTelemetry spans, and Sentry alerting.
- **Cloud Deployment Hardening:** Add HTTPS/TLS reverse proxy (Caddy/Traefik/ALB), cloud secrets manager, automated `pg_dump`/PITR backups, and multi-worker `uvicorn --workers 4`.
- **Live-Model Eval Mode:** Add an optional `--live-gemini` CLI flag to `app.evaluation.runner` to periodically benchmark live `gemini-embedding-001` + `gemini-3.5-flash-lite` metrics alongside the free deterministic CI run.

---

## 5. How to Frame This in an Interview

When asked *"What would you improve next if this went to 100k daily users?"*, answer in strict priority order:
1. **Lock down security & cost first:** JWT/RBAC admin auth, customer-scoped order lookup verification, and Redis sliding-window rate limiting.
2. **Push vector/FTS search down into PostgreSQL:** Activate the existing `HNSW` and `GIN` indexes via SQL candidate generation so memory stays O(1) regardless of corpus size.
3. **Add operational depth:** Redis FAQ caching, async PDF/voice-note ingestion, and a live Postgres `pgvector` CI job.
