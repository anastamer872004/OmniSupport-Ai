# Project Component Index — `PROJECT_COMPONENT_INDEX.md`

Complete map of every verified backend, AI, RAG, channel, infrastructure, and n8n component in the repository.

---

## 1. Core Application, Security & Database Infrastructure

| Component / File Path | Main Class / Function | Responsibility | Key Dependencies | Callers | Related Doc |
|---|---|---|---|---|---|
| `backend/app/main.py` | `create_app`, `lifespan`, `correlation_id_middleware`, `_register_exception_handlers` | App factory, startup seeding, Telegram poller lifecycle, rate limit + correlation ID middleware, global error mapping | `Settings`, `DatabaseSessionManager`, `SupportAIPipeline`, `ChannelAdapterRegistry` | Uvicorn, `tests/conftest.py` | Part 1, Part 2 |
| `backend/app/core/config.py` | `Settings`, `get_settings` | Typed `.env` configuration with `@lru_cache` and validators | `pydantic_settings` | `main.py`, `dependencies.py` | Part 1, Part 9 |
| `backend/app/core/constants.py` | `ChannelType`, `DialectCode`, `IntentType`, `UserRole`, `AppointmentStatus`, `CLINIC_AGENT_TOOL_NAMES` | Canonical domain enums, limits, FinOps model pricing table | `enum.StrEnum` | All backend modules | Part 2, Part 4 |
| `backend/app/core/exceptions.py` | `OmniSupportError`, `AuthenticationError`, `AuthorizationError`, `ConflictError`, `ValidationError`, `ResourceNotFoundError`, `TenantIsolationError`, `LLMProviderError` | Typed domain exception hierarchy decoupled from HTTP | — | Services, Repositories, Providers, `main.py` | Part 2 |
| `backend/app/core/security.py` | `PasswordHasher`, `JWTTokenService`, `RBACEnforcer`, `SlidingWindowRateLimiter`, `ROLE_PERMISSIONS` | Stdlib `scrypt` hashing, HS256 JWT issue/verify, RBAC checks, in-memory sliding-window rate limiter | `hashlib`, `hmac`, `secrets` | `AuthService`, `dependencies.py`, `main.py` | Part 8 |
| `backend/app/core/logging.py` | `LoggingConfigurator`, `JsonLogFormatter`, `LogRedactor`, `correlation_id_ctx` | Structured single-line JSON logs with correlation IDs and PII/secret redaction | `contextvars`, `logging`, `re` | `main.py`, all module loggers | Part 8, Part 12 |
| `backend/app/core/timezone.py` | `TimezoneResolver.resolve` | Windows-safe `Africa/Cairo` timezone resolution with fixed UTC+2 fallback | `zoneinfo` | `AppointmentService` | Part 3 |
| `backend/app/database/base.py` | `Base`, `UUIDPrimaryKeyMixin`, `TimestampMixin`, `TenantScopedMixin` | Shared declarative base, UUID PKs, UTC timestamps, mandatory `tenant_id` FK | `sqlalchemy.orm` | All 23 ORM models | Part 3, Part 8 |
| `backend/app/database/session.py` | `DatabaseSessionManager` | Async engine/pool creation (`pool_pre_ping`, `StaticPool` for SQLite), auto-rollback session generator | `sqlalchemy.ext.asyncio` | `main.py`, `dependencies.py`, `TelegramPollingWorker` | Part 2, Part 3 |
| `backend/app/database/types.py` | `EmbeddingVector`, `EMBEDDING_DIMENSIONS = 256` | Cross-dialect `pgvector.Vector(256)` on PostgreSQL / `JSON` on SQLite | `pgvector.sqlalchemy` | `models/knowledge.py` | Part 3, Part 5 |

---

## 2. API Layer (`backend/app/api/`)

