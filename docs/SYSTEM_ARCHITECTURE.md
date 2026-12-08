# 1. System Architecture — `SYSTEM_ARCHITECTURE.md`

> **Scope & Truthfulness Note:** This document reflects the exact implemented codebase of **OmniClinic AI / OmniSupport AI** (flagship clinic tenant: `nile-dental` — *NileSmile Dental Clinic*, alongside backward-compatible legacy e-commerce tenant `nile-mart`) and the live connected n8n instance. Planned capabilities and current technical debt are explicitly separated from implemented behavior.

---

## 1. Architectural Pattern & High-Level Topology

The platform uses a **Modular Layered Monolith + External Workflow Orchestrator (Hybrid Architecture)**:

- **Core Brain & Source of Truth (`backend/app/`):** Async **FastAPI** application organized into strict clean layers (`API Routers → Domain Services → AI Pipeline / RAG / Tools → Repositories → PostgreSQL 16 + pgvector`). Owns ACID transactions, multi-tenant isolation, double-booking prevention, idempotency, and AI observability.
- **External Automation Engine (`n8n` on host `:80`):** Runs scheduled jobs (hourly reminders/follow-ups, daily reports), event-driven alerting (escalations, negative reviews), and centralized workflow error handling via REST calls to FastAPI.
- **Omnichannel Adapter Layer (`backend/app/channels/`):** Decouples WhatsApp, Telegram, Facebook Messenger, Web Chat, and Generic REST webhooks by normalizing every inbound event into one `NormalizedInboundMessage` schema.

```mermaid
flowchart TB
    subgraph Channels["Omnichannel Entry Points"]
        WC["Web Chat / Clinic Dashboard"]
        WA["WhatsApp (Evolution API :8080)"]
        TG["Telegram Bot API (Webhook + Polling)"]
        MS["Facebook Messenger (Meta Graph API)"]
        GA["Generic REST / n8n Webhook"]
    end

    subgraph FastAPI["FastAPI Backend (:8000) — backend/app/"]
        MW["Middleware: CORS + RequestContext (Correlation ID + Latency)"]
        RT["12 API Routers (/api/v1/*)"]
        AD["ChannelAdapterRegistry (4 External Adapters)"]
        ENG["UnifiedMessageEngine (Idempotency + Persistence + Handoff)"]
        SVC["Domain Services (Auth, Appointment, CRM, Analytics, Seed)"]
        AI["SupportAIPipeline (7-Stage Observable AI Engine)"]
        RAG["HybridRAGRetriever (Dense Cosine + Okapi BM25 + RRF + Reranker)"]
        TOOLS["ClinicToolRegistry (16 Clinic Tools + 2 Legacy Tools)"]
        REPO["10 Tenant-Scoped Async Repositories"]
    end

    subgraph Storage["Isolated Docker Infrastructure (omnisupport_net)"]
        PG[("PostgreSQL 16 + pgvector (:5433)\n19 Tables — omnisupport_postgres")]
        RD[("Redis 7 (:6380)\nomnisupport_redis\n(Readiness Health Check Only)")]
    end

    subgraph External["External Services & Orchestration"]
        GEM["Google Gemini API (google-genai SDK)\ngemini-2.5-flash + gemini-embedding-001"]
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
    ENG -. "Non-Blocking Escalation Webhook" .-> N8N
    N8N -- "HTTP REST (/api/v1/*)" --> RT
    RT -. "Readiness PING" .-> RD
```

---

## 2. Backend Component Inventory

