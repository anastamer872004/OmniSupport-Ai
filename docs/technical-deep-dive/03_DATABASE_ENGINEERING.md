# PART 3 — Complete Database Engineering (`03_DATABASE_ENGINEERING.md`)

**OmniClinic AI** runs on **PostgreSQL 16 + `pgvector`** (`omnisupport_postgres`, host port `5433`) via **SQLAlchemy 2.0 Async (`asyncpg`)** and **Alembic**. Direct inspection of `backend/app/models/__init__.py` confirms exactly **23 ORM models / tables**.

---

## 1. Accurate Entity-Relationship Diagram (All 23 Tables)

```mermaid
erDiagram
    tenants ||--o{ users : "owns"
    tenants ||--o{ audit_logs : "audits"
    tenants ||--o| business_profiles : "configures"
    tenants ||--o{ services : "offers"
    tenants ||--o{ staff : "employs"
    tenants ||--o{ customers : "serves"
    tenants ||--o{ appointments : "schedules"
    tenants ||--o{ conversations : "tracks"
    tenants ||--o{ knowledge_documents : "indexes"
    tenants ||--o{ workflow_registry : "registers"
    tenants ||--o{ integrations : "connects"
    tenants ||--o{ notifications : "alerts"
    tenants ||--o{ orders : "legacy_ecom"

    users ||--o{ audit_logs : "acts_as"
    staff ||--o{ staff_availability : "has_weekly_hours"
    staff ||--o{ appointments : "assigned_to"
    services ||--o{ appointments : "booked_for"

    customers ||--o{ appointments : "books"
    customers ||--o{ conversations : "starts"
    customers ||--o{ customer_notes : "has_notes"
    customers ||--o{ followups : "receives"
    customers ||--o{ reviews : "submits"

    appointments ||--o{ followups : "triggers"
    appointments ||--o{ reviews : "rated_by"

    conversations ||--o{ messages : "contains"
    conversations ||--o{ escalations : "creates"
    conversations ||--o{ ai_traces : "traced_by"
    conversations ||--o{ appointments : "originates"
    messages ||--o{ ai_traces : "explained_by"

    knowledge_documents ||--o{ document_chunks : "split_into"
    workflow_registry ||--o{ workflow_executions : "logs_runs"
```

---

## 2. Shared ORM Mixins (`backend/app/database/base.py`)

- `UUIDPrimaryKeyMixin`: Portable `Uuid(as_uuid=True)` primary key (`default=uuid4`).
- `TimestampMixin`: Timezone-aware UTC `created_at` and `updated_at` (`utc_now()`).
- `TenantScopedMixin`: Non-null indexed `tenant_id` (`ForeignKey("tenants.id", ondelete="CASCADE")`) inherited by all 22 child tables.

---

## 3. Complete 23-Table Reference (`backend/app/models/`)

### Group 1 — Multi-Tenancy & Auth (`models/tenant.py`, `models/auth.py`)
1. **`tenants` (`Tenant`):** Root workspace (`slug VARCHAR(64) UNIQUE IDX`, `name`, `business_type`, `default_dialect`, `is_active` kill switch). *Repo:* `TenantRepository` (`get_by_slug` filters `is_active=True`).
2. **`customers` (`Customer`):** Channel-scoped patient/lead CRM identity (`channel IDX`, `external_user_id IDX`, `display_name`, `phone IDX`, `email IDX`, `preferred_dialect`, `lifecycle_status IDX`: `lead/prospect/patient/vip/inactive`, `preferences_json`, `opt_out_followups`, `last_contacted_at`, `metadata_json`). *Constraint:* `uq_customer_tenant_channel_external_id (tenant_id, channel, external_user_id)`. *Repos:* `CustomerRepository`, `CRMRepository`.
3. **`users` (`User`):** Staff dashboard accounts (`email IDX`, `full_name`, `password_hash` scrypt, `role IDX`: `owner/admin/doctor/receptionist/viewer`, `is_active`, `last_login_at`). *Constraint:* `uq_users_tenant_email (tenant_id, email)`. *Repo:* `AuthRepository`.
4. **`audit_logs` (`AuditLog`):** Immutable security trail (no `updated_at`) recording logins and role mutations (`actor_user_id FK SET NULL`, `actor_email`, `action IDX`, `resource_type`, `resource_id`, `details_json`, `created_at IDX`).