| File Path | Main Routers / Functions | Responsibility | Dependencies | Callers | Related Doc |
|---|---|---|---|---|---|
| `backend/app/api/dependencies.py` | `get_db_session`, `get_ai_pipeline`, `get_rag_retriever`, `get_channel_registry`, `get_message_engine`, `get_current_principal`, `require_permission` | FastAPI `Depends()` providers reading singletons from `app.state` & enforcing JWT/RBAC | `app.state`, `JWTTokenService`, `RBACEnforcer` | All `api/v1/*.py` routers | Part 1, Part 2, Part 8 |
| `backend/app/api/v1/router.py` | `api_v1_router` | Aggregates all 11 v1 routers under `/api/v1` | All 11 v1 router modules | `main.py` | Part 2 |
| `backend/app/api/v1/health.py` | `get_health`, `get_readiness` | `/health` liveness and `/ready` Postgres+Redis probe | `HealthService` | Docker healthcheck, operators | Part 2, Part 9 |
| `backend/app/api/v1/auth.py` | `login`, `register_user`, `get_me`, `list_users`, `update_user` | Login, registration, JWT profile, RBAC user management, audit logs | `AuthService`, `AuthRepository`, `require_permission` | Dashboard, Admin API | Part 2, Part 8 |
| `backend/app/api/v1/clinic.py` | Profile, Agent Config, `execute_ai_tool`, Services CRUD, Staff + Availability CRUD | Clinic configuration, catalog, staff schedules, direct 16-tool execution endpoint | `BusinessRepository`, `ClinicToolRegistryFactory` | Dashboard, n8n workflows | Part 2, Part 4B, Part 10 |
| `backend/app/api/v1/appointments.py` | `check_availability`, `list_appointments`, `create`, `reschedule`, `cancel`, `update_status` | Full appointment lifecycle endpoints | `AppointmentService`, `TenantRepository` | Dashboard, n8n `nxV2kF09vZcbMsRq` | Part 2, Part 11 |
| `backend/app/api/v1/crm.py` | Customers, Notes, Follow-ups, `run_due_followups`, Reviews, Notifications | CRM 360°, persistent notes, due follow-ups batch execution, reviews, owner alerts | `CRMService`, `CRMRepository` | Dashboard, n8n `qrZ3hzdIb14ulHNz`, `dgUGjHaO4kNgNq0Y` | Part 2, Part 6, Part 11 |
| `backend/app/api/v1/workflows.py` | `list_workflows`, `update_workflow`, `list_workflow_executions`, `record_workflow_execution`, Integrations | n8n workflow registry/executions & non-secret integration status | `AutomationRepository` | Dashboard, n8n telemetry | Part 2, Part 6 |
| `backend/app/api/v1/chat.py` | `send_chat_message` (`POST /chat/messages`) | Synchronous Web Chat & simulator turn | `UnifiedMessageEngine` | Dashboard Live Chat | Part 2, Part 7 |
| `backend/app/api/v1/conversations.py` | List, Detail, Traces, `send_human_reply`, `takeover_conversation`, `release_conversation_to_ai` | Thread inspection, X-Ray traces, human agent takeover/release | `ConversationRepository`, `MessageRepository` | Dashboard Inbox | Part 2, Part 10 |
| `backend/app/api/v1/knowledge.py` | List, `upsert_knowledge_document`, `upload_document_file`, Delete, `search_knowledge_base` | Knowledge Base CRUD, UTF-8 text upload, interactive Hybrid RAG search | `KnowledgeIngestionService`, `HybridRAGRetriever` | Dashboard KB, n8n `3da3ePNJJvdH4xqE` | Part 2, Part 5 |
| `backend/app/api/v1/webhooks.py` | `list_channels` (`/channels`), `verify_messenger_webhook`, `receive_channel_webhook` (`/webhooks/{channel}`) | Dynamic omnichannel webhook handler + Meta challenge + channel readiness | `ChannelAdapterRegistry`, `UnifiedMessageEngine` | Evolution API, Telegram, Meta, n8n `sGgyFQd8Pnyi7MAT` | Part 7 |
| `backend/app/api/v1/analytics.py` | `get_clinic_analytics_overview`, `get_analytics_overview`, `list_escalations`, `update_escalation` | Clinic KPIs, FinOps AI telemetry, escalation queue management | `ClinicAnalyticsService`, `AnalyticsService` | Dashboard, n8n `S8Llv3tT9cLzFp9J` | Part 2, Part 6 |