| Layer | Directory | Responsibility | Key Modules |
|---|---|---|---|
| **Entrypoint & Lifespan** | `backend/app/main.py` | Application factory (`create_app`), startup/shutdown lifecycle (`app_lifespan`), middleware, global error handlers | `create_app()`, `app_lifespan()`, `RequestContextMiddleware` |
| **Core Utilities** | `backend/app/core/` | Pydantic settings, domain enums/constants, exception hierarchy, `scrypt`/JWT/rate limiter, JSON log redaction, Cairo timezone resolver | `config.py`, `constants.py`, `exceptions.py`, `security.py`, `logging.py`, `timezone.py` |
| **API Layer** | `backend/app/api/` | 12 domain routers mounted under `/api/v1` + FastAPI DI providers & RBAC dependencies | `router.py`, `dependencies.py`, `auth.py`, `clinic.py`, `appointments.py`, `crm.py`, `chat.py`, `webhooks.py`, `knowledge.py`, `workflows.py`, `conversations.py`, `analytics.py`, `health.py` |
| **Schemas (DTOs)** | `backend/app/schemas/` | Strict Pydantic v2 boundary validation & ORM serialization (`from_attributes=True`) | `auth.py`, `clinic.py`, `appointment.py`, `crm.py`, `message.py`, `ai.py`, `knowledge.py`, `analytics.py` |
| **Service Layer** | `backend/app/services/` | Business rules, transaction orchestration, analytics aggregation, escalation dispatch, demo seeding | `message_engine.py`, `appointment_service.py`, `crm_service.py`, `auth_service.py`, `clinic_analytics_service.py`, `escalation_notifier.py`, `clinic_seed_service.py`, `health_service.py` |
| **AI Engine** | `backend/app/ai/` | 7-stage observable pipeline, prompt-injection/PII guardrails, dialect/intent classifier, sliding-window memory, Gemini/Mock LLM providers, 16 clinic tools | `pipeline.py`, `guardrails.py`, `classifier.py`, `memory.py`, `text_normalizer.py`, `providers/`, `clinic_tools/` |
| **RAG Engine** | `backend/app/rag/` | Recursive chunking, Arabic normalization, Matryoshka 256-dim embeddings, Okapi BM25, RRF fusion, cross-signal reranking, follow-up query rewriting | `ingestion.py`, `chunker.py`, `embeddings.py`, `bm25.py`, `retriever.py`, `reranker.py`, `query_rewriter.py` |
| **Channel Adapters** | `backend/app/channels/` | Signature verification, inbound normalization, outbound delivery / safe simulation, Telegram long-polling worker | `protocols.py`, `registry.py`, `whatsapp_adapter.py`, `telegram_adapter.py`, `telegram_poller.py`, `messenger_adapter.py`, `generic_adapter.py` |
| **Repositories** | `backend/app/repositories/` | Async SQLAlchemy queries strictly filtered by `tenant_id` (zero SQL in routers) | `tenant_repository.py`, `auth_repository.py`, `business_repository.py`, `appointment_repository.py`, `crm_repository.py`, `conversation_repository.py`, `message_repository.py`, `knowledge_repository.py`, `automation_repository.py`, `order_repository.py` |
| **Database & ORM** | `backend/app/models/`, `database/`, `alembic/` | 19 PostgreSQL tables, cross-dialect `EmbeddingVector(256)` column type, 3 Alembic migrations | `base.py`, `session.py`, `types.py`, `0001`–`0003` migrations |

---

## 3. Seven-Stage Observable AI Processing Pipeline

Every non-duplicate inbound message flows through `SupportAIPipeline.run()` (`backend/app/ai/pipeline.py`). Each stage records execution time in milliseconds (`StageTimingDTO`) and persists a full X-Ray trace in `ai_traces`:

```mermaid
flowchart LR
    S1["1. Input Guardrail\n(Injection Regex +\nPII Redaction)"]
    S2["2. Dialect & Intent\n(ar-EG / ar-MSA / en\n+ 15 Intents + Urgency)"]
    S3["3. Query Rewriting\n(Resolve Follow-ups\nfrom Memory)"]
    S4["4. Hybrid RAG\n(Dense Cosine + BM25\n+ RRF + Reranker)"]
    S5["5. Deterministic Tools\n(Intent-Routed Read\nTools + Pydantic Check)"]
    S6["6. LLM Generation\n(Gemini 2.5 Flash ->\nFallback Chain -> Mock)"]
    S7["7. Confidence & Safety\n(Medical Emergency +\nGroundedness Gate)"]

    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7
```

---

## 4. Database, n8n & Communication Overview

