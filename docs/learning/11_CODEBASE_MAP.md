# 11 — Complete Codebase Map (File-by-File Inventory & Safe Editing Guide)

> A practical engineering index of every important file in OmniSupport AI: its responsibility, primary symbols, dependencies, blast radius if broken, and safe modification checklist.

---

## 1. Root & Infrastructure Files

| File | Responsibility & Blast Radius | Safe Editing Guidance |
| :--- | :--- | :--- |
| `docker-compose.yml` | Orchestrates the 4 isolated `omnisupport_*` containers, volumes, and `host.docker.internal` mapping. Breaking it disables one-command stack startup. | Only adjust host ports if needed; **never** alter or prune protected host containers (`n8n`, `evolution_api`). |
| `.env.example` | Secret-free template listing every supported environment variable name. | Update immediately whenever adding a field to `backend/app/core/config.py`. |
| `.github/workflows/ci.yml` | Runs `ruff`, `mypy`, `pytest` (25 tests + eval gates), `evaluation.runner`, `tsc`, and `vite build` on every push/PR. | Never disable quality or evaluation gates to force a green build. |
| `infrastructure/database/init_pgvector.sql` | Runs `CREATE EXTENSION IF NOT EXISTS vector;` on initial PostgreSQL volume creation. | Keep minimal and idempotent. |

---

## 2. Backend Core, Database & Schemas (`backend/app/{core,database,models,repositories,schemas}`)

| Path | Key Classes / Functions | Connected To | Blast Radius if Removed |
| :--- | :--- | :--- | :--- |
| `backend/app/main.py` | `create_app`, `lifespan`, `correlation_id_middleware`, `_register_exception_handlers` | Wires every service, provider, worker, and router | Entire FastAPI app cannot boot |
| `backend/app/core/config.py` | `Settings`, `get_settings()` | `main.py`, `migrations/env.py`, `setup_cli.py` | No typed config for DB, Gemini, or channels |
| `backend/app/core/constants.py` | `ChannelType`, `DialectCode`, `IntentType`, `UrgencyLevel`, `MODEL_PRICING_PER_MILLION` | All backend modules | Breaks imports, enums, and FinOps pricing |
| `backend/app/core/exceptions.py` | `OmniSupportError`, `ResourceNotFoundError`, `TenantIsolationError`, `LLMProviderError` | `main.py`, `services/`, `providers/` | Loses structured `404`/`403`/`500` JSON errors |
| `backend/app/core/logging.py` | `LogRedactor`, `JsonLogFormatter`, `LoggingConfigurator`, `correlation_id_ctx` | `main.py` | Exposes Telegram tokens/PII in logs; loses request correlation |
| `backend/app/database/base.py` | `Base`, `UUIDPrimaryKeyMixin`, `TimestampMixin`, `TenantScopedMixin` | All `models/*.py` | Breaks ORM metadata and multi-tenant FKs |
| `backend/app/database/session.py` | `DatabaseSessionManager` (`session`, `check_health`, `close`) | `main.py`, `dependencies.py`, `tests/conftest.py` | No DB connectivity or SQLite test pool |
| `backend/app/database/types.py` | `EmbeddingVector(256)` | `models/knowledge.py` | Breaks SQLite compatibility with `pgvector` |
| `backend/app/models/*.py` | `Tenant`, `Customer`, `Conversation`, `Message`, `Escalation`, `Order`, `AITrace`, `KnowledgeDocument`, `DocumentChunk` | `repositories/`, `migrations/env.py` | Breaks schema & ORM queries |
| `backend/app/repositories/*.py` | `Tenant/Customer/Conversation/Message/Order/KnowledgeRepository` | `services/`, `rag/`, `ai/tools.py`, `api/v1/` | Breaks data access & tenant isolation |
| `backend/app/schemas/*.py` | `NormalizedInboundMessage`, `ChatTurnResponse`, `AITraceDTO`, `KnowledgeSearchResponse`, `AnalyticsOverviewDTO` | All `api/v1/*.py` | Loses boundary validation & OpenAPI contracts |

---

## 3. AI Pipeline, Hybrid RAG & Evals-as-Code (`backend/app/{ai,rag,evaluation}`)

