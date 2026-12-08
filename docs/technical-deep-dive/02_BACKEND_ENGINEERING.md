# PART 2 — Complete Backend Engineering (`02_BACKEND_ENGINEERING.md`)

Deep architectural breakdown of the FastAPI backend (`backend/app/`): all 11 v1 routers, Pydantic v2 schemas, service layer, 10 repositories, DI providers, middleware, `AsyncSession` lifecycle, and centralized exception handling.

---

## 1. Strict 5-Layer Clean Architecture

Every request traverses five Single-Responsibility layers—no SQL lives in routers, and no HTTP coupling lives in services:
1. **Middleware (`main.py`):** CORS, global sliding-window rate limiting, and `X-Correlation-ID` propagation via `ContextVar`.
2. **API Routers (`backend/app/api/v1/*.py`):** URL/method binding, boundary validation, DI resolution, response serialization.
3. **Schemas / DTOs (`backend/app/schemas/*.py`):** Strict Pydantic v2 contracts decoupling external payloads from ORM models (never exposes `password_hash`).
4. **Services (`backend/app/services/*.py`):** Business rules (slot math, double-booking prevention, CRM promotion, AI pipeline orchestration, audit logging).
5. **Repositories (`backend/app/repositories/*.py`):** Tenant-scoped async SQLAlchemy queries calling `flush()` only (never `commit()`).

---

## 2. Verified v1 Router & Endpoint Inventory (`backend/app/api/v1/router.py`)

All 11 routers mount under `/api/v1` via `api_v1_router`:

| Router File | Base Paths | Verified Endpoints & HTTP Methods |
|---|---|---|
| `health.py` | `/health`, `/ready` | `GET /health` (liveness), `GET /ready` (Postgres + Redis → `200` / `503`) |
| `auth.py` | `/auth/*` | `POST /login`, `POST /register`, `GET /me` (JWT), `GET /users`, `PATCH /users/{user_id}` (`users:write`), `GET /audit-logs` |
| `clinic.py` | `/clinic/*` | `GET/PUT /profile`, `GET/PUT /agent-config`, `POST /tools/{tool_name}/execute`, `GET/POST /services`, `PATCH /services/{id}`, `GET/POST /staff`, `PATCH /staff/{id}`, `PUT /staff/{id}/availability` |
| `appointments.py` | `/appointments/*` | `GET /availability`, `GET/POST ""`, `POST /{id}/reschedule`, `POST /{id}/cancel`, `PATCH /{id}/status` |
| `crm.py` | `/customers*`, `/followups*`, `/reviews*`, `/notifications*` | `GET/POST /customers`, `GET/PATCH /customers/{id}`, `POST /customers/{id}/notes`, `GET/POST /followups`, `POST /followups/{id}/retry`, `POST /followups/run-due`, `GET/POST /reviews`, `GET /notifications`, `PATCH /notifications/{id}/read` |
| `workflows.py` | `/workflows*`, `/integrations*` | `GET /workflows`, `PATCH /workflows/{id}`, `GET /workflows/executions`, `POST /workflows/{id}/execute`, `GET /integrations`, `PATCH /integrations/{provider}` |
| `chat.py` | `/chat/messages` | `POST /chat/messages` (synchronous Web Chat / simulator) |
| `conversations.py` | `/conversations/*` | `GET ""`, `GET /{id}`, `GET /{id}/traces`, `POST /{id}/reply`, `POST /{id}/takeover`, `POST /{id}/release` |
| `knowledge.py` | `/knowledge/*` | `GET/POST /documents`, `POST /upload-text`, `DELETE /documents/{id}`, `POST /search` |
| `webhooks.py` | `/channels`, `/webhooks/*` | `GET /channels`, `GET /webhooks/messenger` (Meta challenge), `POST /webhooks/{channel}` |
| `analytics.py` | `/analytics/*`, `/escalations*` | `GET /analytics/clinic-overview`, `GET /analytics/overview`, `GET /escalations`, `PATCH /escalations/{id}` |

---

## 3. Global HTTP Middleware (`backend/app/main.py:147-170`)

```python
@app.middleware("http")
async def correlation_id_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    client_host = request.client.host if request.client else "unknown"
    limiter: SlidingWindowRateLimiter = request.app.state.rate_limiter
    if request.app.state.settings.app_env != "test" and not limiter.allow(client_host):
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"error": "rate_limit_exceeded", "detail": "Too many requests."},
        )
    correlation_id = request.headers.get(CORRELATION_ID_HEADER) or str(uuid4())
    token = correlation_id_ctx.set(correlation_id)
    try:
        response = await call_next(request)
        response.headers[CORRELATION_ID_HEADER] = correlation_id
        return response
    finally:
        correlation_id_ctx.reset(token)
```
**Line-by-Line Engineering Notes:**
- **Rate Limiting (`lines 155-161`):** Protects **every** non-test HTTP route (`180 req/min` per IP by default). *Limitation:* In-memory per worker and reads `request.client.host` (behind Nginx, trust `X-Forwarded-For` and back with Redis in production).
- **`ContextVar` Isolation (`lines 162-169`):** Unlike a module global, `contextvars.ContextVar` isolates `correlation_id` per concurrent `asyncio` task so interleaved requests never cross-contaminate log entries; `finally: reset(token)` prevents leaks across pooled connections.

