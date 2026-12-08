# 10. ClinicFlow / OmniClinic AI User Manual — `CLINICFLOW_USER_MANUAL.md`

This operational manual guides clinic owners, managers, and receptionists through running **OmniClinic AI** day to day from the Clinic Dashboard (`http://localhost:5173`), explaining what happens inside the backend on every action and how to troubleshoot common issues.

---

## 1. Initial Setup & Signing In

1. **Where to Go:** Open `http://localhost:5173` in your browser (technical staff can also open interactive API docs at `http://localhost:8000/docs`).
2. **Pre-Seeded Demo Credentials (`nile-dental` — NileSmile Dental Clinic):**
   - **Clinic Owner (`owner`):** `owner@nilesmile.clinic` / `ClinicAdmin123!`
   - **Receptionist (`receptionist`):** `reception@nilesmile.clinic` / `Reception123!`
   - **Doctor (`doctor`):** `doctor@nilesmile.clinic` / `Doctor123!`
3. **What Happens Internally:** Submits `POST /api/v1/auth/login` → `AuthService` verifies the `scrypt` password hash, creates a `user_sessions` record, and returns an 8-hour HS256 JWT along with role permissions.
4. **How to Verify Readiness:** Open `http://localhost:8000/api/v1/ready` and confirm `"status": "ready"`, `"database": true`, and `"redis": true`.
5. **If It Fails:** Run `docker ps` and verify `omnisupport_backend`, `omnisupport_postgres`, `omnisupport_redis`, and `omnisupport_frontend` are all `Up`.

---

## 2. Clinic Configuration (Profile, Services, Doctors, Working Hours)

### A. Business Profile & AI Tone
1. **Where to Go:** Sidebar → **Clinic Settings** → **Business Profile**.
2. **What to Enter:** Clinic name, phone, email, address, timezone (`Africa/Cairo`), currency (`EGP`), emergency escalation phone, appointment buffer minutes, and AI tone (e.g., `warm_professional`).
3. **What Happens Internally:** `PUT /api/v1/clinic/profile` updates `businesses`. All future AI responses immediately pull the updated address, phone, and tone via `get_business_info`.
4. **Verify:** Save changes, then ask the AI in **Live Chat**: *"Where is the clinic located?"*

### B. Adding Services & Pricing
1. **Where to Go:** **Clinic Settings** → **Services**.
2. **What to Enter:** Unique service `code` (e.g., `DENT-IMPLANT`), name, category, `duration_minutes`, `price` (EGP), and patient `preparation_notes`.
3. **What Happens Internally:** `POST /api/v1/clinic/services` inserts into `business_services`. The duration controls automatic `end_time` calculation and double-booking checks.
4. **If It Fails:** A `409 Conflict` means that `code` is already taken—choose a unique code.

### C. Adding Doctors & Staff
1. **Where to Go:** **Clinic Settings** → **Doctors / Staff**.
2. **What to Enter:** Name, role title, specialty, phone/email, short bio, and the list of `service_codes` this provider performs.
3. **What Happens Internally:** `POST /api/v1/clinic/staff` writes to `staff_members`. Slot availability (`check_availability`) only proposes doctors whose `service_codes` include the requested service.

### D. Configuring Working Hours
1. **Where to Go:** **Clinic Settings** → **Working Hours**.
2. **What to Enter:** Open/close times (`HH:MM`) for each day (`0=Monday` through `6=Sunday`), or toggle `Closed` (e.g., Friday).
3. **What Happens Internally:** `PUT /api/v1/clinic/working-hours` updates `working_hours`. Any booking attempt on a closed day or outside operating hours is automatically rejected (`400 Validation Error`).

---

## 3. Connecting Communication Channels & Configuring the AI Agent

1. **Where to Go:** Check live readiness in Sidebar → **Channels** (`GET /api/v1/webhooks/channels/status`), and configure credentials in the project root `.env` file.
2. **What to Enter in `.env`:**
   - **Live Gemini AI:** `LLM_PROVIDER=gemini` and `GEMINI_API_KEY=<your-key>`
   - **Enable Live Outbound Replies:** `OUTBOUND_DELIVERY_ENABLED=true`
   - **WhatsApp (Evolution API):** `EVOLUTION_API_URL=http://host.docker.internal:8080`, `EVOLUTION_API_KEY`, `EVOLUTION_INSTANCE`; point Evolution API's webhook to `http://host.docker.internal:8000/api/v1/webhooks/whatsapp?tenant_slug=nile-dental`.
   - **Telegram (Local Polling, No Tunnel):** `TELEGRAM_BOT_TOKEN` and `TELEGRAM_POLLING_ENABLED=true`.
   - **n8n Escalation Alerts:** `N8N_ESCALATION_WEBHOOK_URL=http://host.docker.internal:80/webhook/clinic-escalation`.
