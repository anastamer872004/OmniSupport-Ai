# PART 9 — Complete Infrastructure & Deployment (`10_INFRASTRUCTURE_AND_DEPLOYMENT.md`)

Covers the isolated Docker Compose architecture (`docker-compose.yml`), `backend/Dockerfile`, PostgreSQL + `pgvector`, Redis status, Nginx reverse proxy (`frontend/nginx.conf`), host `n8n`/`evolution_api` connectivity, health checks, and backup/restore operations.

---

## 1. Isolated Docker Stack (`docker-compose.yml`)

Protected host services (`n8n` on `:80`, `evolution_api` on `:8080`, `evolution_postgres`, `evolution_redis`) remain completely untouched because this stack uses dedicated names, volumes, ports, and bridge network **`omnisupport_net`**:

| Container | Image / Build | Port Mapping | Restart Policy | Health Check |
|---|---|---|---|---|
| `omnisupport_postgres` | `pgvector/pgvector:pg16` | `5433:5432` | `unless-stopped` | `pg_isready -U omnisupport -d omnisupport` (`5s`, 10 retries) |
| `omnisupport_redis` | `redis:7-alpine` | `6380:6379` | `unless-stopped` | `redis-cli ping` (`5s`, 10 retries) |
| `omnisupport_backend` | `./backend/Dockerfile` (`python:3.12-slim`) | `8000:8000` | `unless-stopped` | Python `urllib` GET `http://localhost:8000/api/v1/health` (`10s`) |
| `omnisupport_frontend` | `./frontend/Dockerfile` (Nginx service) | `5173:80` | `unless-stopped` | Starts after `omnisupport_backend: service_healthy` |

**Persistent Volumes:** `omnisupport_pg_data` (`/var/lib/postgresql/data`) and `omnisupport_redis_data` (`/data`).

---

## 2. Backend Image & Startup Design (`backend/Dockerfile`)

```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml ./
RUN pip install --upgrade pip && pip install .
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
RUN useradd --create-home --shell /bin/bash appuser
USER appuser
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
```
- **Layer Caching:** Copying `pyproject.toml` and installing dependencies before `COPY app` avoids reinstalling packages on code-only rebuilds.
- **Least Privilege (`USER appuser`):** Runs Uvicorn as a non-root Linux user inside the container.
- **Safe Schema Sync:** Executes `alembic upgrade head` automatically before Uvicorn binds port `8000`.
- **`PYTHONUNBUFFERED=1`:** Flushes structured JSON logs immediately to `docker logs`.

---

## 3. PostgreSQL, Redis, Nginx Proxy & Host `n8n` Connectivity

- **PostgreSQL + `pgvector`:** Mounts `./infrastructure/database/init_pgvector.sql` (`CREATE EXTENSION IF NOT EXISTS vector;`) into `/docker-entrypoint-initdb.d/` on first volume boot. Backend connects internally over `omnisupport_net` at `omnisupport_postgres:5432`.
- **Redis (`omnisupport_redis`):** Reachable at `redis://omnisupport_redis:6379/0` (host `:6380`). **Honest Current State:** Pinged by `HealthService.check_readiness()` (`GET /api/v1/ready`); **not** yet used for runtime caching, sessions, or distributed rate limiting—provisioned as a ready scaling hook.
- **Nginx Reverse Proxy (`frontend/nginx.conf` — infrastructure routing only):**
  - Uses Docker's embedded DNS `resolver 127.0.0.11 valid=10s ipv6=off;` + variable `set $backend_upstream http://omnisupport_backend:8000;` so container restarts that reassign backend IPs never cause sticky `502 Bad Gateway` errors.
  - Proxies `/api/*` to FastAPI with `Host`, `X-Real-IP`, and `X-Forwarded-For` headers.
- **Host Connectivity (`extra_hosts: ["host.docker.internal:host-gateway"]`):**
  - Backend (container) → Host `n8n` (`http://host.docker.internal:80`) & `evolution_api` (`http://host.docker.internal:8080`).
  - Host `n8n` → Backend (`http://host.docker.internal:8000/api/v1/...`).

---

## 4. Essential Operations & Backup Commands (PowerShell)

```powershell
# Build & launch isolated stack without touching host n8n / evolution_api
docker compose up -d --build

# Recreate backend container after editing .env secrets
docker compose up -d --force-recreate omnisupport_backend

# Inspect container health & stream backend JSON logs
docker compose ps
docker logs -f omnisupport_backend --tail 100

# Compressed PostgreSQL backup (clinic DB only) & restore
docker exec omnisupport_postgres pg_dump -U omnisupport -d omnisupport -Fc > clinic_backup.dump
Get-Content -Encoding Byte clinic_backup.dump | docker exec -i omnisupport_postgres pg_restore -U omnisupport -d omnisupport --clean --if-exists

# Stop stack cleanly while preserving volumes (NEVER add -v or run global docker prune!)
docker compose down
```