---

## 3. Domain Services & Repositories (`backend/app/services/`, `repositories/`)

| File Path | Main Class | Responsibility | Dependencies | Callers | Related Doc |
|---|---|---|---|---|---|
| `services/message_engine.py` | `UnifiedMessageEngine` | Idempotent inbound orchestration, history loading, AI pipeline call, atomic persistence, escalation webhook dispatch | `SupportAIPipeline`, `EscalationWebhookNotifier`, 6 Repos | `chat.py`, `webhooks.py`, `TelegramPollingWorker` | Part 2, Part 4A, Part 11 |
| `services/appointment_service.py` | `AppointmentService` | Slot calculation, Cairo↔UTC conversion, double-booking guard, auto-reminder creation, lifecycle updates | `AppointmentRepository`, `BusinessRepository`, `CRMRepository` | `appointments.py`, `appointment_tools.py` | Part 2, Part 3, Part 11 |
| `services/crm_service.py` | `CRMService` | 360° customer profile, notes, `run_due_followups` (opt-out aware), `submit_review` (Google link vs alert) | `CRMRepository`, `BusinessRepository` | `crm.py` | Part 2, Part 11 |
| `services/auth_service.py` | `AuthService` | Login, registration, role updates, `AuditLog` persistence | `AuthRepository`, `TenantRepository`, `PasswordHasher`, `JWTTokenService` | `auth.py` | Part 8 |
| `services/clinic_analytics_service.py` & `analytics_service.py` | `ClinicAnalyticsService`, `AnalyticsService` | Clinic bookings/revenue/CSAT KPIs + AI latency/token/cost FinOps | SQLAlchemy aggregate queries | `analytics.py` | Part 10, Part 11 |
| `services/escalation_notifier.py` | `EscalationWebhookNotifier` | Non-blocking `5s` async POST to `N8N_ESCALATION_WEBHOOK_URL` | `httpx.AsyncClient` | `UnifiedMessageEngine` | Part 1, Part 6 |
| `services/seed_service.py` & `clinic_seed_service.py` | `DemoSeedService`, `ClinicSeedService` | Idempotent seeding of `nile-dental` & `nile-mart` data, users, RAG docs, 16 workflow registry rows | `KnowledgeIngestionService`, Repos | `main.py` lifespan | Part 1 |
| `services/health_service.py` | `HealthService` | Liveness and Postgres `SELECT 1` + Redis `PING` readiness checks | `DatabaseSessionManager`, `redis.asyncio` | `health.py` | Part 9 |
| `repositories/*.py` (10 files) | `TenantRepository`, `AuthRepository`, `BusinessRepository`, `AppointmentRepository`, `CRMRepository`, `CustomerRepository`, `ConversationRepository`, `MessageRepository`, `KnowledgeRepository`, `AutomationRepository`, `OrderRepository` | Tenant-scoped async SQLAlchemy CRUD (`flush()` only) | `AsyncSession`, 23 ORM models | Services, AI Tools, Routers | Part 2, Part 3, Part 8 |

---

## 4. AI Pipeline, Tools, RAG & Channels (`backend/app/ai/`, `rag/`, `channels/`)

