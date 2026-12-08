---
title: OmniClinic AI — Clinic Manager
emoji: 🦷
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
short_description: Multilingual Omnichannel AI Clinic Manager & Hybrid RAG
---

# OmniClinic AI — Live Clinic Manager Space

A live, interactive deployment of **OmniClinic AI**, a multi-tenant, multilingual (**Egyptian Arabic `ar-EG`, Modern Standard Arabic `ar-MSA`, and English `en`**) AI Clinic Management & Omnichannel Support Platform seeded with **NileSmile Dental Clinic (`nile-dental`)**.

## Live Demo Accounts (`nile-dental`)

| Role | Email | Password |
|---|---|---|
| **Clinic Owner (`owner`)** | `owner@nilesmile.clinic` | `ClinicAdmin123!` |
| **Receptionist (`receptionist`)** | `reception@nilesmile.clinic` | `Reception123!` |
| **Doctor (`doctor`)** | `doctor@nilesmile.clinic` | `Doctor123!` |

## Key Features Running Live

- **12-Page Clinic Operations Dashboard** + interactive **FastAPI OpenAPI Docs** (`/docs`)
- **7-Stage Observable AI Pipeline** with prompt-injection guardrails, PII redaction, pre-LLM clinical safety escalation, and X-Ray traces
- **16 Validated Clinic AI Tools** (`get_business_info`, `get_services`, `get_staff`, `check_availability`, `create_appointment`, `reschedule_appointment`, `cancel_appointment`, CRM, follow-ups, reviews, escalations, and owner alerts)
- **Hybrid RAG Knowledge Base** (Dense 256-dim embeddings + Arabic-stemmed Okapi BM25 + RRF + cross-signal reranking + inline `[source:<slug>]` citations)
- **Concurrency-Safe Scheduling & CRM** (`Africa/Cairo` ↔ UTC slot math, double-booking conflict protection, automated 24h reminders)

## Optional Space Secrets (Settings → Variables and secrets)

The Space works out of the box with zero external keys (using deterministic `MockLLMProvider` and embedded SQLite). To upgrade to live Gemini responses or external PostgreSQL, add these secrets in Space Settings:

- `GEMINI_API_KEY` — Enables live Google Gemini (`google-genai` SDK) & `gemini-embedding-001`
- `DATABASE_URL` — Optional external PostgreSQL (`postgresql+asyncpg://...`) with `pgvector`
- `JWT_SECRET` — Optional custom 32+ char signing secret

Source code & full 17-part technical documentation: [GitHub Repository](https://github.com/anastamer872004/OmniSupport-Ai)
