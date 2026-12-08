# 7. n8n Workflows Deep Dive — `N8N_WORKFLOWS_DEEP_DIVE.md`

This guide documents the **actual live n8n architecture** (verified directly via `n8n-skills_n8n-mcp` against the running host n8n instance on `:80`) and compares it explicitly with the local JSON files in `n8n/workflows/`.

---

## 1. Local JSON Templates vs. Live n8n Instance (Exact Diff)

| Dimension | Local Repo Files (`n8n/workflows/*.json`) | Live Host n8n Instance (`http://localhost:80`) |
|---|---|---|
| **Workflow Count** | **16 modular JSON templates** (`01_unified_incoming_messages.json` … `16_daily_business_reports.json`) | **8 consolidated, production-tuned Clinic Manager workflows** (plus 12 unrelated personal user workflows left untouched) |
| **Activation State** | `active: false` (portable reference exports validated by `tests/test_n8n_workflows.py`) | **All 8 Published & Active**, live-tested (`Exec #619`–`#624`) |
| **Backend URL Resolution** | Uses `$env.CLINIC_API_URL` (throws runtime error in n8n 2.47.5 unless env access is unblocked) | Uses explicit **`http://host.docker.internal:8000`** and `tenant_slug=nile-dental` (zero env-var crashes) |
| **Error Handling Link** | No live workflow ID linked | All 7 operational workflows bind **`settings.errorWorkflow = "7PHtSj5cqLretPnm"`** |
| **DB Registry Sync** | 14 seeded default keys in `ClinicSeedService` | All 14 rows in PostgreSQL `workflow_registry` updated to point to the 8 live n8n workflow IDs |

---

## 2. n8n ↔ FastAPI Integration Topology

```mermaid
flowchart LR
    subgraph N8N["Host n8n Instance (:80) — 8 Published Workflows"]
        W_ERR["7PHtSj5cqLretPnm\nGlobal Error Handler"]
        W_OMNI["sGgyFQd8Pnyi7MAT\nOmnichannel Router"]
        W_ESC["XcrfvANdaN5NlVP9\nHuman Escalation Alerts"]
        W_RAG["3da3ePNJJvdH4xqE\nHybrid RAG KB Sync"]
        W_APPT["nxV2kF09vZcbMsRq\nManage Appointments"]
        W_REM["qrZ3hzdIb14ulHNz\nHourly Reminders & Follow-ups"]
        W_REV["dgUGjHaO4kNgNq0Y\nPost-Visit Feedback & Reviews"]
        W_RPT["S8Llv3tT9cLzFp9J\nDaily Analytics Report"]
    end

    subgraph API["FastAPI Backend (http://host.docker.internal:8000)"]
        E1["POST /api/v1/webhooks/generic"]
        E2["POST /api/v1/knowledge/documents"]
        E3["POST /api/v1/appointments\n/{id}/reschedule | /{id}/cancel"]
        E4["GET /api/v1/followups/due\nPATCH /api/v1/followups/{id}"]
        E5["POST /api/v1/reviews\nPOST /api/v1/clinic/tools/notify_business_owner/execute"]
        E6["GET /api/v1/analytics/clinic/summary\nGET /api/v1/analytics/summary"]
        E7["POST /api/v1/workflows/runs"]
    end

    W_OMNI --> E1
    W_RAG --> E2
    W_APPT --> E3
    W_REM --> E4
    W_REV --> E5
    W_RPT --> E6
    W_OMNI & W_ESC & W_RAG & W_APPT & W_REM & W_REV & W_RPT & W_ERR --> E7
    API -. "Async POST /webhook/clinic-escalation" .-> W_ESC
```

---

## 3. Detailed Breakdown of All 8 Published Clinic Workflows

### 1. `Handle Clinic Workflow Errors & Alert Owner` (`ID: 7PHtSj5cqLretPnm`)
- **Purpose:** Centralized safety net invoked automatically whenever any node throws an unhandled error in the other 7 workflows.
- **Trigger:** `n8n-nodes-base.errorTrigger`.
- **Execution Sequence:**
  1. Extracts `workflow.name`, `execution.id`, `execution.error.message`, and `lastNodeExecuted` from trigger payload.
  2. `POST /api/v1/workflows/runs` logs `status: "failed"` + error text into PostgreSQL `workflow_runs`.
  3. `POST /api/v1/clinic/tools/notify_business_owner/execute` fires a `severity: "high"` owner alert.

### 2. `Route Clinic Omnichannel Messages` (`ID: sGgyFQd8Pnyi7MAT` — Verified `Exec #624`)
- **Purpose:** Single webhook gateway routing external channel messages through FastAPI's AI pipeline and returning the reply.
- **Trigger:** `Webhook` (`POST /webhook/clinic-inbound`).
- **Nodes, Branching & Retry:**
  1. Validates `external_user_id` and `text` presence.
  2. `HTTP Request` → `POST /api/v1/webhooks/generic?tenant_slug=nile-dental` with `retryOnFail: true`, `maxTries: 2`.
  3. **IF Node** checks `{{$json.results[0].escalation_id}}` to branch escalation alerts when triggered.
  4. Logs execution telemetry to `POST /api/v1/workflows/runs` and replies synchronously via `Respond to Webhook`.

