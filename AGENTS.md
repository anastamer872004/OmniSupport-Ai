# OmniSupport AI — Permanent Engineering Rules

## 1. Project Identity
- **Product:** OmniSupport AI — Production-Ready Multilingual Omnichannel AI Customer Support Platform (E-Commerce & Logistics domain: NileMart demo store).
- **Languages:** Arabic (MSA), Egyptian Arabic (`ar-EG` / Masri), and English (`en`), including code-switching.
- **Channels:** Web Chat, WhatsApp (Evolution API), Facebook Messenger (Meta Graph API), Telegram Bot API, and Generic Webhook/REST adapters via one normalized message schema.

## 2. Core AI Engineering Architecture
- **Provider Abstraction:** Use `Protocol`-based interfaces for `LLMProvider`, `EmbeddingProvider`, `Reranker`, and `ChannelAdapter`. Use the current `google-genai` SDK (never deprecated `google-generativeai`) with a deterministic `MockLLMProvider` fallback so `docker compose up` works with zero external credentials.
- **AI Processing Pipeline:** Typed, observable multi-stage pipeline:
  1. Input Guardrail (prompt-injection check + PII redaction)
  2. Dialect & Language Detection (`ar-EG`, `ar-MSA`, `en`) + Structured Intent/Urgency Classification
  3. Contextual Query Rewriting from persistent conversation memory
  4. Hybrid RAG Retrieval (`pgvector` dense + PostgreSQL `tsvector`/BM25 fused via Reciprocal Rank Fusion) + Reranking + Arabic normalization + strict inline citations
  5. Safe Tool Calling (order lookup, return eligibility, ticket creation) with Pydantic input validation
  6. Confidence & Groundedness Check driving automatic Human Escalation
  7. Per-stage Telemetry (latency ms, token usage, estimated USD cost, full X-Ray trace payload)
- **Evals-as-Code:** Maintain a reproducible multilingual evaluation dataset (EN / MSA / ar-EG / adversarial / unanswerable) measuring Recall@K, MRR, NDCG, Faithfulness, Intent F1, Escalation Precision, latency, and cost.

## 3. Code Quality & OOP Standards
- Keep every source file under 400 lines (hard cap 500) and functions under 30–40 lines.
- Single Responsibility Principle: dedicated classes/protocols per concern, composition over inheritance, dependency injection.
- No hardcoded secrets, no `print()` in production code (use structured logging), validate all inputs at boundaries.
- Every milestone must pass `pytest`, `ruff check`, and `mypy`.

## 4. Protected Local Infrastructure & Safety
Existing host Docker services (`n8n` on `:80`, `evolution_api` on `:8080`, `evolution_postgres`, `evolution_redis`) are **protected**.
- NEVER delete, stop, recreate, or prune existing containers/volumes (`docker system prune`, `docker volume prune`, `docker compose down -v` on other stacks).
- Always use isolated `omnisupport_*` container/network/volume names and non-conflicting host ports (`8000`, `5173`, `5433`, `6380`).
- Respect read-only n8n MCP permissions; store validated project workflows in `n8n/workflows/`.
- Never commit `.env`, API keys, or customer secrets.
