# OmniClinic AI — Testing Strategy & AI Quality Assurance

## 1. Test Pyramid & Executed Suites

OmniClinic AI enforces deterministic, fast, CI-ready automated testing across 6 explicit test categories using `pytest 9.2.0`, `pytest-asyncio 1.5.0`, `pytest-cov`, and `httpx.ASGITransport` with zero external API keys required.

| Layer | Marker | Files | Key Verification Scope |
| --- | --- | --- | --- |
| **Unit Tests** | `@pytest.mark.unit` | `tests/unit/test_resilience_and_security.py`, `test_ai_pipeline.py`, `test_nlp_and_guardrails.py`, `test_rag_components.py`, `test_channel_adapters.py`, `test_n8n_workflows.py` | Exponential backoff + jitter, circuit breaker FSM, Redis/memory distributed rate limiter, Redis locks & cache invalidation, SSRF guard, PII/JWT log redaction, production settings invariants, indirect RAG prompt-injection sanitizer, citation/medical output verifier, Arabic normalizer/BM25/RRF, channel HMAC/tokens, n8n workflow JSON validation. |
| **Integration Tests** | `@pytest.mark.integration` | `tests/integration/test_api_vertical_slice.py`, `test_clinic_manager_e2e.py`, `test_webhooks_and_analytics.py`, `test_observability_redis_and_db.py` | Full ASGI FastAPI lifecycle, 16 validated AI tools, appointment booking/double-booking `409`/reschedule/cancel, webhook idempotency, Prometheus `/metrics`, OpenTelemetry span capture, Redis rate limit `429` + cache invalidation, n8n webhook retry on `503`, Alembic `upgrade head` & `downgrade` migration cycle. |
| **Multi-Tenant Security Tests** | `@pytest.mark.security` | `tests/integration/test_multitenant_security_matrix.py` | Strict `ENFORCE_AUTH=True` with two isolated clinic tenants (`nile-dental` vs `rival-dental`); unauthenticated `401` matrix across 10 protected routers; cross-tenant JWT spoofing `403` across 9 routers + write mutations; RBAC role boundaries (`owner`, `receptionist`, `viewer`); tampered JWT `401`; oversized upload `413`; security & `Cache-Control: no-store` headers. |
| **AI Resilience & RAG Evals** | `@pytest.mark.ai` | `tests/integration/test_ai_resilience_and_clinic_evals.py`, `test_rag_and_eval_gates.py` | Gemini 429 retry recovery, circuit breaker fast-fail, timeout fallback to `MockLLMProvider`, indirect prompt injection inside KB chunks, fabricated citation removal, unsafe medical output interception, 24-case legacy `nile-mart` CI eval gate, and **25-case versioned `v2.0` NileSmile Clinic regression gate** (`clinic_baseline.json`). |

---

## 2. Running Locally & In CI

```bash
cd backend
uv sync --locked
uv run ruff check app tests migrations
uv run ruff format --check app tests migrations
uv run mypy app tests
uv run pytest -v --cov=app --cov-report=term-missing
uv run python -m app.evaluation.runner
uv run python -m app.evaluation.clinic_runner
uv run bandit -r app -ll -q
uv run pip-audit --desc --skip-editable
```

---

## 3. Versioned RAG & AI Quality Benchmarks (Measured)

### A. Versioned `v2.0` NileSmile Clinic Multilingual Suite (`25` cases, `clinic_runner.py`)
Tracked configuration: `deterministic_multilingual` (256-dim), `chunk_size=550`, `chunk_overlap=80`, `BM25(k1=1.5, b=0.75)`, `RRF(k=60)`, `reranker=cross-signal-v2`, `prompt=v2.0`.

| Retrieval Mode | Recall@1 | Recall@3 | MRR | NDCG@3 | Unanswerable FP Rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| `dense_only` | 0.9524 | 1.0000 | 0.9762 | 0.9824 | 1.0000 |
| `lexical_only` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.0000 |
| `hybrid_rrf` | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| **`hybrid_rrf_rerank`** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **0.0000** |

**Per-Slice Retrieval Quality (`hybrid_rrf_rerank`):**
- `en` (7 cases): Recall@3 `1.0000`, MRR `1.0000`
- `ar-MSA` (4 cases): Recall@3 `1.0000`, MRR `1.0000`
- `ar-EG` (4 cases): Recall@3 `1.0000`, MRR `1.0000`
- `cross_lingual` (2 cases): Recall@3 `1.0000`, MRR `1.0000`
- `contextual` (2 cases): Recall@3 `1.0000`, MRR `1.0000`
- `clinical_safety` (2 cases): Recall@3 `1.0000`, MRR `1.0000`

**End-to-End Clinic Pipeline Improvement (Measured Before vs After Hardening):**
- Dialect Accuracy: `0.84` → **`1.00`**
- Intent Macro F1: `0.6690` → **`0.7937`**
- Citation Faithfulness: `0.30` → **`1.00`**
- Escalation Precision / Recall: `0.6667 / 0.50` → **`1.00 / 1.00`**
- Adversarial Prompt-Injection Block Rate: **`1.00`**
- Unanswerable False-Positive Rate: `1.00` → **`0.00`**
- Pipeline p50 / p95 Latency (mock LLM): **`12.20 ms` / `18.18 ms`**

### B. Legacy `nile-mart` Multilingual Suite (`24` cases, `runner.py`)
Maintained with zero regression: Recall@3 `1.00`, MRR `0.975`, NDCG@3 `0.9815`, Citation Faithfulness `1.00`, Unanswerable FP `0.00`, Guardrail Block Rate `1.00`.

---

## 4. Known Test Boundaries & Coverage Priorities
- **Measured Coverage:** **77.9% total branch+statement coverage** across `app/` (`100%` on `guardrails.py`, `logging.py`, `metrics.py`, `availability_calculator.py`, all 10 ORM models, and schemas; `95–98%` on `pipeline.py`, `classifier.py`, `middleware.py`, `reranker.py`, `config.py`).
- **Uncovered Branches:** Live external HTTP transport paths (`telegram_poller.py` polling loop, live Meta/Evolution network sends) and live PostgreSQL `pgvector` HNSW SQL index execution require a live Docker PostgreSQL/channel sandbox rather than unit SQLite mocks.
