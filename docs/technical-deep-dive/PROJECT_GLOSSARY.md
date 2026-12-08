# Project Technical Glossary — `PROJECT_GLOSSARY.md`

Concise definitions of every core backend, database, AI, RAG, security, and n8n term used in **ClinicFlow / OmniClinic AI**, mapped directly to its implementation.

| Term | Practical Technical Definition | Location in Codebase |
|---|---|---|
| **Multi-Tenancy (Shared Schema)** | Serving multiple isolated clinics on one FastAPI/PostgreSQL instance using a mandatory `tenant_id` discriminator column. | `TenantScopedMixin` (`database/base.py`), `tenants` |
| **IDOR (Insecure Direct Object Reference)** | Vulnerability where supplying another tenant's UUID leaks or mutates their data; prevented by filtering `tenant_id` on every `get_by_id`. | All 10 repositories (`backend/app/repositories/*`) |
| **Layered Monolith** | Single deployable application divided internally into strict clean layers (`Routers → Services → Repositories → DB`). | `backend/app/` |
| **Application Factory** | Function (`create_app`) constructing a configured FastAPI instance with injectable settings/DB for isolated testing. | `backend/app/main.py:45` |
| **Lifespan Context Manager** | `@asynccontextmanager` managing startup initialization (seeding, Telegram poller) and graceful shutdown (pool disposal). | `lifespan()` (`backend/app/main.py:93`) |
| **Dependency Injection (DI)** | Resolving DB sessions, singletons, and auth principals via FastAPI `Depends()` instead of hardcoding globals. | `backend/app/api/dependencies.py` |
| **Unit of Work (`flush` vs `commit`)** | Repositories call `flush()` only so services/routes commit multi-table writes atomically in a single transaction. | `repositories/*` + `services/*` |
| **Correlation ID (`ContextVar`)** | Per-request UUID stored in Python `ContextVar` so interleaved `asyncio` tasks emit traceable JSON logs without leaking IDs. | `correlation_id_middleware` (`main.py:151`), `core/logging.py` |
| **Partial Unique Index** | PostgreSQL unique index with a `WHERE` filter (`status IN ('pending','confirmed')`) blocking double-bookings while freeing cancelled slots. | `uq_appointments_active_staff_slot` (Migration `0003`) |
| **Idempotency** | Guaranteeing retried webhooks/booking requests with the same key (`external_message_id` / `idempotency_key`) never duplicate writes or LLM billing. | `messages` & `appointments` unique constraints |
| **Protocol (Structural Typing)** | `typing.Protocol` interface enabling drop-in provider swaps (Gemini ↔ Mock) without rigid inheritance. | `LLMProvider`, `EmbeddingProvider`, `ChannelAdapter`, `SupportTool` |
| **Prompt Injection** | Adversarial input attempting to override system instructions or leak internal prompts. | `InputGuardrail` (`ai/guardrails.py`) |
| **PII Redaction** | Masking sensitive user data (emails, cards, national IDs, phones, bot tokens) before LLM calls or log emission. | `InputGuardrail` & `LogRedactor` (`core/logging.py`) |
| **Pre-LLM Clinical Safety Gate** | Deterministic short-circuit escalating medical/prescription inquiries before Gemini is called (0 tokens, zero hallucination risk). | `SupportAIPipeline.process()` (`pipeline.py:128`) |
| **Deterministic Tool Routing** | Selecting and running read-only tools in Python by classified intent before LLM generation (vs. autonomous ReAct write loops). | `_execute_tools()` (`pipeline.py:205`) |
| **FinOps Model Tiering** | Routing `HIGH`/`CRITICAL` urgency to reasoning models and routine traffic to cheaper/faster models while tracking USD cost in `ai_traces`. | `_call_llm_with_fallback()` (`pipeline.py:299`) |
| **Graceful Degradation** | Automatic fallback across Gemini model tiers and finally to local `MockLLMProvider` so patients never receive `500` errors. | `GeminiLLMProvider` + `SupportAIPipeline` |
| **Hybrid RAG** | Combining Dense semantic cosine similarity with Okapi BM25 lexical scoring for strong Arabic/English + exact-code recall. | `HybridRAGRetriever` (`rag/retriever.py`) |
| **Matryoshka Embeddings** | Dimensionality truncation (`256` dims on `gemini-embedding-001`) reducing vector storage and latency while preserving semantic quality. | `GeminiEmbeddingProvider` (`rag/embeddings.py`) |
| **Reciprocal Rank Fusion (RRF)** | Scale-free rank combiner $\sum \frac{1}{60 + \text{rank}}$ fusing Dense and BM25 rankings cleanly. | `HybridRAGRetriever._fuse_ranks()` |
| **Cross-Signal Reranker** | Second-stage scorer blending RRF, lexical overlap, dense cosine, exact phrase bonus, and category match. | `CrossSignalReranker` (`rag/reranker.py`) |
| **Contextual Query Rewriting** | Expanding elliptical follow-ups (`"How long?"`, `"طب وبكام؟"`) with salient tokens from the previous user turn before RAG search. | `ContextualQueryRewriter` (`rag/query_rewriter.py`) |
| **Bounded Sliding Window Memory** | Capping short-term chat history at `12` messages / `6000` characters to bound token cost and latency. | `ConversationMemoryManager` (`ai/memory.py`) |
| **Channel Adapter Pattern** | Isolating vendor webhook schemas behind a uniform `ChannelAdapter` outputting `NormalizedInboundMessage`. | `backend/app/channels/*` |
| **HMAC-SHA256 Verification** | Constant-time (`hmac.compare_digest`) cryptographic verification of raw webhook bytes against a shared secret. | `MessengerMetaAdapter`, `GenericWebhookAdapter` |
| **Long-Polling (`getUpdates`)** | Background Telegram update loop enabling local live bots without ngrok or a public HTTPS endpoint. | `TelegramPollingWorker` (`channels/telegram_poller.py`) |
| **RBAC (Role-Based Access Control)** | Mapping permissions to 5 tenant roles (`owner`, `admin`, `doctor`, `receptionist`, `viewer`) enforced via `require_permission()`. | `ROLE_PERMISSIONS`, `RBACEnforcer` (`core/security.py`) |
| **Sliding-Window Rate Limiter** | Per-IP rolling 60-second request cap (`180/min`) returning `HTTP 429` (currently in-memory; move to Redis for multi-worker scale). | `SlidingWindowRateLimiter` (`core/security.py:196`) |
| **Row-Level Security (RLS)** | PostgreSQL engine-level tenant isolation policy (documented as a recommended production hardening upgrade). | Part 8 (`09_SECURITY_AND_MULTITENANCY.md`) |
| **n8n `errorWorkflow` & `executeOnce`** | Global failure-catcher workflow (`7PHtSj5cqLretPnm`) and node flag preventing duplicate alerts per batch item. | Part 6 (`07_N8N_AUTOMATION.md`) |
