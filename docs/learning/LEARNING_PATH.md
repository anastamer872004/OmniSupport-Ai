# OmniSupport AI — Personal Engineering Mastery Path (20 Lessons)

> A structured 20-lesson technical curriculum built **100% from this repository's real source code**. Designed for CS graduates preparing to explain, debug, extend, and defend OmniSupport AI in **AI Engineer**, **RAG Engineer**, and **Python Backend Engineer** interviews.

---

## Module 1: System Architecture & Backend Foundations (Lessons 1–7)

### Lesson 1 — Understanding the Complete OmniSupport AI System
- **Objectives:** Problem statement, user personas, why this is not a naive chatbot wrapper, and honest implemented vs. planned boundaries.
- **Files to Read:** `README.md`, `AGENTS.md`, [01_SYSTEM_ARCHITECTURE.md](./01_SYSTEM_ARCHITECTURE.md).
- **Hands-On Exercise:** Open `http://localhost:5173`, trigger all 6 demo scenarios in `ChatWorkbench`, and inspect the live `TraceXRayPanel`.
- **Interview Prompt:** *"Why did you build OmniSupport AI with FastAPI + n8n instead of building the entire system inside n8n?"*

### Lesson 2 — Component Topology & Cross-Service Data Flow
- **Objectives:** Trace HTTP, asyncpg TCP, HTTPS REST, and `host.docker.internal` hops across Frontend, FastAPI, PostgreSQL/pgvector, Redis, Gemini, Evolution API, and n8n.
- **Files to Read:** `docker-compose.yml`, `backend/app/main.py`, [01_SYSTEM_ARCHITECTURE.md](./01_SYSTEM_ARCHITECTURE.md).
- **Hands-On Exercise:** Sketch the path of a WhatsApp message from `evolution_api` (`:8080`) all the way to `omnisupport_postgres` (`:5433`).

### Lesson 3 — HTTP Request–Response Lifecycle, Middleware & Structured Logging
- **Objectives:** Understand `correlation_id_middleware` (`ContextVar`), `CORSMiddleware`, `LogRedactor`, and unified exception handlers (`404`/`403`/`500`).
- **Files to Read:** `backend/app/main.py`, `backend/app/core/logging.py`, `backend/app/core/exceptions.py`.
- **Debug Lab:** Send a request with header `X-Correlation-ID: trace-demo-1` and grep for it in `docker logs omnisupport_backend`.

### Lesson 4 — FastAPI Application Factory, Lifespan & Dependency Injection
- **Objectives:** Master `create_app(...)`, `lifespan` startup/shutdown hooks, and singleton vs. request-scoped `Depends(get_db_session)`.
- **Files to Read:** `backend/app/main.py`, `backend/app/api/dependencies.py`, `backend/app/api/v1/router.py`.
- **Common Pitfall:** Never share a single `AsyncSession` across concurrent async HTTP requests.

### Lesson 5 — Multi-Tenant Database Design, Async SQLAlchemy & Alembic
- **Objectives:** Study all 9 tables, `TenantScopedMixin`, portable `EmbeddingVector(256)`, and migrations `0001` & `0002`.
- **Files to Read:** `backend/app/database/*.py`, `backend/app/models/*.py`, `backend/migrations/versions/*.py`, [09_DATABASE_DESIGN.md](./09_DATABASE_DESIGN.md).
- **Interview Prompt:** *"How do you enforce multi-tenant data isolation at both the schema and application layers?"*

### Lesson 6 — Message Normalization & Webhook Idempotency
- **Objectives:** Understand `NormalizedInboundMessage`, DB constraint `uq_message_tenant_channel_external_id`, and why duplicate webhooks return `200 OK` without re-sending outbound replies.
- **Files to Read:** `backend/app/schemas/message.py`, `backend/app/services/message_engine.py`.
- **Hands-On Exercise:** Trace `test_egyptian_arabic_order_tracking_and_idempotency` in `backend/tests/integration/test_api_vertical_slice.py`.

### Lesson 7 — Repository Pattern & Atomic Transaction Boundaries
- **Objectives:** Separate SQL data access (`repositories/`) from business orchestration & atomic commits (`services/`).
- **Files to Read:** `backend/app/repositories/*.py`, `backend/app/services/message_engine.py`, [02_BACKEND_DEEP_DIVE.md](./02_BACKEND_DEEP_DIVE.md).
- **Check Question:** Why do repositories call `await session.flush()` instead of `await session.commit()`?

---

## Module 2: Core AI Engineering & Hybrid RAG (Lessons 8–12)

### Lesson 8 — `LLMProvider` Abstraction, `google-genai` & Multi-Model Fallback
- **Objectives:** Protocol-based DI, `asyncio.to_thread` + `wait_for(20s)`, `GEMINI_FALLBACK_MODELS`, `MockLLMProvider`, and FinOps USD cost accounting.
- **Files to Read:** `backend/app/ai/protocols.py`, `backend/app/ai/providers/*.py`, [03_AI_ENGINEERING.md](./03_AI_ENGINEERING.md).
- **Interview Prompt:** *"What happens in your backend if Gemini returns `503` or times out during peak traffic?"*

### Lesson 9 — Prompt Engineering, Input Guardrails & Egyptian Arabic NLP
- **Objectives:** `SYSTEM_PROMPT`, `ArabicTextNormalizer` (`١٠٠١ → 1001`), EN/AR prompt-injection blocking (`0 tokens`), PII redaction, and `DialectAndIntentClassifier`.
- **Files to Read:** `backend/app/ai/{text_normalizer,guardrails,classifier,pipeline}.py`.
- **Hands-On Exercise:** Trigger the Prompt Injection card in the UI and verify `guardrail_flagged=True`, `prompt_tokens=0`, and `$0` cost.

