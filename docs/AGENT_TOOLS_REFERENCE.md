# 5. Agent Tools Reference — `AGENT_TOOLS_REFERENCE.md`

This reference documents every **implemented** AI tool in the codebase (**16 Clinic Manager tools + 2 Legacy E-Commerce tools = 18 total**). Planned or unimplemented tools are excluded.

All tools implement the `AITool` Protocol (`backend/app/ai/tools.py`), enforce Pydantic input validation inside `ToolRegistry.execute()`, are registered by `ClinicToolRegistryFactory.build()` (`backend/app/ai/clinic_tools/__init__.py`), and can be inspected or executed directly via:
- `GET /api/v1/clinic/tools?tenant_slug=nile-dental`
- `POST /api/v1/clinic/tools/{tool_name}/execute?tenant_slug=nile-dental`

> **Invocation Modes Legend:**
> - **Auto-Chat + API/n8n:** Auto-executed inside `SupportAIPipeline._execute_tools()` during chat turns AND callable via REST/n8n.
> - **API/n8n Ready:** Fully implemented and validated, invoked via `/clinic/tools/{tool_name}/execute` or n8n workflows (not auto-executed by the LLM inside `/chat/messages`).

---

## Group A — Clinic Profile, Catalog & Knowledge Tools (`backend/app/ai/clinic_tools/business_tools.py`)

### 1. `get_business_info` — `[Auto-Chat + API/n8n]`
- **Purpose:** Retrieve clinic profile (name, address, phone, email, timezone, currency, AI tone) and weekly working hours.
- **Implementation:** `GetBusinessInfoTool.execute()` (`business_tools.py`)
- **Input Schema (`EmptyToolInput`):** Required: none | Optional: none (`{}`).
- **DB Operations:** `BusinessRepository.get_business(tenant_id)` + `list_working_hours(tenant_id)`.
- **Output:** `{found, name, business_type, phone, email, address, timezone, currency, ai_tone, working_hours: [...]}`.
- **Error Cases:** Returns `{found: false}` if no business profile exists for the tenant.
- **When to Use / Example:** *"Where is the clinic located and are you open Fridays?"* → Returns Maadi address and Sat–Thu `10:00–21:00` (Friday closed).

### 2. `get_services` — `[Auto-Chat + API/n8n]`
- **Purpose:** List active clinic services with duration, EGP price, category, and preparation notes.
- **Implementation:** `GetServicesTool.execute()` (`business_tools.py`)
- **Input Schema (`GetServicesInput`):** Required: none | Optional: `category: str | None`, `active_only: bool = True`.
- **DB Operations:** `BusinessRepository.list_services(tenant_id, active_only, category)`.
- **Output:** `{count, services: [{id, code, name, category, duration_minutes, price, currency, preparation_notes}]}`.
- **Error Cases:** Empty list `{count: 0, services: []}` when filter matches nothing.
- **When to Use / Example:** *"How much is scaling & polishing and how long does it take?"* → `DENT-CLEAN`: `650 EGP`, `45 min`.

### 3. `get_staff` — `[Auto-Chat + API/n8n]`
- **Purpose:** Retrieve doctors/staff profiles, specialties, bios, and supported `service_codes`.
- **Implementation:** `GetStaffTool.execute()` (`business_tools.py`)
- **Input Schema (`GetStaffInput`):** Required: none | Optional: `specialty: str | None`, `service_code: str | None`.
- **DB Operations:** `BusinessRepository.list_staff(tenant_id, active_only=True)` + in-memory specialty/service-code filter.
- **Output:** `{count, staff: [{id, name, role_title, specialty, bio, service_codes}]}`.
- **Error Cases:** Returns `{count: 0, staff: []}` if no staff match.
- **When to Use / Example:** *"Who is your orthodontist?"* → Returns Dr. Mariam Hassan (`Orthodontics`).

### 4. `search_knowledge_base` — `[API/n8n Ready — Pipeline calls HybridRAGRetriever directly in Stage 4]`
- **Purpose:** Execute hybrid (Dense + BM25 + RRF) search over tenant policy/FAQ documents.
- **Implementation:** `SearchKnowledgeBaseTool.execute()` (`business_tools.py`)
- **Input Schema (`SearchKnowledgeInput`):** Required: `query: str (min_length=2)` | Optional: `category: str | None`, `top_k: int (1..10, default=4)`.
- **DB Operations:** `HybridRAGRetriever.retrieve()` via `KnowledgeRepository.list_active_chunks_with_docs()`.
- **Output:** `{count, citations: [{slug, title, chunk_index, score, snippet}]}`.
- **Error Cases:** Pydantic validation error if `query` < 2 chars; `{count: 0, citations: []}` when no relevant chunk exists.
- **When to Use / Example:** *"Is there a fee if I cancel 2 hours before my visit?"* → Returns `[clinic-policies#0]` (12-hour free cancellation window).

