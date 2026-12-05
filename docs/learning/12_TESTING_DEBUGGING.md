# 12 — Testing, Evals-as-Code & Debugging Playbook

> **Verified Test Baseline:** Running `backend\.venv\Scripts\pytest.exe -v` passes **`25 passed in 4.82s`** (0 failures) completely isolated on in-memory async SQLite—never mutating live PostgreSQL data or sending real outbound messages.

---

## 1. Testing Architecture (`backend/tests/conftest.py`)

OmniSupport AI separates fast deterministic unit checks from full-stack ASGI integration tests:
- **Unit Tests (`backend/tests/unit/`):** Test pure domain logic in milliseconds—Arabic normalization, prompt-injection & PII guardrails, dialect/intent classification, recursive chunking, Arabic BM25, query rewriting, IR metrics (`Recall@K`, `MRR`, `NDCG`), channel adapter parsers/HMAC, log redaction, and n8n workflow JSON governance.
- **Integration Tests (`backend/tests/integration/`):** Boot the real FastAPI app via `create_app(...)` and drive HTTP calls through `httpx.AsyncClient(transport=ASGITransport(app=app))` backed by `sqlite+aiosqlite:///:memory:` (`StaticPool`), pre-seeded with the full `nile-mart` demo tenant (4 orders + 10 policy documents).

### Deliberate Mocking Boundaries
1. **LLM Calls:** Replaced by deterministic `MockLLMProvider` (`$0` cost, reproducible assertions). In `test_ai_pipeline.py`, a custom `FailingLLMProvider` stub raises `LLMProviderError` to prove automatic fallback resilience.
2. **Embeddings:** Uses `DeterministicMultilingualEmbeddingProvider` (`256-dim`) so retrieval gates execute identically offline and in GitHub Actions.
3. **Outbound Channel Delivery:** Runs with `OUTBOUND_DELIVERY_ENABLED=false` (`simulated=True`), guaranteeing tests never send WhatsApp/Telegram/Messenger traffic to external APIs.

---

## 2. Complete Inventory of All 25 Verified Tests

| Test File | Count | Exact Behaviors Verified |
| :--- | :---: | :--- |
| `tests/unit/test_nlp_and_guardrails.py` | 5 | Arabic normalization & digit mapping (`١٠٠٢ → 1002`), EN+AR prompt-injection blocking, PII card/email redaction, `ar-EG`/`ar-MSA`/`en` dialect + intent + immediate escalation detection |
| `tests/unit/test_ai_pipeline.py` | 2 | Primary LLM failure recovery (`FailingLLMProvider -> MockLLMProvider`), and `ReturnEligibilityTool` (`NM-1002` eligible within 14 days vs. `NM-1003` expired at 25 days) |
| `tests/unit/test_rag_components.py` | 4 | `RecursiveTextChunker` overlap behavior, Arabic light prefix stemming + Okapi BM25, Egyptian Arabic follow-up expansion (`ContextualQueryRewriter`), and `IRMetricsCalculator` math |
| `tests/unit/test_channel_adapters.py` | 3 | WhatsApp (`fromMe` skip + `apikey` verify), Messenger (`HMAC-SHA256`, challenge handshake, `is_echo` skip), Telegram/Generic, `missing_config()`, and `LogRedactor` `/bot<token>` scrubbing |
| `tests/unit/test_n8n_workflows.py` | 1 | Validates all 3 files in `n8n/workflows/`: zero secrets, `active: false`, unique node IDs, `retryOnFail: true` on HTTP nodes, valid connection graphs |
| `tests/integration/test_api_vertical_slice.py` | 4 | `GET /api/v1/health` + `X-Correlation-ID` echo, Egyptian Arabic order tracking + **DB idempotency**, human escalation flow, and **cross-tenant isolation (`404`)** |
| `tests/integration/test_rag_and_eval_gates.py` | 3 | Knowledge CRUD + hybrid search + tenant isolation, cited chat replies + Tokyo off-topic auto-escalation, and **24-case CI Eval Quality Gates** |
| `tests/integration/test_webhooks_and_analytics.py` | 3 | `/channels` + WhatsApp webhook deduplication, Meta challenge + `401` on invalid HMAC signature, Telegram escalation → `/analytics/overview` → ticket resolution (`PATCH /escalations/{id}`) |

