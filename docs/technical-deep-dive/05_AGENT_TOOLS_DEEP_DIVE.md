# PART 4B — Complete AI Agent Tools Reference (`05_AGENT_TOOLS_DEEP_DIVE.md`)

Exhaustive reference for every **implemented** tool in `backend/app/ai/clinic_tools/` and `backend/app/ai/tools.py` (**16 Clinic Manager tools + 2 Legacy E-Commerce tools = 18 total**).

Every tool conforms to `SupportTool` (`backend/app/ai/protocols.py`), is assembled by `ClinicToolRegistryFactory.build()` (`backend/app/ai/clinic_tools/__init__.py:116-150`), and executes via `SupportToolRegistry.run()` (`backend/app/ai/tools.py`), which records latency, catches Pydantic/runtime errors, and returns a typed `ToolCallRecord`.

> **Execution Surface:**
> - **All 16 Clinic Tools** are executable directly via `POST /api/v1/clinic/tools/{tool_name}/execute?tenant_slug=nile-dental&customer_external_id=...` (used by n8n and testing).
> - Tools marked **`[Auto-Chat]`** also auto-execute inside `SupportAIPipeline._execute_tools()` during `/chat/messages`.

---

## Group 1 — Business, Catalog & Knowledge Tools (`backend/app/ai/clinic_tools/business_tools.py`)

### 1. `get_business_info` — `[Auto-Chat + API/n8n]`
- **Class / Lines:** `GetBusinessInfoTool.execute()` (`business_tools.py:40-70`)
- **Input Schema (`EmptyToolArgs`):** None (`{}`).
- **DB Ops:** `BusinessRepository.get_profile(tenant_id)` (`business_profiles`).
- **Output:** `{found, business_type, display_name, tagline, phone, email, address, timezone, currency, working_hours, booking_rules, google_review_url}`.
- **Error / Fallback:** `{found: False, message: "Business profile not configured."}`.
- **Callers:** `SupportAIPipeline` on `CLINIC_INFO`, `PRICE_OBJECTION`, `FEEDBACK_REVIEW`.

### 2. `get_services` — `[Auto-Chat + API/n8n]`
- **Class / Lines:** `GetServicesTool.execute()` (`business_tools.py:73-118`)
- **Input Schema (`GetServicesArgs`):** Optional: `category (<=64)`, `query (<=120)`.
- **DB Ops:** `BusinessRepository.list_services(tenant_id, active_only=True, category=...)` + case-insensitive filter across `name`, `name_ar`, `category`, `description`.
- **Output:** `{count, services: [{id, code, name, name_ar, category, duration_minutes, price_egp, currency, description}]}`.
- **Callers:** `SupportAIPipeline` on `SERVICE_INQUIRY`, `PRICE_OBJECTION`.

### 3. `get_staff` — `[Auto-Chat + API/n8n]`
- **Class / Lines:** `GetStaffTool.execute()` (`business_tools.py:121-163`)
- **Input Schema (`GetStaffArgs`):** Optional: `specialty (<=120)`.
- **DB Ops:** `BusinessRepository.list_staff(tenant_id, active_only=True)` + `list_staff_availability(tenant_id, member.id)` per active staff member *(note: mild N+1 query acceptable for small clinic rosters)*.
- **Output:** `{count, staff: [{id, code, name, name_ar, role_title, specialty, bio, working_days: [int]}]}`.
- **Callers:** `SupportAIPipeline` on `STAFF_INQUIRY`.

### 4. `search_knowledge_base` — `[API/n8n Ready — Pipeline invokes HybridRAGRetriever directly in Stage 5]`
- **Class / Lines:** `SearchKnowledgeBaseTool.execute()` (`business_tools.py:166-219`)
- **Input Schema (`SearchKBArgs`):** Required: `query (2..400)` | Optional: `top_k (1..8, default=3)`, `category (<=64)`.
- **DB Ops:** `HybridRAGRetriever.retrieve(mode=HYBRID_RRF_RERANK)` (falls back to `KnowledgeRepository.list_documents()` if retriever is `None`).
- **Output:** `{count, hits: [{document_slug, title, category, snippet, rerank_score}]}`.

