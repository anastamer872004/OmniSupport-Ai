# 2. Backend Deep Dive — `BACKEND_DEEP_DIVE.md`

This guide traces the exact FastAPI backend execution model from process startup to HTTP response serialization, citing real classes, files, and transaction boundaries in `backend/app/`.

---

## 1. Application Factory & Lifespan Startup (`backend/app/main.py`)

The backend uses an **Application Factory Pattern** (`create_app(settings: Settings | None = None)`) so test suites (`pytest`) can inject an isolated SQLite in-memory `Settings` instance without touching PostgreSQL.

### Exact Startup Sequence inside `app_lifespan(app)` (`main.py:67-132`)
1. **Structured Logging:** `LoggingConfigurator.configure(settings.log_level)` attaches `JsonLogFormatter` + `LogRedactor` to the root logger.
2. **Async Database Pool:** Instantiates `DatabaseSessionManager(settings.database_url, echo=settings.db_echo)` (with `pool_pre_ping=True`, `expire_on_commit=False`, `autoflush=False`).
3. **AI Provider Factories:**
   - `LLMProviderFactory.create_primary(settings)` → `GeminiLLMProvider` when `GEMINI_API_KEY` is present and `LLM_PROVIDER` is `gemini`/`auto`, otherwise `MockLLMProvider`.
   - `LLMProviderFactory.create_fallback()` → deterministic `MockLLMProvider`.
   - `EmbeddingProviderFactory.create(settings)` → `GeminiEmbeddingProvider` (`gemini-embedding-001`, 256-dim) or `DeterministicHashEmbeddingProvider`.
4. **Singleton Wiring on `app.state`:** Stores `db_manager`, `embedding_provider`, `ai_pipeline` (`SupportAIPipeline`), `channel_registry` (`ChannelAdapterRegistry`), `escalation_notifier` (`EscalationWebhookNotifier`), and `rate_limiter` (`SlidingWindowRateLimiter`).
5. **Idempotent Demo Seeding (`settings.auto_seed_demo=True`):**
   - For SQLite test engines, runs `Base.metadata.create_all`.
   - Runs `DemoSeedService.seed_all()` (`nile-mart`) and `ClinicSeedService.seed_all()` (`nile-dental`: business profile, 6 dental services, 4 staff, 7 working-hour schedules, 6 FAQs, 5 patients, 4 appointments, 3 clinic RAG docs, owner/receptionist users, and 14 `workflow_registry` entries).
6. **Optional Telegram Long-Polling:** If `TELEGRAM_POLLING_ENABLED=true` and `TELEGRAM_BOT_TOKEN` is set, spawns `TelegramPollingWorker.start()` as a background `asyncio.Task`.
7. **Graceful Shutdown (after `yield`):** Cancels/awaits `TelegramPollingWorker.stop()` and disposes SQLAlchemy pools via `await db_manager.close()`.

```python
# backend/app/main.py (lines 105-112)
app.state.db_manager = db_manager
app.state.embedding_provider = embedding_provider
app.state.ai_pipeline = ai_pipeline
app.state.channel_registry = channel_registry
app.state.escalation_notifier = escalation_notifier
app.state.rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.webhook_rate_limit_per_minute
)
```

---

## 2. Middleware Stack (`backend/app/main.py:135-167`)

Requests pass through two middleware layers in order:

1. **`CORSMiddleware`:** Restricts cross-origin access to `settings.cors_origin_list` (default `http://localhost:5173, http://127.0.0.1:5173`).
2. **`RequestContextMiddleware(BaseHTTPMiddleware)` (`main.py:42-63`):**
   - Reads `X-Correlation-ID` from inbound headers or generates a fresh `uuid4()`.
   - Binds it to `correlation_id_ctx` (`ContextVar` in `core/logging.py`) so every log record emitted during the request carries the exact same trace ID.
   - Measures wall-clock request latency via `time.perf_counter()` and injects `X-Correlation-ID` and `X-Process-Time-Ms` onto every HTTP response.

