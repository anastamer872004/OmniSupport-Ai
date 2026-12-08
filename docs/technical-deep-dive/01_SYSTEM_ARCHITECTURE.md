# PART 1 — Complete System Architecture (`01_SYSTEM_ARCHITECTURE.md`)

> **Verification Scope:** Grounded directly in the source code of **OmniClinic AI / ClinicFlow AI** (`OmniClinic AI — Clinic Manager Platform`, flagship clinic tenant `nile-dental` — *NileSmile Dental Clinic*, alongside legacy backward-compatible tenant `nile-mart`), live PostgreSQL schema (23 tables), and live host n8n instance (8 published workflows).

---

## 1. Product Purpose & Architectural Pattern

### 1.1 What Is It?
**OmniClinic AI** is a **Multi-Tenant Omnichannel AI Clinic Management Platform** supporting **Egyptian Arabic (`ar-EG`), Modern Standard Arabic (`ar-MSA`), and English (`en`)**. It ingests patient messages across **Web Chat, WhatsApp (Evolution API), Telegram, Facebook Messenger, and Generic REST Webhooks**, executes a **7-Stage Observable AI Pipeline** backed by **Hybrid RAG** and **16 Clinic Tools**, persists all operational/CRM/scheduling state in **PostgreSQL 16 + `pgvector`**, and delegates scheduled/event automation to **n8n**.

### 1.2 Architectural Style: Modular Layered Monolith + External Workflow Orchestrator (Hybrid)
Instead of premature microservices or fragile no-code-only orchestration, responsibilities are split cleanly:
- **Core Brain & Source of Truth (`backend/app/` — FastAPI Layered Monolith):** Owns ACID transactions, double-booking prevention, multi-tenant isolation, Pydantic boundary validation, Hybrid RAG, AI observability (`ai_traces`), and strict clean layers (`API v1 → Services → AI Pipeline / RAG / Tools → Repositories → PostgreSQL`).
- **Automation & Scheduling Engine (Host `n8n` on `:80`):** Owns cron triggers (hourly due follow-ups, daily 21:00 Cairo executive summary), escalation alert dispatch, webhook routing, and centralized error handling (`7PHtSj5cqLretPnm`).

**Why This Pattern Wins Over Alternatives:**
- *vs. Pure Microservices:* Eliminates distributed-transaction complexity (Sagas) and network hops between booking, CRM, RAG, and AI tracing—critical when an appointment write must atomically update CRM status and schedule a reminder.
- *vs. Pure n8n:* Preserves Git version control, strict typing (`mypy`: 0 issues across 113 files), unit/E2E testing (`pytest`: 29 passed), and DB-level concurrency guards.
- *Evolution Path:* Every external seam uses Python `Protocol` interfaces (`LLMProvider`, `EmbeddingProvider`, `ChannelAdapter`, `SupportTool`), so extracting RAG or AI inference into a standalone service later requires zero domain rewrites.

```mermaid
flowchart TB
    subgraph Channels["Omnichannel Entry Points"]
        WC["Web Chat / Dashboard (:5173 -> Nginx /api/)"]
        WA["WhatsApp (Evolution API :8080)"]
        TG["Telegram Bot API (Webhook + Polling Worker)"]
        MS["Facebook Messenger (Meta Graph API)"]
        GA["Generic REST / n8n Webhook"]
    end

    subgraph FastAPI["FastAPI Layered Monolith (:8000) — backend/app/"]
        MW["Middleware: CORSMiddleware + correlation_id_middleware (180/min Rate Limit + Correlation ID)"]
        RT["11 v1 API Routers (api/v1/router.py — /api/v1/*)"]
        AD["ChannelAdapterRegistry (4 External Adapters)"]
        ENG["UnifiedMessageEngine (Idempotency + Persistence + Handoff)"]
        SVC["Domain Services (Auth, Appointment, CRM, Analytics, Seed, Health)"]
        AI["SupportAIPipeline (7 Observable Stages)"]
        RAG["HybridRAGRetriever (Dense Cosine + Okapi BM25 + RRF + CrossSignalReranker)"]
        TOOLS["ClinicToolRegistryFactory (16 Clinic Tools + 2 Legacy Tools)"]
        REPO["10 Tenant-Scoped Async Repositories"]
    end

    subgraph Storage["Isolated Docker Stack (omnisupport_net)"]
        PG[("PostgreSQL 16 + pgvector (:5433)\n23 Tables — omnisupport_postgres")]
        RD[("Redis 7 (:6380)\nomnisupport_redis\n(Readiness Health Check Only)")]
    end

    subgraph External["External Services"]
        GEM["Google Gemini API (google-genai SDK)\nFast / Reasoning / Fallback + gemini-embedding-001"]
        N8N["Host n8n Instance (:80)\n8 Published Clinic Workflows"]
    end

    WC & GA --> RT
    WA & TG & MS --> AD --> RT
    RT --> MW --> ENG
    RT --> SVC
    ENG --> AI
    AI --> RAG --> REPO
    AI --> TOOLS --> SVC
    AI --> GEM
    ENG --> REPO --> PG
    SVC --> REPO
    ENG -. "Non-Blocking POST (5s timeout)" .-> N8N
    N8N -- "HTTP REST (http://host.docker.internal:8000)" --> RT
    RT -. "Readiness PING" .-> RD
```

---

## 2. Application Factory, Lifespan & `app.state` (`backend/app/main.py`)

