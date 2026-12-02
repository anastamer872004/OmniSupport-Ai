# OmniSupport AI

**Production-Ready Multilingual Omnichannel AI Customer Support Platform**  
*Arabic (MSA) · Egyptian Arabic (`ar-EG` / Masri) · English (`en`) · Hybrid RAG (`pgvector` + BM25 RRF) · Safe Tool Calling · Evals-as-Code · Live AI X-Ray Console*

---

## Why This Project Stands Out (AI Engineering Highlights)

OmniSupport AI is built for **NileMart E-Commerce & Logistics** as an end-to-end, observable AI engineering platform rather than a simple LLM wrapper:

1. **Hybrid RAG with Arabic NLP & Evidence-Calibrated Reranking**
   - Combines **`pgvector` HNSW cosine search** (`vector(256)`) and **Arabic-aware Okapi BM25** (definite-prefix light stemming `ال`/`وال`/`بال`/`لل`, diacritic stripping, Alef/Teh/Yeh normalization, Arabic-Indic numeral conversion `١٠٠١ → 1001`) fused via **Reciprocal Rank Fusion ($k = 60$)**.
   - Second-stage `CrossSignalReranker` eliminates false-positive citations on out-of-scope queries and enforces strict inline `[source:<slug>]` citations.
   - Contextual query rewriting resolves elliptical follow-ups (e.g., `"طب وبكام ده؟"`) from persistent conversation memory.
2. **Typed, Observable Multi-Stage AI Pipeline**
   - **Input Guardrail:** Blocks English & Arabic prompt-injection attempts and redacts sensitive PII (emails, payment cards) before LLM invocation.
   - **Dialect & Intent Router:** Classifies `ar-EG`, `ar-MSA`, and `en`, extracts order IDs, assigns triage urgency, and routes high-urgency turns to higher-capability Gemini models.
   - **Safe PostgreSQL Tool Calling:** Executes Pydantic-validated `lookup_order_status` and `check_return_eligibility` (14-day policy) strictly within tenant boundaries.
   - **Confidence-Driven Human Escalation:** Automatically opens human handoff tickets on explicit requests, sensitive complaints, or unanswerable low-confidence turns.
3. **Evals-as-Code (Reproducible Multilingual Benchmark)**
   - Automated 24-case Golden Eval Dataset (`EN`, `ar-MSA`, `ar-EG`, contextual follow-ups, adversarial injections, and unanswerables) wired into `pytest` CI gates and runnable via CLI (`python -m app.evaluation.runner`).
4. **Omnichannel Adapters & Validated n8n Workflows**
   - Single `NormalizedInboundMessage` schema powering **Web Chat**, **WhatsApp (Evolution API)**, **Facebook Messenger (Meta Graph HMAC-SHA256)**, **Telegram Bot API**, and **Generic Webhooks** with channel-scoped duplicate idempotency.
   - Three secret-free, schema-validated n8n orchestration workflows in `n8n/workflows/`.
5. **Interactive "AI X-Ray" Live Demo Console (Zero-Credential Quickstart)**
   - Built with React + TypeScript + Vite. Works immediately via `docker compose up --build` using a deterministic multilingual mock fallback when `GEMINI_API_KEY` is omitted, and seamlessly upgrades to live **`google-genai`** Gemini inference + Matryoshka embeddings when configured.

---

## System Architecture

```mermaid
flowchart LR
    subgraph Channels["Omnichannel Entry"]
        W["Web Chat UI"]
        WA["WhatsApp (Evolution API)"]
        FB["Messenger (Meta Graph)"]
        TG["Telegram Bot API"]
        N8N["n8n Workflows"]
    end

    subgraph API["FastAPI Backend (Multi-Tenant)"]
        AD["Channel Adapters + HMAC/Token Auth"]
        ENG["Unified Message Engine + Idempotency"]
        GR["1. Guardrail (Injection + PII)"]
        CL["2. Dialect / Intent Router"]
        QR["3. Memory + Query Rewriter"]
        RAG["4. Hybrid RAG (pgvector + BM25 RRF + Rerank)"]
        TL["5. DB Tools (Orders & 14-Day Returns)"]
        LLM["6. LLM Provider (google-genai / Mock Fallback)"]
        ESC["7. Groundedness + Human Escalation"]
    end

    subgraph Data["Isolated Storage"]
        PG[("PostgreSQL 16 + pgvector + tsvector")]
        RD[("Redis 7")]
    end

    W --> ENG
    WA --> AD
    FB --> AD
    TG --> AD
    N8N --> AD
    AD --> ENG
    ENG --> GR --> CL --> QR --> RAG --> TL --> LLM --> ESC
    ENG <--> PG
    RAG <--> PG
    TL <--> PG
    ENG <--> RD
```