---

## Group 2 — Scheduling & Appointment Tools (`backend/app/ai/clinic_tools/appointment_tools.py`)

### 5. `check_availability` — `[Auto-Chat + API/n8n]`
- **Class / Lines:** `CheckAvailabilityTool.execute()` (`appointment_tools.py:66-134`)
- **Input Schema (`CheckAvailabilityArgs`):** Optional: `target_date (YYYY-MM-DD)`, `service_id (UUID)`, `service_query`, `staff_id (UUID)`, `staff_query`.
- **Smart Date Default (`_resolve_date`):** Defaults to tomorrow and automatically skips Friday (`weekday() == 4`) to Saturday. Returns up to 8 open slots.
- **DB Ops:** `AppointmentService.check_availability()` reading `business_profiles`, `services`, `staff`, `staff_availability`, `appointments`.
- **Output:** `{date, available_count, slots: [{staff_id, staff_name, service_id, service_name, start_time_utc, local_start_time, local_end_time, timezone}]}`.

### 6. `create_appointment` — `[API/n8n Ready]`
- **Class / Lines:** `CreateAppointmentTool.execute()` (`appointment_tools.py:136-189`)
- **Input Schema (`CreateAppointmentArgs`):** Required: `start_time (datetime)` | Optional: `staff_id`, `service_id`, `notes (<=500)`, `idempotency_key (<=128)`.
- **Execution & DB Ops:** Resolves customer by `customer_external_id`, defaults unset `staff_id`/`service_id` to first active records, then delegates to `AppointmentService.create_appointment()` (overlap check + `INSERT appointments` + 24h `followups` reminder + promotes customer to `patient`).
- **Output / Errors:** `{created: True, appointment_id, booking_code, staff_name, service_name, start_time, status, price_egp}` or `{created: False, error: ...}` / `ConflictError (409)`.

### 7. `get_appointments` — `[Auto-Chat + API/n8n]`
- **Class / Lines:** `GetAppointmentsTool.execute()` (`appointment_tools.py:192-224`)
- **Input Schema (`GetAppointmentsArgs`):** Optional: `booking_code (<=32)`, `status (<=24)`.
- **DB Ops:** Looks up exact `booking_code` via `AppointmentRepository.get_by_booking_code()` or returns up to 10 enriched customer appointments via `AppointmentService.list_enriched()`.
- **Callers:** `SupportAIPipeline` on `RESCHEDULE_APPOINTMENT` and `CANCEL_APPOINTMENT`.

### 8. `reschedule_appointment` — `[API/n8n Ready]`
- **Class / Lines:** `RescheduleAppointmentTool.execute()` (`appointment_tools.py:227-264`)
- **Input Schema (`RescheduleAppointmentArgs`):** Required: `new_start_time (datetime)` | Optional: `appointment_id (UUID)`, `booking_code`, `reason (3..256)`, `new_staff_id (UUID)`.
- **DB Ops:** Resolves ID from `booking_code` if omitted, then calls `AppointmentService.reschedule_appointment()` (re-validates overlaps excluding self, persists `reschedule_reason`).

### 9. `cancel_appointment` — `[API/n8n Ready]`
- **Class / Lines:** `CancelAppointmentTool.execute()` (`appointment_tools.py:267-299`)
- **Input Schema (`CancelAppointmentArgs`):** Optional: `appointment_id (UUID)`, `booking_code`, `reason (3..256)`.
- **DB Ops:** Calls `AppointmentService.cancel_appointment()`, setting `status='cancelled'` and freeing the slot immediately from `uq_appointments_active_staff_slot`.

---

## Group 3 — CRM, Follow-ups, Reviews & Alerting Tools (`backend/app/ai/clinic_tools/crm_tools.py`)