---

## Group B — Appointment Scheduling Tools (`backend/app/ai/clinic_tools/appointment_tools.py`)

### 5. `check_availability` — `[Auto-Chat + API/n8n]`
- **Purpose:** Compute open booking slots for a service and date (optionally filtered by doctor) honoring working hours, booking buffer, and active appointments.
- **Implementation:** `CheckAvailabilityTool.execute()` (`appointment_tools.py`)
- **Input Schema (`CheckAvailabilityInput`):** Required: `service_id: UUID`, `appointment_date: date` | Optional: `staff_id: UUID | None`.
- **DB Operations:** Reads `businesses`, `business_services`, `working_hours`, `staff_members`, `appointments` via `AppointmentService.check_availability()`.
- **Output:** `{date, service_name, duration_minutes, available_count, slots: [{start_time, end_time, staff_id, staff_name}]}`.
- **Error Cases:** `ResourceNotFoundError` for unknown `service_id`; returns `slots: []` on closed days (Friday).
- **When to Use / Example:** *"What slots are open tomorrow for teeth whitening?"*

### 6. `create_appointment` — `[API/n8n Ready]`
- **Purpose:** Create a new booking with double-booking prevention and auto-promote customer `lead_status` to `booked`.
- **Implementation:** `CreateAppointmentTool.execute()` (`appointment_tools.py`)
- **Input Schema (`CreateAppointmentToolInput`):** Required: `customer_id: UUID`, `service_id: UUID`, `appointment_date: date`, `start_time: datetime` | Optional: `staff_id: UUID | None`, `notes: str | None`, `source_channel: ChannelType = web_chat`.
- **Validation & DB Ops:** `AppointmentService.create_appointment()` checks working hours + overlap query + partial unique index → `INSERT appointments` + `UPDATE customers`.
- **Output:** `{appointment_id, status, appointment_date, start_time, end_time, staff_id}`.
- **Error Cases:** `ValidationDomainError (400)` outside working hours; `ConflictDomainError (409)` on overlapping doctor slot.
- **When to Use / Example:** Called by n8n workflow `Manage Clinic Appointments` once a patient confirms a slot.

### 7. `reschedule_appointment` — `[API/n8n Ready]`
- **Purpose:** Move an active appointment to a new date/time or staff member while re-checking conflicts.
- **Implementation:** `RescheduleAppointmentTool.execute()` (`appointment_tools.py`)
- **Input Schema (`RescheduleAppointmentToolInput`):** Required: `appointment_id: UUID`, `appointment_date: date`, `start_time: datetime` | Optional: `staff_id: UUID | None`, `notes: str | None`.
- **DB Operations:** `AppointmentService.reschedule_appointment()` excludes self (`exclude_appointment_id`) during overlap check and updates row.
- **Output:** `{appointment_id, status, appointment_date, start_time, end_time}`.
- **Error Cases:** `404` unknown appointment; `400` already cancelled/completed; `409` target slot busy.
- **When to Use / Example:** *"Move my Sunday appointment to Monday at 4 PM."*

### 8. `cancel_appointment` — `[API/n8n Ready]`
- **Purpose:** Cancel an appointment with an audit reason, immediately freeing the doctor's slot.
- **Implementation:** `CancelAppointmentTool.execute()` (`appointment_tools.py`)
- **Input Schema (`CancelAppointmentToolInput`):** Required: `appointment_id: UUID` | Optional: `reason: str | None`.
- **DB Operations:** `UPDATE appointments SET status='cancelled', cancellation_reason=...`.
- **Output:** `{appointment_id, status: "cancelled", cancellation_reason}`.
- **Error Cases:** `404` if appointment does not exist in tenant.
- **When to Use / Example:** *"Something came up today, please cancel my 5 PM visit."*

### 9. `get_appointments` — `[Auto-Chat + API/n8n]`
- **Purpose:** List appointments filtered by patient, date, or status.
- **Implementation:** `GetAppointmentsTool.execute()` (`appointment_tools.py`)
- **Input Schema (`GetAppointmentsToolInput`):** Required: none | Optional: `customer_id: UUID | None`, `appointment_date: date | None`, `status: AppointmentStatus | None`.
- **DB Operations:** `AppointmentRepository.list_appointments(...)`.
- **Output:** `{count, appointments: [{id, date, start_time, end_time, status, service_id, staff_id}]}`.
- **Error Cases:** Empty list when no appointments match.
- **When to Use / Example:** *"When is my next appointment?"*

---

## Group C — CRM, Follow-ups, Reviews & Escalation Tools (`backend/app/ai/clinic_tools/crm_tools.py`)