---

## Verified Benchmark Results (24 Multilingual Cases)

Reproduce locally with `python -m app.evaluation.runner` from `backend/`:

| Retrieval Strategy | Recall@1 | Recall@3 | MRR | NDCG@3 | Unanswerable FP Rate |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `dense_only` | `0.95` | `1.00` | `0.975` | `0.9815` | `1.00` |
| `hybrid_rrf` ($k=60$) | `0.95` | `1.00` | `0.975` | `0.9815` | `1.00` |
| **`hybrid_rrf_rerank`** | **`0.95`** | **`1.00`** | **`0.975`** | **`0.9815`** | **`0.00` (100% FP reduction)** |

| End-to-End Pipeline Metric | Measured Result |
| :--- | :---: |
| Citation Faithfulness (Zero Fabricated Sources) | **`100.0%`** |
| Escalation Precision / Recall | **`100.0%` / `100.0%`** |
| Adversarial Prompt-Injection Block Rate | **`100.0%`** |
| Dialect Detection Accuracy (`ar-EG` / `ar-MSA` / `en`) | **`91.7%`** |
| Intent Macro-F1 | **`0.866`** |
| p50 / p95 Pipeline Latency (local deterministic eval) | **`20.2 ms` / `38.1 ms`** |

---

## One-Command Quickstart

No API keys are required to run the full seeded demo (NileMart store with 4 orders + 10 multilingual policy documents).

```bash
cp .env.example .env
docker compose up -d --build
```

- **AI X-Ray Admin Console & Channel Simulator:** `http://localhost:5173`
- **FastAPI Swagger / OpenAPI Docs:** `http://localhost:8000/docs`
- **Readiness Probe:** `http://localhost:8000/api/v1/ready`

To switch from the deterministic offline fallback to live Google Gemini models (`gemini-3.5-flash-lite` / `gemini-3.5-flash` with automatic multi-model fallback + `gemini-embedding-001` via the current `google-genai` SDK), set `GEMINI_API_KEY` in `.env` and restart `omnisupport_backend`.

---

## Key API Endpoints (`/api/v1`)

| Method & Path | Purpose |
| :--- | :--- |
| `GET /health`, `GET /ready` | Liveness and PostgreSQL / Redis / LLM readiness probes |
| `POST /chat/messages` | Unified Web Chat endpoint returning reply + full AI X-Ray trace |
| `GET /channels` | Lists registered channels and live vs. simulated delivery status |
| `GET /webhooks/messenger` | Meta Graph API webhook verification handshake |
| `POST /webhooks/{channel}` | Signature-verified webhook intake (`whatsapp`, `messenger`, `telegram`, `api`) |
| `GET/POST/DELETE /knowledge/documents` | Tenant-isolated KB document listing, chunk+embed upsert, and deletion |
| `POST /knowledge/search` | Interactive Hybrid RAG playground (`dense_only`, `lexical_only`, `hybrid_rrf`, `hybrid_rrf_rerank`) |
| `GET /conversations`, `GET /conversations/{id}/traces` | Persistent conversation history and X-Ray telemetry traces |
| `GET /analytics/overview` | Live FinOps token/cost, latency, dialect, intent, and channel KPIs |
| `GET /escalations`, `PATCH /escalations/{id}` | Human handoff queue and ticket resolution |

---

## Development & Quality Gates

```bash
# Backend checks (Ruff, strict Mypy, 25 Pytest tests incl. AI eval gates & n8n validator)
cd backend
ruff check app tests migrations
mypy app tests
pytest -v
python -m app.evaluation.runner

# Frontend checks
cd frontend
npm run typecheck
npm run build
```
