# ClinicFlow / OmniClinic AI — Complete Technical Handbook (`FULL_PROJECT_TECHNICAL_HANDBOOK.md`)

> **Central Engineering Reference:** Master index and executive architecture blueprint linking all 12 technical deep-dive parts, component index, glossary, and verified feature matrix inside `docs/technical-deep-dive/`. Every file path, ORM table (**23 tables**), v1 router (**11 routers**), AI tool (**16 clinic + 2 legacy**), live n8n workflow (**8 published active workflows**), and test result (**29 passed**, `ruff` clean, `mypy` 0 issues across 113 files) has been verified directly against the running codebase and live n8n MCP instance.

---

## 1. Complete Documentation Map (`docs/technical-deep-dive/`)

| Section | Document | Scope |
|---|---|---|
| **PART 1** | [`01_SYSTEM_ARCHITECTURE.md`](./01_SYSTEM_ARCHITECTURE.md) | Layered Monolith + Hybrid n8n, App Factory, Lifespan, `app.state`, DI, Config, Mermaid topology |
| **PART 2** | [`02_BACKEND_ENGINEERING.md`](./02_BACKEND_ENGINEERING.md) | FastAPI, 11 v1 Routers, Pydantic v2, Services, 10 Repos, Middleware, `AsyncSession`, Exception Handling |
| **PART 3** | [`03_DATABASE_ENGINEERING.md`](./03_DATABASE_ENGINEERING.md) | All **23 real tables**, columns, constraints, `uq_appointments_active_staff_slot`, 3 Migrations, ER diagram, `pgvector` |
| **PART 4A** | [`04_AI_AGENT_ARCHITECTURE.md`](./04_AI_AGENT_ARCHITECTURE.md) | 7-stage `SupportAIPipeline.process()`, Guardrails, Classifier, Deterministic Tool Routing, Pre-LLM Safety Gate, Gemini FinOps + Mock |
| **PART 4B** | [`05_AGENT_TOOLS_DEEP_DIVE.md`](./05_AGENT_TOOLS_DEEP_DIVE.md) | All **16 Clinic Tools + 2 Legacy Tools** individually documented (file, class, Pydantic Args, DB ops, errors, callers) |
| **PART 5** | [`06_RAG_AND_MEMORY.md`](./06_RAG_AND_MEMORY.md) | Full document trace in Hybrid RAG (550/80 chunking, Arabic normalization, Matryoshka 256d, Cosine, BM25, RRF, Rerank) + Two-Tier Memory |
| **PART 6** | [`07_N8N_AUTOMATION.md`](./07_N8N_AUTOMATION.md) | Exact diff: 16 local JSON templates vs **8 live published n8n workflows**, node expressions, 409/502 handling, live runs `#619–#630` |
| **PART 7** | [`08_COMMUNICATION_INTEGRATIONS.md`](./08_COMMUNICATION_INTEGRATIONS.md) | WhatsApp Evolution API, Telegram Webhook + Polling, Messenger Meta HMAC/Challenge, Generic REST, Web Chat |
| **PART 8** | [`09_SECURITY_AND_MULTITENANCY.md`](./09_SECURITY_AND_MULTITENANCY.md) | Multi-Tenancy, `scrypt`, HS256 JWT, 5 RBAC Roles, `audit_logs`, PII masking, Rate Limiting, Idempotency, Hardening Matrix |
| **PART 9** | [`10_INFRASTRUCTURE_AND_DEPLOYMENT.md`](./10_INFRASTRUCTURE_AND_DEPLOYMENT.md) | Docker Compose (`omnisupport_net`), `backend/Dockerfile`, Postgres/Redis, Nginx `/api/` proxy, host n8n connectivity, Backups |
| **PART 10** | [`11_APPLICATION_USER_MANUAL.md`](./11_APPLICATION_USER_MANUAL.md) | Owner / Receptionist / Doctor operational manual mapped to exact backend APIs & DB effects |
| **PART 11** | [`12_END_TO_END_SCENARIOS.md`](./12_END_TO_END_SCENARIOS.md) | All 12 end-to-end NileSmile scenarios traced across APIs, AI stages, tools, PostgreSQL, and n8n |
| **PART 12** | [`13_DEBUGGING_TESTING_MAINTENANCE.md`](./13_DEBUGGING_TESTING_MAINTENANCE.md) | Docker logs, `psql`, `redis-cli`, n8n executions, tool/RAG debugging, `pytest`/`ruff`/`mypy`, Troubleshooting table |
| **Ref A** | [`PROJECT_GLOSSARY.md`](./PROJECT_GLOSSARY.md) | Practical engineering & AI terminology glossary mapped to real codebase symbols |
| **Ref B** | [`PROJECT_COMPONENT_INDEX.md`](./PROJECT_COMPONENT_INDEX.md) | Complete module-to-responsibility-to-caller engineering map |
| **Ref C** | [`FEATURE_IMPLEMENTATION_MATRIX.md`](./FEATURE_IMPLEMENTATION_MATRIX.md) | Strict classification: Implemented & Verified / Implemented (Unverified Externally) / Partial / Not Implemented |

