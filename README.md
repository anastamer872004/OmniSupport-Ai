# OmniClinic AI — Multi-Tenant Omnichannel AI Clinic Manager Platform

> **Production-Grade AI Engineering Portfolio Project** — A multi-tenant, multilingual (**Egyptian Arabic `ar-EG`, Modern Standard Arabic `ar-MSA`, and English `en`**) omnichannel AI customer support and clinic operations platform. Built around **NileSmile Dental Clinic (`nile-dental`)** as its flagship clinic template while preserving backward compatibility for e-commerce (`nile-mart`).

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](backend/pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-Async-009688?logo=fastapi&logoColor=white)](backend/app/main.py)
[![PostgreSQL 16 + pgvector](https://img.shields.io/badge/PostgreSQL%2016-pgvector-336791?logo=postgresql&logoColor=white)](docker-compose.yml)
[![Google GenAI SDK](https://img.shields.io/badge/Google-google--genai-4285F4?logo=google&logoColor=white)](backend/app/ai/providers/gemini_provider.py)
[![n8n Automation](https://img.shields.io/badge/n8n-Workflow%20Orchestration-EA4B71?logo=n8n&logoColor=white)](n8n/workflows)
[![Tests](https://img.shields.io/badge/Pytest-29%20Passed-2EA44F)](backend/tests)
[![Typing](https://img.shields.io/badge/Mypy-0%20Issues%20(113%20Files)-blue)](backend/pyproject.toml)

[![Live App on Hugging Face](https://img.shields.io/badge/🤗%20Hugging%20Face-Live%20Space-FFD21E?logoColor=black)](https://huggingface.co/spaces/AnasTamer/OmniClinic-AI)
[![Live API on Railway](https://img.shields.io/badge/Railway-Live%20Production-0B0D0E?logo=railway&logoColor=white)](https://omniclinic-app-production.up.railway.app)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/anastamer872004/OmniSupport-Ai)

---

## Live Demo & Production URLs

| Surface | Live URL | Description |
|---|---|---|
| **Hugging Face Space Page** | https://huggingface.co/spaces/AnasTamer/OmniClinic-AI | Public Space page hosting the live Clinic Manager Dashboard |
| **Direct Hugging Face App** | https://anastamer-omniclinic-ai.static.hf.space | Fullscreen interactive Clinic Dashboard connected to the live Railway API |
| **Railway Live Full App & API** | https://omniclinic-app-production.up.railway.app | Production FastAPI + AI Pipeline + Hybrid RAG + Dashboard deployment |
| **Live OpenAPI / Swagger Docs** | https://omniclinic-app-production.up.railway.app/docs | Interactive API explorer for all 11 v1 routers and 16 clinic tools |
| **Live Health Probe** | https://omniclinic-app-production.up.railway.app/api/v1/health | Real-time production health check |

> **Authentication:** Configure initial clinic staff passwords via environment variables (`SEED_OWNER_PASSWORD`, `SEED_RECEPTION_PASSWORD`, `SEED_DOCTOR_PASSWORD`) or create staff accounts via `POST /api/v1/auth/register`.

---

## System Architecture

OmniClinic AI uses a **Modular Layered Monolith (FastAPI)** paired with an **External Workflow Orchestrator (n8n)**—giving strict ACID transactions and concurrency-safe scheduling in PostgreSQL alongside visual cron scheduling, retries, and alert dispatch in n8n.

```mermaid
flowchart TB
    subgraph Channels["Omnichannel Ingress"]
        WC["Clinic Dashboard / Web Chat (:5173 -> Nginx /api/)"]
        WA["WhatsApp (Evolution API :8080)"]
        TG["Telegram Bot API (Webhook + Local Polling)"]
        MS["Facebook Messenger (Meta Graph API)"]
        GA["Generic REST / n8n Webhook"]
    end

    subgraph Backend["FastAPI Core (:8000) — backend/app/"]
        MW["Middleware: CORS + Rate Limit (180/min) + Correlation ID"]
        API["11 v1 API Routers (/api/v1/*) + Pydantic v2"]
        ENG["UnifiedMessageEngine (Idempotency + Handoff + Persistence)"]
        AI["SupportAIPipeline (7 Observable Stages + X-Ray Traces)"]
        RAG["Hybrid RAG (256-dim Dense Cosine + Okapi BM25 + RRF + Reranker)"]
        TOOLS["16 Clinic Tools + 2 Legacy Tools (Pydantic Validated)"]
        REPOS["10 Tenant-Scoped Async Repositories"]
    end

    subgraph Infra["Isolated Docker Stack (omnisupport_net)"]
        PG[("PostgreSQL 16 + pgvector (:5433)\n23 Tables")]
        RD[("Redis 7 (:6380)\nReadiness Checked")]
        GEM["Google Gemini API (google-genai)\n+ Deterministic Mock Fallback"]
        N8N["Host n8n (:80)\n8 Published Active Workflows"]
    end

    WC & GA --> API
    WA & TG & MS --> API
    API --> MW --> ENG --> AI
    AI --> RAG & TOOLS --> REPOS --> PG
    AI --> GEM
    ENG -. "Non-Blocking Escalation POST" .-> N8N
    N8N -- "REST Calls (host.docker.internal:8000)" --> API
    API -. "Readiness PING" .-> RD
```

---

## Core Engineering Highlights

- **7-Stage Observable AI Pipeline (`backend/app/ai/pipeline.py`):**
  1. **Input Guardrail** — English/Arabic prompt-injection short-circuit (`0` LLM tokens) + pre-LLM PII redaction.
  2. **Dialect & Intent Classifier** — Deterministic `ar-EG` / `ar-MSA` / `en` detection across 19 clinic & support intents plus entity extraction (`APT-xxxx`, service/doctor hints).
  3. **Memory & Query Rewriting** — Bounded sliding-window history (`12` messages / `6,000` chars) + elliptical follow-up expansion before RAG.
  4. **Deterministic Read-Tool Routing** — Intent-routed read tools (`get_business_info`, `get_services`, `get_staff`, `get_customer_profile`, `check_availability`, `get_appointments`) injected as verified JSON context; all 16 clinic tools also callable via `POST /api/v1/clinic/tools/{tool_name}/execute` & n8n.
  5. **Hybrid RAG + Pre-LLM Clinical Safety Gate** — Dense 256-dim cosine (`gemini-embedding-001` Matryoshka / offline BLAKE2b hash) + Arabic-stemmed Okapi BM25 fused via Reciprocal Rank Fusion (`k=60`) and 5-signal cross-reranking with `[source:<slug>]` citations. Medical/prescription queries (`MEDICAL_CLINICAL`) short-circuit **before** Gemini to guarantee zero hallucinated diagnoses.
  6. **FinOps Model Tiering & Resilience** — Routes high/critical urgency to reasoning models and routine traffic to fast models with automatic Gemini fallback chains and local `MockLLMProvider` degradation (works with zero API keys).
  7. **Confidence Gate & X-Ray Telemetry** — Persists full per-stage timings, tool records, citations, token counts, and estimated USD cost in `ai_traces`.
- **Concurrency-Safe Scheduling & CRM (`backend/app/services/`):**
  - Real-time `Africa/Cairo ↔ UTC` slot generation respecting doctor weekly availability.
  - Two-layer double-booking defense: transactional overlap detection + PostgreSQL partial unique index `uq_appointments_active_staff_slot` (`WHERE status IN ('pending', 'confirmed')`) returning `HTTP 409 Conflict`.
  - Automatic 24-hour reminder scheduling, lead-to-patient lifecycle promotion, opt-out compliance, and post-visit review routing (`4–5★` Google Review link vs. `1–3★` urgent staff alert).
- **Multi-Tenant PostgreSQL 16 Schema (23 Tables, 3 Alembic Migrations):**
  - Mandatory `TenantScopedMixin` (`tenant_id` FK) across all tenant-owned tables with tenant filtering in every repository method (`nile-dental` and `nile-mart` run completely isolated on the same database).
- **Omnichannel Adapters & Zero-Tunnel Telegram (`backend/app/channels/`):**
  - Unified `ChannelAdapter` Protocol covering Web Chat, WhatsApp (Evolution API), Telegram (Webhook + built-in `TelegramPollingWorker` requiring no ngrok tunnel), Facebook Messenger (Meta HMAC-SHA256 + challenge handshake), and Generic REST webhooks—with safe simulation mode by default (`OUTBOUND_DELIVERY_ENABLED=false`).
- **n8n Automation Architecture (`n8n/workflows/`):**
  - Ships 16 modular, secret-free JSON workflow templates (`01_*.json` – `16_*.json`) validated by unit tests, plus live deployment patterns for 8 consolidated production workflows (omnichannel routing, unified booking/reschedule/cancel with `409` handling, hourly reminders/follow-ups, post-visit reviews, KB RAG sync, escalation alerts, daily 21:00 Cairo KPI report, and a shared `errorTrigger` handler).
- **Security & Observability (`backend/app/core/`):**
  - Stdlib salted `scrypt` password hashing, HS256 JWT tokens, 5-role RBAC (`owner`, `admin`, `doctor`, `receptionist`, `viewer`), immutable `audit_logs`, sliding-window rate limiting (`180 req/min`), webhook signature verification, DB-level message/booking idempotency, and PII/token-redacted JSON logging with `X-Correlation-ID`.

---

## Quick Start (Docker Compose)

Runs on an isolated `omnisupport_net` bridge network with non-conflicting host ports (`8000`, `5173`, `5433`, `6380`) so existing host `n8n` (`:80`) and `evolution_api` (`:8080`) services remain untouched.

```bash
cp .env.example .env
docker compose up -d --build
```

| Service | URL | Notes |
|---|---|---|
| **Clinic Manager Dashboard** | http://localhost:5173 | 12-page operational UI served via Nginx (`/api/` proxied to FastAPI) |
| **FastAPI OpenAPI / Swagger** | http://localhost:8000/docs | 11 v1 routers under `/api/v1` |
| **Readiness Probe** | http://localhost:8000/api/v1/ready | Verifies PostgreSQL + Redis + active LLM provider |
| **Host n8n UI** | http://localhost | Connects to backend via `http://host.docker.internal:8000` |

### Staff Authentication (`tenant_slug = nile-dental`)

Set `SEED_OWNER_PASSWORD`, `SEED_RECEPTION_PASSWORD`, and `SEED_DOCTOR_PASSWORD` in `.env` (or your cloud host's secret variables) to seed RBAC accounts on startup, or register users via `POST /api/v1/auth/register`. Never commit credentials to source control.

*(To enable live Gemini responses, set `GEMINI_API_KEY` in `.env` and recreate the backend container; without a key, the platform runs deterministically via `MockLLMProvider` and hash embeddings.)*

### Free Cloud Deployment (Render / Railway / Koyeb)

The repository includes a verified single-container multi-stage Dockerfile ([`infrastructure/hf_space/Dockerfile`](infrastructure/hf_space/Dockerfile)) that serves both the React Dashboard and FastAPI backend on `${PORT:-7860}` with auto-seeded SQLite (or external PostgreSQL via `DATABASE_URL`) plus a 1-click [`render.yaml`](render.yaml) Blueprint:

1. **Render (Free Docker Web Service — 1 Click):** Click **Deploy to Render** above (or go to [render.com/deploy](https://render.com/deploy?repo=https://github.com/anastamer872004/OmniSupport-Ai)), authorize your GitHub repo, optionally paste `GEMINI_API_KEY` (leave blank for deterministic mock mode), and click **Apply**.
2. **Koyeb / Railway:** Create a new Docker service pointing to `https://github.com/anastamer872004/OmniSupport-Ai` with Dockerfile path `infrastructure/hf_space/Dockerfile` and health check `/api/v1/health`.

---

## Project Structure

```text
├── backend/
│   ├── app/
│   │   ├── ai/              # 7-stage pipeline, guardrails, classifier, memory, Gemini/Mock, 16 clinic tools
│   │   ├── api/v1/          # 11 FastAPI routers (auth, clinic, appointments, crm, chat, webhooks, rag, ...)
│   │   ├── channels/        # WhatsApp, Telegram (+ local poller), Messenger, Generic adapters
│   │   ├── core/            # Settings, constants, exceptions, scrypt/JWT/RBAC, JSON logging, Cairo TZ
│   │   ├── database/        # AsyncSession manager, TenantScopedMixin, cross-dialect EmbeddingVector(256)
│   │   ├── models/          # 23 SQLAlchemy 2.0 ORM models
│   │   ├── rag/             # Chunking, Arabic normalizer, Matryoshka/Hash embeddings, BM25, RRF, reranker
│   │   ├── repositories/    # 10 tenant-scoped async repositories
│   │   ├── schemas/         # Pydantic v2 request/response DTOs
│   │   └── services/        # Appointment, CRM, Auth, MessageEngine, Analytics, Seed, EscalationNotifier
│   ├── migrations/          # 3 Alembic migrations (initial, pgvector RAG, clinic manager platform)
│   └── tests/               # Unit, integration, E2E, RAG eval gates, and n8n JSON validation tests
├── frontend/                # Clinic Manager Dashboard & Nginx reverse proxy (frontend/nginx.conf)
├── infrastructure/database/ # PostgreSQL pgvector initialization script
├── n8n/workflows/           # 16 modular importable Clinic Manager n8n workflow blueprints
├── docs/                    # Concise architecture/operations docs + docs/technical-deep-dive/ (17-part handbook)
└── docker-compose.yml       # Isolated 4-container stack (postgres, redis, backend, frontend)
```

---

## Technical Documentation

Start with the central engineering handbook in **`docs/technical-deep-dive/`** (17 verified, source-grounded guides covering every backend, database, AI, RAG, n8n, integration, security, and operational detail):

- **[Complete Technical Handbook](docs/technical-deep-dive/FULL_PROJECT_TECHNICAL_HANDBOOK.md)** — Master index & architectural reality sheet
- **[System Architecture](docs/technical-deep-dive/01_SYSTEM_ARCHITECTURE.md)** · **[Backend Engineering](docs/technical-deep-dive/02_BACKEND_ENGINEERING.md)** · **[Database Engineering (23 Tables)](docs/technical-deep-dive/03_DATABASE_ENGINEERING.md)**
- **[AI Agent Architecture](docs/technical-deep-dive/04_AI_AGENT_ARCHITECTURE.md)** · **[16 Agent Tools Reference](docs/technical-deep-dive/05_AGENT_TOOLS_DEEP_DIVE.md)** · **[Hybrid RAG & Memory](docs/technical-deep-dive/06_RAG_AND_MEMORY.md)**
- **[n8n Automation](docs/technical-deep-dive/07_N8N_AUTOMATION.md)** · **[Omnichannel Integrations](docs/technical-deep-dive/08_COMMUNICATION_INTEGRATIONS.md)** · **[Security & Multi-Tenancy](docs/technical-deep-dive/09_SECURITY_AND_MULTITENANCY.md)**
- **[Infrastructure & Deployment](docs/technical-deep-dive/10_INFRASTRUCTURE_AND_DEPLOYMENT.md)** · **[User Manual](docs/technical-deep-dive/11_APPLICATION_USER_MANUAL.md)** · **[12 End-to-End Scenarios](docs/technical-deep-dive/12_END_TO_END_SCENARIOS.md)** · **[Debugging & Testing](docs/technical-deep-dive/13_DEBUGGING_TESTING_MAINTENANCE.md)**
- **[Component Index](docs/technical-deep-dive/PROJECT_COMPONENT_INDEX.md)** · **[Feature Implementation Matrix](docs/technical-deep-dive/FEATURE_IMPLEMENTATION_MATRIX.md)** · **[Glossary](docs/technical-deep-dive/PROJECT_GLOSSARY.md)**

---

## Quality Verification

```bash
cd backend
pytest -q                 # 29 passed
ruff check app tests      # All checks passed
mypy app                  # 0 issues across 113 source files

cd ../frontend
npm run build             # TypeScript + Vite production bundle
```

---

## Production Hardening Roadmap (Honest Current Gaps)

Documented transparently in [FEATURE_IMPLEMENTATION_MATRIX.md](docs/technical-deep-dive/FEATURE_IMPLEMENTATION_MATRIX.md):
- Enforce JWT/RBAC (`require_permission`) + `X-Service-API-Key` across all operational endpoints (currently enforced on `/auth/me` and `PATCH /auth/users/{id}`) and add PostgreSQL Row-Level Security (RLS).
- Migrate `SlidingWindowRateLimiter` from process-local memory to `omnisupport_redis` (currently readiness-checked only).
- Push Hybrid RAG cosine (`<=>` HNSW) and `ts_rank_cd` (GIN) scoring into PostgreSQL SQL above ~1,000 chunks/tenant and add binary PDF extraction to `/knowledge/upload-text`.
- Add PostgreSQL `EXCLUDE USING gist` overlap constraint for same-millisecond partial-overlap concurrency and an outbound channel retry Dead Letter Queue (DLQ).
