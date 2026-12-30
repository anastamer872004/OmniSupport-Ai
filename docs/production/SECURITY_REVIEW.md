# OmniClinic AI — Production Security & Privacy Review

**Review Date:** 2026-12-29  
**Domain Risk Profile:** Healthcare Clinic Operations (Patient PII, Appointments, Clinical Safety) + Multi-Tenant SaaS.

---

## 1. Security Control Matrix

| Control Area | Status | Implementation Evidence | Verification |
| --- | --- | --- | --- |
| **JWT Authentication (HS256)** | **IMPLEMENTED** | `backend/app/core/security.py` (`JWTTokenService`, constant-time `hmac.compare_digest`, `exp` enforcement). | `test_jwt_auth_and_rbac_enforcement`, tampered-secret test in `test_multitenant_security_matrix.py`. |
| **Password Hashing** | **IMPLEMENTED** | `PasswordHasher` using stdlib salted `hashlib.scrypt` (`N=16384, r=8, p=1`, 16-byte random salt, constant-time verify). | `test_clinic_manager_e2e.py`. |
| **Role-Based Access Control (RBAC)** | **IMPLEMENTED** | 5 roles (`owner`, `admin`, `doctor`, `receptionist`, `viewer`) enforced via `RBACEnforcer` and `authorize_tenant_access()` across all operational routers (`auth`, `clinic`, `appointments`, `crm`, `knowledge`, `conversations`, `workflows`, `analytics`). | `test_rbac_boundaries_for_receptionist_and_viewer_and_upload_cap`. |
| **Strict Multi-Tenant Isolation** | **IMPLEMENTED** | Non-null indexed `tenant_id` (`TenantScopedMixin`) on all tenant tables, mandatory `tenant_id` repository filters, AND `authorize_tenant_access()` verifying `principal.tenant_slug == requested_tenant_slug` (`403 tenant_isolation_violation`). | `test_cross_tenant_token_access_blocked_across_all_routers` (tested across 9 routers + write mutations). |
| **Production Startup Invariants** | **IMPLEMENTED** | `Settings.validate_production_invariants()` refuses default/short `JWT_SECRET` (<32 chars) and wildcard `*` CORS in `APP_ENV=production`; `effective_enforce_auth` auto-enables strict JWT/RBAC in production. | `test_log_redactor_and_production_settings_invariants`. |
| **Secrets Management** | **IMPLEMENTED** | Zero secrets hardcoded in repo, docs, seed scripts, or frontend; initial demo passwords injected via `SEED_*_PASSWORD` env vars; `.env` gitignored. | `git grep` audit + `bandit -r app -ll` + `test_n8n_workflows.py`. |
| **Webhook Signature Verification** | **IMPLEMENTED** | Raw-byte constant-time verification before JSON decode: Meta `X-Hub-Signature-256` HMAC-SHA256, Telegram `X-Telegram-Bot-Api-Secret-Token`, Evolution `apikey`, Generic `X-Webhook-Signature`. | `test_channel_adapters.py`, `test_webhooks_and_analytics.py`. |
| **Webhook Replay & Idempotency** | **IMPLEMENTED** | PostgreSQL unique constraint `(tenant_id, channel, external_message_id)` + Redis `SET NX PX` in-flight lock + `IntegrityError` duplicate recovery in `UnifiedMessageEngine`. | `test_egyptian_arabic_order_tracking_and_idempotency`, `test_redis_locks_and_tenant_cache_invalidation`. |
| **SSRF Protection** | **IMPLEMENTED** | `SSRFUrlValidator` in `backend/app/core/resilience.py` blocks non-HTTP(S) schemes, cloud metadata endpoints (`169.254.169.254`, `metadata.google.internal`), link-local/multicast IPs, and private/loopback ranges when `ALLOW_PRIVATE_WEBHOOK_URLS=false` (enforced in `docker-compose.prod.yml`). | `test_ssrf_url_validator_blocks_metadata_and_private_targets`, `test_escalation_webhook_retries_on_503_and_blocks_ssrf`. |
| **Distributed Rate Limiting** | **IMPLEMENTED** | `DistributedRateLimiter` using atomic Redis Lua window counters (`INCR` + `PEXPIRE`) with LRU-bounded in-memory fallback (`max_memory_keys=10,000`) and standard `Retry-After` / `X-RateLimit-*` headers. | `test_distributed_rate_limiter_uses_redis_and_falls_back_to_bounded_memory`, `test_redis_rate_limiting_and_profile_cache_invalidation`. |
| **File / Text Upload Guardrails** | **IMPLEMENTED** | `POST /api/v1/knowledge/upload-text` enforces `MAX_UPLOAD_BYTES` (default 1 MB -> HTTP `413`), strips NUL bytes, and sanitizes generated slugs. | `test_rbac_boundaries_for_receptionist_and_viewer_and_upload_cap`. |
| **SQL Injection Protection** | **IMPLEMENTED** | 100% parameterized SQLAlchemy 2.0 ORM queries; zero raw string-interpolated SQL in application code. | Code audit + `bandit`. |
| **CORS & Security Headers** | **IMPLEMENTED** | Explicit allowed methods & headers (no wildcard `*` methods/headers); middleware injects `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, and `Cache-Control: no-store` on `/auth`, `/customers`, and `/conversations`. | `test_unauthenticated_requests_rejected_under_strict_auth`, `test_rbac_boundaries_for_receptionist_and_viewer_and_upload_cap`. |
| **Healthcare Privacy & Log Redaction** | **IMPLEMENTED** | `LogRedactor` strips Bearer JWTs, Egyptian 14-digit national IDs, emails, phone numbers, Telegram bot tokens, and secret key-value pairs before JSON log serialization. OpenTelemetry spans record only non-PII operational labels (`tenant_slug`, `channel`, `intent`, `dialect`, `status_code`). | `test_log_redactor_and_production_settings_invariants`, `test_prometheus_metrics_and_opentelemetry_spans_recorded`. |
| **AI Prompt-Injection & Clinical Safety** | **IMPLEMENTED** | 3-layer defense: (1) `InputGuardrail` blocks EN/AR direct injections & redacts cards/emails/national IDs pre-LLM; (2) `DocumentSafetySanitizer` neutralizes indirect prompt injections embedded in retrieved RAG chunks; (3) Pre-LLM clinical handoff + `OutputSafetyVerifier` catches fabricated citations and medication dosage claims. | `test_indirect_prompt_injection_and_output_safety_verifier`, `test_pipeline_sanitizes_indirect_rag_injection_and_guards_outputs`. |
| **Dependency & Static Security Scanning** | **IMPLEMENTED** | `bandit -r app -ll` (SAST) and `pip-audit --desc` (CVE scan) run locally and in GitHub Actions CI. | Verified in CI and local verification log. |

---

## 2. Healthcare Privacy & Tenant Boundaries in Observability

- **Never logged:** Patient message text, patient full names, phone numbers, email addresses, JWT tokens, API keys, or medical notes are excluded from structured access logs, Prometheus labels (which avoid high-cardinality IDs), and OpenTelemetry span attributes.
- **Error Responses:** The catch-all `Exception` handler in `backend/app/main.py` returns a generic `{"error": "internal_server_error", "detail": "An unexpected internal error occurred."}` payload without stack traces, SQL fragments, or table names.

---

## 3. Remaining Security Hardening Recommendations (Honest Roadmap)

1. **PostgreSQL Row-Level Security (RLS):** Current multi-tenant isolation is enforced at the API (`authorize_tenant_access`) and Repository (`tenant_id == ...`) layers. Adding PostgreSQL RLS policies (`SET LOCAL app.current_tenant_id = ...`) provides defense-in-depth at the database engine layer.
2. **JWT Refresh Tokens & Revocation List:** Current HS256 JWTs are stateless until `exp` (default 12h). Storing a `jti` revocation set in Redis enables instant staff session logout/revocation.
3. **Encrypted-at-Rest PHI Column Encryption:** Patient phone numbers, notes, and messages rely on disk/volume encryption at the cloud provider level; adding application-layer envelope encryption (KMS + AES-GCM) is recommended before regulated HIPAA/GDPR healthcare certification.
4. **External Webhook Timestamp Replay Window:** Meta and Generic webhooks validate signatures and deduplicate by `external_message_id`, but adding a strict `<= 5 min` timestamp freshness check further hardens against signed replay of events without IDs.