### Lesson 10 — Deterministic Routed Tool Calling vs. Autonomous ReAct Agents
- **Objectives:** Understand trade-offs between open-ended ReAct loops and deterministic tool routing; trace `OrderLookupTool` and `ReturnEligibilityTool`.
- **Files to Read:** `backend/app/ai/tools.py`, `backend/app/ai/pipeline.py`, [03_AI_ENGINEERING.md](./03_AI_ENGINEERING.md).
- **Interview Prompt:** *"Why choose deterministic routed tool calling over an autonomous ReAct agent for e-commerce support?"*

### Lesson 11 — Hybrid RAG (`pgvector` + Arabic BM25 + RRF + `CrossSignalReranker`)
- **Objectives:** `550/80` recursive chunking, `256-dim` Matryoshka embeddings, Arabic light prefix stemming, Okapi BM25, RRF ($k=60$), and the `0.24` anti-hallucination cutoff.
- **Files to Read:** `backend/app/rag/*.py`, [04_RAG_DEEP_DIVE.md](./04_RAG_DEEP_DIVE.md).
- **Hands-On Exercise:** Run `python -m app.evaluation.runner` and compare `Unanswerable FP Rate` between `dense_only` (`1.00`) and `hybrid_rrf_rerank` (`0.00`).

### Lesson 12 — Conversation Memory & Contextual Query Rewriting
- **Objectives:** Bounded sliding window (`12` turns / `6000` chars) paired with `ContextualQueryRewriter` for elliptic Egyptian Arabic follow-ups (*"طب وبكام ده؟"*).
- **Files to Read:** `backend/app/ai/memory.py`, `backend/app/rag/query_rewriter.py`, [10_END_TO_END_FLOWS.md](./10_END_TO_END_FLOWS.md).
- **Check Question:** Why must `prior_messages` be queried *before* inserting the current inbound user message?

---

## Module 3: Automation, Channels, Frontend & Production Readiness (Lessons 13–20)

### Lesson 13 — n8n Automation & Post-Commit Escalation Webhooks
- **Objectives:** Master the 3 exported workflows (`01`..`03`), non-blocking `EscalationWebhookNotifier`, and CI workflow JSON governance.
- **Files to Read:** `n8n/workflows/*.json`, `backend/app/services/escalation_notifier.py`, [05_N8N_AUTOMATION.md](./05_N8N_AUTOMATION.md).

### Lesson 14 — WhatsApp Integration via Evolution API
- **Objectives:** `messages.upsert`, `fromMe` echo-loop and `@g.us` group filtering, `apikey` verification, and `setup_cli.py --register-evolution`.
- **Files to Read:** `backend/app/channels/whatsapp_adapter.py`, `backend/app/channels/setup_cli.py`, [06_COMMUNICATION_CHANNELS.md](./06_COMMUNICATION_CHANNELS.md).

### Lesson 15 — Facebook Messenger & Telegram (HMAC Webhooks vs. Long-Polling)
- **Objectives:** Raw-body `HMAC-SHA256` verification, Meta challenge handshake, and zero-tunnel `TelegramPollingWorker`.
- **Files to Read:** `backend/app/channels/{messenger_adapter,telegram_adapter,telegram_poller}.py`, [06_COMMUNICATION_CHANNELS.md](./06_COMMUNICATION_CHANNELS.md).

### Lesson 16 — React 19 + TypeScript AI X-Ray Console
- **Objectives:** `OmniSupportApiClient`, lifting trace state in `App.tsx`, inline citation pills, and the 3-tab Operations workflow.
- **Files to Read:** `frontend/src/App.tsx`, `frontend/src/components/*.tsx`, [07_FRONTEND_DEEP_DIVE.md](./07_FRONTEND_DEEP_DIVE.md).

### Lesson 17 — Docker Isolation, Multi-Stage Builds & Nginx Dynamic DNS
- **Objectives:** Layer caching, non-root `appuser`, `resolver 127.0.0.11`, and `localhost` vs. service name vs. `host.docker.internal`.
- **Files to Read:** `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, [08_DOCKER_DEVOPS.md](./08_DOCKER_DEVOPS.md).

### Lesson 18 — Security Hardening, Secret Redaction & Honest Security Gaps
- **Objectives:** Review implemented defenses (`hmac.compare_digest`, `LogRedactor`, `InputGuardrail`) alongside missing production controls (JWT/RBAC, Redis rate limiting, order ownership checks).
- **Files to Read:** `backend/app/core/logging.py`, `backend/app/ai/guardrails.py`, [13_TECHNICAL_REVIEW.md](./13_TECHNICAL_REVIEW.md).

### Lesson 19 — Automated Testing & Evals-as-Code
- **Objectives:** Unit vs. ASGI integration testing, `StaticPool` in-memory SQLite, `FailingLLMProvider`, and CI retrieval/pipeline quality gates.
- **Files to Read:** `backend/tests/**/*.py`, `backend/app/evaluation/*.py`, [12_TESTING_DEBUGGING.md](./12_TESTING_DEBUGGING.md).

### Lesson 20 — CI/CD, Observability & Senior-Level Interview Defense
- **Objectives:** Walk through `.github/workflows/ci.yml`, `/api/v1/analytics/overview`, and rehearse defending architectural trade-offs and the prioritized roadmap from [13_TECHNICAL_REVIEW.md](./13_TECHNICAL_REVIEW.md).
- **Files to Read:** `.github/workflows/ci.yml`, `backend/app/services/analytics_service.py`, [13_TECHNICAL_REVIEW.md](./13_TECHNICAL_REVIEW.md).