### Group 2 — Clinic Configuration & Catalog (`models/business.py`)
5. **`business_profiles` (`BusinessProfile`):** 1-to-1 per tenant (`uq_business_profile_tenant`). Stores `display_name`, `tagline`, `phone`, `email`, `address`, `timezone` (`Africa/Cairo`), `currency` (`EGP`), `google_review_url`, `working_hours_json`, `booking_rules_json`, `ai_config_json` (custom prompt, `enabled_tools`, `llm_model_preference`), `notification_settings_json`.
6. **`services` (`Service`):** Bookable treatments (`code IDX`, `name`, `name_ar`, `category IDX`, `description`, `duration_minutes`, `price_egp`, `currency`, `is_active`). *Constraint:* `uq_service_tenant_code (tenant_id, code)`.
7. **`staff` (`StaffMember`):** Doctors/providers (`code IDX`, `name`, `name_ar`, `role_title`, `specialty`, `phone`, `email`, `bio`, `is_active`). *Constraint:* `uq_staff_tenant_code (tenant_id, code)`.
8. **`staff_availability` (`StaffAvailability`):** Weekly recurring windows (`staff_id FK CASCADE`, `day_of_week 0=Mon..6=Sun`, `start_time "10:00"`, `end_time "20:00"`, `slot_duration_minutes 30`, `is_active`). *Constraint:* `uq_staff_availability_day (tenant_id, staff_id, day_of_week)`. *Repo:* `BusinessRepository`.

### Group 3 — Scheduling & Double-Booking Guard (`models/appointment.py`)
9. **`appointments` (`Appointment`):** All timestamps persisted in **UTC** (`DateTime(timezone=True)`), converted to `Africa/Cairo` via `TimezoneResolver`.
   - *Columns:* `booking_code IDX` (`APT-1001`), `customer_id FK CASCADE`, `staff_id FK RESTRICT`, `service_id FK RESTRICT`, `conversation_id FK SET NULL`, `start_time IDX`, `end_time`, `status IDX` (`pending/confirmed/completed/cancelled/no_show`), `price_egp`, `source_channel`, `notes`, `cancellation_reason`, `reschedule_reason`, `reminder_sent`, `feedback_requested`, `idempotency_key`.
   - *Constraints & Partial Unique Index:*
     - `uq_appointment_tenant_booking_code (tenant_id, booking_code)`
     - `uq_appointment_tenant_idempotency_key (tenant_id, idempotency_key)`
     - **PostgreSQL Partial Unique Index (Migration `0003`):**
       `CREATE UNIQUE INDEX uq_appointments_active_staff_slot ON appointments (tenant_id, staff_id, start_time) WHERE status IN ('pending', 'confirmed')`
   - *Why `ondelete="RESTRICT"` on `staff_id`/`service_id`?* Blocks deleting a doctor or treatment that has booked history.

### Group 4 — CRM, Follow-ups, Reviews & Owner Alerts (`models/crm.py`)
10. **`customer_notes` (`CustomerNote`):** Persistent clinical/preference notes (`customer_id FK CASCADE`, `author_name`, `category`, `content`).
11. **`followups` (`FollowUp`):** Automated outreach queue (`customer_id FK CASCADE`, `appointment_id FK SET NULL`, `followup_type IDX`, `channel`, `status IDX`, `scheduled_at IDX`, `completed_at`, `message_content`, `attempts`, `last_error`).
12. **`reviews` (`Review`):** Post-visit CSAT (`customer_id`, `appointment_id`, `rating 1..5`, `comment`, `google_review_sent`, `staff_notified`).
13. **`notifications` (`Notification`):** Clinic owner alert feed (`category IDX`, `title`, `message`, `severity`: `info/warning/critical`, `is_read IDX`, `metadata_json`).

