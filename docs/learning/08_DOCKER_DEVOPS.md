# 08 — Docker, Networking & DevOps Deep Dive

> Complete infrastructure breakdown of `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, container networking on Windows Docker Desktop, and `.github/workflows/ci.yml`.

---

## 1. Infrastructure Isolation Strategy (Protecting Host Services)

The development machine already runs protected services (`n8n` on `:80`, `evolution_api` on `:8080`, `evolution_postgres`, `evolution_redis`). OmniSupport AI guarantees **zero interference** via strict isolation:
- Dedicated container prefixes: `omnisupport_*`
- Dedicated bridge network: `omnisupport_net` (internal DNS resolution by service name)
- Dedicated persistent volumes: `omnisupport_pg_data`, `omnisupport_redis_data` (survive `restart` and `up --build`)
- Non-conflicting host ports: `5433`, `6380`, `8000`, `5173`

---

## 2. Container Inventory (`docker-compose.yml`)

| Container | Image / Build | Port Mapping (`Host -> Container`) | Healthcheck & Restart | Responsibility |
| :--- | :--- | :--- | :--- | :--- |
| `omnisupport_postgres` | `pgvector/pgvector:pg16` | `5433 -> 5432` | `pg_isready` every 5s / `unless-stopped` | Relational DB + `pgvector` extension (`init_pgvector.sql` on first init) |
| `omnisupport_redis` | `redis:7-alpine` | `6380 -> 6379` | `redis-cli ping` every 5s / `unless-stopped` | Health-monitored cache layer reserved for rate limiting & caching |
| `omnisupport_backend` | Build `./backend/Dockerfile` | `8000 -> 8000` | Python `urllib` on `/api/v1/health` every 10s | Runs `alembic upgrade head`, FastAPI/Uvicorn, and `TelegramPollingWorker` |
| `omnisupport_frontend` | Build `./frontend/Dockerfile` | `5173 -> 80` | Depends on `backend: service_healthy` | Nginx serving static React build + reverse proxy for `/api/` |

```mermaid
flowchart LR
    Dev["Developer Browser (Windows)"] -->|"http://localhost:5173"| FE["omnisupport_frontend (Nginx :80)"]
    FE -->|"omnisupport_net -> omnisupport_backend:8000"| BE["omnisupport_backend (FastAPI)"]
    BE -->|"omnisupport_net -> omnisupport_postgres:5432"| PG[("omnisupport_postgres + pg_data")]
    BE -->|"omnisupport_net -> omnisupport_redis:6379"| RD[("omnisupport_redis + redis_data")]
    BE <-->|"host.docker.internal:8080"| EVO["Protected Host: evolution_api"]
    BE -->|"host.docker.internal:80"| N8N["Protected Host: n8n"]
