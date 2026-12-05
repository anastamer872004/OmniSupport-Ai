# 02 — Backend Deep Dive (FastAPI, Async SQLAlchemy & Clean Architecture)

> A code-level walkthrough of `backend/app/`: application bootstrap, lifespan management, middleware, Dependency Injection, async PostgreSQL/SQLite persistence, repository isolation, and the exact execution anatomy of `UnifiedMessageEngine.process_inbound`.

---

## 1. Application Factory & Lifespan (`backend/app/main.py`)

Instead of wiring global state at import time, OmniSupport AI uses the **Application Factory Pattern**:

```python
def create_app(
    settings: Settings | None = None,
    db_manager: DatabaseSessionManager | None = None,
    seed_on_startup: bool = True,
) -> FastAPI:
```

### Why an Application Factory Matters
- **Isolated Testing:** `backend/tests/conftest.py` calls `create_app(settings=test_settings, db_manager=sqlite_manager, seed_on_startup=False)` to spin up a fresh FastAPI instance against in-memory SQLite and `MockLLMProvider` without ever touching live PostgreSQL or external APIs.
- **Deterministic Dependency Graph:** Every singleton is instantiated once inside `create_app` and attached to `app.state`—making ownership explicit and avoiding circular module-level imports.

### Startup Initialization Order inside `create_app`
1. **Logging (`LoggingConfigurator.configure`):** Configures structured JSON logging with `LogRedactor` (scrubs Telegram bot tokens, API keys, emails, and phone numbers) and lowers `httpx`/`httpcore` verbosity to `WARNING`.
2. **Singleton Wiring on `app.state`:**
   - `db_manager` (`DatabaseSessionManager`)
   - `primary_llm` & `fallback_llm` (`LLMProviderFactory`)
   - `embedding_provider` (`EmbeddingProviderFactory`)
   - `rag_retriever` (`HybridRAGRetriever` + `CrossSignalReranker`)
   - `ai_pipeline` (`SupportAIPipeline`)
   - `channel_registry` (`ChannelAdapterRegistry`)
   - `escalation_notifier` (`EscalationWebhookNotifier`)
   - `health_service` (`HealthService`)
3. **Lifespan Context Manager (`lifespan`):**
   - **Startup:** Runs `DemoSeedService.seed_demo_data(...)` idempotently (creates tenant `nile-mart`, 4 demo orders, and 10 knowledge documents if absent). If `settings.telegram_polling_enabled` is `True`, launches `TelegramPollingWorker.start()` as a background `asyncio.Task`.
   - **Shutdown:** Gracefully cancels `telegram_poller.stop()` and disposes the async SQLAlchemy engine pool via `await active_db.close()`.
4. **Middleware Stack:**
   - `CORSMiddleware`: Restricts browser origins to `settings.cors_origins_list`.
   - `correlation_id_middleware`: Reads incoming `X-Correlation-ID` (or generates a UUID4), stores it in a `ContextVar` (`correlation_id_ctx`), and echoes it on the HTTP response header so every JSON log line for that request shares one traceable ID.
5. **Global Exception Handlers (`_register_exception_handlers`):**
   - `ResourceNotFoundError` → `404 Not Found`
   - `TenantIsolationError` → `403 Forbidden`
   - `OmniSupportError` → `500 Internal Server Error`
   - Every error returns a consistent JSON envelope: `{"error": "<type>", "detail": "<message>"}`.

---

## 2. Dependency Injection Architecture (`backend/app/api/dependencies.py`)

FastAPI's `Depends(...)` separates **application-scoped singletons** from **request-scoped transactional units**:

```mermaid
flowchart LR
    State["app.state Singletons (db_manager, ai_pipeline, rag_retriever, channel_registry)"] --> Dep1["get_db_session() -> AsyncGenerator[AsyncSession]"]
    State --> Dep2["get_ai_pipeline() / get_escalation_notifier()"]
    Dep1 --> Engine["get_message_engine() -> UnifiedMessageEngine (Request-Scoped)"]
    Dep2 --> Engine
    Engine --> Route["API Route Handler"]
```

