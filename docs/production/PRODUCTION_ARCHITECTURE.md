# OmniClinic AI — Production Architecture & Conditional MLOps ADR

**Version:** 1.1.0  
**Scope:** Backend API, Multi-Tenant Data Layer, Redis Caching & Locking, 7-Stage AI Pipeline, Hybrid RAG, n8n Orchestration, Observability Stack, and Conditional MLOps Decisions.

---

## 1. End-to-End Production System Architecture

```mermaid
flowchart LR
    subgraph Channels["Omnichannel Clients"]
        WEB["Web Chat & Staff Dashboard"]
        WA["WhatsApp (Evolution API)"]
        TG["Telegram Bot API"]
        FB["Facebook Messenger (Meta Graph)"]
        WH["Generic REST Webhooks"]
    end

    subgraph Edge["FastAPI Production Runtime (uvicorn, non-root)"]
        MW["Observability & Security Middleware\n(Request/Corr ID, Security Headers,\nDistributed Rate Limit, 30s Timeout)"]
        AUTH["TenantAccessGuard\n(HS256 JWT + Tenant Binding + RBAC)"]
        ENG["UnifiedMessageEngine\n(Redis Idempotency Lock + Integrity Recovery)"]
        PIPE["SupportAIPipeline (7 Stages)\nGuardrails -> Classifier -> Memory/Rewrite\n-> 16 Clinic Tools -> Hybrid RAG\n-> Circuit-Broken Gemini -> Output Verifier"]
        SUP["BackgroundTaskSupervisor\n(Bounded Semaphore=32, Graceful Drain)"]
        METRICS["GET /metrics (Prometheus)"]
    end

    subgraph Data["Data & State Layer"]
        PG[("PostgreSQL 16 + pgvector\n23 Tenant-Scoped Tables\nAsync Pool 10+20")]
        RD[("Redis 7.4\nLua Rate Limit, Locks,\nTenant Profile/Service Cache")]
    end

    subgraph External["AI & Automation"]
        GEM["Google Gemini (google-genai)\nSemaphore=16, Retry+Jitter, CircuitBreaker\n-> MockLLMProvider Fallback"]
        N8N["n8n Workflows (8 Published)\nSSRF-Validated Webhooks"]
    end

    subgraph Obs["Observability Profile"]
        PROM["Prometheus v3.1 + Alerts"]
        GRAF["Grafana 11.4 Provisioned Dashboards"]
        OTEL["OpenTelemetry SDK\n(Optional OTLP HTTP Exporter)"]
    end

    WEB & WA & TG & FB & WH --> MW --> AUTH --> ENG --> PIPE
    ENG --> PG
    ENG <--> RD
    MW <--> RD
    PIPE --> PG
    PIPE --> GEM
    ENG --> SUP --> N8N
    N8N --> MW
    METRICS --> PROM --> GRAF
    Edge --> OTEL
```

---

## 2. Layered Monolith Boundaries

| Layer | Directory / Module | Single Responsibility |
| --- | --- | --- |
| **App Factory & Lifecycle** | `backend/app/main.py` | Creates stateless singletons on `app.state`, configures structured logging, OpenTelemetry, pooled DB/Redis/HTTP clients, and drains tasks on `SIGTERM`. |
| **Middleware & Cross-Cutting** | `backend/app/api/middleware.py` | Propagates `X-Request-ID` & `X-Correlation-ID`, enforces distributed rate limits, request timeout (`504`), security headers, OTel HTTP spans, and Prometheus HTTP metrics. |
| **API & Authorization** | `backend/app/api/v1/*.py`, `backend/app/api/dependencies.py` | Pydantic boundary validation, `authorize_tenant_access()` enforcing JWT-to-tenant binding and RBAC permissions, upload caps, and explicit cache invalidation. |
| **Domain Services** | `backend/app/services/` | Transactional orchestration (`UnifiedMessageEngine`, `AppointmentService`, `CRMService`, `AuthService`, `HealthService`, `EscalationWebhookNotifier`). |
| **AI & RAG Subsystems** | `backend/app/ai/`, `backend/app/rag/` | 7-stage `SupportAIPipeline`, inbound/indirect/output safety guards, 16 clinic tools, Arabic-normalized Hybrid RAG (`pgvector` + Okapi BM25 + RRF + `cross-signal-v2`), `Protocol`-based providers. |
| **Repositories & ORM** | `backend/app/repositories/`, `backend/app/models/` | Tenant-scoped SQLAlchemy 2.0 async persistence (`TenantScopedMixin`), Unit-of-Work flush-only discipline, Alembic migrations `0001..0003`. |
| **Resilience & State** | `backend/app/core/resilience.py`, `backend/app/core/redis_client.py` | `AsyncRetryPolicy` (exponential backoff + jitter), `CircuitBreaker`, `SSRFUrlValidator`, `BackgroundTaskSupervisor`, `RedisManager`, `DistributedRateLimiter`, `TenantCacheService`. |
| **Observability** | `backend/app/observability/` | Prometheus `MetricsRegistry` (`/metrics`) and `TracingConfigurator` (OpenTelemetry). |

---

## 3. AI Pipeline Tracing & Failure Isolation

