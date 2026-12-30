# OmniClinic AI — Observability & Monitoring Guide

OmniClinic AI implements the three pillars of production observability — **Structured JSON Logs**, **OpenTelemetry Distributed Tracing**, and **Prometheus Metrics + Provisioned Grafana Dashboards & Alert Rules** — without leaking patient PII or secrets.

---

## 1. Architecture Overview

```mermaid
flowchart LR
    API["FastAPI Backend\n(:8000)"] -->|"stdout JSON"| LOGS["Structured Logs\n(LogRedactor + Request/Corr ID)"]
    API -->|"GET /metrics"| PROM["Prometheus v3.1\n(:9090, 15s scrape)"]
    PROM --> ALERTS["Alert Rules\n(alerts.yml)"]
    PROM --> GRAF["Grafana 11.4\n(:3001, Auto-Provisioned)"]
    API -->|"Optional OTLP HTTP"| OTEL["OTLP Collector\n(Jaeger / Tempo / Honeycomb)"]
```

---

## 2. Structured JSON Logging (`backend/app/core/logging.py`)

Every log line is emitted as single-line UTF-8 JSON containing:
- `timestamp` (UTC ISO-8601)
- `level`, `service`, `logger`
- `request_id` (`X-Request-ID`) and `correlation_id` (`X-Correlation-ID`)
- `tenant_slug` (non-PII workspace slug, never patient IDs)
- `operation`, `duration_ms`, `status_code`, `error_class` (where applicable)
- `message` and `exception` passed through `LogRedactor.redact()` (masking Bearer JWTs, Egyptian national IDs, credit cards, emails, phone numbers, Telegram bot tokens, and secret assignments).

---

## 3. Distributed Tracing (`backend/app/observability/tracing.py`)

Instrumented end-to-end span hierarchy:

```text
http.post (/api/v1/chat/messages)
 └── message_engine.process_inbound
      └── ai_pipeline.process
           ├── ai_pipeline.tool_execution
           ├── rag.retrieve
           │    └── rag.rerank
           └── ai_pipeline.llm_generation
                └── llm.gemini.generate
 └── webhook.escalation.dispatch  (supervised background task, if escalated)
```

Enable remote trace export by installing the optional OTLP extra (`uv sync --extra otlp`) and setting:
```bash
OTEL_SERVICE_NAME=omniclinic-ai-backend
OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318/v1/traces
```

---

## 4. Prometheus Metrics (`GET /metrics`)

Implemented in `backend/app/observability/metrics.py`:

| Metric | Type | Labels | Purpose |
| --- | --- | --- | --- |
| `omniclinic_http_requests_total` | Counter | `method`, `route`, `status_code` | Request rate & 4xx/5xx error rate |
| `omniclinic_http_request_duration_seconds` | Histogram | `method`, `route` | API p50 / p95 / p99 latency |
| `omniclinic_http_requests_in_flight` | Gauge | — | Real-time concurrency pressure |
| `omniclinic_db_pool_connections` | Gauge | `state` (`checked_in`/`checked_out`/`overflow`) | Async SQLAlchemy pool saturation |
| `omniclinic_redis_healthy` | Gauge | — | Redis availability (`1=up`, `0=degraded`) |
| `omniclinic_worker_tasks_active` | Gauge | — | Supervised background task count |
| `omniclinic_ai_stage_duration_seconds` | Histogram | `stage` | Per-stage latency (guardrail, RAG, LLM, etc.) |
| `omniclinic_ai_provider_requests_total` | Counter | `provider`, `model`, `outcome` | Upstream success / timeout / error / circuit_open |
| `omniclinic_ai_provider_latency_seconds` | Histogram | `provider`, `model` | Upstream LLM p50/p95 latency |
| `omniclinic_ai_provider_retries_total` | Counter | `provider`, `reason` | Retry pressure on 429 / 503 / timeouts |
| `omniclinic_ai_tokens_total` | Counter | `provider`, `model`, `token_type` | Prompt & completion token consumption |
| `omniclinic_ai_estimated_cost_usd_total` | Counter | `provider`, `model` | FinOps spend tracking |
| `omniclinic_rag_retrieval_duration_seconds` | Histogram | `mode` | Hybrid RAG retrieval duration |
| `omniclinic_rag_hits_total` | Counter | `mode`, `has_hits` | Grounded hit rate vs abstention rate |
| `omniclinic_escalations_total` | Counter | `reason`, `intent` | Clinical/human handoff volume |
| `omniclinic_circuit_breaker_state` | Gauge | `name` | `0=closed`, `1=half_open`, `2=open` |
| `omniclinic_rate_limit_rejections_total` | Counter | `backend` | HTTP 429 rejections (Redis vs local fallback) |

---

## 5. Grafana Dashboard & Alerting Rules

- **Prometheus config:** `infrastructure/observability/prometheus/prometheus.yml`
- **Alert rules:** `infrastructure/observability/prometheus/alerts.yml`
  - `HighApiErrorRate` (>5% 5xx for 3m, critical)
  - `HighApiP95Latency` (p95 >2.5s for 5m, warning)
  - `AiProviderOutage` (`gemini_llm` circuit breaker OPEN for 1m, critical)
  - `DatabasePoolExhausted` (overflow >=15 for 2m, critical)
  - `RedisUnreachable` (`omniclinic_redis_healthy == 0` for 2m, warning)
  - `ExcessiveProviderRetryRate` (>0.5 retries/s for 5m, warning)
  - `BackgroundWorkerBacklog` (>25 active tasks for 3m, warning)
- **Auto-provisioned Grafana Dashboard:** `infrastructure/observability/grafana/provisioning/dashboards/omniclinic_overview.json` (7 panels covering API RPS, p50/p95/p99 latency, in-flight & workers, AI stage latencies, RAG latency & hit rate, provider reliability/circuit breakers, and DB pool + FinOps cost).

### Starting the Observability Stack
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile observability up -d
```
- **Prometheus UI:** `http://localhost:9090`
- **Grafana UI:** `http://localhost:3001` (credentials from `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD`)