### Critical Async Rule: Why `AsyncSession` Is Never a Singleton
- `get_db_session` opens a fresh `AsyncSession` per HTTP request inside `async with db_manager.session() as session:`.
- Sharing one `AsyncSession` across concurrent coroutines causes race conditions, transaction corruption, and `asyncpg` `"another operation is in progress"` errors.
- If any exception escapes a route, `db_manager.session()` automatically runs `await session.rollback()` before closing the session.

---

## 3. API Routers & Boundary Validation (`backend/app/api/v1/`)

All routes are mounted under `/api/v1` via `backend/app/api/v1/router.py`:

| Module | Endpoints | Boundary Validation & Security |
| :--- | :--- | :--- |
| `health.py` | `GET /health`, `GET /ready` | `/ready` returns `503` if PostgreSQL is unreachable; `200` with `"status": "degraded"` if only Redis is down |
| `chat.py` | `POST /chat/messages` (`201`) | Pydantic `NormalizedInboundMessage`: strips whitespace, rejects empty text or text > `4000` chars |
| `conversations.py` | `GET /conversations`, `GET /{id}`, `GET /{id}/traces` | Requires `tenant_slug`; every query filters strictly by `tenant.id` |
| `knowledge.py` | `GET/POST/DELETE /knowledge/documents`, `POST /knowledge/search` | Regex `^[a-z0-9\-_]+$` on `slug`, max `25,000` chars content, `top_k ∈ [1, 10]` |
| `webhooks.py` | `GET /channels`, `GET /webhooks/messenger`, `POST /webhooks/{channel}` | Constant-time signature verification (`hmac.compare_digest`); rejects bad signatures with `401` before parsing |
| `analytics.py` | `GET /analytics/overview`, `GET/PATCH /escalations` | `EscalationUpdateRequest` validates status against `EscalationStatus` Enum |

> **Honest Security Note:** Webhook authentication (`apikey`, `X-Hub-Signature-256`, `X-Telegram-Bot-Api-Secret-Token`) is **implemented and verified**. Admin JWT/RBAC authentication for `/conversations`, `/knowledge`, and `/analytics` is **not implemented yet** (`JWT_SECRET` exists only in `.env.example`).

---

## 4. Database Layer & Dual-Backend Compatibility (`backend/app/database/`)

### Session & Connection Pooling (`session.py`)
`DatabaseSessionManager` creates an `AsyncEngine` with `pool_pre_ping=True` (automatically recycles dead TCP connections after DB restarts).
- **Test-Mode Smart Switch:** When `database_url` is `sqlite+aiosqlite:///:memory:`, it enables `StaticPool` and `connect_args={"check_same_thread": False}` so multiple async sessions inside the same test share one in-memory schema.

### Shared ORM Mixins (`base.py`)
- `UUIDPrimaryKeyMixin`: Portable UUID primary key across PostgreSQL and SQLite.
- `TimestampMixin`: UTC `created_at` and `updated_at` (`datetime.now(UTC)`).
- `TenantScopedMixin`: Mandatory indexed `tenant_id` (`ForeignKey("tenants.id", ondelete="CASCADE")`) inherited by every multi-tenant model.

### Portable Vector Column (`types.py`)
`EmbeddingVector(256)` is a SQLAlchemy `TypeDecorator`:
- On **PostgreSQL:** compiles to `pgvector.sqlalchemy.Vector(256)`.
- On **SQLite:** compiles to `JSON` (list of 256 floats) and validates `len(value) == 256` on bind.

---

## 5. Repository Pattern vs. Service Layer

### Clean Separation of Responsibilities
- **Repositories (`backend/app/repositories/*.py`):** Own SQL queries exclusively (`TenantRepository`, `CustomerRepository`, `ConversationRepository`, `MessageRepository`, `OrderRepository`, `KnowledgeRepository`).
  - Every read/write method requires `tenant_id` as an explicit parameter—making cross-tenant data leakage structurally hard to introduce.
  - Repositories call `await session.flush()` (to obtain generated IDs), **never `commit()`**.
- **Services (`backend/app/services/*.py`):** Own business orchestration and **transaction boundaries** (`commit()` happens once at the end of a unit of work).

---

## 6. Execution Anatomy: `UnifiedMessageEngine.process_inbound`

File: `backend/app/services/message_engine.py`

