# PART 10 — Complete Application User Manual (`11_APPLICATION_USER_MANUAL.md`)

Operational handbook for **Clinic Owners (`owner`)**, **Receptionists (`receptionist`)**, and **Doctors (`doctor`)** running **OmniClinic AI** from `http://localhost:5173`, mapping every user action to its exact FastAPI backend calls and PostgreSQL side effects. *(Zero frontend implementation details.)*

---

## 1. Login, Team Management & RBAC

- **Access URLs:** Clinic Dashboard at `http://localhost:5173` (interactive API docs at `http://localhost:8000/docs`).
- **Pre-Seeded Accounts (`tenant_slug = nile-dental`):**
  - **Owner (`*` permissions):** `owner@nilesmile.clinic` / `ClinicAdmin123!`
  - **Receptionist:** `reception@nilesmile.clinic` / `Reception123!`
  - **Doctor:** `doctor@nilesmile.clinic` / `Doctor123!`
- **Internal Flow:** `POST /api/v1/auth/login` verifies the `scrypt` password hash in `users`, updates `last_login_at`, writes an immutable `audit_logs` record (`user_login`), and returns a 12-hour HS256 JWT.
- **Managing Staff Roles:** Owner opens **Settings / Team** → `GET /api/v1/auth/users`, adds staff via `POST /api/v1/auth/register`, or updates roles/active status via `PATCH /api/v1/auth/users/{user_id}` (enforces `require_permission("users:write")` and logs to `audit_logs`).

---

## 2. Clinic Profile, Services, Doctors & Availability

- **Business Profile:** Open **Clinic Settings → Profile** to update clinic display name, phone, email, address, timezone (`Africa/Cairo`), currency (`EGP`), `google_review_url`, working hours, booking rules, and notification preferences. Calls `PUT /api/v1/clinic/profile` (`business_profiles`), immediately reflected in `get_business_info` and `send_review_request`.
- **Services Catalog:** Open **Services** to create (`POST /api/v1/clinic/services`) or edit (`PATCH /api/v1/clinic/services/{id}`) treatments (`code`, English/Arabic names, category, `duration_minutes`, `price_egp`, `is_active`). Duplicate codes return `409 Conflict`. Duration drives slot calculation and conflict checks; prices power `get_services`.
- **Doctors & Weekly Hours:** Open **Doctors / Staff** → `POST /api/v1/clinic/staff` inserts the provider in `staff` and auto-creates default Sat–Thu `10:00–20:00` availability in `staff_availability` (Friday off). Customize schedules via `PUT /api/v1/clinic/staff/{id}/availability` (atomic replace).

---

## 3. Customers (CRM), Appointments & Follow-ups

- **Customer CRM 360°:** Open **Customers** to search/filter by `lifecycle_status` (`lead`, `prospect`, `patient`, `vip`, `inactive`), view full 360° detail (`GET /api/v1/customers/{id}`), toggle `opt_out_followups` (`PATCH /api/v1/customers/{id}`), or attach persistent medical/preference notes (`POST /api/v1/customers/{id}/notes` → stored in `customer_notes` and auto-loaded by `get_customer_profile`).
- **Appointment Booking & Lifecycle:** Open **Appointments** → query open slots (`GET /api/v1/appointments/availability?date=YYYY-MM-DD`) → book (`POST /api/v1/appointments`). Internally, `AppointmentService.create_appointment()` checks overlaps + DB partial unique index, generates `APT-xxxx`, inserts into `appointments`, auto-schedules a 24-hour reminder in `followups`, and promotes the customer to `patient`. Reschedule (`POST /{id}/reschedule`), cancel (`POST /{id}/cancel` — frees slot immediately), or mark `completed`/`no_show` (`PATCH /{id}/status`).
- **Automated Follow-ups:** Inspect queue (`GET /api/v1/followups`), schedule manually (`POST /api/v1/followups`), or retry (`POST /api/v1/followups/{id}/retry`). Every hour, n8n workflow `qrZ3hzdIb14ulHNz` runs `POST /api/v1/followups/run-due` automatically.

---

## 4. Conversations, Human Takeover, AI Config & Knowledge Base

- **Live Chat & Inbox Takeover:** Test AI turns and inspect X-Ray traces in **Live Chat** (`POST /api/v1/chat/messages`). In **Inbox**, inspect threads (`GET /api/v1/conversations/{id}`), switch to human takeover (`POST /{id}/takeover` → sets `status="escalated"`, pausing automated AI replies), send manual staff replies (`POST /{id}/reply` as `human_agent`), and hand back to AI (`POST /{id}/release` → `status="open"`). Manage escalations via `GET /api/v1/escalations` and `PATCH /api/v1/escalations/{id}`.
- **AI Agent Configuration:** Open **AI Config** → `PUT /api/v1/clinic/agent-config` updates `business_profiles.ai_config_json` (`system_instructions`, `llm_model_preference`, `escalation_confidence_threshold`, `enabled_tools`)—applied immediately on the next message with zero restart.
- **Knowledge Base (RAG):** Open **Knowledge Base** to author policies (`POST /api/v1/knowledge/documents`) or upload `.txt`/`.md` files (`POST /api/v1/knowledge/upload-text`; *note:* binary PDFs are not parsed automatically). Verify indexing immediately via the live search bar (`POST /api/v1/knowledge/search`).

---

## 5. Reviews, Workflows, Integrations & Analytics

- **Reviews:** `GET /api/v1/reviews` and `POST /api/v1/reviews` (`4–5★` auto-queues Google Review link; `1–3★` creates an urgent staff alert in `notifications`).
- **Workflows & Integrations:** Monitor live n8n links (`GET /api/v1/workflows`), toggle active flags (`PATCH /api/v1/workflows/{id}`), check channel live/simulation readiness (`GET /api/v1/channels` & `GET /api/v1/integrations`).
- **Analytics & Owner Alerts:** View clinic KPIs (`GET /api/v1/analytics/clinic-overview`), AI token/cost FinOps (`GET /api/v1/analytics/overview`), and unread alerts (`GET /api/v1/notifications?unread_only=true`, mark read via `PATCH /api/v1/notifications/{id}/read`).
