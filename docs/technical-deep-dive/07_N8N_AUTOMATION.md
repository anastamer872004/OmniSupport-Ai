# PART 6 — Complete n8n Automation Architecture (`07_N8N_AUTOMATION.md`)

Verified directly via `n8n-skills_n8n-mcp` (`search_workflows`, `get_workflow_details`, `search_workflow_executions`) against the live host n8n instance (`http://localhost:80`) and cross-checked against the 16 JSON files in `n8n/workflows/`.

---

## 1. Local Disk JSONs vs. Live Published n8n Instance (Exact Diff)

| State | Count | Verified Reality |
|---|---|---|
| **Local Repo Templates (`n8n/workflows/*.json`)** | **16 files** | `01_unified_incoming_messages.json` … `16_daily_business_reports.json`. Reference blueprints validated by `tests/unit/test_n8n_workflows.py`; `active: false`; use `$env.CLINIC_API_URL` (throws runtime error in n8n 2.47.5 unless env access is unblocked). |
| **Live Published Workflows on Host n8n (`:80`)** | **8 workflows** | Consolidated, production-tuned workflows (`active: true`, `availableInMCP: true`, `timezone: Africa/Cairo`) targeting `http://host.docker.internal:8000` and `nile-dental`. All 7 operational workflows bind `settings.errorWorkflow = "7PHtSj5cqLretPnm"`. |
| **Runtime-Verified Executions** | **6 manual + 1 live hourly cron** | Manual tests `Exec #619–#624` all `status: "success"`; hourly schedule `qrZ3hzdIb14ulHNz` verified running automatically every hour (`Exec #625–#630`, `mode: "trigger"`, `status: "success"`). |
| **Honest Telemetry Gap** | — | Live workflows dispatch alerts to `notifications` via `notify_business_owner`, but do **not** yet POST to `POST /api/v1/workflows/{id}/execute` to auto-populate `workflow_executions`. |

---

## 2. Live n8n ↔ FastAPI Topology

```mermaid
flowchart LR
    subgraph N8N["Live Host n8n (:80) — 8 Published Active Workflows"]
        W1["sGgyFQd8Pnyi7MAT\nRoute Omnichannel Messages\nPOST /webhook/omnisupport-inbound/:channel"]
        W2["XcrfvANdaN5NlVP9\nDispatch Escalation Alerts\nPOST /webhook/omnisupport-escalation"]
        W3["3da3ePNJJvdH4xqE\nSync Hybrid RAG KB\nPOST /webhook/omnisupport-kb-upsert"]
        W4["nxV2kF09vZcbMsRq\nManage Appointments\nPOST /webhook/clinic-appointments"]
        W5["qrZ3hzdIb14ulHNz\nHourly Reminders (Cron :00)\nLIVE Exec #625-#630"]
        W6["dgUGjHaO4kNgNq0Y\nPost-Visit Feedback\nPOST /webhook/clinic-feedback"]
        W7["S8Llv3tT9cLzFp9J\nDaily Analytics (21:00 Cairo)"]
        W8["7PHtSj5cqLretPnm\nGlobal Error Handler\n(errorTrigger)"]
    end

    subgraph FastAPI["FastAPI Backend (http://host.docker.internal:8000)"]
        A1["POST /api/v1/webhooks/:channel"]
        A2["POST /api/v1/knowledge/documents"]
        A3["POST /api/v1/appointments\n/{id}/reschedule | /{id}/cancel"]
        A4["POST /api/v1/followups/run-due"]
        A5["POST /api/v1/reviews"]
        A6["GET /api/v1/analytics/clinic-overview"]
        A7["POST /api/v1/clinic/tools/notify_business_owner/execute"]
    end

    W1 --> A1
    W1 -. "If escalated=true" .-> W2
    W2 & W5 & W7 & W8 --> A7
    W3 --> A2
    W4 --> A3
    W5 --> A4
    W6 --> A5
    W7 --> A6
```

---

## 3. Node-by-Node Breakdown of All 8 Published Workflows

1. **`Route Clinic Omnichannel Messages` (`sGgyFQd8Pnyi7MAT` — 6 nodes — Verified `Exec #624`):**
   - *Trigger:* `POST /webhook/omnisupport-inbound/:channel` (`rawBody: true`, `responseMode: responseNode`).
   - *Forward Node:* `POST http://host.docker.internal:8000/api/v1/webhooks/{{channel}}?tenant_slug={{query.tenant_slug || 'nile-dental'}}`, forwarding `apikey`, `x-hub-signature-256`, `x-telegram-bot-api-secret-token` (`retryOnFail: true, maxTries: 3, waitBetweenTries: 5000, onError: continueErrorOutput`).
   - *Branching:* Error output → `Respond Upstream Error` (`HTTP 502`). Success → IF node checks `Boolean(turns?.[0]?.trace?.escalated)` → True pushes to `http://localhost:5678/webhook/omnisupport-escalation` (`onError: continueRegularOutput`) → `Respond Webhook OK` (`HTTP 200`).