```mermaid
sequenceDiagram
    participant C as Channel / User
    participant MW as Middleware
    participant ENG as UnifiedMessageEngine
    participant RD as Redis Lock
    participant AI as SupportAIPipeline
    participant RAG as HybridRAGRetriever
    participant CB as Gemini + CircuitBreaker
    participant SUP as BackgroundTaskSupervisor

    C->>MW: POST /api/v1/chat/messages
    MW->>RD: Lua INCR rate-limit check
    MW->>ENG: process_inbound (OTel Span)
    ENG->>RD: SET NX PX 30000 idempotency lock
    ENG->>AI: process()
    AI->>AI: 1. InputGuardrail (injection + PII)
    AI->>AI: 2. Dialect & Intent Classifier
    AI->>AI: 3. Memory & Query Rewriting
    AI->>AI: 4. Validated Tool Execution
    AI->>RAG: 5. Hybrid RAG (to_thread if >=32 chunks)
    AI->>AI: 5b. DocumentSafetySanitizer (indirect injection)
    alt Medical / Human Escalation
        AI-->>ENG: Pre-LLM Safe Handoff (0 tokens)
    else Grounded Generation
        AI->>CB: 6. Semaphore + Retry(jitter) + CircuitBreaker
        alt Gemini Open / Failed
            CB-->>AI: Fallback to MockLLMProvider
        end
        AI->>AI: 7. OutputSafetyVerifier (citations + clinical)
    end
    ENG->>RD: Release idempotency lock
    opt Escalated
        ENG->>SUP: dispatch_background(n8n webhook + SSRF check + retry)
    end
    ENG-->>C: 201 ChatTurnResponse + X-Ray Trace
```

---

## 4. Phase 11 — Conditional MLOps Tools Evaluation (ADR)

Every specialized MLOps tool was evaluated strictly against OmniClinic AI's real workload (hosted Gemini API + 256-dim embeddings + lightweight BM25/pgvector + n8n orchestration). None are adopted speculatively; each has an explicit trigger threshold:

| Tool | Real Workload Solved | Why Existing Stack Is Currently Sufficient | Operational Complexity & Resources | Decision | Concrete Adoption Trigger Criteria |
| --- | --- | --- | --- | --- | --- |
| **BentoML** | Packaging & autoscaling self-hosted ML model microservices | All LLM and embedding inference calls external `google-genai` API (with local deterministic fallback); zero self-hosted PyTorch models in serving path. | Additional serving cluster, container images, GPU/CPU autoscaling. | **Evaluated — Not Adopted** | Adopt only if deploying a self-hosted Arabic cross-encoder reranker or local LLM requiring dedicated batching/autoscaling. |
| **ONNX Runtime** | Low-latency CPU/GPU inference for exported neural networks | `CrossSignalReranker` and `OkapiBM25Scorer` are pure lightweight Python (<2 ms p95); no neural weights executed locally. | Extra native binary wheel, model export & quantization pipeline. | **Evaluated — Not Adopted** | Adopt if replacing `CrossSignalReranker` with a fine-tuned multilingual MiniLM/BGE cross-encoder requiring <25 ms CPU p95. |
| **TensorRT** | NVIDIA GPU FP16/INT8 kernel fusion for high-throughput neural serving | Zero NVIDIA GPUs in deployment target (Railway/Docker CPU runtime); Gemini runs remotely. | Strict CUDA/cuDNN/driver pinning; GPU instances (\$300+/mo). | **Evaluated — Not Adopted** | Adopt only if migrating to self-hosted GPU LLM serving at >50 concurrent tokens/s where API cost exceeds GPU hosting. |
| **MLflow** | Experiment tracking UI & binary model artifact registry | `ClinicEvaluationRunner` tracks all 12 config dimensions + per-slice JSON metrics in git (`clinic_baseline.json`) and CI artifacts with zero infra overhead. | Dedicated tracking server + artifact object store + metadata DB. | **Evaluated — Not Adopted** | Adopt when running >=20 weekly prompt/embedding/reranker experiments across multiple engineers requiring UI comparison. |
| **DVC** | Versioning multi-GB datasets & model checkpoints outside Git | Golden eval datasets (`dataset.py`, `clinic_dataset.py`) are <20 KB of non-sensitive text versioned directly in Git. | Remote S3/GCS bucket + `dvc pull` step in CI and dev onboarding. | **Evaluated — Not Adopted** | Adopt when evaluation corpora or fine-tuning datasets exceed 50 MB or include audio/medical imaging artifacts. |
| **Airflow** | Complex DAG scheduling for ETL & ML training pipelines | **n8n** already orchestrates all 8 clinic automation workflows (reminders, follow-ups, daily summaries, escalations) with webhook & cron triggers. | Scheduler, webserver, worker, metadata DB (heavy duplication of n8n). | **Evaluated — Not Adopted** | Adopt only if introducing multi-stage offline analytics warehouse ETL or periodic model fine-tuning DAGs. |
| **Optuna** | Automated Bayesian hyperparameter search | Retrieval weights (`RRF k=60`, `BM25 k1=1.5, b=0.75`, rerank threshold `0.24`) already achieve `1.00 Recall@3`, `1.00 MRR`, and `0.00` unanswerable FP on both benchmarks. | Optimization study DB + overfitting risk on small (<50 case) datasets. | **Evaluated — Not Adopted** | Adopt once labeled real-world query corpus exceeds 500+ annotated queries per dialect to tune reranker weights without overfitting. |
| **Celery / RabbitMQ / Kafka** | Distributed durable task queue / event streaming | `BackgroundTaskSupervisor` + n8n handle asynchronous escalation webhooks and scheduled follow-ups without extra broker operations. | Broker cluster, worker fleet, dead-letter queue ops. | **Evaluated — Not Adopted** | Adopt Redis Streams or Celery only when async job throughput exceeds 100 jobs/s or strict durable multi-hour retry semantics are required inside FastAPI. |
