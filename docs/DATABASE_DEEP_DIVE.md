# 3. Database Deep Dive — `DATABASE_DEEP_DIVE.md`

OmniClinic AI runs on **PostgreSQL 16 + `pgvector`** (`omnisupport_postgres`, host port `5433`) via **SQLAlchemy 2.0 Async (`asyncpg`)** and **Alembic** migrations. Every table inherits `UUIDPrimaryKeyMixin` (`UUID` PK) and `TimestampMixin` (timezone-aware UTC `created_at` / `updated_at`) from `backend/app/database/base.py`.

---

## 1. Real Entity-Relationship Diagram (All 19 Tables)

```mermaid
erDiagram
    tenants ||--o{ users : "owns"
    tenants ||--o| businesses : "has profile"
    tenants ||--o{ business_services : "offers"
    tenants ||--o{ staff_members : "employs"
    tenants ||--o{ working_hours : "defines"
    tenants ||--o{ faqs : "publishes"
    tenants ||--o{ customers : "serves"
    tenants ||--o{ appointments : "schedules"
    tenants ||--o{ conversations : "tracks"
    tenants ||--o{ knowledge_documents : "indexes"
    tenants ||--o{ workflow_registry : "registers"

    users ||--o{ user_sessions : "authenticates"

    customers ||--o{ appointments : "books"
    customers ||--o{ conversations : "initiates"
    customers ||--o{ customer_notes : "annotated with"
    customers ||--o{ followups : "targeted by"
    customers ||--o{ reviews : "submits"

    business_services ||--o{ appointments : "booked for"
    staff_members ||--o{ appointments : "assigned to"
    appointments ||--o{ reviews : "rated via"

    conversations ||--o{ messages : "contains"
    conversations ||--o{ escalations : "triggers"
    conversations ||--o{ ai_traces : "observed by"
    messages ||--o| ai_traces : "explained by"

    knowledge_documents ||--o{ document_chunks : "chunked into"
    workflow_registry ||--o{ workflow_runs : "records"
```

*(Legacy e-commerce tables `orders` and `return_requests` also link to `tenants` and `customers` for `nile-mart` backward compatibility.)*

---

## 2. Complete Table & Index Reference (`backend/app/models/`)

### A. Multi-Tenancy & Auth (`models/tenant.py`, `models/auth.py`)
| Table | Key Columns | Constraints & Indexes | Purpose |
|---|---|---|---|
| **`tenants`** | `slug`, `name`, `default_dialect`, `is_active` | PK `id`, Unique `slug` | Root isolation boundary (`nile-dental`, `nile-mart`) |
| **`users`** | `tenant_id` (FK), `email`, `full_name`, `password_hash`, `role`, `is_active`, `last_login_at` | Unique `(tenant_id, email)` | Staff/owner accounts with RBAC roles (`owner`, `admin`, `doctor`, `staff`, `receptionist`) |
| **`user_sessions`** | `tenant_id`, `user_id` (FK), `token_jti`, `expires_at`, `revoked_at` | Unique `token_jti` | Tracks issued JWT IDs (*Gap:* `revoked_at` is not yet checked per request) |

### B. Clinic Configuration & Catalog (`models/business.py`)
| Table | Key Columns | Constraints & Indexes | Purpose |
|---|---|---|---|
| **`businesses`** | `tenant_id` (FK), `name`, `business_type`, `phone`, `email`, `address`, `timezone` (`Africa/Cairo`), `currency` (`EGP`), `default_language`, `ai_tone`, `escalation_phone`, `booking_buffer_minutes`, `settings_json` | Unique `tenant_id` (1-to-1 with `tenants`) | Clinic identity, operational policy, and AI tone configuration |
| **`business_services`** | `tenant_id`, `code`, `name`, `category`, `description`, `duration_minutes`, `price`, `currency`, `preparation_notes`, `is_active` | Unique `(tenant_id, code)` | Service catalog driving pricing answers and slot duration math |
| **`staff_members`** | `tenant_id`, `name`, `role_title`, `specialty`, `phone`, `email`, `bio`, `service_codes_json`, `is_active` | Index `tenant_id` | Doctors/hygienists and the `service_codes` each provider performs |
| **`working_hours`** | `tenant_id`, `day_of_week` (`0=Mon..6=Sun`), `open_time`, `close_time`, `is_closed` | Unique `(tenant_id, day_of_week)` | Weekly schedule enforced during availability lookup and booking |
| **`faqs`** | `tenant_id`, `question`, `answer`, `category`, `language`, `is_active` | Index `tenant_id` | Structured clinic Q&A entries |