---

## 4. Async Database Session & Unit-of-Work (`backend/app/database/session.py:21-46`)

```python
class DatabaseSessionManager:
    def __init__(self, database_url: str, echo: bool = False) -> None:
        engine_kwargs: dict[str, object] = {"echo": echo, "pool_pre_ping": True}
        if database_url.startswith("sqlite") and ":memory:" in database_url:
            engine_kwargs["poolclass"] = StaticPool
            engine_kwargs["connect_args"] = {"check_same_thread": False}
        self._engine: AsyncEngine = create_async_engine(database_url, **engine_kwargs)
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self._session_factory() as db_session:
            try:
                yield db_session
            except Exception:
                await db_session.rollback()
                raise
```
- **`pool_pre_ping=True`:** Evicts stale DB connections transparently if PostgreSQL restarts.
- **`expire_on_commit=False`:** Prevents SQLAlchemy async `MissingGreenlet` crashes when Pydantic reads ORM attributes immediately after `await session.commit()`.
- **`StaticPool` for SQLite `:memory:`:** Keeps a single shared in-memory DB connection alive across `pytest` calls.
- **Auto-Rollback Guard:** Guarantees no partial write or `IDLE IN TRANSACTION` lock survives an unhandled error.

---

## 5. End-to-End Request Lifecycle Example (Booking an Appointment)

```mermaid
sequenceDiagram
    autonumber
    participant Client as Dashboard / n8n
    participant MW as correlation_id_middleware
    participant Router as api/v1/appointments.py
    participant Schema as AppointmentCreateRequest
    participant Svc as AppointmentService
    participant Repo as AppointmentRepository
    participant DB as PostgreSQL

    Client->>MW: POST /api/v1/appointments (JSON)
    MW->>MW: Rate Limit (180/min) + Bind correlation_id_ctx
    MW->>Router: Dispatch
    Router->>Schema: Pydantic v2 Validation (UUIDs, datetime, notes)
    Router->>Router: _resolve_tenant_id(session, tenant_slug)
    Router->>Svc: create_appointment(tenant_id, customer_id, staff_id, service_id, start_time)
    Svc->>Repo: get_by_idempotency_key() + find_overlapping_active()
    Repo->>DB: SELECT ... WHERE tenant_id = :tid AND staff_id = :sid AND start_time < :end AND end_time > :start
    DB-->>Repo: [] (No Overlap)
    Svc->>DB: INSERT appointments + INSERT followups (24h reminder) + UPDATE customers (patient) + COMMIT
    Svc-->>Router: AppointmentDTO
    Router-->>Client: HTTP 201 Created + X-Correlation-ID
```

---

## 6. Centralized Exception Mapping (`backend/app/core/exceptions.py` & `main.py:172-222`)

Services raise domain exceptions inheriting from `OmniSupportError` instead of HTTP-coupled exceptions:

| Exception | HTTP Status | Error JSON (`{"error", "detail"}`) | Real Trigger |
|---|---|---|---|
| `AuthenticationError` | `401` | `authentication_failed` | Bad password, expired/tampered JWT |
| `AuthorizationError` | `403` | `authorization_denied` | `receptionist` calling `PATCH /auth/users/{id}` (`users:write`) |
| `TenantIsolationError` | `403` | `tenant_isolation_violation` | Explicit cross-tenant violation |
| `ResourceNotFoundError` | `404` | `resource_not_found` | Unknown `tenant_slug` or cross-tenant UUID lookup |
| `ConflictError` | `409` | `conflict_error` | Overlapping doctor booking or duplicate service/staff `code` |
| `ValidationError` | `422` | `validation_error` | Past booking date or invalid status transition |
| `OmniSupportError` | `500` | `internal_error` | Base domain failure |

> **Honest Code Note:** `webhooks.py` (`lines 57, 78, 86`) still raises `fastapi.HTTPException` directly for webhook `403`/`401`/`400`, and `main.py` has no custom catch-all `@app.exception_handler(Exception)` (unhandled Python errors fall back to Starlette's standard `500`).

---

## 7. Practical Testing & Interview Perspective

```powershell
# 1. Verify global 404 domain handler
try { Invoke-RestMethod "http://localhost:8000/api/v1/appointments?tenant_slug=nonexistent" } catch { $_.ErrorDetails.Message }
# Expected: {"error":"resource_not_found","detail":"Tenant 'nonexistent' was not found."}

# 2. Verify Pydantic 422 boundary validation (tenant_slug < min_length=2)
try { Invoke-RestMethod "http://localhost:8000/api/v1/appointments?tenant_slug=x" } catch { $_.Exception.Response.StatusCode.value__ }
# Expected: 422
```
- **Interview Question:** *Why do repositories call `session.flush()` instead of `session.commit()`?*
  - **Strong Answer:** `flush()` issues SQL within the active transaction to populate PKs and verify constraints without closing the transaction—enabling multi-repository services (e.g., booking + reminder + CRM upgrade) to commit or roll back atomically.