| File Path | Main Class | Responsibility | Dependencies | Callers | Related Doc |
|---|---|---|---|---|---|
| `ai/pipeline.py` | `SupportAIPipeline` | 7-stage observable AI pipeline with pre-LLM safety short-circuit and model tiering | `InputGuardrail`, `DialectAndIntentClassifier`, `ConversationMemoryManager`, `ContextualQueryRewriter`, `HybridRAGRetriever`, `LLMProvider` | `UnifiedMessageEngine` | Part 4A |
| `ai/guardrails.py` | `InputGuardrail` | Prompt-injection regex detection & PII redaction | `re` | `SupportAIPipeline` | Part 4A, Part 8 |
| `ai/classifier.py` | `DialectAndIntentClassifier` | Fast deterministic `ar-EG`/`ar-MSA`/`en` dialect, 19 intents, urgency, entity hints | `ArabicTextNormalizer` | `SupportAIPipeline` | Part 4A |
| `ai/memory.py` | `ConversationMemoryManager` | Bounded sliding-window history (`12` msgs / `6000` chars) | `Message` ORM | `SupportAIPipeline` | Part 5 |
| `ai/providers/gemini_provider.py` & `mock_provider.py` & `factory.py` | `GeminiLLMProvider`, `MockLLMProvider`, `LLMProviderFactory` | `google-genai` SDK with fallback model chain & deterministic local fallback | `google.genai` | `main.py`, `SupportAIPipeline` | Part 4A |
| `ai/clinic_tools/*.py` & `ai/tools.py` | `ClinicToolRegistryFactory`, `SupportToolRegistry`, 16 clinic tools + 2 legacy tools | Validated domain tools implementing `SupportTool` Protocol | Pydantic, Services, Repos | `UnifiedMessageEngine`, `clinic.py` | Part 4B |
| `rag/ingestion.py`, `chunker.py`, `embeddings.py`, `bm25.py`, `retriever.py`, `reranker.py`, `query_rewriter.py` | `KnowledgeIngestionService`, `RecursiveTextChunker`, `GeminiEmbeddingProvider`, `DeterministicHashEmbeddingProvider`, `OkapiBM25Scorer`, `HybridRAGRetriever`, `CrossSignalReranker`, `ContextualQueryRewriter` | Full Hybrid RAG indexing (550/80 chunking, 256-dim Matryoshka/Hash) and retrieval (Cosine + BM25 + RRF + 5-signal rerank) | `google.genai`, `ArabicTextNormalizer`, `KnowledgeRepository` | `knowledge.py`, `SupportAIPipeline`, `DemoSeedService` | Part 5 |
| `channels/*.py` | `ChannelAdapterRegistry`, `WhatsAppEvolutionAdapter`, `TelegramBotAdapter`, `TelegramPollingWorker`, `MessengerMetaAdapter`, `GenericWebhookAdapter` | Signature verification, inbound normalization, outbound delivery/simulation, local Telegram polling | `httpx`, `hmac`, `UnifiedMessageEngine` | `webhooks.py`, `main.py` | Part 7 |

---

## 5. Infrastructure & Live n8n Automation

| Component | Location / ID | Responsibility | Related Doc |
|---|---|---|---|
| Docker Stack & Reverse Proxy | `docker-compose.yml`, `backend/Dockerfile`, `frontend/nginx.conf`, `infrastructure/database/init_pgvector.sql` | Isolated 4-container stack (`omnisupport_net`), pgvector init, Nginx `/api/` proxy, `host.docker.internal` | Part 9 |
| 16 Local n8n Templates | `n8n/workflows/01_*.json` … `16_*.json` | Modular reference templates (`active: false`, validated by `test_n8n_workflows.py`) | Part 6 |
| 8 Live Published n8n Workflows | `sGgyFQd8Pnyi7MAT`, `nxV2kF09vZcbMsRq`, `qrZ3hzdIb14ulHNz`, `dgUGjHaO4kNgNq0Y`, `S8Llv3tT9cLzFp9J`, `3da3ePNJJvdH4xqE`, `XcrfvANdaN5NlVP9`, `7PHtSj5cqLretPnm` | Active production-tuned workflows on host n8n (`:80`) linked to FastAPI (`host.docker.internal:8000`) | Part 6, Part 11 |
