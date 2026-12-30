# OmniClinic AI — Production Deployment, Docker & CI/CD Guide

## 1. Container & Compose Architecture

```mermaid
flowchart TB
    subgraph Compose["Isolated Docker Network: omnisupport_net"]
        FE["omnisupport_frontend\nNginx + React SPA (:5173->80)"]
        BE["omnisupport_backend\nPython 3.12.11-slim multi-stage uv\nNon-root appuser (:8000)\nHealthcheck + SIGTERM drain"]
        PG[("omnisupport_postgres\npgvector:0.8.0-pg16 (:5433->5432)\nVolume: omnisupport_pg_data")]
        RD[("omnisupport_redis\nredis:7.4.2-alpine (:6380->6379)\nAOF + 256MB LRU")]
        PROM["omnisupport_prometheus [observability]\nprom/prometheus:v3.1.0 (:9090)"]
        GRAF["omnisupport_grafana [observability]\ngrafana/grafana:11.4.0 (:3001)"]
    end

    FE --> BE
    BE --> PG
    BE --> RD
    PROM --> BE
    GRAF --> PROM
```

> **Host Isolation Guarantee:** All containers, networks, and volumes use the isolated `omnisupport_*` prefix and non-conflicting host ports (`8000`, `5173`, `5433`, `6380`, `9090`, `3001`) so existing host Docker services (`n8n` on `:80`, `evolution_api` on `:8080`) are never touched.

---

## 2. Hardened Multi-Stage Backend Image (`backend/Dockerfile`)

- **Pinned Base Images:** `ghcr.io/astral-sh/uv:0.5.14` (builder tooling) + `python:3.12.11-slim` (builder & runtime).
- **Deterministic Build:** Installs strictly from `uv.lock` via `uv sync --frozen --no-dev` (`backend/.dockerignore` excludes `.venv`, tests, loadtests, caches, and `.env`).
- **Least Privilege:** Runs as dedicated non-root `appuser` (`UID 10001`, shell `/usr/sbin/nologin`).
- **Lifecycle:** Built-in `HEALTHCHECK` against `/api/v1/health`, `STOPSIGNAL SIGTERM`, and `exec uvicorn ... --timeout-graceful-shutdown 25` ensuring FastAPI's `lifespan` drains background webhook tasks and closes DB/Redis pools cleanly.

---

## 3. Environment Variables Reference (No Secrets)

All variables are documented in `.env.example`. Required production invariants validated at startup (`Settings.validate_production_invariants`):
- `APP_ENV=production` automatically enforces `ENFORCE_AUTH=true`.
- `JWT_SECRET` **must** be a non-default random string `>= 32` characters (`openssl rand -hex 32`).
- `CORS_ORIGINS` **must not** contain `*`.
- `ALLOW_PRIVATE_WEBHOOK_URLS=false` blocks SSRF to loopback/private/cloud metadata IPs.
- `GRAFANA_ADMIN_PASSWORD` is required when launching `--profile observability`.

---

## 4. Build, Run, Inspect, and Stop Commands

### Local Development Stack (Unchanged & Backward Compatible)
```bash
docker compose up -d --build
docker compose ps
docker compose logs -f omnisupport_backend
```

### Production Overlay + Observability Stack
```bash
# 1. Verify .env has strong JWT_SECRET, explicit CORS_ORIGINS, GRAFANA_ADMIN_PASSWORD
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile observability up -d --build

# 2. Verify liveness, readiness, and Prometheus metrics
curl -fsS http://127.0.0.1:8000/api/v1/health
curl -fsS http://127.0.0.1:8000/api/v1/ready
curl -fsS http://127.0.0.1:8000/metrics | head -n 20
```

### Safe Stop (Preserves Persistent Volumes & Host Containers)
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile observability down
```
*(Never run `docker compose down -v` or `docker system prune` in shared environments.)*

---

## 5. CI/CD Pipeline Architecture (`.github/workflows/`)

```mermaid
flowchart LR
    PR["Push / Pull Request"] --> UV["uv sync --locked"]
    UV --> QUAL["ruff check + ruff format --check + mypy"]
    QUAL --> TEST["pytest --cov + Legacy & v2.0 Clinic Evals"]
    TEST --> SEC["bandit SAST + pip-audit CVE Scan"]
    SEC --> DKR["docker build + Container /health & /metrics Smoke Test"]
    PR --> FE["Frontend npm ci + typecheck + build"]

    TAG["Semver Tag v*.*.*"] --> VER["Pre-Release Gate"] --> REL["Build Versioned + SHA Image\n& Smoke Test"] --> GHCR["Push to GHCR\n(gated by ENABLE_GHCR_PUBLISH)"]
```

---

## 6. Database Migration & Rollback Procedure

### Forward Migration
Container startup executes `alembic upgrade head` before `exec uvicorn`. For zero-downtime blue/green releases, run migrations as a pre-deploy job using expand/contract schema changes after taking a verified backup (`./infrastructure/scripts/backup_postgres.sh`).

### Application & Schema Rollback
1. **Image Rollback:** Re-deploy the previous immutable image digest (`ghcr.io/<owner>/omniclinic-backend:sha-<previous_sha>` or Railway deployment rollback).
2. **Schema Rollback (only if incompatible migration was applied):**
   ```bash
   docker compose exec omnisupport_backend alembic downgrade -1
   ```
   Or restore the pre-release verified dump via `./infrastructure/scripts/restore_postgres.sh <backup.dump>`.
3. **Post-Rollback Verification:** Confirm `/api/v1/ready` returns `200`, `omniclinic_http_requests_total` 5xx rate returns to `0`, and `alembic current` matches the rolled-back release.

> **Local Environment Note:** During this audit on Windows, the Docker Desktop daemon was not running locally, so the Dockerfile and Compose overlays were verified structurally and via GitHub Actions CI smoke tests; live local Docker build execution requires starting Docker Desktop first.
