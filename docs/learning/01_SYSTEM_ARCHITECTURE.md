# 01 — Complete System Architecture

> A source-verified architectural breakdown of **OmniSupport AI** (demo domain: **NileMart** e-commerce & logistics). Every diagram and table below distinguishes clearly between **what is implemented and verified today** versus **planned production extensions**.

---

## 1. Problem Statement & Core Value Proposition

Modern e-commerce companies receive customer inquiries across fragmented messaging channels (**Web Chat**, **WhatsApp**, **Facebook Messenger**, **Telegram**, and custom webhooks) in multiple languages and dialects (**Egyptian Arabic `ar-EG`**, **Modern Standard Arabic `ar-MSA`**, and **English `en`**, including code-switching).

### Why Naive Chatbots Fail Here
1. **Rule-based bots** break immediately on Egyptian Arabic phrasing (*"فين الأوردر رقم ١٠٠١؟"*) and code-switched queries (*"عايز اعمل return عشان الـ size طلع صغير"*).
2. **Basic LLM wrappers** hallucinate store policies, lack live order database access, leak cross-tenant context, provide zero retrieval observability, and fail to escalate frustrated customers.
3. **Automation-only prototypes** (e.g., n8n-only) lack typed contracts, automated retrieval benchmarks (`Recall@K`, `MRR`, `NDCG`), atomic DB transactions, and deterministic safety boundaries.

### How OmniSupport AI Solves It
OmniSupport AI is a **Multi-Tenant Omnichannel AI Support Core** implemented as a modular async FastAPI backend paired with a React 19 **AI X-Ray Console** and external **n8n** workflow hooks:
- **Normalized Omnichannel Ingestion:** Every channel adapter converts platform payloads into one typed schema (`NormalizedInboundMessage`) with cryptographic signature verification and database-enforced idempotency.
- **Observable 6-Stage AI Pipeline (`SupportAIPipeline`):** Input Guardrails → Dialect & Intent Classification → Memory & Contextual Query Rewriting → Safe Pydantic-Validated DB Tools → Hybrid RAG (`pgvector` + Arabic BM25 + RRF + Reranker) → Grounded LLM Generation with strict `[source:<slug>]` citations and confidence-driven Human Escalation.
- **Zero-Credential Resilience:** Runs live on Google Gemini (`google-genai`) with a multi-model fallback chain and degrades seamlessly to `MockLLMProvider` + `DeterministicMultilingualEmbeddingProvider` so `docker compose up` and CI run with zero external keys.

### Users & Requirements
- **End Customers:** Interact naturally across WhatsApp, Telegram, Messenger, or Web Chat in `ar-EG`, `ar-MSA`, or `en`.
- **Human Support Agents:** Receive escalated tickets (stored in PostgreSQL + pushed to n8n) with conversation summary, detected dialect, intent, and confidence score, then resolve them in the Operations dashboard.
- **AI / Backend Engineers:** Inspect every turn in the **AI X-Ray Inspector** (per-stage latency, rewritten query, tool JSON, dense/BM25/RRF/rerank scores, token usage, estimated USD cost) and manage KB policies live.

---

## 2. Implemented vs. Planned Feature Matrix (Source-Verified)

