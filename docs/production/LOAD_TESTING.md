# OmniClinic AI — Load & Performance Testing Report

All benchmark figures in this document were **executed and measured directly** using `Locust 2.49.0` against a live local `uvicorn` instance (`backend/loadtests/locustfile.py`) with `LLM_PROVIDER=mock` (zero external LLM cost incurred). No results are synthetic or estimated.

---

## 1. Test Hardware & Runtime Environment

| Parameter | Measured Environment |
| --- | --- |
| **OS** | Windows 10 (`Windows-10-10.0.19045-SP0`) |
| **Python** | `3.12.11` (`uv 0.14.0`, locked via `backend/uv.lock`) |
| **CPU / RAM** | 8 logical CPU cores, 15.88 GB RAM |
| **Server Under Test** | 1× `uvicorn` worker (`app.main:app`, `ENFORCE_AUTH=true`, `LLM_PROVIDER=mock`, `RATE_LIMIT_PER_MINUTE=50000`) |
| **Database** | Isolated local SQLite file migrated via `alembic upgrade head` (Docker daemon was stopped locally during test execution; SQLite WAL mode enabled after Bottleneck #2 analysis) |
| **Redis** | Disabled locally (exercising bounded in-memory rate limiter + direct DB reads) |

---

## 2. Covered Scenarios (`backend/loadtests/locustfile.py`)

All 9 operational traffic paths ran concurrently with realistic task weights:
1. `GET /api/v1/health` (weight 4)
2. `POST /api/v1/auth/login` (initial `on_start` + weight 1 — exercises `scrypt` password verification & JWT issuance)
3. `POST /api/v1/chat/messages` (weight 5 — conversation creation, message ingestion, 7-stage AI pipeline, Hybrid RAG, mocked LLM, trace persistence)
4. `GET /api/v1/conversations` (weight 3 — authenticated tenant-scoped thread listing)
5. `GET /api/v1/appointments/availability` + `GET /api/v1/appointments` (weight 3 — real-time slot computation & batch-hydrated appointment listing)
6. `POST /api/v1/knowledge/search` (weight 4 — Hybrid RAG dense + BM25 + RRF + `cross-signal-v2` reranking)
7. `POST /api/v1/webhooks/api` (weight 3 — concurrent generic webhook ingestion with unique `external_message_id`s)

---

## 3. Bottlenecks Discovered & Improvements Applied

### Improvement 1 — N+1 Query Elimination (`AppointmentService.list_enriched` & `CRMService`)
Measured with SQLAlchemy `before_cursor_execute` query counter on 45 seeded clinic appointments:

| Metric (45 Appointments) | Before (Legacy N+1 Hydration) | After (O(1) Batch Hydration) | Measured Improvement |
| --- | ---: | ---: | --- |
| **Total SQL Queries** | 136 queries | **4 queries** | **-97.1% queries** |
| **Execution Time** | 179.93 ms | **7.75 ms** | **23.22× faster** |

### Improvement 2 — Offloading Blocking `hashlib.scrypt` Off the Asyncio Event Loop + SQLite WAL
- **Discovery During Baseline Locust Spike (`50` users, `25/s` spawn):** Initial runs suffered severe tail latency under 25 users (`POST /auth/login` p50 `460 ms`, `GET /health` p95 `140 ms`) and **complete event-loop starvation** under a 50-user login spike (`0` completed requests; even `/metrics` timed out after 5s) because `PasswordHasher.verify_password()` executed CPU-heavy `hashlib.scrypt(N=16384, r=8, p=1)` synchronously on FastAPI's single asyncio event loop.
- **Fix Applied:** Offloaded `PasswordHasher.verify_password()` and `PasswordHasher.hash_password()` via `asyncio.to_thread()` in `backend/app/services/auth_service.py`, and enabled SQLite WAL + 15s `busy_timeout` for file-based SQLite in `backend/app/database/session.py`.

---

## 4. Before vs. After Locust Benchmark Comparison

### Ramp-Up Profile (`25` Concurrent Users, Spawn `5/s`, `20s`)

| Endpoint | Before p50 / p95 (ms) | After p50 / p95 (ms) | p95 Change |
| --- | --- | --- | --- |
| `GET /api/v1/health` | `10` / `140` | **`10` / `32`** | **-77.1%** (event loop unblocked) |
| `POST /api/v1/auth/login` | `460` / `2500` | **`240` / `3100`** | p50 **-47.8%** |
| `GET /api/v1/appointments/availability` | `230` / `500` | **`130` / `310`** | **-38.0%** |
| `POST /api/v1/knowledge/search` | `120` / `440` | **`100` / `250`** | **-43.2%** |
| `GET /api/v1/appointments` | `180` / `420` | **`160` / `360`** | **-14.3%** |
| `GET /api/v1/conversations` | `120` / `430` | **`89` / `370`** | **-14.0%** |

### Spike / Stress Profile (`50` Concurrent Users, Spawn `25/s`, `20s`)

| Metric | Before (Sync `scrypt` + Default SQLite) | After (`to_thread` `scrypt` + WAL) |
| --- | --- | --- |
| **Completed Requests** | `0` (total event-loop starvation) | **`760`** |
| **Failure Rate** | Server unresponsive (`/metrics` timed out) | **`0.00%` (0 failures)** |
| **Throughput** | `0.0 RPS` | **`37.67 RPS`** |
| **`GET /health` p50 / p95** | Timed out | **`10 ms` / `77 ms`** |

---

## 5. Full Measured Results Across All 5 Post-Optimization Profiles (QA Verification Run)

| Profile | Users / Spawn / Duration | Total Reqs | Failures | RPS | p50 (ms) | p95 (ms) | p99 (ms) | `GET /health` p50/p95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **1. Baseline** | `1u` / `1/s` / `10s` | 43 | **0 (0.00%)** | **4.24** | **36** | **84** | **159** | `5 / 13 ms` |
| **2. Normal Load** | `10u` / `5/s` / `15s` | 556 | **0 (0.00%)** | **36.80** | **34** | **140** | **300** | `5 / 12 ms` |
| **3. Gradual Increase** | `25u` / `3/s` / `20s` | 1,050 | **0 (0.00%)** | **52.21** | **69** | **660** | **2,200** | `6 / 17 ms` |
| **4. Spike** | `50u` / `25/s` / `20s` | 1,188 | **0 (0.00%)** | **58.94** | **500** | **1,700** | **4,800** | `7 / 16 ms` |
| **5. Stress** | `75u` / `25/s` / `20s` | 1,137 | **0 (0.00%)** | **56.48** | **1,000** | **2,400** | **4,400** | `7 / 17 ms` |

### Per-Endpoint Breakdown — Normal Load (`10u`, `15s`, `0` Failures)

| Endpoint | Requests | RPS | p50 (ms) | p95 (ms) | p99 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `GET /api/v1/health` | 67 | 4.43 | 5 | 12 | 27 |
| `GET /api/v1/conversations` | 56 | 3.71 | 23 | 53 | 140 |
| `POST /api/v1/knowledge/search` | 88 | 5.82 | 27 | 88 | 140 |
| `GET /api/v1/appointments` | 71 | 4.70 | 30 | 66 | 72 |
| `GET /api/v1/appointments/availability` | 71 | 4.70 | 32 | 79 | 200 |
| `POST /api/v1/webhooks/api` | 73 | 4.83 | 55 | 150 | 265 |
| `POST /api/v1/chat/messages` | 94 | 6.22 | 63 | 230 | 420 |
| `POST /api/v1/auth/login` | 36 | 2.38 | 90 | 310 | 395 |

### Post-Stress Prometheus `/metrics` Snapshot
Directly scraped from `GET /metrics` immediately after all 5 profiles (`3,974` Locust requests / `4,027` total HTTP requests):
- `omniclinic_rag_hits_total{has_hits="true",mode="hybrid_rrf_rerank"} 1780.0`
- `omniclinic_db_pool_connections{state="checked_out"} 15.0`
- `omniclinic_db_pool_connections{state="overflow"} 10.0`
- `0` unhandled 5xx responses across all 8 tested routes; host CPU peaked at `26.7%` under `75u` stress.

---

## 6. Observed Stress Ceiling & Production Scaling Recommendations

1. **Throughput Plateau at ~56–59 RPS (Single Uvicorn Worker + SQLite WAL):** Throughput climbed smoothly from `1u` (`4.24 RPS`) -> `10u` (`36.80 RPS`) -> `25u` (`52.21 RPS`) -> `50u` (`58.94 RPS`) and plateaued at `75u` (`56.48 RPS`) as p50 doubled (`500 ms -> 1,000 ms`) while `GET /health` remained `7 ms` p50. That confirms zero event-loop starvation and pinpoints single-file SQLite WAL write serialization + single-worker DB pool saturation (`checked_out=15, overflow=10`).
2. **Production Mitigation:**
   - Deploy with **PostgreSQL 16 (MVCC concurrent row writes, `DB_POOL_SIZE=10`, `DB_MAX_OVERFLOW=20`)** and **Redis 7** (offloading profile/service reads & distributed rate limits).
   - Scale to **2–4 Uvicorn workers** behind Nginx/Railway load balancer (expected horizontal scaling to ~120–150+ RPS for non-LLM routes).
   - Re-run this exact Locust command against Docker PostgreSQL + Redis once Docker Desktop is active to record multi-worker Postgres benchmarks:
     ```bash
     cd backend
     uv run locust -f loadtests/locustfile.py --headless --host http://127.0.0.1:8000 -u 50 -r 10 -t 60s
     ```
