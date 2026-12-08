# PART 12 — Debugging, Testing & Maintenance (`13_DEBUGGING_TESTING_MAINTENANCE.md`)

Operational troubleshooting playbook covering Docker JSON logs, PostgreSQL/Redis inspection, n8n execution auditing, AI/RAG/tool debugging, verified CI quality gates, and common failure resolutions.

---

## 1. Live System Inspection Commands (PowerShell)

### A. Structured JSON Logs & `X-Correlation-ID` Tracing
```powershell
# Tail last 80 structured JSON backend logs
docker logs omnisupport_backend --tail 80

# Filter every log line belonging to one specific failed HTTP request
docker logs omnisupport_backend 2>&1 | Select-String "<correlation-id>"
```

### B. PostgreSQL & Alembic Inspection (`omnisupport_postgres`)
```powershell
# Inspect latest 5 AI X-Ray traces (provider, model, dialect, intent, latency, cost)
docker exec omnisupport_postgres psql -U omnisupport -d omnisupport -c "SELECT created_at, provider, model, dialect, intent, confidence, escalated, total_latency_ms FROM ai_traces ORDER BY created_at DESC LIMIT 5;"

# Inspect latest 5 owner alerts (n8n reports, workflow errors, escalations)
docker exec omnisupport_postgres psql -U omnisupport -d omnisupport -c "SELECT created_at, category, severity, title FROM notifications ORDER BY created_at DESC LIMIT 5;"

# Verify active Alembic revision inside container
docker exec omnisupport_backend alembic current
```

### C. Redis & n8n Diagnostics
```powershell
# Verify Redis connectivity (currently used for /api/v1/ready health check only)
docker exec omnisupport_redis redis-cli ping    # Expected: PONG
docker exec omnisupport_redis redis-cli dbsize  # Expected today: (integer) 0
```
- **n8n Executions:** Open `http://localhost:80` → **Executions**, or inspect via n8n MCP (`search_workflow_executions` + `get_workflow_execution(includeData=true)`). Unhandled failures automatically trigger `Handle Clinic Workflow Errors & Alert Owner` (`7PHtSj5cqLretPnm`) and write a `critical` row to `notifications` (`category='n8n_workflow_error'`).

---

## 2. Targeted Subsystem Debugging

- **API Requests:** Use Swagger (`http://localhost:8000/docs`) and inspect `{"error", "detail"}` + `X-Correlation-ID`.
- **AI Tools:** Isolate any tool from Gemini via `POST /api/v1/clinic/tools/{tool_name}/execute?tenant_slug=nile-dental` to inspect Pydantic errors, DB output, and `latency_ms`.
- **Hybrid RAG:** Query `POST /api/v1/knowledge/search` across `dense`, `lexical`, `hybrid_rrf`, and `hybrid_rrf_rerank` modes to pinpoint whether recall dropped in embeddings, BM25 tokenization, or reranking.
- **Channel Integrations:** Call `GET /api/v1/channels` to inspect `live` vs `simulated` mode and `missing_config`. Confirm clinic webhook URLs explicitly include `?tenant_slug=nile-dental`.
- **Reading Common Stack Traces:**
  - `IntegrityError` on `uq_appointments_active_staff_slot` → double-booking guard worked (mapped to `409`).
  - `MissingGreenlet` → async attribute accessed after session expiration (prevented by `expire_on_commit=False`).
  - `LLMProviderError` → invalid `GEMINI_API_KEY`, rate limit, or model name; pipeline falls back to `MockLLMProvider`.

---

## 3. Verified Test Suite & Quality Gates (`backend/`)

All three engineering gates were executed directly against the current repository:

| Gate | Command (inside `backend/`) | Verified Result |
|---|---|---|
| **Pytest Suite** | `.venv\Scripts\pytest -q` | **`29 passed in 18.31s`** |
| **Ruff Lint** | `.venv\Scripts\ruff check app tests` | **`All checks passed!`** |
| **Mypy Strict Typing** | `.venv\Scripts\mypy app` | **`Success: no issues found in 113 source files`** |

### Test Architecture (`backend/tests/`)
- **`conftest.py`:** Provisions isolated SQLite in-memory (`StaticPool`), `MockLLMProvider`, `DeterministicHashEmbeddingProvider`, `app_env="test"` (bypasses rate limit), and `seed_on_startup=False`.
- **Unit (`tests/unit/`):** `test_ai_pipeline.py`, `test_nlp_and_guardrails.py`, `test_rag_components.py`, `test_channel_adapters.py`, `test_n8n_workflows.py` (validates all 16 JSON blueprints).
- **Integration / E2E (`tests/integration/`):** `test_api_vertical_slice.py`, `test_clinic_manager_e2e.py` (Auth/RBAC, Clinic CRUD, double-booking `409`, CRM, follow-ups, reviews, 16 tools, cross-tenant isolation), `test_rag_and_eval_gates.py` (Recall@K / MRR gates), `test_webhooks_and_analytics.py`.

---

## 4. Quick Troubleshooting Reference

| Failure Symptom | Root Cause | Fix |
|---|---|---|
| Replies come from `mock-multilingual-v1` | Blank `GEMINI_API_KEY`, `LLM_PROVIDER=mock`, or Gemini model error | Check `.env` and `docker logs omnisupport_backend` for `Primary LLM failed` |
| WhatsApp webhook responds as `nile-mart` | Missing `?tenant_slug=nile-dental` (default in `webhooks.py:68` is `nile-mart`) | Append `?tenant_slug=nile-dental` to webhook URL |
| n8n HTTP Request gets `ECONNREFUSED` | URL points to `localhost:8000` inside container | Use `http://host.docker.internal:8000` |
| AI stops replying to a patient | Conversation is in `escalated` takeover mode | Call `POST /api/v1/conversations/{id}/release` or click Release in Inbox |
| Booking returns `409 Conflict` | Overlapping active booking for that doctor | Query `GET /api/v1/appointments/availability` and choose an open slot |
| `GET /api/v1/ready` returns `503` | `omnisupport_postgres` or `omnisupport_redis` unhealthy | Run `docker compose up -d` and verify `docker compose ps` |