### 10. `get_customer_profile` — `[Auto-Chat + API/n8n]`
- **Class / Lines:** `GetCustomerProfileTool.execute()` (`crm_tools.py:75-116`)
- **DB Ops:** `CRMRepository.get_customer_by_external_id()` + top 5 `customer_notes` + top 5 `appointments`.
- **Output:** `{found, customer_id, display_name, phone, email, channel, preferred_dialect, lifecycle_status, preferences, opt_out_followups, recent_notes, appointment_count, upcoming_bookings}`.

### 11. `update_customer_profile` — `[API/n8n Ready]`
- **Class / Lines:** `UpdateCustomerProfileTool.execute()` (`crm_tools.py:119-157`)
- **Input Schema (`UpdateCustomerProfileArgs`):** Optional: `display_name`, `phone`, `email`, `lifecycle_status`, `preferences (merged JSON)`, `opt_out_followups`.

### 12. `save_customer_note` — `[API/n8n Ready]`
- **Class / Lines:** `SaveCustomerNoteTool.execute()` (`crm_tools.py:160-189`)
- **Input Schema (`SaveCustomerNoteArgs`):** Required: `content (2..1000)` | Optional: `category = "ai_memory"`.
- **DB Ops:** `INSERT INTO customer_notes (author_name="AI Clinic Coordinator", ...)`.

### 13. `create_followup` — `[API/n8n Ready]`
- **Class / Lines:** `CreateFollowUpTool.execute()` (`crm_tools.py:192-232`)
- **Input Schema (`CreateFollowUpArgs`):** Required: `message_content (3..1000)` | Optional: `followup_type = LEAD_FOLLOWUP`, `delay_hours (0..720, default=24)`, `appointment_id`.
- **Opt-Out Compliance (`line 210`):** Returns `{scheduled: False, reason: "customer_opted_out"}` if `customer.opt_out_followups` is `True`.

### 14. `send_review_request` — `[API/n8n Ready]`
- **Class / Lines:** `SendReviewRequestTool.execute()` (`crm_tools.py:235-273`)
- **Input Schema (`SendReviewRequestArgs`):** Optional: `appointment_id`, `custom_message (<=600)`.
- **DB Ops:** Pulls `business_profiles.google_review_url` and queues an immediate `FollowUp` (`REVIEW_REQUEST`).

### 15. `escalate_to_human` — `[API/n8n Ready]`
- **Class / Lines:** `EscalateToHumanTool.execute()` (`crm_tools.py:276-324`)
- **Input Schema (`EscalateToHumanArgs`):** Required: `reason (3..256)`, `summary (3..1000)` | Optional: `conversation_id`.
- **DB Ops:** Inserts `escalations` ticket + `CRITICAL` row in `notifications`.

### 16. `notify_business_owner` — `[API/n8n Ready — Live Target of 4 n8n Workflows]`
- **Class / Lines:** `NotifyBusinessOwnerTool.execute()` (`crm_tools.py:327-353`)
- **Input Schema (`NotifyOwnerArgs`):** Required: `title (3..180)`, `message (3..1000)` | Optional: `category = "ai_alert"`, `severity = INFO | WARNING | CRITICAL`.
- **DB Ops:** `INSERT INTO notifications (...)`. Invoked in production by n8n workflows `7PHtSj5cqLretPnm`, `XcrfvANdaN5NlVP9`, `qrZ3hzdIb14ulHNz`, and `S8Llv3tT9cLzFp9J`.

---

## Group 4 — Legacy E-Commerce Tools (`backend/app/ai/tools.py`, `nile-mart` Only)
17. **`lookup_order_status` `[Auto-Chat for legacy tenant]`:** Queries `orders` by `order_number` (`NM-1001`).
18. **`check_return_eligibility` `[Auto-Chat for legacy tenant]`:** Validates 14-day return window from `delivered_at`.

```powershell
# Direct Tool Verification
Invoke-RestMethod -Method Post `
  -Uri "http://localhost:8000/api/v1/clinic/tools/check_availability/execute?tenant_slug=nile-dental" `
  -ContentType "application/json" -Body '{"service_query":"whitening"}' | ConvertTo-Json -Depth 5
```
