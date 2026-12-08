# PART 8 — Complete Security & Multi-Tenancy (`09_SECURITY_AND_MULTITENANCY.md`)

Candid security audit covering multi-tenancy, authentication, RBAC, PII redaction, rate limiting, idempotency, and concurrency—explicitly separating **Implemented**, **Partially Implemented**, and **Missing** controls.

---

## 1. Multi-Tenancy & Isolation Architecture

- **`Tenant` (`tenants`):** Workspace boundary (`nile-dental`, `nile-mart`) with UUID PK `id`, human-readable unique `slug`, and kill-switch `is_active` (`TenantRepository.get_by_slug` rejects inactive tenants with `404`).
- **`User` (`users`):** Individual clinic staff account scoped to one tenant (`UniqueConstraint(tenant_id, email)`).
- **Mandatory Row Ownership (`TenantScopedMixin`, `database/base.py:36-44`):** Every tenant-owned table enforces `tenant_id: UUID` (`FK tenants.id ON DELETE CASCADE`, `index=True`, `nullable=False`).
- **IDOR Defense:** Every method across all 10 repositories filters strictly by `tenant_id`—including `get_by_id(tenant_id, resource_id)`—so probing another clinic's UUID returns `404 Not Found`.

---

## 2. Authentication, Password Hashing, JWT & RBAC (`backend/app/core/security.py`)

- **Password Hashing (`PasswordHasher`, `lines 77-109`):** Python stdlib **`hashlib.scrypt`** (`n=16384, r=8, p=1, dklen=32`) with per-user 16-byte random salt (`scrypt$<salt>$<hash>`) and constant-time `hmac.compare_digest`.
- **JWT Signing (`JWTTokenService`, `lines 112-180`):** Stdlib **HS256** tokens (`jwt_expire_minutes = 720` = 12h) signing `{sub, tenant_id, tenant_slug, email, full_name, role, iat, exp}`. Login and role updates persist immutable rows in `audit_logs`.
- **RBAC Matrix (`ROLE_PERMISSIONS`, `lines 22-62`):**
  - `owner`: `{"*"}` (wildcard full control)
  - `admin`: `clinic:*`, `appointments:*`, `crm:*`, `workflows:*`, `users:*`, `analytics:read`, `conversations:write`
  - `doctor`: `clinic:read`, `appointments:read/write`, `crm:read/write`, `analytics:read`, `conversations:write`
  - `receptionist`: `clinic:read`, `appointments:read/write`, `crm:read/write`, `conversations:write`
  - `viewer`: `clinic:read`, `appointments:read`, `crm:read`, `analytics:read`

---

## 3. Defense Layers: PII Masking, Rate Limiting, Idempotency & Concurrency

1. **Dual PII Redaction:** `InputGuardrail` masks emails/cards/national IDs before Gemini prompts; `LogRedactor` (`core/logging.py:20-30`) redacts Telegram bot URLs (`/bot[REDACTED_TOKEN]`), `api_key/token/secret/password=...`, emails, and phone numbers from all JSON logs.
2. **Global Rate Limiting (`SlidingWindowRateLimiter`, `core/security.py:196-214`, `main.py:155-161`):** Enforces `180 req/min` per client IP across all non-test HTTP routes (`HTTP 429`).
3. **End-to-End Idempotency:** Unique constraints on `messages(tenant_id, channel, external_message_id)` and `appointments(tenant_id, idempotency_key)` block duplicate LLM billing and duplicate bookings during retries.
4. **Double-Booking Concurrency Control:** Combines `AppointmentRepository.find_overlapping_active()` with PostgreSQL partial unique index `uq_appointments_active_staff_slot` (`WHERE status IN ('pending', 'confirmed')`), catching `IntegrityError` → `ConflictError (409)`.

---

## 4. Security Status Matrix (Implemented vs. Partial vs. Missing)

| Security Control | Status | Exact Reality & Production Hardening Action |
|---|---|---|
| `scrypt` Hashing, HS256 JWT, RBAC Enforcer, Immutable `audit_logs` | **Implemented** | Verified in `test_clinic_manager_e2e.py`. |
| Logical Tenant Isolation across all 10 Repositories | **Implemented** | Cross-tenant probes return `404`. |
| Message/Booking Idempotency & Double-Booking Guard | **Implemented** | Enforced at both service and PostgreSQL constraint levels. |
| Dual PII/Secret Redaction (AI Guardrail + JSON Log Redactor) | **Implemented** | Active on prompts and structured logs. |
| **Route-Level JWT/RBAC Enforcement** | **Partially Implemented** | Attached only to `GET /auth/me` and `PATCH /auth/users/{id}`. Operational routes (`/clinic/*`, `/appointments/*`, `/customers/*`, `/workflows/*`, `/analytics/*`) accept `tenant_slug` without auth for n8n/demo ergonomics. **Fix:** Bind `Depends(require_permission(...))` on dashboard routes + `X-Service-API-Key` for n8n. |
| **Sliding-Window Rate Limiter** | **Partially Implemented** | Active on all HTTP routes, but **in-memory (`deque`)**—not shared across multiple workers and sees Nginx IP behind a proxy. **Fix:** Move counters to `omnisupport_redis` and trust proxy `X-Forwarded-For`. |
| **Webhook Signature Verification** | **Partially Implemented** | Constant-time verified when secrets are set, permissive (`True`) when blank for local dev. **Fix:** Add `REQUIRE_WEBHOOK_SIGNATURES=true` for production. |
| **Token Revocation / Logout / Refresh Tokens** | **Missing** | Stateless 12h JWTs only; add `/auth/logout` + Redis deny-list. |
| **PostgreSQL Row-Level Security (RLS)** | **Missing** | Add `SET LOCAL app.current_tenant_id` + RLS policies for defense-in-depth. |
| **Production Secret Guard & TLS 1.3** | **Missing** | Fail fast if default `JWT_SECRET` is used in `APP_ENV=production`; terminate TLS via reverse proxy. |

```powershell
# Practical Auth Verification (401 without token, 200 with signed JWT)
$login = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/auth/login" -ContentType "application/json" -Body '{"tenant_slug":"nile-dental","email":"owner@nilesmile.clinic","password":"<YOUR_SEED_OWNER_PASSWORD>"}'
Invoke-RestMethod -Uri "http://localhost:8000/api/v1/auth/me" -Headers @{ Authorization = "Bearer $($login.access_token)" } | ConvertTo-Json
```