3. **What Happens Internally:** Restart the backend (`docker compose up -d --force-recreate backend`) so `app_lifespan` reloads `ChannelAdapterRegistry` and `GeminiLLMProvider`.
4. **Verify:** Refresh **Channels** and confirm each configured channel switches from `Simulation` to `Live` with zero missing variables.

---

## 4. Uploading & Testing Knowledge Base Documents (RAG)

1. **Where to Go:** Sidebar → **Knowledge Base**.
2. **What to Enter:** Either author a document (`slug`, `title`, `category`, `language`, `content`) or upload a `.txt` / `.md` file (*Note:* binary `.pdf` files are not parsed automatically yet—paste text or upload `.txt`).
3. **What Happens Internally:** `POST /api/v1/knowledge/documents` or `/upload-text` runs `KnowledgeIngestionService`: splits text (550 chars, 80 overlap), normalizes Arabic, generates 256-dim embeddings, and atomically replaces `document_chunks`.
4. **Verify:** Run a test query in the page's search bar (`POST /api/v1/knowledge/search`) in English or Egyptian Arabic and verify the new document appears at the top with its `[slug#chunk_index]` citation.

---

## 5. Managing Appointments & Patients (Scheduling & CRM)

### A. Booking, Confirming, Rescheduling & Cancelling Appointments
1. **Where to Go:** Sidebar → **Appointments**.
2. **What to Enter:** Select patient, service, and date → click **Check Availability** (`GET /api/v1/appointments/availability`) → pick an open doctor slot → click **Book**.
3. **What Happens Internally:** `POST /api/v1/appointments` validates working hours and staff overlap, creates the booking, and auto-updates the patient's CRM `lead_status` to `booked`. Use row actions to **Confirm**, **Reschedule**, or **Cancel** (with reason).
4. **If It Fails:** `409 Conflict` = selected doctor already has an overlapping booking (pick another slot/doctor); `400 Validation Error` = closed weekday or outside clinic hours.

### B. Managing Patients & Long-Term Notes
1. **Where to Go:** Sidebar → **Patients / CRM**.
2. **What to Enter:** Search by name or phone, update `lead_status` (`interested`, `booked`, `active_patient`), edit tags, or add clinical/preference notes (e.g., *"Anesthetic allergy — prefers evening slots"*).
3. **What Happens Internally:** `POST /api/v1/customers/{id}/notes` writes to `customer_notes`, making the note immediately available to the AI on future conversations.

---

## 6. Handling Conversations & Human Handoff

1. **Where to Go:** Sidebar → **Live Chat** (simulate patient chat + inspect AI X-Ray traces) or **Inbox / Conversations** (manage live patient threads).
2. **How Human Handoff Works:**
   - When a patient reports an emergency (severe pain, bleeding, swelling), asks for a human, or triggers low confidence (`< 0.55`), the conversation flips to **`escalated`**, automated AI replies pause automatically, and n8n alerts the clinic owner.
   - Reception opens the thread in **Inbox**, reviews the **AI X-Ray Trace** (dialect, intent, confidence, tool calls, citations), sends a human reply (`POST /api/v1/conversations/{id}/reply`), and clicks **Resolve** when finished—or **Reopen** to hand the thread back to the AI.

---

## 7. Follow-ups, Analytics & Workflow Monitoring

- **Follow-ups:** Schedule automated lead follow-ups (`POST /api/v1/followups`). Every hour, n8n workflow `Run Scheduled Clinic Reminders & Lead Follow-ups` pulls due items from `GET /api/v1/followups/due` and marks them sent.
- **Analytics:** Open **Dashboard / Analytics** (`GET /api/v1/analytics/clinic/summary` + `/analytics/summary`) to review total bookings, projected EGP revenue, cancellation rate, average review score, AI token usage, and estimated USD cost.
- **Workflow Monitoring:** Open **Workflows** to inspect all 14 registered workflows (`workflow_registry`) and live execution logs (`workflow_runs`). For any `failed` run, open n8n at `http://localhost:80` and inspect the matching `external_execution_id`.

---

## 8. Common Troubleshooting Guide

| Symptom | Most Likely Cause | Immediate Fix |
|---|---|---|
| AI returns templated `Mock` replies instead of Gemini | `GEMINI_API_KEY` empty or `LLM_PROVIDER=mock` in `.env` | Set `GEMINI_API_KEY` and `LLM_PROVIDER=gemini` in `.env`, then recreate `omnisupport_backend` |
| AI stops replying to a patient in chat | Conversation is in `escalated` status (Human-in-the-loop pause) | Open **Inbox** and click **Reopen** or **Resolve** on that conversation |
| n8n HTTP Request node fails to connect to FastAPI | Node points to `localhost:8000` inside Docker | Use `http://host.docker.internal:8000` in n8n HTTP Request URLs |
| Appointment booking returns `400` on a valid date | Selected day is closed (Friday) or outside `working_hours` | Check **Working Hours** or query `/api/v1/appointments/availability` first |
