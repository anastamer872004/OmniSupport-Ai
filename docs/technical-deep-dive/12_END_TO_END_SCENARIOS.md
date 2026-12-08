# PART 11 — Complete End-to-End Scenarios (`12_END_TO_END_SCENARIOS.md`)

Traces all **12 operational scenarios** for *NileSmile Dental Clinic (`nile-dental`)* across exact APIs, classes, AI stages, tools, PostgreSQL mutations, and live n8n workflows.

---

## 1. Customer Sends a WhatsApp Message
- **Ingress:** Evolution API (`:8080`) POSTs either directly to `POST /api/v1/webhooks/whatsapp?tenant_slug=nile-dental` (`webhooks.py:64`) or through n8n `sGgyFQd8Pnyi7MAT` (`POST /webhook/omnisupport-inbound/whatsapp`).
- **Execution:** `WhatsAppEvolutionAdapter.verify_signature()` (`apikey`) → `parse_inbound()` (extracts `remoteJid`, message text, and `key.id` as `external_message_id`) → `UnifiedMessageEngine.process_inbound()` → `TenantRepository.get_by_slug("nile-dental")` → `_check_idempotency()` → `CustomerRepository.get_or_create()` → `ConversationRepository.get_latest_open()/create()` → `MessageRepository.create_message(CUSTOMER)` → `SupportAIPipeline.process()` → persists reply + `AITrace` + `commit()` → `WhatsAppEvolutionAdapter.send_reply()` (`simulated=True` unless `OUTBOUND_DELIVERY_ENABLED=true`).

## 2. Customer Asks About Prices
- **Flow:** `POST /api/v1/chat/messages` or webhook → Stage 1 `InputGuardrail` (allowed) → Stage 2 `DialectAndIntentClassifier` returns `dialect="ar-EG"`, `intent=SERVICE_INQUIRY`, `extracted_service_hint="whitening"` → Stage 4 `_execute_tools()` runs `GetServicesTool.execute()` querying `services` for `DENT-WHITE` (`price_egp`, `duration_minutes`) → Stage 5 `HybridRAGRetriever` fetches pricing/installment policy → Stage 6 `GeminiLLMProvider` (`gemini-3.5-flash-lite` or `MockLLMProvider`) drafts grounded reply with `[source:<slug>]` → saves `ai_traces`.

## 3. Customer Books an Appointment
- **Discovery Turn (Chat):** `IntentType.BOOK_APPOINTMENT` → `SupportAIPipeline._execute_tools()` auto-runs `get_customer_profile` + `check_availability` to show open Cairo-timezone slots.
- **Confirmed Booking (API / Dashboard / n8n `nxV2kF09vZcbMsRq`):** `POST /webhook/clinic-appointments` (`action: "book"`) → n8n Switch `Route Booking Action` → `POST /api/v1/appointments` → `AppointmentService.create_appointment()` checks `idempotency_key`, computes `end_time`, calls `find_overlapping_active()`, inserts into `appointments` (`APT-xxxx`), inserts a 24h reminder into `followups`, upgrades `customers.lifecycle_status = "patient"`, commits atomically → returns `201 AppointmentDTO` (`200` from n8n).

## 4. Two Customers Try to Book the Same Slot (Double-Booking Race)
- **Booking #1:** Passes overlap check and inserts cleanly (`201 Created`).
- **Booking #2:**
  - *Sequential:* `AppointmentRepository.find_overlapping_active()` detects overlap → `ConflictError` → **`HTTP 409 Conflict`**.
  - *Same-Millisecond Race:* PostgreSQL partial unique index **`uq_appointments_active_staff_slot`** raises `IntegrityError` → caught in `AppointmentService` → `ConflictError` → **`HTTP 409 Conflict`**.
  - *In n8n (`nxV2kF09vZcbMsRq`):* `onError: continueErrorOutput` routes to `Respond Appointment Error` returning `HTTP 409` + `{error: "double_booking_conflict"}`.

## 5. Customer Reschedules an Appointment
- **Chat Lookup:** `IntentType.RESCHEDULE_APPOINTMENT` → `GetAppointmentsTool` fetches booking by `booking_code` or customer ID.
- **Execution:** `POST /webhook/clinic-appointments` (`action: "reschedule"`) or `POST /api/v1/appointments/{id}/reschedule` → `AppointmentService.reschedule_appointment()` checks conflicts with `exclude_appointment_id=appt.id`, updates `start_time`, `end_time`, and `reschedule_reason`, commits.