---

## 3. Router & Endpoint Map (`backend/app/api/router.py`)

All 12 routers are aggregated onto `api_router` under prefix `/api/v1`:

| Module | Prefix | Endpoints | Primary Responsibilities |
|---|---|---|---|
| `health.py` | `/health`, `/ready` | 2 | Liveness probe and readiness probe (`PostgreSQL SELECT 1` + `Redis PING`) |
| `auth.py` | `/auth` | 5 | `POST /register`, `POST /login`, `GET /me`, `GET /users`, `PATCH /users/{user_id}` |
| `clinic.py` | `/clinic` | 15 | Business profile, services CRUD, staff CRUD, working hours, FAQs, and direct AI tool inspection/execution (`/tools`, `/tools/{tool_name}/execute`) |
| `appointments.py` | `/appointments` | 6 | Availability slot computation (`/availability`), book, list, confirm, reschedule, cancel |
| `crm.py` | `/customers`, `/followups`, `/reviews` | 9 | Customer directory/search/update, persistent notes, follow-up scheduling & `/followups/due`, post-visit reviews |
| `chat.py` | `/chat` | 1 | `POST /chat/messages` — synchronous web-chat turn returning reply + full `AITraceDTO` |
| `conversations.py` | `/conversations` | 5 | List threads, inspect detail + traces + escalations, human agent reply (`/reply`), `/resolve`, `/reopen` |
| `knowledge.py` | `/knowledge` | 5 | List docs, upsert doc, upload UTF-8 text (`/upload-text`), delete doc, live hybrid search (`/search`) |
| `webhooks.py` | `/webhooks` | 6 | Channel status (`/channels/status`), WhatsApp, Telegram, Generic webhooks, Messenger GET challenge + POST events |
| `workflows.py` | `/workflows` | 5 | List/upsert `workflow_registry`, toggle status, record n8n executions (`POST /runs`), inspect run history |
| `analytics.py` | `/analytics` | 2 | `GET /summary` (AI tokens, cost, latency, escalation rate) and `GET /clinic/summary` (bookings, revenue, ratings, follow-ups) |

---

## 4. Dependency Injection & Unit-of-Work Pattern (`backend/app/api/dependencies.py`)

FastAPI's `Depends()` cleanly injects infrastructure singletons, per-request async DB sessions, and RBAC guards:

| Dependency | Return Type | Behavior |
|---|---|---|
| `get_settings` | `Settings` | Reads immutable config from `request.app.state.settings` |
| `get_db_session` | `AsyncSession` | Yields session from `db_manager.session()` with automatic `rollback()` on any unhandled exception |
| `get_ai_pipeline` | `SupportAIPipeline` | Reuses warm singleton on `app.state` (avoids recreating HTTP/LLM clients per request) |
| `get_channel_registry` | `ChannelAdapterRegistry` | Reuses registered channel adapters |
| `get_current_principal` | `AuthPrincipal` | Validates `Bearer` HS256 JWT (`TokenService.decode_token`), verifies active `Tenant` and `User` in DB |
| `require_permission(perm)` | Dependency Factory | Checks `ROLE_PERMISSIONS[principal.role]` and raises `AuthorizationError (403)` if missing |

### Real Cross-Layer Cooperation Example (`backend/app/api/appointments.py`)

```python
@router.post("", response_model=AppointmentDTO, status_code=status.HTTP_201_CREATED)
async def create_appointment(
    payload: AppointmentCreateRequest,               # 1. Pydantic v2 input validation
    tenant_slug: str = Query(default="nile-dental"),
    session: AsyncSession = Depends(get_db_session), # 2. Scoped AsyncSession via DI
) -> AppointmentDTO:
    service = AppointmentService(session)            # 3. Domain business logic
    appt = await service.create_appointment(tenant_slug, payload)
    await session.commit()                           # 4. Explicit Unit-of-Work commit
    return AppointmentDTO.model_validate(appt)       # 5. ORM -> Pydantic DTO serialization
```