### C. Scheduling & Double-Booking Defense (`models/appointment.py`)
| Table | Key Columns | Constraints & Indexes | Purpose |
|---|---|---|---|
| **`appointments`** | `tenant_id`, `customer_id` (FK), `service_id` (FK), `staff_id` (FK nullable), `appointment_date`, `start_time`, `end_time`, `status` (`pending`, `confirmed`, `cancelled`, `completed`, `no_show`), `source_channel`, `notes`, `cancellation_reason`, `reminder_24h_sent_at`, `reminder_2h_sent_at`, `feedback_requested_at` | Index `(tenant_id, appointment_date, start_time)` + **Partial Unique Index** `uq_appointments_active_staff_slot` | Core booking ledger plus idempotency timestamps preventing duplicate reminders/review requests |

#### Two-Layer Double-Booking Prevention
1. **Application Overlap Query (`AppointmentRepository.find_overlapping_active`):** Checks active bookings (`status IN ('pending', 'confirmed')`) for the same `(tenant_id, staff_id)` where `existing.start_time < new_end_time AND existing.end_time > new_start_time`.
2. **PostgreSQL Partial Unique Index (`alembic/versions/0003_clinic_manager_platform.py:212`):**
```sql
CREATE UNIQUE INDEX uq_appointments_active_staff_slot
ON appointments (tenant_id, staff_id, start_time)
WHERE status IN ('pending', 'confirmed') AND staff_id IS NOT NULL;
```
> **Staff-Level Concurrency Nuance:** The partial unique index blocks concurrent exact-same `start_time` races at the DB level while allowing cancelled slots to be rebooked. Under extreme concurrency for *partially overlapping* intervals (e.g., 10:00–11:00 vs. 10:30–11:00), a PostgreSQL `EXCLUDE USING gist (staff_id WITH =, tstzrange(start_time, end_time) WITH &&)` constraint or `SELECT ... FOR UPDATE` lock on the `staff_members` row would close the remaining race window.

### D. CRM, Follow-ups & Reviews (`models/tenant.py`, `models/crm.py`)
| Table | Key Columns | Constraints & Indexes | Purpose |
|---|---|---|---|
| **`customers`** | `tenant_id`, `channel`, `external_user_id`, `display_name`, `phone`, `email`, `preferred_language`, `lead_status` (`new`, `interested`, `booked`, `active_patient`, `inactive`), `tags_json`, `preferences_json`, `last_contact_at` | Unique `(tenant_id, channel, external_user_id)` | Channel-scoped patient profile and CRM pipeline state |
| **`customer_notes`** | `tenant_id`, `customer_id` (FK), `author_type` (`ai`/`staff`/`system`), `author_name`, `note` | Index `(tenant_id, customer_id)` | Persistent clinical/preference memory injected into future AI turns |
| **`followups`** | `tenant_id`, `customer_id` (FK), `appointment_id` (FK nullable), `followup_type`, `channel`, `status` (`scheduled`/`sent`/`completed`/`cancelled`/`failed`), `scheduled_for`, `sent_at`, `message_template`, `metadata_json` | Index `(tenant_id, status, scheduled_for)` | Queue polled hourly by n8n `GET /api/v1/followups/due` |
| **`reviews`** | `tenant_id`, `customer_id` (FK), `appointment_id` (FK nullable), `rating` (`1..5`), `comment`, `sentiment`, `google_review_link_sent`, `escalation_triggered` | Index `(tenant_id, rating)` | Post-visit ratings; ratings `<= 3` trigger owner escalation |