---

## 3. Daily Verification Commands (Windows PowerShell)

```powershell
# 1) Run the full 25-test suite
Set-Location backend
.\.venv\Scripts\pytest.exe -v

# 2) Run a targeted test file or keyword filter
.\.venv\Scripts\pytest.exe tests\unit\test_rag_components.py -v
.\.venv\Scripts\pytest.exe -k "idempotency" -v

# 3) Run the exact static analysis gates executed in GitHub Actions CI
.\.venv\Scripts\ruff.exe check app tests migrations
.\.venv\Scripts\mypy.exe app tests

# 4) Run the 24-case Multilingual RAG Ablation Benchmark
.\.venv\Scripts\python.exe -m app.evaluation.runner

# 5) Read-only live channel & service diagnostics inside Docker
docker exec omnisupport_backend python -m app.channels.setup_cli --check
```

---

## 4. Systematic Production Debugging Playbook

| Symptom | First Diagnostic Command / Check | Most Likely Root Cause & Fix |
| :--- | :--- | :--- |
| **`test_multilingual_eval_harness_meets_ci_quality_gates` fails** | Run `python -m app.evaluation.runner` | Inspect which exact metric regressed (`recall_at_3`, `mrr`, `unanswerable_false_positive_rate`, or `escalation_recall`) after recent keyword/reranker edits. |
| **`401 Unauthorized` on `/api/v1/webhooks/{channel}`** | Check request headers (`apikey`, `X-Hub-Signature-256`, `X-Telegram-Bot-Api-Secret-Token`) | Header missing, secret mismatch vs. `.env`, or proxy modified raw JSON body bytes before HMAC calculation. |
| **`502 Bad Gateway` on `http://localhost:5173/api/...`** | Run `docker ps` and `docker logs --tail 30 omnisupport_backend` | Backend still finishing `alembic upgrade head` startup, or crashed on bad `.env` config. (Stale Nginx IP is already prevented by `resolver 127.0.0.11`). |
| **Replies coming from `mock` instead of `gemini`** | Inspect `trace.provider` in X-Ray and run `docker logs omnisupport_backend \| Select-String "Primary LLM failed"` | Retired model (`404`), transient Google overload (`503`), quota exhausted (`429`), or blank `GEMINI_API_KEY`. |
| **Trace one specific user turn across concurrent logs** | Grab `X-Correlation-ID` from HTTP response headers | Filter structured logs: `docker logs omnisupport_backend \| Select-String "<correlation_id>"`. |

---

## 5. Interview Defense Notes

- **"How do you test AI quality reliably in CI if LLMs are non-deterministic and cost money?"**
  We test two layers deterministically: (1) our 24-case `EvaluationRunner` runs in CI using `DeterministicMultilingualEmbeddingProvider` + `MockLLMProvider` to enforce hard regression gates on `Recall@3`, `MRR`, `NDCG@3`, `Unanswerable FP Rate`, `Guardrail Block Rate`, and `Escalation Recall` at \$0 cost; (2) live Gemini behavior is verified through `AITrace` telemetry and interactive Knowledge Lab / X-Ray benchmarks.
- **"How do you prevent SQLite in-memory tests from silently breaking PostgreSQL `pgvector` models?"**
  `EmbeddingVector(256)` is a SQLAlchemy `TypeDecorator` that emits `pgvector.Vector(256)` on PostgreSQL and validated 256-float JSON on SQLite, letting all 25 unit/integration tests run in <5 seconds without Docker while keeping ORM models identical.