```python
async def process_inbound(
    self,
    payload: NormalizedInboundMessage,
) -> ChatTurnResponse:
```

### Exact 8-Step Execution Flow
1. **Tenant Resolution:** Looks up `payload.tenant_slug` via `TenantRepository.get_by_slug`. Missing/inactive tenant raises `ResourceNotFoundError` (`404`).
2. **Idempotency Gate (`_check_idempotency`):** If `payload.external_message_id` already exists in `(tenant_id, channel, external_message_id)`, immediately returns the stored assistant reply + trace with `duplicate=True` (**zero LLM tokens spent, zero duplicate DB rows**).
3. **Customer & Conversation Resolution:** Upserts customer via `CustomerRepository.get_or_create`. Resolves explicit `conversation_id` (strictly scoped to `tenant_id`, returning `404` if owned by another tenant to avoid existence disclosure), or resumes the latest open conversation, or creates a new one.
4. **Load Prior Memory BEFORE Saving Inbound:** Calls `MessageRepository.list_recent(tenant_id, conversation_id, limit=20)` *before* inserting the current customer message so the current turn is never duplicated inside conversation history.
5. **Persist Customer Message:** Inserts `Message(role="customer", ...)` and calls `flush()` inside the open transaction.
6. **Execute AI Pipeline:** Constructs a request-scoped `SupportToolRegistry([OrderLookupTool, ReturnEligibilityTool])` bound to the active `AsyncSession`, then awaits `self._pipeline.process(...)`.
7. **Persist Assistant Reply, AITrace & Escalation:** Inserts `Message(role="assistant")`, inserts `AITrace` (latency, tokens, cost, rewritten query, citations, tool calls), updates `conversation.detected_dialect` and `conversation.last_intent`, and—if `ai_result.escalated` is `True`—marks `conversation.status = "escalated"` and creates an `Escalation` ticket.
8. **Atomic Commit + Post-Commit n8n Notification:** Executes `await self._session.commit()` once for steps 3–7. Only **after** commit succeeds does it call `self._escalation_notifier.notify(...)` so an unreachable n8n server can never roll back a persisted customer reply.

### Edge Cases & Verification
- **Duplicate webhook retries (WhatsApp/Messenger):** Step 2 returns `duplicate=True`, and `webhooks.py` skips outbound `send_reply()` while returning `200 OK` so the external platform stops retrying.
- **Cross-tenant probing:** Requesting another tenant's `conversation_id` returns `404` rather than `403`, avoiding ID enumeration leaks.
- **Tests:** Verified in `backend/tests/integration/test_api_vertical_slice.py` (4 tests covering health/correlation ID, Egyptian Arabic order tracking + idempotency, escalation, and tenant isolation).

---

## 7. Configuration & Secret-Safe Logging (`core/config.py`, `core/logging.py`)

- **`Settings(BaseSettings)`:** Loads typed config from environment / `.env`, enforces `LLM_PROVIDER ∈ {auto, gemini, mock}`, and bounds `LLM_TIMEOUT_SECONDS` and `ESCALATION_CONFIDENCE_THRESHOLD`.
- **`LogRedactor.redact`:** Regex-scrubs four sensitive classes before any log line is emitted: Telegram `/bot<token>` URLs, `api_key`/`access_token`/`secret`/`password` assignments, email addresses, and phone numbers.

---

## 8. Interview Defense Notes

- **"Why do repositories call `flush()` instead of `commit()`?"**
  A single customer message writes across up to 5 tables (`customers`, `conversations`, `messages`, `ai_traces`, `escalations`). Calling `commit()` in repositories breaks atomicity—if the AI pipeline fails midway, you'd be left with orphaned messages. Putting `commit()` in `UnifiedMessageEngine` ensures all-or-nothing durability.
- **"Why do you load `prior_messages` before saving the inbound message?"**
  Because `list_recent` queries the same transaction's flushed state; saving first would cause the current user turn to appear both as the last item in `Conversation History` and again as `Customer Message`, wasting tokens and confusing query rewriting.
- **"How do you trace one failing request across dozens of concurrent async requests?"**
  `correlation_id_middleware` binds `X-Correlation-ID` into a Python `ContextVar` (which is task-local per coroutine), and `JsonLogFormatter` injects it into every structured log entry.