### E. Omnichannel Messaging & AI Observability (`models/conversation.py`, `models/telemetry.py`)
| Table | Key Columns | Constraints & Indexes | Purpose |
|---|---|---|---|
| **`conversations`** | `tenant_id`, `customer_id` (FK), `channel`, `status` (`open`/`escalated`/`resolved`), `detected_dialect`, `summary` | Index `(tenant_id, status)` | Thread state; `escalated` pauses automated AI replies until reopened |
| **`messages`** | `tenant_id`, `conversation_id` (FK), `role` (`user`/`assistant`/`agent`/`system`), `channel`, `external_message_id`, `content`, `metadata_json` | Unique `(tenant_id, channel, external_message_id)` | Message log + **Webhook Idempotency Key** |
| **`escalations`** | `tenant_id`, `conversation_id` (FK), `reason`, `confidence_score`, `summary`, `status` (`open`/`acknowledged`/`resolved`) | Index `(tenant_id, status)` | Human handoff tickets |
| **`ai_traces`** | `tenant_id`, `conversation_id`, `message_id` (Unique FK), `provider`, `model`, `dialect`, `intent`, `urgency`, `confidence`, `guardrail_flagged`, `escalated`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`, `total_latency_ms`, `rewritten_query`, `stage_timings_json`, `tool_calls_json`, `citations_json` | Unique `message_id` | Full X-Ray telemetry per assistant reply |

### F. Hybrid RAG, Automation & Legacy (`models/knowledge.py`, `models/automation.py`, `models/commerce.py`)
| Table | Key Columns | Constraints & Indexes | Purpose |
|---|---|---|---|
| **`knowledge_documents`** | `tenant_id`, `slug`, `title`, `category`, `language`, `source_name`, `content`, `metadata_json`, `is_active` | Unique `(tenant_id, slug)` | Canonical clinic policies and guides |
| **`document_chunks`** | `tenant_id`, `document_id` (FK CASCADE), `chunk_index`, `content`, `normalized_content`, `token_count`, `embedding` (`EmbeddingVector(256)`), `metadata_json` | HNSW Cosine Index (`embedding`) + GIN Full-Text Index (`normalized_content`) | Vector + lexical search units (`vector(256)` on PostgreSQL, `JSON` on SQLite via `database/types.py`) |
| **`workflow_registry`** | `tenant_id`, `workflow_key`, `name`, `category`, `n8n_workflow_id`, `webhook_path`, `trigger_type`, `is_active`, `description`, `config_json` | Unique `(tenant_id, workflow_key)` | Maps backend keys to live n8n workflow IDs |
| **`workflow_runs`** | `tenant_id`, `workflow_registry_id` (FK), `workflow_key`, `external_execution_id`, `status`, `trigger_source`, `payload_json`, `result_json`, `error_message`, `duration_ms` | Index `(tenant_id, workflow_key, created_at)` | Audit trail of every n8n run |
| **`orders` / `return_requests`** | Legacy commerce columns | Retained from Migration `0001` | Supports backward-compatible `nile-mart` tenant & tests |

---

## 3. Migrations, Tenant Isolation & Transactional Workflows

- **Alembic History (`backend/alembic/versions/`):**
  - `0001_initial_schema.py`: Core multi-tenant messaging, AI traces, escalations, legacy commerce.
  - `0002_rag_knowledge_base.py`: Enables `CREATE EXTENSION IF NOT EXISTS vector`, adds `knowledge_documents`, `document_chunks`, HNSW vector index, and GIN FTS index.
  - `0003_clinic_manager_platform.py`: Adds Auth/RBAC, clinic catalog, scheduling + partial unique index, CRM notes/follow-ups/reviews, and workflow registry/runs.
- **Logical Tenant Isolation:** Every repository method requires `tenant_id: UUID` and appends `Model.tenant_id == tenant_id` to every `SELECT`/`UPDATE`/`DELETE`. Cross-tenant ID probes return `404 Not Found`.
- **Key Atomic Write Transactions:**
  1. **Book Appointment (`AppointmentService.create_appointment`):** Validates working hours & staff overlap → `INSERT appointments` + `UPDATE customers SET lead_status='booked', last_contact_at=now()` → single `commit()`.
  2. **Process Inbound Message (`UnifiedMessageEngine.process_inbound`):** Checks `external_message_id` → `INSERT messages (user)` → runs AI pipeline → `INSERT messages (assistant)` + `INSERT ai_traces` (+ `INSERT escalations` & `UPDATE conversations SET status='escalated'` if triggered) → single `commit()`.
  3. **Re-index Knowledge Document (`KnowledgeIngestionService.upsert_document`):** Upserts `knowledge_documents` → atomically `DELETE` old chunks + `INSERT` new 256-dim chunks → single `commit()`.
