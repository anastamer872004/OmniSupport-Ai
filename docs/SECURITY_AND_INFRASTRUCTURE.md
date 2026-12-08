# 9. Security & Infrastructure Deep Dive — `SECURITY_AND_INFRASTRUCTURE.md`

This guide audits every implemented security control, distinguishes **built controls** from **production-hardening gaps**, and documents the isolated Docker, PostgreSQL, and Redis infrastructure.

---

## Part 1 — Implemented Security Controls

### 1. Password Hashing & JWT Authentication (`backend/app/core/security.py`, `services/auth_service.py`)
- **Password Hashing (`PasswordHasher`):** Uses stdlib **`hashlib.scrypt`** (`n=16384, r=8, p=1, dklen=32`) with a 16-byte per-user CSPRNG salt (`secrets.token_hex(16)`), stored as `scrypt$<salt>$<hash>` and verified with constant-time `hmac.compare_digest` (zero legacy `passlib`/`bcrypt` dependency issues).
- **JWT Signing (`TokenService`):** Stdlib **HS256** (HMAC-SHA256) issuing tokens with claims `{sub, tid, tslug, role, email, jti, iat, exp}` (default TTL `480` minutes = 8h). Every login records a row in `user_sessions` with `token_jti` and `expires_at`.

### 2. RBAC Permission Model (`backend/app/core/constants.py`)
Defined in `ROLE_PERMISSIONS` and enforced via `require_permission(perm)` in `api/dependencies.py`:
- **`owner` / `admin`:** Full access (`clinic:*`, `appointments:*`, `crm:*`, `knowledge:*`, `workflows:*`, `analytics:read`, `users:write`).
- **`doctor`:** `clinic:read`, `appointments:read/write`, `crm:read/write`, `knowledge:read`.
- **`staff` / `receptionist`:** Same as `doctor` plus `analytics:read` (cannot mutate clinic config or user roles).

### 3. Multi-Tenant Isolation, Webhook Security, Rate Limiting & Idempotency
- **Logical Tenant Isolation:** Every domain table has a non-null `tenant_id` FK and every repository query filters strictly by `tenant_id`. Cross-tenant UUID probes return `404 Not Found`.
- **Webhook Verification:** Constant-time signature/token checks per channel (`X-Hub-Signature-256` HMAC-SHA256 for Messenger, `X-Telegram-Bot-Api-Secret-Token` for Telegram, `apikey`/`x-evolution-apikey` for Evolution API, `X-Webhook-Signature` HMAC-SHA256 for Generic).
- **Rate Limiting (`SlidingWindowRateLimiter` in `core/security.py`):** Applies a sliding window (`60 req/min` default per `{channel}:{client_ip}`) on `/api/v1/webhooks/*`, raising `429 RateLimitExceededError`.
- **Webhook Idempotency:** Enforced at the database level via `UniqueConstraint(tenant_id, channel, external_message_id)` on `messages` and checked before AI execution in `UnifiedMessageEngine`, preventing duplicate LLM billing and duplicate patient replies during vendor webhook retries.

### 4. Structured JSON Logging & PII/Secret Redaction (`backend/app/core/logging.py`)
- Emits single-line JSON logs with `timestamp`, `level`, `logger`, `correlation_id` (from `ContextVar`), and `message`.
- `LogRedactor.redact()` strips Telegram bot tokens (`/bot[REDACTED_TOKEN]`), `api_key`/`token`/`secret`/`password` key-value pairs, email addresses (`[REDACTED_EMAIL]`), and phone numbers (`[REDACTED_PHONE]`) before output.

---

## Part 2 — Missing Security Controls (Production Hardening Checklist)