| Capability | Actual Status | Code Evidence |
| :--- | :--- | :--- |
| Multi-tenant FastAPI backend + 2 Alembic migrations | **Implemented & Verified** | `backend/app/main.py`, `migrations/versions/0001..0002` |
| Unified Message Engine + DB-level idempotency | **Implemented & Verified** | `backend/app/services/message_engine.py` |
| Arabic normalization (`١٠٠١→1001`) + `ar-EG`/`ar-MSA`/`en` router | **Implemented & Verified** | `backend/app/ai/text_normalizer.py`, `classifier.py` |
| Prompt-injection defense (EN/AR) + PII redaction | **Implemented & Verified** | `backend/app/ai/guardrails.py` |
| Hybrid RAG (Dense + Arabic BM25 + RRF + Reranker) | **Implemented & Verified** | `backend/app/rag/{retriever,bm25,reranker,query_rewriter}.py` |
| `google-genai` Gemini + multi-model fallback + Mock | **Implemented & Verified** | `backend/app/ai/providers/{gemini_provider,mock_provider}.py` |
| Safe DB tool calling (`OrderLookupTool`, `ReturnEligibilityTool`) | **Implemented & Verified** | `backend/app/ai/tools.py` |
| WhatsApp (Evolution), Telegram (Webhook + Poller), Web Chat | **Implemented & Verified Live** | `backend/app/channels/{whatsapp,telegram}_adapter.py`, `telegram_poller.py` |
| Facebook Messenger adapter (HMAC-SHA256 + challenge) | **Implemented & Unit-Tested** | `backend/app/channels/messenger_adapter.py` (needs HTTPS tunnel + valid Page Token for live delivery) |
| 24-case multilingual Evals-as-Code + CI quality gates | **Implemented & Verified** | `backend/app/evaluation/*.py`, `.github/workflows/ci.yml` |
| React 19 + TypeScript AI X-Ray Console + Nginx proxy | **Implemented & Verified** | `frontend/src/components/*.tsx`, `frontend/nginx.conf` |
| n8n workflow exports + non-blocking escalation push | **Implemented & Verified (JSON)** | `n8n/workflows/01..03_*.json`, `escalation_notifier.py` |
| SQL-native `pgvector <=>` / `ts_rank` query execution | **Partially Implemented** | HNSW & GIN indexes created in migration `0002`; current scoring runs in Python for SQLite/Postgres parity |
| Redis rate limiting, semantic cache, or job queue | **Partially Implemented** | `omnisupport_redis` runs and is verified in `/ready`, but not yet wired for caching/rate limiting |
| Admin JWT / RBAC authentication | **Not Implemented** | `JWT_SECRET` appears only in `.env.example` |
| PDF/DOCX extraction, Voice/Image multimodal, LLM auto-summary | **Not Implemented** | Ingestion accepts raw text JSON; `Conversation.summary` column exists but is unused |

---

## 3. Technology Stack Rationale & Trade-Offs

| Technology | Role in OmniSupport AI | Location | Impact if Removed | Alternatives Considered |
| :--- | :--- | :--- | :--- | :--- |
| **FastAPI (Python 3.12)** | Async REST/Webhook API, OpenAPI docs, Pydantic v2 validation, DI | `backend/app/api/` | No HTTP gateway or typed request boundaries | Litestar, Django Ninja, Flask |
| **SQLAlchemy 2 Async + Alembic** | Async ORM, connection pooling, versioned schema migrations | `backend/app/database/`, `migrations/` | Raw SQL strings + manual schema drift | Tortoise ORM, SQLModel, Prisma |
| **PostgreSQL 16 + `pgvector`** | Single source of truth for relational tables, `vector(256)`, and FTS indexes | `docker-compose.yml`, `models/` | Requires separate vector store + loses cross-table ACID transactions | Qdrant/Pinecone + MySQL |
| **Redis 7** | Ready-state health dependency; reserved for rate limiting & caching | `docker-compose.yml`, `health_service.py` | Zero runtime breakage today (readiness drops to `degraded`) | Valkey, Memcached |
| **`google-genai` SDK** | Primary LLM (`gemini-3.5-flash-lite` + fallback chain) & `gemini-embedding-001` | `gemini_provider.py`, `embeddings.py` | Automatically falls back to deterministic offline providers | OpenAI SDK, Anthropic SDK, LiteLLM |
| **React 19 + TS + Vite 6** | Lightweight (~81 kB gzipped) AI X-Ray Console, RAG Lab, Ops Dashboard | `frontend/src/` | Operations limited to Swagger UI / `curl` | Next.js, Vue 3 |
| **n8n** | External alerting, KB sync automation, and optional webhook routing | `n8n/workflows/` | External Slack/CRM alerts stop; core AI chat still works | Temporal, Celery, Make |
| **Docker Compose + Nginx** | Isolated 4-container stack with dynamic DNS reverse proxy | `docker-compose.yml`, `frontend/nginx.conf` | Manual setup and port clashes with protected host services | Kubernetes, Podman |

---

## 4. Implemented Architecture Diagrams

