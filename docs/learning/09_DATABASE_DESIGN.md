# 09 — Database Design, Indexes & Transaction Flow

> **PostgreSQL 16 + `pgvector 0.8.7`** acts as OmniSupport AI's **Single Source of Truth**, storing relational support data, telemetry traces, and `vector(256)` embeddings across **9 tables** managed by **2 Alembic migrations** (`0001_initial_schema` and `0002_rag_knowledge_base`).

---

## 1. Entity Relationship Diagram (Implemented Schema)

```mermaid
erDiagram
    tenants {
        uuid id PK
        string slug UK
        string name
        string default_dialect
        bool is_active
    }
    customers {
        uuid id PK
        uuid tenant_id FK
        string channel
        string external_user_id
        string display_name
        string preferred_dialect
    }
    conversations {
        uuid id PK
        uuid tenant_id FK
        uuid customer_id FK
        string channel
        string status
        string detected_dialect
        string last_intent
        text summary
    }
    messages {
        uuid id PK
        uuid tenant_id FK
        uuid conversation_id FK
        string role
        string channel
        string external_message_id
        text content
        datetime created_at
    }
    escalations {
        uuid id PK
        uuid tenant_id FK
        uuid conversation_id FK
        string reason
        float confidence_score
        text summary
        string status
    }
    orders {
        uuid id PK
        uuid tenant_id FK
        string order_number
        string customer_external_id
        string status
        float total_amount_egp
        string shipping_city
        string tracking_number
        datetime delivered_at
    }
    ai_traces {
        uuid id PK
        uuid tenant_id FK
        uuid conversation_id FK
        uuid message_id FK
        string provider
        string model
        string dialect
        string intent
        float confidence
        bool guardrail_flagged
        bool escalated
        int prompt_tokens
        int completion_tokens
        float estimated_cost_usd
        float total_latency_ms
        string rewritten_query
        json citations_json
    }
    knowledge_documents {
        uuid id PK
        uuid tenant_id FK
        string slug
        string title
        string category
        text content
        bool is_active
    }
    document_chunks {
        uuid id PK
        uuid tenant_id FK
        uuid document_id FK
        int chunk_index
        text content
        text normalized_content
        vector256 embedding
    }

    tenants ||--o{ customers : owns
    tenants ||--o{ conversations : owns
    tenants ||--o{ orders : owns
    tenants ||--o{ knowledge_documents : owns
    customers ||--o{ conversations : opens
    conversations ||--o{ messages : contains
    conversations ||--o{ escalations : triggers
    conversations ||--o{ ai_traces : records
    messages ||--o| ai_traces : traced_by
    knowledge_documents ||--o{ document_chunks : splits_into
```

---

## 2. Table Catalog, Unique Constraints & Indexes

| Table | ORM Model File | Unique Constraints | Key Indexes | Engineering Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `tenants` | `models/tenant.py` | `slug` (Unique) | `ix_tenants_slug` | Multi-tenant root isolation boundary |
| `customers` | `models/tenant.py` | `uq_customer_tenant_channel_external_id (tenant_id, channel, external_user_id)` | `tenant_id`, `channel`, `external_user_id` | Canonical customer identity per tenant & channel |
| `conversations` | `models/conversation.py` | — | `tenant_id`, `customer_id`, `status` | Session lifecycle (`open` / `escalated` / `resolved`), dialect & last intent |
| `messages` | `models/conversation.py` | `uq_message_tenant_channel_external_id (tenant_id, channel, external_message_id)` | `tenant_id`, `conversation_id`, `external_message_id`, `created_at` | Persistent chat log + **DB-enforced webhook idempotency** |
| `escalations` | `models/conversation.py` | — | `tenant_id`, `conversation_id`, `status` | Human handoff queue with reason, confidence score, and summary |
| `orders` | `models/commerce.py` | `uq_order_tenant_order_number (tenant_id, order_number)` | `tenant_id`, `order_number`, `customer_external_id` | Live commerce data queried by `OrderLookupTool` & `ReturnEligibilityTool` |
| `ai_traces` | `models/telemetry.py` | — | `tenant_id`, `conversation_id`, `message_id`, `created_at` | Full X-Ray observability (latency, tokens, USD cost, rewritten query, citations) |
| `knowledge_documents` | `models/knowledge.py` | `uq_kb_doc_tenant_slug (tenant_id, slug)` | `tenant_id`, `category` | Canonical source policy documents for RAG |
| `document_chunks` | `models/knowledge.py` | — | `tenant_id`, `document_id`, **`ix_doc_chunks_embedding_hnsw` (HNSW cosine)**, **`ix_doc_chunks_fts` (GIN `tsvector`)** | Normalized text chunks + `vector(256)` embeddings for Hybrid RAG |