- **Database (`PostgreSQL 16 + pgvector`):** 19 tables across 6 domains (Multi-Tenancy/Auth, Clinic Catalog, Scheduling, CRM/Follow-ups, Omnichannel/AI Traces, RAG/Automation + legacy commerce). Protected against double-booking via application overlap checks plus partial unique index `uq_appointments_active_staff_slot`.
- **n8n Orchestration (`http://localhost:80`):** 8 published, consolidated Clinic Manager workflows (replacing the 16 modular JSON templates in `n8n/workflows/`) connected to FastAPI via `http://host.docker.internal:8000`, all guarded by global Error Workflow `7PHtSj5cqLretPnm` and tracked in PostgreSQL `workflow_registry` & `workflow_runs`.
- **Bidirectional Communication:**
  - **n8n → FastAPI:** Standard REST calls (`POST /webhooks/generic`, `POST /appointments`, `GET /followups/due`, `POST /knowledge/documents`, `POST /workflows/runs`).
  - **FastAPI → n8n:** Non-blocking fire-and-forget `POST` via `EscalationWebhookNotifier` (`5s` timeout, catches all network errors so patient replies never fail if n8n is unreachable).

---

## 5. End-to-End Request & Data Flow

```mermaid
sequenceDiagram
    autonumber
    actor Patient as Patient (WhatsApp / Web / Telegram)
    participant Adapter as ChannelAdapter / ChatRouter
    participant Engine as UnifiedMessageEngine
    participant DB as PostgreSQL (pgvector)
    participant AI as SupportAIPipeline
    participant Gemini as Google Gemini API
    participant N8N as n8n Escalation Workflow

    Patient->>Adapter: "How much is teeth whitening? Can I book tomorrow at 5?"
    Adapter->>Adapter: Verify Webhook Signature + Normalize -> NormalizedInboundMessage
    Adapter->>Engine: process_inbound(inbound)
    Engine->>DB: Resolve Tenant + Customer + Idempotency Check (external_message_id)
    Engine->>DB: Insert Inbound Message + Load Recent Window (<= 12 msgs / 6000 chars)
    Engine->>AI: run(text, history, tenant_id, customer_id)
    AI->>AI: Stage 1 Guardrail -> Stage 2 Dialect/Intent -> Stage 3 Query Rewrite
    AI->>DB: Stage 4 Hybrid RAG (Load active tenant chunks -> Dense + BM25 + RRF)
    AI->>DB: Stage 5 Clinic Tools (get_services, check_availability, get_customer_profile)
    AI->>Gemini: Stage 6 generate(system_prompt + RAG citations + Tool JSON + history)
    Gemini-->>AI: Dialect-Matched Grounded Reply + Token Usage
    AI->>AI: Stage 7 Confidence Score & Clinical Safety Gate
    AI-->>Engine: PipelineExecutionResult (reply + AITraceDTO + escalation decision)
    Engine->>DB: Insert Assistant Message + AITrace (+ Escalation if triggered) & COMMIT
    opt If Escalated
        Engine-->>N8N: Async POST /webhook/clinic-escalation (Non-Blocking)
    end
    Engine-->>Adapter: ChatTurnResponse
    Adapter-->>Patient: Deliver via Channel API (or Synchronous HTTP Response)
```

---

## 6. Known Architectural Limitations & Technical Debt

| Area | Current Implementation | Production Scaling / Hardening Required |
|---|---|---|
| **Tool Calling Mode** | Deterministic intent-routed **read-only** tools inside `SupportAIPipeline._execute_tools()`; write tools run via `/clinic/tools/{name}/execute` & n8n. | Add optional native Gemini `FunctionDeclaration` ReAct loop with explicit confirmation for mutations. |
| **RAG Scoring Location** | Active tenant chunks are fetched into Python for Cosine + BM25 scoring (portable across SQLite tests and PostgreSQL). | Push vector cosine (`<=>` HNSW) and lexical (`ts_rank_cd` GIN) directly into PostgreSQL SQL above ~1,000 chunks/tenant. |
| **Redis Utilization** | `omnisupport_redis` is running and health-checked in `/api/v1/ready`, but **not** yet backing rate limiting or memory caching. | Migrate `SlidingWindowRateLimiter` from in-memory `deque` to Redis and add conversation/session caching. |
| **API Auth Enforcement** | JWT + RBAC enforced on `/auth/me` and `/auth/users/*`; operational routes accept `tenant_slug` without auth for n8n/demo ergonomics. | Enforce `Depends(require_permission(...))` on all dashboard routes and `X-Service-API-Key` for n8n calls. |