### 4.1 High-Level System Architecture
```mermaid
flowchart LR
    subgraph External["External Channels & Tools"]
        Web["React AI X-Ray UI (:5173)"]
        WA["WhatsApp via Evolution API (:8080)"]
        FB["Facebook Messenger (Meta Graph)"]
        TG["Telegram Bot API (@OmniSupport77_bot)"]
        N8N["Host n8n (:80)"]
    end

    subgraph Core["OmniSupport FastAPI Backend (:8000)"]
        API["REST & Webhook Routers (/api/v1)"]
        Poller["TelegramPollingWorker (Async Task)"]
        Adapters["ChannelAdapterRegistry (HMAC / Token Verify)"]
        Engine["UnifiedMessageEngine (Idempotency + Persistence)"]
        Pipeline["SupportAIPipeline (6 Observable Stages)"]
        Notifier["EscalationWebhookNotifier"]
    end

    subgraph Infra["Isolated Data & Model Layer"]
        PG[("PostgreSQL 16 + pgvector (:5433)")]
        RD[("Redis 7 (:6380)")]
        GEM["Google Gemini API (google-genai)"]
    end

    Web -->|"HTTP POST /api/v1/chat/messages"| API
    WA -->|"HTTP POST /api/v1/webhooks/whatsapp"| API
    FB -->|"HTTPS POST (via ngrok)"| API
    TG -->|"HTTPS Long-Polling getUpdates"| Poller
    API --> Adapters --> Engine
    Poller --> Adapters
    Engine --> Pipeline
    Pipeline -->|"HTTPS REST (20s timeout)"| GEM
    Engine <-->|"Asyncpg TCP Pool"| PG
    Pipeline <-->|"Asyncpg TCP Pool"| PG
    API -.->|"Health Ping (/ready)"| RD
    Engine -->|"Async POST (5s timeout, non-blocking)"| Notifier -->|"HTTP POST"| N8N
```

**Connection Contracts & Failure Behavior:**
- **Browser → Nginx (`:5173`) → FastAPI (`:8000`):** Synchronous HTTP/1.1 JSON. Nginx uses `resolver 127.0.0.11 valid=10s` so backend restarts never cause stale-IP `502` errors.
- **Evolution API → FastAPI:** Asynchronous inbound HTTP `POST` with `apikey` header checked via constant-time `hmac.compare_digest` (returns `401` on mismatch).
- **TelegramPollingWorker → Telegram API:** Background `asyncio.Task` running `getUpdates?timeout=20`. Network errors sleep 3s and retry without crashing FastAPI.
- **FastAPI → PostgreSQL:** Async TCP via `asyncpg` with `pool_pre_ping=True`. Any unhandled error inside a request triggers `session.rollback()`.
- **FastAPI → Gemini API:** Sync SDK wrapped in `asyncio.to_thread` + `asyncio.wait_for(20s)`. On `404`/`503`/`429`/timeout, walks `GEMINI_FALLBACK_MODELS`, then degrades to `MockLLMProvider`.
- **FastAPI → n8n:** Fires **after** `session.commit()` with a 5s timeout. Failures are logged as warnings and never roll back the customer's persisted reply.

### 4.2 Layered Backend Component Architecture
```mermaid
flowchart TD
    R["API Layer (api/v1/*.py)"] --> D["Dependency Injection (api/dependencies.py)"]
    D --> S["Service Layer (UnifiedMessageEngine, AnalyticsService, HealthService)"]
    S --> AI["AI & RAG Layer (SupportAIPipeline, HybridRAGRetriever, Tools)"]
    S --> Repo["Repository Layer (Tenant-Scoped Repositories)"]
    AI --> Repo
    Repo --> ORM["SQLAlchemy 2 Async Models + EmbeddingVector(256)"]
    ORM --> DB[("PostgreSQL 16 / In-Memory SQLite (Tests)")]
```

### 4.3 AI Processing & Hybrid RAG Pipeline
```mermaid
flowchart LR
    In["Customer Text"] --> N["ArabicTextNormalizer"]
    N --> G["1. InputGuardrail (Injection + PII)"]
    G -->|"Blocked"| Ref["Localized Safe Refusal (0 tokens, $0)"]
    G -->|"Allowed"| C["2. DialectAndIntentClassifier"]
    C --> M["3. Memory (12 msgs / 6k chars) + QueryRewriter"]
    M --> T["4. SupportToolRegistry (Order + 14-Day Return)"]
    M --> RAG["5. HybridRAGRetriever (Dense + BM25 -> RRF k=60 -> Reranker)"]
    C -->|"requires_human"| Esc["Immediate Human Handoff"]
    T --> LLM["6. GeminiLLMProvider (Fallback Chain -> Mock)"]
    RAG --> LLM
    LLM --> Gate{"Confidence >= 0.55?"}
    Gate -->|"Yes"| Out["Grounded Reply + [source:slug] + AITrace"]
    Gate -->|"No"| Esc2["Auto Escalation + AITrace + n8n Hook"]
```