**Why this Unit-of-Work split matters:** Repositories (`backend/app/repositories/*.py`) call `await self._session.flush()` only—never `commit()`. That allows a service operation touching multiple tables (e.g., creating an appointment AND updating `customer.lead_status = "booked"`) to succeed or roll back atomically in a single DB transaction.

---

## 5. Schemas & Boundary Validation (`backend/app/schemas/`)

Every inbound payload is validated before touching a service or repository:
- `NormalizedInboundMessage` (`schemas/message.py`): enforces `tenant_slug` length, non-empty trimmed `text`, and `MAX_MESSAGE_LENGTH = 2000`.
- `AppointmentCreateRequest` (`schemas/appointment.py`): enforces valid `UUID`s, ISO `date`, timezone-aware/normalized `start_time`, and `ChannelType`.
- `AITraceDTO` (`schemas/ai.py`): strictly types stage timings, tool calls, RAG citations, tokens, latency, and estimated USD cost.

---

## 6. Full Request & Response Lifecycle

```mermaid
flowchart TD
    A["HTTP Request -> Uvicorn (:8000)"] --> B["CORSMiddleware"]
    B --> C["RequestContextMiddleware\n(Assign Correlation ID + Start Timer)"]
    C --> D["FastAPI Route Resolution"]
    D --> E["Pydantic Request Validation"]
    E -- "Validation Fails" --> E1["HTTP 422 Unprocessable Entity"]
    E -- "Valid" --> F["Resolve Depends()\n(AsyncSession, Singletons, Auth)"]
    F --> G["Route Handler -> Domain Service"]
    G --> H["Service -> Tenant-Scoped Repositories\n(flush only, no commit)"]
    H --> I{"Outcome?"}
    I -- "Success" --> J["session.commit() -> Pydantic DTO"]
    J --> K["Attach X-Correlation-ID & X-Process-Time-Ms\n-> HTTP 200 / 201"]
    I -- "AppError Subclass" --> L["Global AppError Handler\n(400 / 401 / 403 / 404 / 409 / 429 / 502)"]
    I -- "Unhandled Exception" --> M["get_db_session() auto-rollback +\nLog with Correlation ID -> Safe HTTP 500 JSON"]
```

---

## 7. Centralized Exception Handling (`backend/app/core/exceptions.py`)

Services raise typed domain exceptions rather than HTTP-coupled `HTTPException` objects, keeping business logic reusable across HTTP routes, background workers (`TelegramPollingWorker`), and AI tools:

| Domain Exception | HTTP Status | Error Code | Real Trigger Example |
|---|---|---|---|
| `ValidationDomainError` | `400` | `VALIDATION_ERROR` | Booking on a closed weekday (Friday) or outside clinic working hours |
| `AuthenticationError` | `401` | `AUTHENTICATION_ERROR` | Invalid password, expired JWT, or invalid webhook HMAC signature |
| `AuthorizationError` | `403` | `AUTHORIZATION_ERROR` | `receptionist` role calling `PATCH /auth/users/{id}` (`users:write`) |
| `ResourceNotFoundError` | `404` | `NOT_FOUND` | Unknown `tenant_slug` or cross-tenant UUID lookup |
| `ConflictDomainError` | `409` | `CONFLICT` | Overlapping staff appointment (**Double Booking**) or duplicate user email |
| `RateLimitExceededError` | `429` | `RATE_LIMIT_EXCEEDED` | Exceeding `WEBHOOK_RATE_LIMIT_PER_MINUTE` (`60/min`) |
| `ExternalServiceError` | `502` | `EXTERNAL_SERVICE_ERROR` | Upstream third-party provider failure |

`register_exception_handlers(app)` in `main.py` serializes every `AppError` into a consistent envelope (`{"error": {"code": "...", "message": "..."}}`) and converts unexpected runtime exceptions into a safe `500 INTERNAL_SERVER_ERROR` without leaking stack traces or SQL details.
