# OmniSupport AI — Engineering Documentation & Learning Library

Welcome to the complete, source-verified reverse-engineering library for **OmniSupport AI**. Every architecture diagram, code reference, metric, and technical trade-off in this folder is derived directly from the actual repository—designed to take you from high-level architecture to defending every design choice in senior **AI Engineer**, **RAG Engineer**, and **Python Backend** interviews.

---

## Recommended Study Order

| # | Document | Core Focus |
| :-: | :--- | :--- |
| 0 | [PROJECT_GLOSSARY.md](./PROJECT_GLOSSARY.md) | 28 core engineering, AI, RAG, and DevOps terms anchored to real project files |
| 1 | [01_SYSTEM_ARCHITECTURE.md](./01_SYSTEM_ARCHITECTURE.md) | Problem statement, honest implemented vs. planned matrix, tech stack trade-offs, and 6 Mermaid diagrams |
| 2 | [02_BACKEND_DEEP_DIVE.md](./02_BACKEND_DEEP_DIVE.md) | FastAPI app factory, lifespan, middleware, DI, Async SQLAlchemy, repositories, and `UnifiedMessageEngine` |
| 3 | [03_AI_ENGINEERING.md](./03_AI_ENGINEERING.md) | `google-genai` multi-model fallback, guardrails, Egyptian Arabic NLP, deterministic tool calling vs. ReAct, memory |
| 4 | [04_RAG_DEEP_DIVE.md](./04_RAG_DEEP_DIVE.md) | Recursive chunking (`550/80`), `256-dim` embeddings, Arabic BM25, RRF ($k=60$), `CrossSignalReranker`, and Evals |
| 5 | [05_N8N_AUTOMATION.md](./05_N8N_AUTOMATION.md) | Node-by-node breakdown of the 3 exported workflows, post-commit escalation push, and CI JSON governance |
| 6 | [06_COMMUNICATION_CHANNELS.md](./06_COMMUNICATION_CHANNELS.md) | `ChannelAdapter` Protocol, WhatsApp (Evolution API), Messenger (HMAC-SHA256), Telegram (Webhook + Poller), Web Chat |
| 7 | [07_FRONTEND_DEEP_DIVE.md](./07_FRONTEND_DEEP_DIVE.md) | React 19 + TypeScript AI X-Ray Console, `OmniSupportApiClient`, Knowledge Lab, and Operations Dashboard |
| 8 | [08_DOCKER_DEVOPS.md](./08_DOCKER_DEVOPS.md) | Isolated 4-container stack, multi-stage Dockerfiles, Nginx `resolver 127.0.0.11`, networking cheat sheet, CI |
| 9 | [09_DATABASE_DESIGN.md](./09_DATABASE_DESIGN.md) | Full 9-table ERD, unique constraints, HNSW & GIN indexes, single-turn transaction trace, and Alembic migrations |
| 10 | [10_END_TO_END_FLOWS.md](./10_END_TO_END_FLOWS.md) | 5 complete end-to-end sequence traces (WhatsApp, Arabic RAG, Follow-up Memory, 14-day Return Tools, Escalation) |
| 11 | [11_CODEBASE_MAP.md](./11_CODEBASE_MAP.md) | File-by-file codebase inventory with blast radius and safe editing rules |
| 12 | [12_TESTING_DEBUGGING.md](./12_TESTING_DEBUGGING.md) | All 25 verified `pytest` tests, mocking boundaries, PowerShell verification commands, and debugging playbook |
| 13 | [13_TECHNICAL_REVIEW.md](./13_TECHNICAL_REVIEW.md) | Objective, prioritized engineering debt audit (Critical / High / Medium / Low) + interview framing |
| 14 | [LEARNING_PATH.md](./LEARNING_PATH.md) | Structured 20-lesson mastery curriculum with hands-on labs and interview prompts |

---

## Fast-Track 4-Day Interview Prep Plan
- **Day 1 — Architecture, Backend & Data:** `PROJECT_GLOSSARY` → `01` → `02` → `09`
- **Day 2 — AI Engineering & Hybrid RAG (Highest Interview ROI):** `03` → `04` → `10`
- **Day 3 — Channels, Automation, Frontend & Docker:** `05` → `06` → `07` → `08`
- **Day 4 — Codebase Mastery, Testing & Production Readiness:** `11` → `12` → `13` → `LEARNING_PATH`