### 4.4 Isolated Docker Stack vs. Protected Host Services
```mermaid
flowchart TB
    subgraph OmniNet["omnisupport_net (Isolated Bridge Network)"]
        FE["omnisupport_frontend (Nginx :5173->80)"]
        BE["omnisupport_backend (FastAPI :8000->8000)"]
        PG["omnisupport_postgres (pgvector:pg16 :5433->5432)"]
        RD["omnisupport_redis (redis:7-alpine :6380->6379)"]
        FE --> BE
        BE --> PG
        BE --> RD
    end
    subgraph HostProtected["Protected Host Services (Untouched)"]
        EVO["evolution_api (:8080)"]
        HN8N["n8n (:80)"]
    end
    BE <-->|"host.docker.internal:8080"| EVO
    BE -->|"host.docker.internal:80"| HN8N
```

### 4.5 End-to-End WhatsApp Message Sequence
```mermaid
sequenceDiagram
    participant C as Customer (WhatsApp)
    participant E as Evolution API
    participant API as FastAPI Webhook
    participant Eng as UnifiedMessageEngine
    participant AI as SupportAIPipeline
    participant DB as PostgreSQL
    participant G as Gemini API

    C->>E: "لو سمحت فين الأوردر رقم ١٠٠١؟"
    E->>API: POST /api/v1/webhooks/whatsapp (header: apikey)
    API->>API: verify_signature() + parse_inbound()
    API->>Eng: process_inbound(NormalizedInboundMessage)
    Eng->>DB: Resolve tenant + check idempotency + upsert customer/conv + load history
    Eng->>AI: process(text, history, tools, knowledge_repo)
    AI->>DB: lookup_order_status("NM-1001") + Hybrid RAG chunks
    AI->>G: generate_content(system + evidence + tool_json + query)
    G-->>AI: Grounded ar-EG reply + token usage
    Eng->>DB: Save assistant reply + AITrace + COMMIT
    API->>E: POST /message/sendText/omnisupport
    E-->>C: Final WhatsApp Reply
```

### 4.6 Proposed Future Production Architecture (Not Yet Implemented)
```mermaid
flowchart LR
    Client["Admin / Customer"] --> Auth["JWT / RBAC Auth Gateway (Planned)"]
    Auth --> RL["Redis Rate Limiter + Semantic Cache (Planned)"]
    RL --> BE["FastAPI Backend (Multi-Worker)"]
    BE --> SQLVec["Native SQL pgvector <=> + ts_rank (Scale > 50k chunks)"]
    BE --> Worker["Async PDF / Voice / Image Worker (Planned)"]
```

---

## 5. Interview Defense Notes

- **"Why FastAPI + n8n instead of building the whole system in n8n?"**
  Core AI logic (hybrid retrieval, Arabic normalization, deterministic guardrails, ACID multi-tenant persistence, and automated `pytest` CI evaluation gates) belongs in typed, version-controlled Python code. n8n acts as the side-effect glue layer (Slack/CRM alerts, KB sync triggers) so notification targets can change without redeploying backend code.
- **"Why PostgreSQL + `pgvector` instead of a standalone vector DB like Pinecone?"**
  At e-commerce policy scale (tens of thousands of chunks), co-locating relational tables (`tenants`, `orders`, `messages`) with `document_chunks.embedding` gives atomic multi-tenant filtering (`WHERE tenant_id = ...`), `ON DELETE CASCADE` cleanup, simpler Docker ops, and zero synchronization lag between metadata and vectors.
- **"What are the top three gaps before public internet production?"**
  (1) JWT/RBAC auth on admin endpoints, (2) Redis-backed rate limiting to prevent LLM DoS, and (3) moving vector/BM25 scoring from Python into SQL `pgvector <=>` + `ts_rank_cd` once a tenant exceeds ~50k chunks.