### 2.1 Engineering Purpose
- **Application Factory (`create_app()`):** Builds a fresh FastAPI instance with optional injected `settings`, `db_manager`, and `seed_on_startup=False`—enabling isolated in-memory SQLite test suites (`tests/conftest.py`) with zero production side effects.
- **Lifespan (`@asynccontextmanager async def lifespan`):** Modern FastAPI lifecycle hook handling startup seeding (`DemoSeedService`), spawning the optional `TelegramPollingWorker`, and cleanly stopping background tasks + disposing SQLAlchemy connection pools on shutdown.
- **Application State (`app.state`):** Holds warm process-wide singletons (`settings`, `db_manager`, `ai_pipeline`, `embedding_provider`, `rag_retriever`, `channel_registry`, `escalation_notifier`, `health_service`, `jwt_service`, `rate_limiter`) to avoid re-instantiating HTTP/LLM clients per request.

### 2.2 Actual Code (`backend/app/main.py:45-144`)
```python
def create_app(
    settings: Settings | None = None,
    db_manager: DatabaseSessionManager | None = None,
    seed_on_startup: bool = True,
) -> FastAPI:
    active_settings = settings or get_settings()
    LoggingConfigurator.configure(active_settings.log_level)

    active_db = db_manager or DatabaseSessionManager(active_settings.database_url)
    primary_llm = LLMProviderFactory.create_primary(active_settings)
    fallback_llm = LLMProviderFactory.create_fallback()
    embedding_provider = EmbeddingProviderFactory.create(active_settings)
    rag_retriever = HybridRAGRetriever(
        embedding_provider=embedding_provider, reranker=CrossSignalReranker()
    )
    ai_pipeline = SupportAIPipeline(
        settings=active_settings,
        primary_provider=primary_llm,
        fallback_provider=fallback_llm,
        guardrail=InputGuardrail(),
        classifier=DialectAndIntentClassifier(),
        memory_manager=ConversationMemoryManager(),
        query_rewriter=ContextualQueryRewriter(),
        rag_retriever=rag_retriever,
    )
    # ... wires health_service, channel_registry, escalation_notifier, telegram_poller
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if seed_on_startup:
            async with active_db.create_session() as session:
                await DemoSeedService(
                    session=session, embedding_provider=embedding_provider
                ).seed_demo_data(active_settings.demo_tenant_slug)
        if telegram_poller is not None:
            telegram_poller.start()
        yield
        if telegram_poller is not None:
            await telegram_poller.stop()
        if db_manager is None:
            await active_db.close()
```
**Key Code Reasoning:**
1. **Composition Root:** All concrete providers (`GeminiLLMProvider` vs `MockLLMProvider`) are constructed once here and injected by `Protocol`—making unit testing deterministic and offline.
2. **Ownership Guard (`if db_manager is None: await active_db.close()`):** Only disposes engines created internally so externally injected test engines stay open across assertions.
3. **Fail-Fast Config (`backend/app/core/config.py`):** `Settings(BaseSettings)` validates `LLM_PROVIDER in {"auto", "gemini", "mock"}`, timeout bounds, and CORS lists at boot via `@lru_cache` (`get_settings()`).

---

## 3. Infrastructure & Inter-Component Topology

```mermaid
flowchart LR
    subgraph Host["Protected Host Containers (Untouched)"]
        N8N["n8n (:80)"]
        EVO["evolution_api (:8080)"]
    end

    subgraph Stack["omnisupport_net (Isolated Bridge Network)"]
        FE["omnisupport_frontend\n(Nginx :5173 -> :80)\nProxies /api/*"]
        BE["omnisupport_backend\n(Uvicorn :8000)\nalembic upgrade head + FastAPI"]
        PG[("omnisupport_postgres\n(pgvector/pg16 :5433 -> :5432)\nVol: omnisupport_pg_data")]
        RD[("omnisupport_redis\n(redis:7-alpine :6380 -> :6379)\nVol: omnisupport_redis_data")]
    end

    FE -- "http://omnisupport_backend:8000" --> BE
    BE -- "asyncpg :5432" --> PG
    BE -. "PING :6379 (readiness)" .-> RD
    BE <-- "host.docker.internal" --> N8N
    BE <-- "host.docker.internal" --> EVO
```

---

## 4. Technology Rationale, Verification & Interview Perspective

| Technology | Why Chosen | Rejected Alternative |
|---|---|---|
| **FastAPI + Async SQLAlchemy (`asyncpg`)** | Non-blocking I/O during `1–3s` LLM/webhook waits + Pydantic v2 + auto OpenAPI | Synchronous WSGI frameworks (block worker threads on I/O) |
| **PostgreSQL 16 + `pgvector`** | Single ACID database for scheduling, CRM, and 256-dim embeddings (zero sync drift) | Separate managed Vector DB (adds dual-write consistency bugs) |
| **`google-genai` SDK + `MockLLMProvider`** | Current official Gemini SDK + Matryoshka embeddings + zero-credential fallback boot | Deprecated `google-generativeai` |
| **Host `n8n`** | Visual retries, cron scheduling, error routing without building Celery Beat + Flower | In-process APScheduler (duplicates jobs under multi-worker Uvicorn) |

```powershell
# Practical Verification
Invoke-RestMethod "http://localhost:8000/api/v1/ready" | ConvertTo-Json -Depth 4
(Invoke-WebRequest "http://localhost:8000/api/v1/health").Headers["X-Correlation-ID"]
```
- **Interview Deep Question:** *Why is `SupportAIPipeline` a process singleton in `app.state`, whereas `UnifiedMessageEngine` is instantiated per request via `Depends(get_message_engine)`?*
  - **Strong Answer:** `SupportAIPipeline` is stateless and reuses warm LLM/embedding clients; `UnifiedMessageEngine` holds a request-scoped `AsyncSession` (SQLAlchemy sessions are not concurrent-task safe and must commit/rollback per HTTP request).