### 3. `Dispatch Clinic Human Escalation Alerts` (`ID: XcrfvANdaN5NlVP9`)
- **Purpose:** Receives real-time escalation events pushed by FastAPI's `EscalationWebhookNotifier`.
- **Trigger:** `Webhook` (`POST /webhook/clinic-escalation`).
- **Input Payload:** `{event, tenant_slug, channel, conversation_id, escalation_id, dialect, intent, confidence, reason, summary}`.
- **Execution Sequence:** Classifies severity (`intent === 'medical_emergency'` → `critical`), invokes `POST /api/v1/clinic/tools/notify_business_owner/execute`, records run in `/api/v1/workflows/runs`, and responds `200 OK`.

### 4. `Sync Clinic Hybrid RAG Knowledge Base` (`ID: 3da3ePNJJvdH4xqE` — Verified `Exec #622`)
- **Purpose:** Automated ingestion and re-indexing of clinic policies/FAQs into PostgreSQL `document_chunks` with 256-dim embeddings.
- **Trigger:** `Webhook` (`POST /webhook/clinic-kb-sync`).
- **Input Payload:** `{slug, title, category, language, content}`.
- **Execution Sequence:** Calls `POST /api/v1/knowledge/documents?tenant_slug=nile-dental`, logs indexed `chunk_count` to `/api/v1/workflows/runs`, and returns `{document_id, chunk_count}`.

### 5. `Manage Clinic Appointments (Book, Reschedule, Cancel)` (`ID: nxV2kF09vZcbMsRq` — Verified `Exec #623`)
- **Purpose:** Unified scheduling gateway handling booking, rescheduling, and cancellation with structured `409 Conflict` handling.
- **Trigger:** `Webhook` (`POST /webhook/clinic-appointments`).
- **Branching & Error Output:**
  - **Switch Node** routes on `{{$json.body.action}}`:
    - `book` → `POST /api/v1/appointments?tenant_slug=nile-dental`
    - `reschedule` → `POST /api/v1/appointments/{{id}}/reschedule?tenant_slug=nile-dental`
    - `cancel` → `POST /api/v1/appointments/{{id}}/cancel?tenant_slug=nile-dental`
  - Uses **`onError: "continueErrorOutput"`** so double-booking (`409 Conflict`) or closed-day (`400`) errors return a structured JSON conflict payload to the caller instead of crashing the workflow.
  - Logs every outcome to `POST /api/v1/workflows/runs`.

### 6. `Run Scheduled Clinic Reminders & Lead Follow-ups` (`ID: qrZ3hzdIb14ulHNz` — Verified `Exec #620`)
- **Purpose:** Automated 24h/2h appointment reminders and stalled-lead nurturing.
- **Trigger:** `Schedule Trigger` (hourly — `0 * * * *`).
- **Execution Sequence:**
  1. `GET /api/v1/followups/due?tenant_slug=nile-dental` fetches due scheduled items (`status='scheduled' AND scheduled_for <= now()`).
  2. **IF Node** skips empty batches.
  3. Iterates over due items, updates status to `sent` via `PATCH /api/v1/followups/{{id}}` (extension point for live Evolution WhatsApp send node), and records the batch summary in `/api/v1/workflows/runs`.

### 7. `Process Post-Visit Clinic Feedback & Google Reviews` (`ID: dgUGjHaO4kNgNq0Y` — Verified `Exec #621`)
- **Purpose:** Captures post-visit ratings, routes satisfied patients to Google Reviews, and escalates negative experiences immediately.
- **Trigger:** `Webhook` (`POST /webhook/clinic-feedback`).
- **Branching:**
  1. Persists review via `POST /api/v1/reviews?tenant_slug=nile-dental`.
  2. **IF Node** evaluates `{{$json.rating >= 4}}`:
     - **True (`4–5★`):** Returns thank-you payload with Google Review link.
     - **False (`1–3★`):** Calls `POST /api/v1/clinic/tools/notify_business_owner/execute` so the clinic manager can recover the patient immediately.
  3. Logs result to `/api/v1/workflows/runs`.

### 8. `Send Daily Clinic Analytics Report` (`ID: S8Llv3tT9cLzFp9J` — Verified `Exec #619`)
- **Purpose:** End-of-day operational & AI KPI digest for clinic leadership.
- **Trigger:** `Schedule Trigger` (daily at `21:00` Cairo time).
- **Execution Sequence:** Fetches `GET /api/v1/analytics/clinic/summary` + `GET /api/v1/analytics/summary`, aggregates bookings, projected EGP revenue, ratings, tokens, and USD AI cost, and persists the report to `/api/v1/workflows/runs` (ready to attach email/WhatsApp delivery).

---

## 4. Failure Propagation & Observability Sequence

```mermaid
sequenceDiagram
    participant Trigger as Schedule / Webhook
    participant WF as Operational Workflow
    participant API as FastAPI (:8000)
    participant ErrWF as Global Error Handler (7PHtSj5cqLretPnm)

    Trigger->>WF: Start Execution
    WF->>API: HTTP Request (retryOnFail=true, maxTries=2)
    alt 2xx Success
        API-->>WF: JSON Payload
        WF->>API: POST /api/v1/workflows/runs (status=success)
    else Unhandled 5xx / Timeout
        API-->>WF: Error
        WF--xErrWF: n8n triggers settings.errorWorkflow automatically
        ErrWF->>API: POST /api/v1/workflows/runs (status=failed, error_message)
        ErrWF->>API: POST /api/v1/clinic/tools/notify_business_owner/execute
    end
```