### Referential Integrity (`ON DELETE CASCADE`)
Every child foreign key uses `ondelete="CASCADE"`: deleting a `knowledge_document` atomically purges all associated `document_chunks` without leaving orphan vectors behind.

---

## 3. Single-Turn SQL Transaction Lifecycle (Mock Data Walkthrough)

All database writes for one inbound customer message execute inside **one atomic SQLAlchemy transaction** inside `UnifiedMessageEngine.process_inbound`:

1. `SELECT * FROM tenants WHERE slug = 'nile-mart' AND is_active = true;`
2. `SELECT * FROM messages WHERE tenant_id = $1 AND channel = 'whatsapp' AND external_message_id = 'WA-MOCK-99';` *(Idempotency short-circuit)*
3. `SELECT / INSERT INTO customers (..., external_user_id='201000000001', display_name='Mona Mock');`
4. `SELECT / INSERT INTO conversations (..., status='open', detected_dialect='en');`
5. `SELECT * FROM messages WHERE tenant_id = $1 AND conversation_id = $2 ORDER BY created_at DESC LIMIT 20;` *(Load prior memory BEFORE saving current turn)*
6. `INSERT INTO messages (role='customer', content='فين الاوردر NM-1001؟', ...);` *(flushed, uncommitted)*
7. Tool & RAG reads:
   - `SELECT * FROM orders WHERE tenant_id = $1 AND order_number = 'NM-1001';`
   - `SELECT document_chunks JOIN knowledge_documents WHERE tenant_id = $1 AND is_active = true;`
8. `INSERT INTO messages (role='assistant', content='أوردرك رقم NM-1001...', ...);` *(flushed)*
9. `INSERT INTO ai_traces (provider='gemini', model='gemini-3.5-flash-lite', total_latency_ms=1771.4, ...);`
10. `UPDATE conversations SET detected_dialect='ar-EG', last_intent='order_status';` *(plus `INSERT INTO escalations` if escalated)*
11. `COMMIT;` — If any step raises an exception, `DatabaseSessionManager.session()` executes `ROLLBACK;`, preventing partial state or orphaned customer messages.

---

## 4. Alembic Migrations (`backend/migrations/`)

- **`env.py`:** Reads `DATABASE_URL` dynamically from `get_settings()` and inspects `Base.metadata` across all imported ORM models.
- **`0001_initial_schema.py`:** Creates the 7 core support tables (`tenants`, `customers`, `conversations`, `messages`, `escalations`, `orders`, `ai_traces`).
- **`0002_rag_knowledge_base.py`:** Enables `CREATE EXTENSION IF NOT EXISTS vector`, creates `knowledge_documents` and `document_chunks` with HNSW cosine + GIN FTS indexes, and adds `rewritten_query` and `citations_json` columns to `ai_traces`.
- **Automatic Startup Execution:** `backend/Dockerfile` runs `alembic upgrade head` before starting Uvicorn—safe and idempotent across container restarts.

---

## 5. Interview Defense Notes

- **"How is multi-tenancy enforced at the schema level?"**
  Every tenant-owned model inherits `TenantScopedMixin` (indexed `tenant_id` FK with `CASCADE`), every unique constraint is composite with `tenant_id` (`uq_order_tenant_order_number`, `uq_kb_doc_tenant_slug`, `uq_message_tenant_channel_external_id`), and every repository method mandates `tenant_id` as its first parameter.
- **"Why does `ai_traces` store `citations_json` as JSON instead of a separate normalized join table?"**
  Trace snapshots must be **immutable historical records**. If a policy document is later edited or deleted from `knowledge_documents`, the historical `ai_traces` row still preserves the exact snippet, slug, and Dense/BM25/RRF/Rerank scores that produced the answer at that moment.