---

## 2. One-Page System Mental Model

```mermaid
flowchart LR
    subgraph Ingress["1. Ingress"]
        C1["Dashboard / Web Chat\n(Nginx :5173 -> /api/)"]
        C2["WhatsApp / Telegram / Messenger\n(Webhooks + TG Poller)"]
        C3["Host n8n (:80)\n8 Published Active Workflows"]
    end

    subgraph Core["2. FastAPI Core (:8000)"]
        M["Middleware\n(180/min RateLimit + CorrelationID)"]
        R["11 v1 Routers\n(Pydantic v2 + DI)"]
        S["UnifiedMessageEngine +\nDomain Services"]
        P["SupportAIPipeline\n(7 Stages + 16 Tools + Hybrid RAG)"]
        DBR["10 Tenant-Scoped\nAsync Repositories"]
    end

    subgraph Data["3. Data & AI"]
        PG[("PostgreSQL 16 + pgvector\n23 Tables (:5433)")]
        RD[("Redis 7 (:6380)\nReadiness PING Only")]
        LLM["Google Gemini API\n+ Mock Fallback"]
    end

    C1 & C2 & C3 --> M --> R --> S --> DBR --> PG
    S --> P --> LLM
    P --> DBR
    S -. "Async Escalation" .-> C3
    R -. "PING" .-> RD
```

---

## 3. Seven Non-Negotiable Architectural Realities

1. **Deterministic Read-Tool Routing (Not ReAct Write Loop):** `SupportAIPipeline._execute_tools()` auto-runs 6 read-only clinic tools by intent; the 10 write tools run via `POST /api/v1/clinic/tools/{name}/execute` and n8n—preventing hallucinated DB mutations.
2. **Pre-LLM Clinical Safety Short-Circuit (`pipeline.py:128`):** Medical/prescription queries (`MEDICAL_CLINICAL`) escalate **before** calling Gemini (**0 tokens**, 100% deterministic).
3. **23 Verified PostgreSQL Tables:** All tenant-owned tables inherit `TenantScopedMixin`, and `appointments` enforces double-booking safety via overlap queries + partial unique index `uq_appointments_active_staff_slot`.
4. **Python-Side Hybrid RAG Scoring:** Active tenant chunks load into Python for Cosine + BM25 + RRF + Reranking (for SQLite test parity); migrate to SQL `<=>` HNSW + `ts_rank_cd` GIN above ~1,000 chunks/tenant.
5. **Redis Is Readiness-Only Today:** `omnisupport_redis` answers `PING` on `/api/v1/ready`, while `SlidingWindowRateLimiter` runs in-memory and conversation memory queries PostgreSQL directly.
6. **Production Security Hardening Needed:** JWT/RBAC currently guards `/auth/me` and `PATCH /auth/users/{id}`; operational routes remain open by `tenant_slug` for n8n/demo convenience and require JWT + `X-Service-API-Key` + PostgreSQL RLS before public deployment.
7. **Live n8n Runs 8 Consolidated Active Workflows:** Replaces the 16 inactive disk JSON templates; hourly reminders (`qrZ3hzdIb14ulHNz`) verified running automatically (`Exec #625–#630`, all `success`), and all 7 operational flows bind global error handler `7PHtSj5cqLretPnm`.

```powershell
# One-Minute Live Verification
Invoke-RestMethod "http://localhost:8000/api/v1/ready" | ConvertTo-Json
Invoke-RestMethod "http://localhost:8000/api/v1/channels" | Select-Object channel, mode, webhook_path
```