### Group 5 — Omnichannel Messaging & AI Observability (`models/conversation.py`, `telemetry.py`)
14. **`conversations` (`Conversation`):** Persistent thread (`customer_id`, `channel IDX`, `status IDX`: `open/escalated/resolved`, `detected_dialect`, `last_intent`, `summary`).
15. **`messages` (`Message`):** Message log (`conversation_id FK CASCADE`, `role`: `customer/assistant/human_agent/system`, `channel`, `external_message_id IDX`, `content`, `metadata_json`, `created_at IDX`). *Idempotency Constraint:* `uq_message_tenant_channel_external_id (tenant_id, channel, external_message_id)`.
16. **`escalations` (`Escalation`):** Human handoff tickets (`conversation_id`, `reason`, `confidence_score`, `summary`, `status IDX`: `pending/in_progress/resolved`).
17. **`ai_traces` (`AITrace`):** Full per-reply X-Ray telemetry (`conversation_id`, `message_id`, `provider`, `model`, `dialect`, `intent`, `urgency`, `confidence`, `guardrail_flagged`, `escalated`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`, `total_latency_ms`, `stage_timings_json`, `tool_calls_json`, `rewritten_query`, `citations_json`).

### Group 6 — Hybrid RAG, Automation & Legacy (`models/knowledge.py`, `automation.py`, `commerce.py`)
18. **`knowledge_documents` (`KnowledgeDocument`):** Source policies/FAQs (`slug IDX` unique with `tenant_id`, `title`, `category IDX`, `language`, `source_name`, `content`, `metadata_json`, `is_active`).
19. **`document_chunks` (`DocumentChunk`):** Indexed chunks (`document_id FK CASCADE`, `chunk_index`, `content`, `normalized_content`, `token_count`, `embedding: EmbeddingVector(256)` → `pgvector.Vector(256)` on Postgres / `JSON` on SQLite via `database/types.py`, `metadata_json`).
20. **`workflow_registry` (`WorkflowRegistry`):** Catalog of n8n workflows (`workflow_key` unique with `tenant_id`, `name`, `category`, `n8n_workflow_id`, `webhook_path`, `json_filename`, `is_active`, `config_json`).
21. **`workflow_executions` (`WorkflowExecution`):** Recorded workflow runs (`workflow_id FK CASCADE`, `status IDX`, `trigger_source`, `duration_ms`, `error_message`, `payload_json`, `started_at IDX`, `finished_at`).
22. **`integrations` (`IntegrationConfig`):** Non-secret tenant integration toggles (`provider` unique with `tenant_id`, `display_name`, `category`, `is_enabled`, `status`, `config_json`).
23. **`orders` (`Order`):** Legacy e-commerce table for `nile-mart` backward compatibility (`order_number` unique with `tenant_id`, `status`, `items_json`, `total_amount_egp`, `delivered_at`).

---

## 4. Alembic Migrations & Practical SQL Inspection

- **`0001_initial_schema.py`:** Core multi-tenant messaging, AI traces, escalations, orders.
- **`0002_rag_knowledge_base.py`:** `CREATE EXTENSION IF NOT EXISTS vector`, `knowledge_documents`, `document_chunks`, HNSW cosine index (`idx_document_chunks_embedding_hnsw`), and GIN FTS index (`idx_document_chunks_fts_gin`).
- **`0003_clinic_manager_platform.py`:** 14 Clinic Manager tables, CRM columns on `customers`, and partial unique index `uq_appointments_active_staff_slot`.

```powershell
# Inspect all 23 live tables and double-booking partial unique index
docker exec omnisupport_postgres psql -U omnisupport -d omnisupport -c "\dt"
docker exec omnisupport_postgres psql -U omnisupport -d omnisupport -c "\d+ appointments"
```
- **Concurrency Trade-Off:** `uq_appointments_active_staff_slot` prevents exact-same `start_time` race conditions at DB level while allowing rebooking after cancellation. For high-concurrency *partial interval overlaps* (10:00–11:00 vs. 10:30–11:00), add a PostgreSQL `EXCLUDE USING gist (staff_id WITH =, tstzrange(start_time, end_time) WITH &&)` constraint or lock the `staff` row with `SELECT ... FOR UPDATE`.