### 10. `get_customer_profile` — `[Auto-Chat + API/n8n]`
- **Purpose:** Fetch patient profile, `lead_status`, tags, preferences, and persistent notes.
- **Implementation:** `GetCustomerProfileTool.execute()` (`crm_tools.py`)
- **Input Schema (`CustomerIdInput`):** Required: `customer_id: UUID`.
- **DB Operations:** `CRMRepository.get_customer()` + `list_notes()`.
- **Output:** `{found, customer_id, display_name, phone, email, lead_status, preferred_language, tags, preferences, notes}`.
- **Error Cases:** `{found: false}` if customer not found in tenant.
- **When to Use / Example:** Auto-loaded in chat so the AI remembers clinical preferences (e.g., needle anxiety).

### 11. `update_customer_profile` — `[API/n8n Ready]`
- **Purpose:** Update patient contact details, language, `lead_status`, `tags`, or `preferences`.
- **Implementation:** `UpdateCustomerProfileTool.execute()` (`crm_tools.py`)
- **Input Schema (`UpdateCustomerToolInput`):** Required: `customer_id: UUID` | Optional: `display_name`, `phone`, `email`, `preferred_language`, `lead_status`, `tags`, `preferences`.
- **DB Operations:** `UPDATE customers` via `CRMService.update_customer()`.
- **Error Cases:** `404` if customer not found.

### 12. `save_customer_note` — `[API/n8n Ready]`
- **Purpose:** Append a persistent long-term note to the patient's CRM record.
- **Implementation:** `SaveCustomerNoteTool.execute()` (`crm_tools.py`)
- **Input Schema (`SaveNoteToolInput`):** Required: `customer_id: UUID`, `note: str (min_length=2)` | Optional: `author_name: str = "Clinic AI"`.
- **DB Operations:** `INSERT INTO customer_notes (author_type='ai', ...)`.
- **Output:** `{note_id, customer_id, note}`.
- **When to Use / Example:** Patient mentions *"I'm allergic to penicillin"* → saved permanently for staff & future chats.

### 13. `create_followup` — `[API/n8n Ready]`
- **Purpose:** Schedule an automated future outreach (lead nurture or appointment reminder) picked up by n8n's hourly scheduler.
- **Implementation:** `CreateFollowupTool.execute()` (`crm_tools.py`)
- **Input Schema (`CreateFollowupToolInput`):** Required: `customer_id: UUID`, `scheduled_for: datetime` | Optional: `followup_type = "lead_nurture"`, `channel = whatsapp`, `appointment_id`, `message_template`.
- **DB Operations:** `INSERT INTO followups (status='scheduled', ...)`.
- **Output:** `{followup_id, status: "scheduled", scheduled_for}`.

### 14. `send_review_request` — `[API/n8n Ready]`
- **Purpose:** Record a post-visit feedback outreach and stamp `appointments.feedback_requested_at` to prevent duplicate requests.
- **Implementation:** `SendReviewRequestTool.execute()` (`crm_tools.py`)
- **Input Schema (`SendReviewRequestInput`):** Required: `customer_id: UUID` | Optional: `appointment_id: UUID | None`, `channel: ChannelType = whatsapp`.
- **DB Operations:** Inserts `followup` (`post_visit_feedback`) + updates `appointments.feedback_requested_at`.
- **Output:** `{followup_id, status, review_url_configured}`.

### 15. `escalate_to_human` — `[API/n8n Ready — Pipeline also auto-escalates in Stage 7]`
- **Purpose:** Open a human handoff ticket and pause automated AI responses on the conversation.
- **Implementation:** `EscalateToHumanTool.execute()` (`crm_tools.py`)
- **Input Schema (`EscalateToolInput`):** Required: `conversation_id: UUID`, `reason: str`, `summary: str` | Optional: `confidence_score: float = 0.4`.
- **DB Operations:** `INSERT escalations` + `UPDATE conversations SET status='escalated'`.
- **Output:** `{escalation_id, conversation_id, status: "escalated"}`.

### 16. `notify_business_owner` — `[API/n8n Ready]`
- **Purpose:** Log a high-severity owner alert in `workflow_runs` and trigger `EscalationWebhookNotifier` when configured.
- **Implementation:** `NotifyOwnerTool.execute()` (`crm_tools.py`)
- **Input Schema (`NotifyOwnerInput`):** Required: `title: str`, `message: str` | Optional: `severity: str = "high"`, `conversation_id: UUID | None`.
- **DB Operations:** `INSERT workflow_runs (workflow_key='owner_alert', ...)` + optional webhook dispatch.
- **Output:** `{notified, run_id, escalation_phone, severity}`.

---

## Group D — Legacy E-Commerce Tools (`backend/app/ai/tools.py`, `nile-mart` Only)

17. **`lookup_order_status` `[Auto-Chat for legacy tenant]`:** Queries `orders` by `order_number` (e.g., `NM-1001`).
18. **`check_return_eligibility` `[Auto-Chat for legacy tenant]`:** Validates 14-day return eligibility window on delivered orders.