```

---

## 3. Dockerfile Engineering & Nginx Dynamic DNS Fix

### A) `backend/Dockerfile`
- **Slim Base:** `python:3.12-slim` minimizes image attack surface and pull time.
- **Layer-Cache Ordering:** Copies `pyproject.toml` and installs dependencies (`pip install --no-cache-dir .`) **before** copying `app/` and `migrations/`. Code-only edits hit Docker's build cache on the dependency layer, cutting rebuilds from ~4 minutes to ~3 seconds.
- **Least Privilege:** Creates and switches to non-root user `appuser`.
- **Idempotent Startup `CMD`:**
  ```sh
  sh -c "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"
  ```
  Automatically applies pending schema migrations on every startup before opening HTTP traffic.

### B) `frontend/Dockerfile` (Multi-Stage Build) & `frontend/nginx.conf`
- **Stage 1 (`node:22-alpine AS builder`):** Runs `npm ci` and `npm run build`, producing static assets in `dist/`.
- **Stage 2 (`nginx:1.27-alpine`):** Copies only `dist/` and `nginx.conf`—discarding Node.js, TypeScript, and `node_modules` from the final production image.
- **Production-Grade Nginx Upstream Resolution (`frontend/nginx.conf`):**
  ```nginx
  resolver 127.0.0.11 valid=10s ipv6=off;

  location /api/ {
      set $backend_upstream http://omnisupport_backend:8000;
      proxy_pass $backend_upstream;
  }
  ```
  - **Why this matters:** By default, Nginx resolves upstream hostnames **once at startup** and caches the container IP forever. If you recreate `omnisupport_backend` (which gets a new bridge IP), Nginx returns `502 Bad Gateway` until restarted. Using Docker's embedded DNS (`127.0.0.11`) with a runtime variable (`set $backend_upstream`) forces fresh DNS re-resolution every 10 seconds—eliminating stale-IP `502` outages completely.

---

## 4. Docker Networking Cheat Sheet (Classic DevOps Interview Topic)

| Address Type | Resolves To | Real Example in OmniSupport AI |
| :--- | :--- | :--- |
| **`localhost` / `127.0.0.1`** | The **same host or same container** executing the call | Browser on Windows opens `http://localhost:5173`; backend healthcheck probes `http://localhost:8000/api/v1/health` inside its own container |
| **Docker Service Name** | Another container on the **same bridge network (`omnisupport_net`)** | Backend connects to `omnisupport_postgres:5432` and `omnisupport_redis:6379`; Nginx proxies to `omnisupport_backend:8000` |
| **`host.docker.internal`** | The **host machine (Windows)** from inside a container (`extra_hosts: host-gateway`) | `omnisupport_backend` calls host `evolution_api` at `http://host.docker.internal:8080` and host `n8n` at `http://host.docker.internal:80`; host `evolution_api` posts webhooks to `http://host.docker.internal:8000` |
| **Ephemeral Container IP** (`172.x.x.x`) | Temporary DHCP address assigned per container start | **Never hardcode**—changes across container recreations |
| **Public HTTPS URL** (`https://...ngrok...`) | Internet-routable TLS endpoint | Required for **Meta Messenger** webhooks (or Telegram webhook mode) to reach a local machine |

---

## 5. CI/CD Pipeline (`.github/workflows/ci.yml`)

Every push or pull request to `main` executes two parallel GitHub Actions jobs:
1. **`backend-quality-and-evals` (Python 3.12):**
   - `ruff check app tests migrations` (linting & style)
   - `mypy app tests` (strict static type checking)
   - `pytest -v` (25 unit + integration + n8n + Eval CI Gate tests)
   - `python -m app.evaluation.runner` (24-case multilingual RAG ablation report)
2. **`frontend-build` (Node 22):**
   - `npm ci` → `npm run typecheck` (`tsc --noEmit`) → `npm run build` (`vite build`)

> **Honest Production Note:** Cloud deployment manifests (TLS termination, managed secrets manager, automated Postgres PITR backups, horizontal multi-worker Uvicorn/Gunicorn autoscaling) are **not implemented yet**—the current stack is optimized for reproducible local runs and CI verification.

---

## 6. Interview Defense Notes

- **"Why did Nginx throw `502 Bad Gateway` after you rebuilt only the backend container, and how did you fix it?"**
  Nginx cached the old container IP of `omnisupport_backend` at boot. Adding `resolver 127.0.0.11 valid=10s ipv6=off;` and storing the target in a variable (`set $backend_upstream ...`) makes Nginx re-query Docker's internal DNS dynamically.
- **"Why use a multi-stage Dockerfile for the React frontend?"**
  It keeps the Node toolchain and hundreds of megabytes of `node_modules` out of the final runtime image, shrinking attack surface and deployment size to just Nginx + compiled static files.
- **"Why is `localhost:8080` wrong inside `omnisupport_backend` when calling Evolution API?"**
  Inside a container, `localhost` refers to the container's own loopback interface, not the Windows host. Reaching a sibling host service requires `host.docker.internal:8080` (mapped via `extra_hosts: host-gateway`).
