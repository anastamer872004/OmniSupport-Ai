# OmniClinic AI — Production Engineering & MLOps Changelog

**Release:** `v1.1.0` (Production Readiness Transformation)  
**Date:** 2026-12-29

---

## Summary of Production Upgrades

### Phase 0 — Baseline Audit
- Created [PRODUCTION_READINESS_AUDIT.md](./PRODUCTION_READINESS_AUDIT.md) auditing 18 production domains against actual source paths with explicit status classification (`IMPLEMENTED` / `PARTIALLY IMPLEMENTED` / `MISSING`) and prioritized remediation plan.

### Phase 1 — Reproducible Python Environment (`uv`, Ruff, Mypy)
- Migrated `backend/pyproject.toml` to `uv` with committed lockfile `backend/uv.lock` while maintaining PEP 621 compatibility.
- Separated runtime dependencies, optional `otlp` exporter extra, and `dev` tooling (`pytest 9.2.0`, `pytest-asyncio 1.5.0`, `pytest-cov`, `ruff`, `mypy`, `locust`, `bandit`, `pip-audit`).
- Upgraded `pytest` (`8.4.2 -> 9.2.0`) and `pytest-asyncio` (`0.26.0 -> 1.5.0`) after `pip-audit` detected `PYSEC-2026-1845` in `pytest 8.4.2`, bringing known CVEs to **0**.
- Enforced `ruff check`, `ruff format --check`, and `mypy --strict` across all 139+ backend & test modules.

### Phase 2 — Comprehensive Test Suite
- Expanded test suite from **29** to **47** passing tests with **77.9% total branch+statement coverage** (`100%` on `guardrails.py`, `logging.py`, `metrics.py`, `availability_calculator.py`, schemas, and models).
- Added dedicated suites:
  - `backend/tests/unit/test_resilience_and_security.py`
  - `backend/tests/integration/test_multitenant_security_matrix.py`
  - `backend/tests/integration/test_ai_resilience_and_clinic_evals.py`
  - `backend/tests/integration/test_observability_redis_and_db.py`
  - `backend/tests/fakes.py`
- Fixed real migration bugs uncovered by the Alembic upgrade/downgrade cycle test:
  - `backend/migrations/env.py` now imports all 10 ORM model modules and honors explicit `sqlalchemy.url` / `DATABASE_URL`.
  - `backend/migrations/versions/0002_rag_knowledge_base.py` is dialect-aware (full `pgvector` HNSW + GIN FTS on PostgreSQL, `JSON` parity on SQLite).
  - `backend/migrations/versions/0003_clinic_manager_platform.py` drops `customers` indexes before dropping columns in `downgrade()`.

### Phase 3 & 4 — Async Performance, Redis & Distributed Reliability
- Created `backend/app/core/resilience.py`: `AsyncRetryPolicy` (bounded exponential backoff + jitter), `CircuitBreaker` FSM, `SSRFUrlValidator`, and `BackgroundTaskSupervisor` (bounded concurrency + graceful shutdown drain).
- Created `backend/app/core/redis_client.py`: pooled `RedisManager`, Redis Lua `DistributedRateLimiter` with LRU-bounded memory fallback (`max_memory_keys=10,000`) + `Retry-After`/`X-RateLimit-*` headers, distributed idempotency locks (`SET NX PX` + Lua token-checked release), and `TenantCacheService` with explicit invalidation on clinic profile/service mutations.
- Eliminated N+1 queries in `AppointmentService.list_enriched()` and `CRMService.list_customers()` / `list_followups()` / `list_reviews()` and extracted `AvailabilitySlotCalculator`.
- Offloaded CPU-bound `hashlib.scrypt` password hashing/verification in `AuthService` to `asyncio.to_thread()` after Locust load tests exposed event-loop starvation under concurrent login spikes.
- Offloaded CPU-bound Hybrid RAG scoring in `HybridRAGRetriever` via `asyncio.to_thread()` above 32 chunks, added explicit PostgreSQL connection pool tuning + SQLite WAL mode in `DatabaseSessionManager`, added shared pooled `httpx.AsyncClient`, added `REQUEST_TIMEOUT_SECONDS` (`504`), and moved n8n escalation webhooks off the chat critical path.

### Phase 5 — Security & Healthcare Privacy Hardening
- Implemented `authorize_tenant_access()` in `backend/app/api/dependencies.py` and wired it across all operational routers (`auth`, `clinic`, `appointments`, `crm`, `knowledge`, `conversations`, `workflows`, `analytics`), enforcing strict JWT-to-tenant binding (`403 tenant_isolation_violation`) whenever a Bearer token is supplied and mandatory JWT + RBAC in production (`APP_ENV=production` or `ENFORCE_AUTH=true`).
- Added production startup invariants refusing weak/default `JWT_SECRET` and wildcard CORS `*`.
- Added security headers middleware (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, and `Cache-Control: no-store` on `/auth`, `/customers`, `/conversations`), upload size limit (`413`), SSRF URL guard, and enhanced `LogRedactor` (Bearer JWTs + Egyptian 14-digit national IDs).
- Documented full review in [SECURITY_REVIEW.md](./SECURITY_REVIEW.md).

### Phase 6 — Observability & Monitoring
- Created `backend/app/observability/metrics.py` exposing 17 Prometheus metrics at `GET /metrics`.
- Created `backend/app/observability/tracing.py` configuring OpenTelemetry distributed tracing across HTTP, `UnifiedMessageEngine`, `SupportAIPipeline`, RAG, LLM, DB, and webhooks.
- Added provisioned Prometheus scrape config, 7 alerting rules, and a 7-panel Grafana dashboard under `infrastructure/observability/`.
- Documented stack in [OBSERVABILITY_GUIDE.md](./OBSERVABILITY_GUIDE.md).

### Phase 7 — AI / RAG Production Quality
- Added `DocumentSafetySanitizer` (indirect prompt-injection guard on retrieved chunks) and `OutputSafetyVerifier` (fabricated citation stripping + unsafe medical dosage interception).
- Extracted `backend/app/rag/concept_lexicon.py` with dental clinic bilingual concept bridges, added clinic intent-category affinity in `CrossSignalReranker`, and fixed classifier edge cases (`infection control`, `مواعيد عمل`, out-of-domain bookings, Egyptian markers).
- Created versioned `v2.0` 25-case NileSmile Clinic multilingual evaluation suite (`clinic_dataset.py`, `clinic_runner.py`, `clinic_baseline.json`) tracking 12 experiment config fields and 6 language/safety slices.

### Phase 8, 9, 10, 11 & 12 — Load Testing, Docker, CI/CD, MLOps ADR & Runbooks
- Built `backend/loadtests/locustfile.py` covering all 9 scenarios and executed live local headless benchmarks recorded in [LOAD_TESTING.md](./LOAD_TESTING.md).
- Hardened `backend/Dockerfile` (pinned Python 3.12.11-slim multi-stage `uv` build, non-root `appuser`, `HEALTHCHECK`, `SIGTERM` drain), added `backend/.dockerignore`, `docker-compose.prod.yml` (with `observability` profile), and PostgreSQL backup/restore scripts under `infrastructure/scripts/`.
- Upgraded `.github/workflows/ci.yml` (`uv`, format check, coverage, both RAG evals, `bandit`, `pip-audit`, Docker smoke test) and added `.github/workflows/release.yml`.
- Completed all 10 production engineering documents in `docs/production/`.