| Path | Key Classes / Functions | Safe Editing Guidance |
| :--- | :--- | :--- |
| `backend/app/ai/protocols.py` | `LLMProvider`, `SupportTool`, `LLMRequest`, `LLMResponse` | Primary extension seam for adding OpenAI/Anthropic or new tools. |
| `backend/app/ai/text_normalizer.py` | `ArabicTextNormalizer.normalize()`, `arabic_ratio()` | Impacts Classifier **and** BM25 simultaneously—always re-run `pytest` + evals. |
| `backend/app/ai/guardrails.py` | `InputGuardrail.inspect()`, `_redact_pii()` | Add new attack regexes to `INJECTION_PATTERNS` paired with a unit test. |
| `backend/app/ai/classifier.py` | `DialectAndIntentClassifier.classify()` | When editing `EGYPTIAN_MARKERS` or `INTENT_KEYWORDS`, verify `Intent Macro-F1` stays above gate. |
| `backend/app/ai/memory.py` | `ConversationMemoryManager.build_history()` | Tune `MAX_HISTORY_MESSAGES` / `MEMORY_CHAR_BUDGET` via `core/constants.py`. |
| `backend/app/ai/tools.py` | `OrderLookupTool`, `ReturnEligibilityTool`, `SupportToolRegistry` | Implement `SupportTool` protocol + Pydantic args schema and register in `message_engine.py`. |
| `backend/app/ai/providers/gemini_provider.py` | `GeminiLLMProvider` (fallback chain + FinOps) | Prefer changing model IDs via `.env` rather than editing code. |
| `backend/app/ai/providers/mock_provider.py` | `MockLLMProvider` | Required for zero-key Docker demos and CI—never delete. |
| `backend/app/ai/pipeline.py` | `SupportAIPipeline.process()` | Core AI orchestrator; emit `StageTiming` for any new stage added. |
| `backend/app/rag/chunker.py` | `RecursiveTextChunker.chunk()` | After changing chunk size/overlap, re-index docs via `upsert_document`. |
| `backend/app/rag/bm25.py` | `MultilingualTokenizer`, `OkapiBM25Scorer` | Preserve boilerplate stopwords (`policy`, `nilemart`, `سياسة`) to prevent off-topic hits. |
| `backend/app/rag/embeddings.py` | `GeminiEmbeddingProvider`, `DeterministicMultilingualEmbeddingProvider` | Keep `EMBEDDING_DIMENSIONS = 256` aligned with `document_chunks.embedding`. |
| `backend/app/rag/query_rewriter.py` | `ContextualQueryRewriter.rewrite()` | Regression-test against `ctx_followup_19`/`20` in `evaluation/dataset.py`. |
| `backend/app/rag/retriever.py` | `HybridRAGRetriever.retrieve()`, `_fuse_rrf()` | Keep all 4 `RetrievalMode` strategies intact for ablation benchmarks. |
| `backend/app/rag/reranker.py` | `CrossSignalReranker.rerank()` | Re-run `python -m app.evaluation.runner` after any weight or `0.24` threshold adjustment. |
| `backend/app/rag/ingestion.py` & `seed_knowledge.py` | `KnowledgeIngestionService`, `NILEMART_KNOWLEDGE_CORPUS` | Edit `NILEMART_KNOWLEDGE_CORPUS` to re-skin the demo for a different store domain. |
| `backend/app/evaluation/*.py` | `GOLDEN_EVAL_DATASET`, `IRMetricsCalculator`, `PipelineMetricsCalculator`, `EvaluationRunner` | Add a golden eval case whenever you fix a real-world retrieval or routing bug. |

---

## 4. Channels, Services, API, Frontend & n8n

| Path | Core Responsibility |
| :--- | :--- |
| `backend/app/channels/{whatsapp,messenger,telegram,generic}_adapter.py` | Signature verification, inbound normalization, and fault-isolated outbound delivery per platform. |
| `backend/app/channels/telegram_poller.py` | Background `getUpdates` long-polling worker enabling live Telegram without ngrok. |
| `backend/app/channels/setup_cli.py` | Operator CLI (`--check`, `--register-telegram`, `--register-evolution`). |
| `backend/app/services/{message_engine,analytics_service,escalation_notifier,health_service,seed_service}.py` | Business workflows, FinOps analytics aggregation, n8n push, readiness probes, and idempotent demo seeding. |
| `backend/app/api/v1/{health,chat,conversations,knowledge,webhooks,analytics}.py` | HTTP REST and Webhook endpoints under `/api/v1`. |
| `frontend/src/{services/apiClient.ts,types/api.ts,utils/displayLabels.ts}` | Typed HTTP client, Pydantic-mirrored TypeScript DTOs, and human-friendly UI labels. |
| `frontend/src/components/{ChatWorkbench,TraceXRayPanel,KnowledgeLab,OperationsView}.tsx` | Customer simulator, AI X-Ray inspector, Hybrid RAG playground, and Operations/FinOps dashboard. |
| `n8n/workflows/{01,02,03}_*.json` | Secret-free, CI-validated n8n automation exports (`active: false`). |