## 6. Customer Cancels an Appointment
- **Execution:** `POST /webhook/clinic-appointments` (`action: "cancel"`) or `POST /api/v1/appointments/{id}/cancel` → `AppointmentService.cancel_appointment()` sets `status="cancelled"` and stores `cancellation_reason`. Because `uq_appointments_active_staff_slot` applies only to `WHERE status IN ('pending', 'confirmed')`, the doctor's slot becomes bookable again immediately.

## 7. Customer Requests Medical Advice (Clinical Safety Gate)
- **Execution:** Patient reports severe swelling/bleeding or asks for antibiotics → Stage 2 `DialectAndIntentClassifier` flags `intent=MEDICAL_CLINICAL`, `urgency=CRITICAL`, `requires_human=True` → **Pre-LLM short-circuit at `pipeline.py:128`** skips Gemini completely (**0 tokens**), returning localized `_localize_clinical_handoff()` with `escalated=True` → `UnifiedMessageEngine` marks `conversations.status="escalated"`, inserts into `escalations`, and asynchronously POSTs to n8n `XcrfvANdaN5NlVP9`.

## 8. Customer Asks About Clinic Policies Using RAG
- **Execution:** Stage 3 `ContextualQueryRewriter` enriches follow-up queries → Stage 5 `HybridRAGRetriever.retrieve()` normalizes Arabic (`ArabicTextNormalizer`), computes 256-dim Dense Cosine + `OkapiBM25Scorer`, fuses via `RRF (k=60)`, and reranks with `CrossSignalReranker` → top 3 chunks enter Stage 6 prompt → reply includes `[source:<slug>]` and all 4 score dimensions persist in `ai_traces.citations_json`.

## 9. Customer Leaves Post-Visit Feedback
- **Execution:** `POST /webhook/clinic-feedback` (n8n `dgUGjHaO4kNgNq0Y`) or `POST /api/v1/reviews` → `CRMService.submit_review()` persists `reviews`:
  - `rating >= 4`: sets `google_review_sent=True` and queues a `REVIEW_REQUEST` follow-up containing `business_profiles.google_review_url`.
  - `rating <= 3`: sets `staff_notified=True` and creates a `WARNING`/`CRITICAL` alert in `notifications` for immediate service recovery.

## 10. Customer Does Not Respond to Scheduled Follow-Up
- **Execution:** n8n hourly schedule `qrZ3hzdIb14ulHNz` (verified live `Exec #625–#630`) calls `POST /api/v1/followups/run-due?tenant_slug=nile-dental` → `CRMService.run_due_followups()` fetches due `scheduled` items, honors `customer.opt_out_followups` (auto-cancels if opted out), increments `attempts`, marks `status="sent"`, and n8n `Log Reminder Batch Summary` (`executeOnce: true`) notifies owner. *(Gap: automatic second-attempt re-chasing is not automated yet; staff can trigger `POST /api/v1/followups/{id}/retry` or schedule a new follow-up.)*

## 11. Owner Receives an Escalation Alert
- **Execution:** Triggered either by `EscalationWebhookNotifier` from `UnifiedMessageEngine` or by n8n `sGgyFQd8Pnyi7MAT` (`Requires Human Escalation?` → True) calling `XcrfvANdaN5NlVP9` (`POST /webhook/omnisupport-escalation`) → invokes `POST /api/v1/clinic/tools/notify_business_owner/execute` (`category="human_escalation"`, `severity="critical"`) → inserts into `notifications` → surfaced via `GET /api/v1/notifications?unread_only=true`.

## 12. Daily Business Summary Generation
- **Execution:** n8n workflow `S8Llv3tT9cLzFp9J` fires daily at `21:00 Africa/Cairo` (`Exec #619` verified) → `GET /api/v1/analytics/clinic-overview?tenant_slug=nile-dental` (`ClinicAnalyticsService`) → formats KPIs with Luxon Cairo date → POSTs summary to `notify_business_owner` (`category="daily_report"`) → persisted in `notifications`.