2. **`Manage Clinic Appointments (Book, Reschedule, Cancel)` (`nxV2kF09vZcbMsRq` — 8 nodes — Verified `Exec #623`):**
   - *Trigger:* `POST /webhook/clinic-appointments`.
   - *Switch Node (`Route Booking Action`):* Branches case-insensitively on `body.action` into `book` (`POST /api/v1/appointments`), `reschedule` (`POST /api/v1/appointments/{{id}}/reschedule`), `cancel` (`POST /api/v1/appointments/{{id}}/cancel`), and fallback `Invalid Action` (`HTTP 400`).
   - *Dynamic Conflict Handling (`Respond Appointment Error`):* Wired to all 3 HTTP error outputs; returns status `$json.statusCode === 409 ? 409 : ($json.statusCode === 422 ? 422 : 502)` with `error: "double_booking_conflict"` on `409`.

3. **`Run Scheduled Clinic Reminders & Lead Follow-ups` (`qrZ3hzdIb14ulHNz` — 3 nodes — LIVE Verified `Exec #625–#630`):**
   - *Trigger:* Hourly `Schedule Trigger` at minute `:00`.
   - *Execution:* `POST /api/v1/followups/run-due?tenant_slug=nile-dental` (executes due reminders respecting `opt_out_followups`), followed by **`Log Reminder Batch Summary` with `executeOnce: true`** posting a single consolidated count (`$("Execute Due Reminders & Follow-ups").all().length`) to `notify_business_owner`.

4. **`Process Post-Visit Clinic Feedback & Google Reviews` (`dgUGjHaO4kNgNq0Y` — 4 nodes — Verified `Exec #621`):**
   - *Trigger:* `POST /webhook/clinic-feedback` → `POST /api/v1/reviews` (`CRMService.submit_review()` atomically routes `4–5★` to Google Review follow-ups or alerts staff on `1–3★`) → responds `201` or `502`.

5. **`Send Daily Clinic Analytics Report` (`S8Llv3tT9cLzFp9J` — 3 nodes — Verified `Exec #619`):**
   - *Trigger:* Daily `21:00` (`Africa/Cairo`) → `GET /api/v1/analytics/clinic-overview?tenant_slug=nile-dental` → formats summary using Luxon `$now.setZone("Africa/Cairo").toFormat("yyyy-MM-dd")` → posts to `notify_business_owner` (`category: "daily_report"`).

6. **`Sync Clinic Hybrid RAG Knowledge Base` (`3da3ePNJJvdH4xqE` — 4 nodes — Verified `Exec #622`):**
   - *Trigger:* `POST /webhook/omnisupport-kb-upsert` → `POST /api/v1/knowledge/documents` → responds `201` (`chunks_indexed`, `embedding_provider`) or `502`.

7. **`Dispatch Clinic Human Escalation Alerts` (`XcrfvANdaN5NlVP9` — 4 nodes — Active):**
   - *Trigger:* `POST /webhook/omnisupport-escalation` → calls `notify_business_owner` (`category: "human_escalation"`, `severity: "critical"`) → responds `200` or `502`.

8. **`Handle Clinic Workflow Errors & Alert Owner` (`7PHtSj5cqLretPnm` — 2 nodes — Active Global Error Handler):**
   - *Trigger:* `n8n-nodes-base.errorTrigger` → logs `workflow.name`, `execution.id`, and `execution.error.message` to `notify_business_owner` (`category: "n8n_workflow_error"`, `severity: "critical"`).

---

## 4. Practical Test & Interview Note

```powershell
# Trigger live n8n Hybrid RAG KB sync webhook
$kb = @{ tenant_slug="nile-dental"; slug="n8n-test-policy"; title="Valet Parking"; category="clinic_info"; content="Free underground valet parking is available for all NileSmile patients." } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:80/webhook/omnisupport-kb-upsert" -ContentType "application/json" -Body $kb | ConvertTo-Json
```
- **Interview Note:** Setting `executeOnce: true` on `Log Reminder Batch Summary` prevents n8n's default per-item execution loop from firing $N$ duplicate notifications when `POST /followups/run-due` returns $N$ processed reminders.
