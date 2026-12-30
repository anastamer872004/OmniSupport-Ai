# OmniClinic AI — Production Incident Response Runbook

## 1. Severity Classification

| Severity | Definition | Target Ack | Examples |
| --- | --- | --- | --- |
| **SEV-1 (Critical)** | Complete outage, data isolation breach, or clinical safety failure | < 15 min | `/api/v1/ready` returning `503` (DB unreachable), 5xx > 5%, suspected cross-tenant leak, unsafe medical response. |
| **SEV-2 (High)** | Degraded primary capability with fallback active | < 30 min | `AiProviderOutage` (Gemini circuit breaker OPEN; running on `MockLLMProvider`), p95 latency > 2.5s, webhook delivery failures. |
| **SEV-3 (Medium)** | Non-critical subsystem degraded | < 4 hours | `RedisUnreachable` (local fallback active), elevated Gemini retries, single n8n follow-up failure. |

---

## 2. Immediate Triage Checklist (First 5 Minutes)

1. **Check Liveness & Readiness:**
   ```bash
   curl -sS http://localhost:8000/api/v1/health
   curl -sS http://localhost:8000/api/v1/ready
   ```
2. **Inspect Prometheus Metrics & Alerts:**
   Check `http://localhost:9090/alerts` and `GET /metrics` for:
   - `omniclinic_circuit_breaker_state` (`2` = OPEN)
   - `omniclinic_db_pool_connections` (`checked_out` / `overflow`)
   - `omniclinic_redis_healthy` (`0` = degraded)
   - `omniclinic_http_requests_in_flight` & `omniclinic_worker_tasks_active`
3. **Trace by Correlation ID:**
   Filter structured JSON logs by `X-Correlation-ID` or `X-Request-ID` returned in the failing response header.

---

## 3. Scenario-Specific Failure & Recovery Procedures

### A. Gemini LLM Outage / 429 Quota Exhaustion (`AiProviderOutage`)
- **Automatic Behavior:** `GeminiLLMProvider` retries transient 429/503/timeout errors with exponential backoff + jitter, steps through `GEMINI_FALLBACK_MODELS`, opens `gemini_llm` `CircuitBreaker` after 5 consecutive failures, and fast-fails to `MockLLMProvider` so patient chats stay online without 20s stalls.
- **Operator Action:** Verify Gemini API key/quota, confirm `omniclinic_ai_provider_requests_total{outcome="circuit_open"}`, wait 30s recovery probe (HALF_OPEN) or rotate key / adjust `GEMINI_FAST_MODEL`.

### B. Redis Outage (`RedisUnreachable`)
- **Automatic Behavior:** `RedisManager` marks health `0` (`GET /ready` reports `"status": "degraded"` while still returning `200` if PostgreSQL is healthy). `DistributedRateLimiter` transparently fails over to LRU-bounded local memory (`max_memory_keys=10,000`), and `TenantCacheService` bypasses cache directly to PostgreSQL.
- **Operator Action:** Inspect `docker logs omnisupport_redis`, check memory usage (`maxmemory 256mb`), restart `omnisupport_redis` if hung.

### C. PostgreSQL Saturation or Outage (`DatabasePoolExhausted`)
- **Automatic Behavior:** `/api/v1/ready` returns `503 Service Unavailable` so load balancers stop routing traffic; `DatabaseSessionManager` rolls back failed sessions cleanly.
- **Operator Action:** Check slow queries (`pg_stat_activity`), verify pool sizing (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`), ensure no unindexed full-table scans, and follow `BACKUP_AND_RECOVERY.md` if corruption occurred.

### D. n8n Escalation Webhook Failure
- **Automatic Behavior:** Escalations are **always persisted in PostgreSQL first** (`escalations` table + `conversations.status = 'escalated'`), then dispatched asynchronously via `BackgroundTaskSupervisor` with `X-Idempotency-Key`, SSRF check, retry+jitter, and circuit breaker. Patient chat replies never fail because n8n is down.
- **Operator Action:** Review open escalations in the Clinic Dashboard (`GET /api/v1/escalations?status=open`), fix n8n workflow/connectivity, and replay unnotified tickets manually.

### E. Suspected Security / Multi-Tenant Incident
1. Confirm `ENFORCE_AUTH=true` and `APP_ENV=production` are set.
2. Rotate `JWT_SECRET` immediately (invalidates all active tokens globally) and inspect `GET /api/v1/auth/audit-logs`.
3. Verify webhook secrets (`META_APP_SECRET`, `TELEGRAM_WEBHOOK_SECRET`, `EVOLUTION_API_KEY`, `GENERIC_WEBHOOK_SECRET`).
4. Never paste raw patient messages, phone numbers, or tokens into external issue trackers.