| Security Gap | Current Implemented State | Required Production Fix |
|---|---|---|
| **1. Route-Level Auth Coverage** | `get_current_principal` / `require_permission` are attached only to `/auth/me`, `/auth/users`, and `/auth/users/{id}`. Operational routes (`/clinic/*`, `/appointments/*`, `/customers/*`, `/workflows/*`, `/analytics/*`) accept `tenant_slug` unauthenticated for n8n & demo convenience. | Attach `Depends(require_permission(...))` to all dashboard routes and introduce a dedicated `X-Service-API-Key` header for n8n service-to-service calls. |
| **2. Default JWT Secret** | `JWT_SECRET_KEY` ships with a development fallback string in `core/config.py`. | Fail fast on startup when `APP_ENV=production` if `JWT_SECRET_KEY` is missing or weak (< 32 random bytes). |
| **3. Session Revocation & Logout** | `user_sessions.revoked_at` exists in the schema, but no `/auth/logout` endpoint or per-request revocation check is implemented yet. | Add `POST /api/v1/auth/logout` and verify `jti` against a Redis deny-list or `user_sessions.revoked_at`. |
| **4. In-Memory Rate Limiter** | `SlidingWindowRateLimiter` uses process-local RAM (`defaultdict(deque)`), does not synchronize across multiple Uvicorn workers, and does not cover `/auth/login` or `/chat/messages`. | Move sliding-window counters to **Redis** (`omnisupport_redis`) and protect `/auth/login` (brute-force protection) and `/chat/messages` (LLM cost protection). |
| **5. Permissive Unset Webhook Secrets** | When channel secrets are blank, `verify_signature()` returns `True` to allow local simulation. | Add `REQUIRE_WEBHOOK_SIGNATURES=true` in production to reject unsigned webhooks outright. |
| **6. TLS & Defense-in-Depth RLS** | Local HTTP only; tenant isolation lives in application repositories. | Terminate TLS 1.3 via reverse proxy (Nginx/Caddy/Cloudflare) and enable PostgreSQL Row-Level Security (RLS) policies on `tenant_id`. |

---

## Part 3 — Docker, Networking, PostgreSQL, Redis & Backups (`docker-compose.yml`)

The entire stack runs inside an isolated Docker bridge network (`omnisupport_net`) with dedicated container/volume names and non-conflicting host ports so protected host services (`n8n` on `:80`, `evolution_api` on `:8080`, `evolution_postgres`, `evolution_redis`) are never disturbed.

```mermaid
flowchart LR
    subgraph Host["Protected Host Containers (Untouched)"]
        N8N["n8n (:80)"]
        EVO["evolution_api (:8080)"]
    end

    subgraph Net["Isolated Stack: omnisupport_net"]
        FE["omnisupport_frontend\n(:5173)"]
        BE["omnisupport_backend\n(:8000 — FastAPI/Uvicorn)"]
        PG[("omnisupport_postgres\n(:5433 — pgvector/pg16)\nVol: omnisupport_pg_data")]
        RD[("omnisupport_redis\n(:6380 — redis:7-alpine)\nVol: omnisupport_redis_data")]
    end

    FE --> BE
    BE --> PG
    BE -. "Readiness PING Only" .-> RD
    BE <-- "host.docker.internal" --> N8N
    BE <-- "host.docker.internal" --> EVO
```

### Container Configuration Summary
- **`omnisupport_postgres` (`pgvector/pgvector:pg16`):** Host port `5433 → 5432`, persistent volume `omnisupport_pg_data`, healthcheck `pg_isready`.
- **`omnisupport_redis` (`redis:7-alpine`):** Host port `6380 → 6379`, persistent volume `omnisupport_redis_data`. **Honest Status:** Actively health-checked by `GET /api/v1/ready` (`HealthService._check_redis`), provisioned as a ready extension point—not yet used for runtime caching or distributed rate limiting.
- **`omnisupport_backend` (`backend/Dockerfile`, Python 3.12-slim):** Boot command runs `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000`, injects `extra_hosts: host.docker.internal:host-gateway` for host `n8n` and `evolution_api` connectivity, and reads secrets strictly from `.env` (never hardcoded).

### Safe PostgreSQL Backup & Restore (Scoped to Clinic Container Only)
```powershell
# Create a compressed custom-format backup of omnisupport_postgres
docker exec omnisupport_postgres pg_dump -U omnisupport -d omnisupport -Fc > clinic_backup.dump

# Restore into omnisupport_postgres
Get-Content -Encoding Byte clinic_backup.dump | docker exec -i omnisupport_postgres pg_restore -U omnisupport -d omnisupport --clean --if-exists
```
*(Safety rule: never run global `docker system prune` or `docker volume prune` on hosts running shared n8n/Evolution stacks.)*
