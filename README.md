# OmniClinic AI — Production Multi-Tenant Omnichannel AI Clinic Platform (`v1.1.0`)

> **Production-Hardened AI Engineering & MLOps Platform** — A multi-tenant, multilingual (**Egyptian Arabic `ar-EG`, Modern Standard Arabic `ar-MSA`, and English `en`**) omnichannel AI customer support and clinic operations backend. Built around **NileSmile Dental Clinic (`nile-dental`)** as its flagship template while preserving full backward compatibility for e-commerce (`nile-mart`).

[![Python 3.12 · uv](https://img.shields.io/badge/Python-3.12%20(uv)-3776AB?logo=python&logoColor=white)](backend/pyproject.toml)
[![FastAPI Async](https://img.shields.io/badge/FastAPI-Async-009688?logo=fastapi&logoColor=white)](backend/app/main.py)
[![PostgreSQL 16 + pgvector](https://img.shields.io/badge/PostgreSQL%2016-pgvector-336791?logo=postgresql&logoColor=white)](docker-compose.yml)
[![Redis 7](https://img.shields.io/badge/Redis%207-Rate%20Limit%20%26%20Locks-DC382D?logo=redis&logoColor=white)](backend/app/core/redis_client.py)
[![OpenTelemetry + Prometheus](https://img.shields.io/badge/Observability-OTel%20%2B%20Prometheus-E6522C?logo=prometheus&logoColor=white)](infrastructure/observability)
[![Tests](https://img.shields.io/badge/Pytest-54%20Passed%20(78.9%25%20Cov)-2EA44F)](docs/production/FINAL_TEST_REPORT.md)
[![Typing](https://img.shields.io/badge/Mypy-0%20Issues%20(142%20Files)-blue)](backend/pyproject.toml)
[![Security](https://img.shields.io/badge/Security-0%20CVEs%20%C2%B7%200%20Bandit-brightgreen)](docs/production/SECURITY_REVIEW.md)

[![Live App on Hugging Face](https://img.shields.io/badge/🤗%20Hugging%20Face-Live%20Space-FFD21E?logoColor=black)](https://huggingface.co/spaces/AnasTamer/OmniClinic-AI)
[![Live API on Railway](https://img.shields.io/badge/Railway-Live%20Production-0B0D0E?logo=railway&logoColor=white)](https://omniclinic-app-production.up.railway.app)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/anastamer872004/OmniSupport-Ai)

---

## Live Demo & Production URLs

| Surface | Live URL | Description |
|---|---|---|
| **Hugging Face Space Page** | https://huggingface.co/spaces/AnasTamer/OmniClinic-AI | Public Space hosting the live Clinic Manager Dashboard |
| **Direct Hugging Face App** | https://anastamer-omniclinic-ai.static.hf.space | Fullscreen interactive Clinic Dashboard connected to the live Railway API |
| **Railway Live Full App & API** | https://omniclinic-app-production.up.railway.app | Production FastAPI + AI Pipeline + Hybrid RAG + Dashboard deployment |
| **Live OpenAPI / Swagger Docs** | https://omniclinic-app-production.up.railway.app/docs | Interactive API explorer for all 11 v1 routers and 16 clinic tools |
| **Live Health & Readiness** | https://omniclinic-app-production.up.railway.app/api/v1/health | Real-time liveness (`/health`), readiness (`/ready`), and Prometheus (`/metrics`) |

> **Authentication:** Configure initial clinic staff passwords via environment variables (`SEED_OWNER_PASSWORD`, `SEED_RECEPTION_PASSWORD`, `SEED_DOCTOR_PASSWORD`) or create staff accounts via `POST /api/v1/auth/register`. Never commit credentials or secrets to source control.

---

## System Architecture

OmniClinic AI uses a **Modular Layered Monolith (FastAPI)** paired with **Redis 7** (atomic Lua rate limits, tenant cache, distributed idempotency locks), **OpenTelemetry + Prometheus/Grafana** telemetry, and **n8n** external workflow orchestration—delivering ACID scheduling in PostgreSQL alongside resilient visual automation.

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
        MW["Middleware: OTel Spans + Prometheus + Redis Lua Rate Limit + Timeout/500 Guard"]
        API["11 v1 API Routers (/api/v1/*) + Strict JWT/RBAC + Pydantic v2"]
        ENG["UnifiedMessageEngine (Redis Lock + DB Idempotency + Handoff)"]
        AI["SupportAIPipeline (7 Stages + Indirect-RAG Guardrail + Circuit Breaker)"]
        RAG["Hybrid RAG (256-dim Dense + Arabic BM25 + RRF + cross-signal-v2 Reranker)"]
        TOOLS["16 Clinic Tools + 2 Legacy Tools (Pydantic Validated)"]
        REPOS["10 Tenant-Scoped Async Repositories (O(1) Batch Hydration)"]
    end

    subgraph Infra["Isolated Docker Stack (omnisupport_net)"]
        PG[("PostgreSQL 16 + pgvector (:5433)\n23 Tables")]
        RD[("Redis 7 (:6380)\nLua Rate Limit · Cache · Locks")]
        GEM["Google Gemini API (google-genai)\nRetry/Jitter + Circuit Breaker + Mock Fallback"]
        OBS["Prometheus (:9090) + Grafana (:3001)\n7 Alert Rules · OTel Tracing"]
        N8N["Host n8n (:80)\n8 Live Workflows (16 Templates)"]
    end

    WC & GA & WA & TG & MS --> API --> MW --> ENG --> AI
    AI --> RAG & TOOLS --> REPOS --> PG
    AI --> GEM
    MW & ENG --> RD
    MW -. "/metrics & OTel" .-> OBS
    ENG -. "SSRF-Validated Retry + CB POST" .-> N8N
    N8N -- "REST Calls (host.docker.internal:8000)" --> API
```

---

## Verified Production Engineering & AI Highlights (`v1.1.0`)

- **7-Stage Observable AI Pipeline (`backend/app/ai/pipeline.py`):**
  - EN/AR direct & **indirect-RAG prompt-injection guardrails** + pre-LLM PII redaction.
  - Deterministic `ar-EG` / `ar-MSA` / `en` dialect & 19-intent classifier with pre-LLM **clinical safety escalation** (zero hallucinated diagnoses or prescriptions).
  - Bounded sliding-window memory (`12` msgs / `6,000` chars) + contextual query rewriting + **16 Pydantic-validated clinic tools**.
  - **FinOps Gemini model tiering** backed by bounded retries with exponential jitter, `CircuitBreaker` state transitions, and deterministic `MockLLMProvider` fallback.
- **Hybrid RAG & Versioned Evals-as-Code (`backend/app/rag/`, `backend/app/evaluation/`):**
  - 256-dim `gemini-embedding-001` (with offline deterministic hash fallback) + Arabic light-stemmed Okapi BM25 fused via RRF (`k=60`) and `cross-signal-v2` reranking with strict `[source:<slug>]` citations.
  - **25-case Clinic v2.0 regression suite (`clinic_runner.py`):** **`1.00 Recall@1`, `1.00 Recall@3`, `1.00 MRR`, `1.00 NDCG@3`, `100% Citation Faithfulness`, `0.00` unanswerable FP**, `1.00` dialect accuracy.
  - **24-case legacy multilingual suite (`runner.py`):** `1.00 Recall@3`, `0.975 MRR`, `0.9815 NDCG@3`, `100% Faithfulness`, `0.00` unanswerable FP.
- **Performance & 5-Profile Locust Load Verification ([LOAD_TESTING.md](docs/production/LOAD_TESTING.md)):**
  - Replaced N+1 appointment/CRM hydration with **O(1) batch loading**: **`136 -> 4` SQL queries (`-97.1%`, `~20×` faster)**.
  - Offloaded CPU-heavy `hashlib.scrypt` via `asyncio.to_thread()` to prevent event-loop starvation under login bursts.
  - Verified across **5 Locust profiles (`1u` baseline -> `10u` -> `25u` -> `50u` spike -> `75u` stress)**: **`3,974` requests, `0` failures (`0.00%`)**, peak **`58.94 RPS`**, and `GET /api/v1/health` p50 steady at **`5–7 ms`** throughout.
- **Multi-Tenant Security, Reliability & Observability ([SECURITY_REVIEW.md](docs/production/SECURITY_REVIEW.md)):**
  - **23 PostgreSQL tables** with mandatory `TenantScopedMixin`, strict JWT/5-role RBAC across all routers, cross-tenant JWT (`403`) & UUID IDOR (`404`) isolation, `X-Idempotency-Key` booking dedup, partial unique index blocking double-booking (`409`), 4-channel webhook signature enforcement, SSRF URL validation, `512 KB` upload cap (`413`), and PII/secret log redaction.
  - **OpenTelemetry** parent-child span propagation (`http -> message_engine -> ai_pipeline -> rag`), **Prometheus `/metrics`**, 7 alert rules ([alerts.yml](infrastructure/observability/prometheus/alerts.yml)), and provisioned Grafana dashboard ([omniclinic_overview.json](infrastructure/observability/grafana/provisioning/dashboards/omniclinic_overview.json)).
  - Locked `uv` environment (`backend/uv.lock`): **`54/54 pytest` (`78.9%` coverage)**, **`0` Ruff issues**, **`0` Mypy issues across `142` files**, **`0` Bandit Medium/High findings**, **`0` CVEs (`pip-audit`)**.

---

## Quick Start (Docker Compose)

Runs on an isolated `omnisupport_net` bridge network (`8000`, `5173`, `5433`, `6380`) so existing host `n8n` (`:80`) and `evolution_api` (`:8080`) services remain untouched.

```bash
cp .env.example .env

# Local development stack (Postgres 16 + Redis 7 + FastAPI + React Dashboard)
docker compose up -d --build

# Production-hardened stack + Prometheus (:9090) & Grafana (:3001)
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile observability up -d --build
```

| Service | URL | Notes |
|---|---|---|
| **Clinic Manager Dashboard** | http://localhost:5173 | 12-page operational UI served via Nginx (`/api/` proxied to FastAPI) |
| **FastAPI OpenAPI / Swagger** | http://localhost:8000/docs | 11 v1 routers under `/api/v1` |
| **Readiness & Metrics** | http://localhost:8000/api/v1/ready | Readiness (`/ready`) & Prometheus scrape (`/metrics`) |
| **Grafana / Prometheus** | http://localhost:3001 · `:9090` | Provisioned overview dashboard & 7 alert rules (`--profile observability`) |

### Free Cloud Deployment (Render / Railway / Koyeb)

Uses the verified single-container multi-stage Dockerfile ([`infrastructure/hf_space/Dockerfile`](infrastructure/hf_space/Dockerfile)) and 1-click [`render.yaml`](render.yaml) Blueprint (explicit CORS origins + generated `JWT_SECRET`).

---

## Project Structure

```text
├── .github/workflows/       # CI quality/security/eval/docker gates (ci.yml) + release pipeline (release.yml)
├── backend/
│   ├── app/
│   │   ├── ai/              # 7-stage pipeline, EN/AR & RAG guardrails, classifier, memory, Gemini/Mock, 16 tools
│   │   ├── api/             # Unified middleware (OTel, Prom, Redis Lua limit, timeout/500) + 11 v1 routers
│   │   ├── channels/        # WhatsApp, Telegram (+ local poller), Messenger, Generic adapters
│   │   ├── core/            # Settings invariants, scrypt/JWT/RBAC, Redis client, retry/CB resilience, JSON logging
│   │   ├── database/        # AsyncSession pool metrics, TenantScopedMixin, cross-dialect EmbeddingVector(256)
│   │   ├── evaluation/      # Legacy 24-case & versioned Clinic v2.0 25-case RAG/pipeline regression runners
│   │   ├── models/          # 23 SQLAlchemy 2.0 ORM models
│   │   ├── observability/   # OpenTelemetry tracing configurator + Prometheus metrics registry
│   │   ├── rag/             # Chunking, Arabic stemmer, concept lexicon, embeddings, BM25, RRF, cross-signal-v2
│   │   ├── repositories/    # 10 tenant-scoped async repositories
│   │   ├── schemas/         # Pydantic v2 request/response DTOs
│   │   └── services/        # Appointment (O(1) batch), CRM, Auth (to_thread scrypt), MessageEngine, Escalation
│   ├── loadtests/           # Locust 9-scenario load-testing suite (locustfile.py)
│   ├── migrations/          # 3 dialect-safe Alembic migrations
│   ├── tests/               # 54 unit, integration, security, observability, AI/RAG, and QA verification tests
│   ├── pyproject.toml       # uv-managed dependencies + strict Ruff/Mypy/Pytest configuration
│   └── uv.lock              # Locked reproducible environment (0 CVEs)
├── frontend/                # Clinic Manager Dashboard & Nginx reverse proxy
├── infrastructure/          # Database init, Prometheus/Grafana observability stack, PG backup/restore scripts, HF Docker
├── n8n/workflows/           # 16 modular importable Clinic Manager n8n workflow blueprints
├── docs/
│   ├── production/          # 11 Production Readiness, QA Verification, Load Testing, Security & Ops docs
│   └── technical-deep-dive/ # 17-part source-grounded engineering handbook
├── docker-compose.yml       # Isolated 4-container development stack
└── docker-compose.prod.yml  # Hardened production & observability overlay
```

---

## Documentation

### Production Engineering & QA Verification (`docs/production/`)
- **[Final Production Readiness Test Report](docs/production/FINAL_TEST_REPORT.md)** — Complete QA ledger (PASS / FAIL / BLOCKED) & honest readiness verdict
- **[Production Readiness Audit](docs/production/PRODUCTION_READINESS_AUDIT.md)** · **[Security Review](docs/production/SECURITY_REVIEW.md)** · **[Load Testing Report](docs/production/LOAD_TESTING.md)**
- **[Production Architecture](docs/production/PRODUCTION_ARCHITECTURE.md)** · **[Observability Guide](docs/production/OBSERVABILITY_GUIDE.md)** · **[Deployment Guide](docs/production/DEPLOYMENT_GUIDE.md)**
- **[Testing Strategy](docs/production/TESTING_STRATEGY.md)** · **[Backup & Recovery](docs/production/BACKUP_AND_RECOVERY.md)** · **[Incident Response](docs/production/INCIDENT_RESPONSE.md)** · **[Changelog](docs/production/PRODUCTION_CHANGELOG.md)**

### Architecture & Operations Handbook (`docs/technical-deep-dive/`)
- **[Complete Technical Handbook](docs/technical-deep-dive/FULL_PROJECT_TECHNICAL_HANDBOOK.md)** — 17-part deep dive covering Backend, Database (23 Tables), AI Agent, 16 Tools, Hybrid RAG, n8n, Integrations, Security, User Manual, and 12 End-to-End Scenarios.

---

## Quality & Security Verification (`uv`)

```bash
cd backend
uv sync --locked                                   # Reproducible locked install (110 packages)
uv run ruff check . && uv run ruff format --check . # Lint + format (147 files)
uv run mypy .                                      # 0 issues across 142 source files
uv run pytest -v --cov=app                         # 54 passed, 78.9% branch+statement coverage
uv run bandit -r app -ll                           # 0 Medium/High findings
uv run pip-audit --desc --skip-editable            # 0 known vulnerabilities
uv run python -m app.evaluation.clinic_runner      # 25-case Clinic v2.0 RAG eval (Recall@3=1.00, MRR=1.00)

cd ../frontend
npm run typecheck && npm run build                 # TypeScript + Vite production bundle
```

---

## Remaining Production Hardening Roadmap (Honest Current Boundaries)

Tracked transparently in [FINAL_TEST_REPORT.md](docs/production/FINAL_TEST_REPORT.md):
- Execute live container runtime verification (Docker build, PostgreSQL 16 + `pgvector` HNSW migrations, live Redis 7 Lua, live Grafana UI) on a Docker-enabled host / CI runner.
- Add PostgreSQL Row-Level Security (RLS) policies alongside repository-level tenant filtering and a Redis JWT `jti` revocation blocklist.
- Push Hybrid RAG cosine (`<=>` HNSW) and `ts_rank_cd` (GIN) scoring into PostgreSQL SQL above ~2,000 chunks/tenant and add binary PDF extraction.
- Expand integration test coverage on secondary management routes (`workflows.py`, `telegram_poller.py`, `crm_service.py`).
