# 07 — Frontend Deep Dive (React 19 + TypeScript AI X-Ray Console)

> A walkthrough of `frontend/src/`: a zero-bloat **React 19 + Strict TypeScript + Vite 6 + Lucide Icons** operations & observability console (~81 kB gzipped production bundle, every source file under 355 lines).

---

## 1. Entry Point & Styling Architecture (`index.html`, `main.tsx`, `styles/`)

- **`frontend/index.html`:** Hosts `<div id="root"></div>` and loads `/src/main.tsx`.
- **`frontend/src/main.tsx`:** Mounts `<StrictMode><App /></StrictMode>` via `createRoot` and imports two cleanly separated stylesheets (no heavy CSS framework):
  - `styles/theme.css` (242 lines): Design tokens (dark theme CSS custom properties), glassmorphic sticky topbar, navigation tabs, and responsive grid primitives.
  - `styles/components.css` (352 lines): Scenario cards, RTL/LTR chat bubbles, citation pills, 6-stage pipeline stepper, confidence bars, and KPI metric cards.

---

## 2. Typed API Layer & Human-Readable Labels (`services/`, `types/`, `utils/`)

- **`frontend/src/types/api.ts`:** 1:1 TypeScript interfaces mirroring FastAPI's Pydantic response schemas (`ChatTurnResponse`, `AITraceDTO`, `CitationDTO`, `KnowledgeSearchResponse`, `AnalyticsOverviewDTO`, `EscalationDTO`, `ChannelInfoDTO`, `HealthResponseDTO`). Caught at build time by `tsc --noEmit`.
- **`OmniSupportApiClient` (`frontend/src/services/apiClient.ts`):**
  - Single OOP HTTP client targeting `/api/v1` (proxied to `omnisupport_backend:8000` by Nginx in Docker, or `localhost:8000` by `vite.config.ts` in local dev—zero CORS friction).
  - Central `request<T>(path, init)` method attaches `Content-Type: application/json`, throws descriptive errors on `!response.ok`, and cleanly handles `204 No Content` responses (e.g., document deletion).
- **`frontend/src/utils/displayLabels.ts`:** Maps internal backend codes (`ar-EG`, `lookup_order_status`, `hybrid_rrf_rerank`, `memory_and_rewrite`) into crisp human-readable labels and short tooltips for non-technical reviewers and recruiters.

---

## 3. State Architecture (`frontend/src/App.tsx`)

Instead of introducing Redux or React Router for a 3-tab single-page console, state stays minimal and explicit via React hooks (`useState`, `useEffect`, `useCallback`, `useRef`):

```mermaid
flowchart TD
    App["App.tsx (Owns activeTab, health, selectedTrace, selectedMessageId)"]
    App --> Top["Topbar (Live Badges: Postgres pgvector, Redis, Gemini Live / Mock)"]
    App --> Tab1["Tab 1: ChatWorkbench (Left) <-> TraceXRayPanel (Right)"]
    App --> Tab2["Tab 2: KnowledgeLab (Hybrid RAG Playground + KB CRUD)"]
    App --> Tab3["Tab 3: OperationsView (KPIs + Escalation Queue + Channel Health)"]
    Tab1 -.->|"onSelectTrace(trace, msgId)"| App
```

- **Lifting State Up:** `selectedTrace` and `selectedMessageId` live in `App.tsx` so clicking *any* historical assistant bubble in `ChatWorkbench` immediately updates the `TraceXRayPanel` inspector on the right.
- **Live Readiness Probe:** On mount, `App.tsx` calls `GET /api/v1/ready` to render live status pills (`PostgreSQL pgvector`, `Redis`, and `Gemini AI Live` vs `Offline Mock AI`).

---

## 4. Component-by-Component Breakdown

### A) `ChatWorkbench.tsx` — Omnichannel Customer Simulator
- **Features:** Channel selector (`Web Chat`, `WhatsApp`, `Messenger`, `Telegram`), 6 one-click multilingual demo scenario cards (Egyptian Arabic order lookup, return eligibility, off-topic Tokyo flight test, prompt-injection test, follow-up memory test, escalation), and message composer.
- **Bi-Directional Text Support:** Message bubbles use HTML `dir="auto"` so Arabic renders naturally RTL while English renders LTR—even within the same conversation.
- **Inline Citation Pills (`renderWithCitations`):** Splits assistant replies using regex `(\[source:[a-z0-9\-_]+\])` and transforms raw `[source:return-refund-policy]` tags into styled `<span className="cite-pill">Source: return-refund-policy</span>` badges.
- **Session & UX Behavior:** Persists `conversationId` across turns for multi-turn memory testing (`Clear Chat` resets it), auto-scrolls on `[messages, sending]` via `streamRef`, disables submit while pending with a stage indicator (`Running Guardrail -> Hybrid RAG -> Tools -> Gemini...`), and surfaces errors in `.error-banner`.

### B) `TraceXRayPanel.tsx` — Live AI Decision Inspector
- **Empty State:** Renders a visual 6-stage pipeline overview before the first message so any viewer immediately understands the architecture.
- **Active Turn Inspection:**
  - Status chips: active LLM provider & model, `Guardrail Passed/Blocked`, `Escalated`, detected dialect, intent, urgency, total latency (`ms`), prompt/completion tokens, and estimated USD cost.
  - **Confidence Meter:** Visual percentage bar compared against the escalation threshold (`0.55`).
  - **6-Stage Pipeline Stepper:** Displays per-stage execution latency (`1. Safety Guardrail` through `6. AI Reply Generation`).
  - **Rewritten Query Box:** Reveals how `ContextualQueryRewriter` expanded short follow-up questions.
  - **PostgreSQL Tool Calls & Retrieved Evidence:** Shows tool execution JSON (`lookup_order_status`, `check_return_eligibility`) alongside each retrieved chunk's **Final Rerank %**, **Dense Cosine**, **Arabic BM25**, and **RRF** scores.

### C) `KnowledgeLab.tsx` — Interactive Hybrid RAG Lab
- **Left Pane (Retrieval Playground):** Lets you switch live among all 4 `RetrievalMode` strategies (`dense_only`, `lexical_only`, `hybrid_rrf`, `hybrid_rrf_rerank`) with quick test buttons (including the off-topic Tokyo flight query to visually prove `Vector Only` false positives vs. `Hybrid + Rerank` rejection). Calls `POST /api/v1/knowledge/search`.
- **Right Pane (Knowledge Base Manager):** Form to upsert store policies (`POST /api/v1/knowledge/documents`) with green `.success-banner` feedback, live document list (`GET /api/v1/knowledge/documents`), and one-click delete (`DELETE /api/v1/knowledge/documents/{id}`) with immediate list refresh.

### D) `OperationsView.tsx` — Human Handoff, Channels & FinOps Dashboard
- Fires three endpoints in parallel via `Promise.all([getAnalyticsOverview(), listChannels(), listEscalations()])` on mount and on `Refresh Live Data`.
- Displays 5 KPI cards (total conversations, escalation rate, average latency, total tokens, total USD cost), the interactive **Human Support Escalation Queue** with `Mark Resolved` (`PATCH /api/v1/escalations/{id}`), live channel diagnostics (including exact missing env var badges), and `DistributionBars` for dialects, intents, and channels.

---

## 5. Honest Testing & Feature Gaps
- **No Frontend Unit/E2E Tests Yet:** CI currently validates the frontend via `npm run typecheck` (`tsc --noEmit`) and `npm run build` (`vite build`), without Vitest or Playwright suites.
- **No Auth / Login Screen Yet:** Mirrors the backend's unauthenticated admin endpoints (tracked in [13_TECHNICAL_REVIEW.md](./13_TECHNICAL_REVIEW.md)).

---

## 6. Interview Defense Notes

- **"Why skip Redux and React Router?"**
  The console has 3 tabs and a small, localized state tree (`selectedTrace`, `health`, tab selection). Lifting state into `App.tsx` keeps bundle size at `~81 kB` gzipped and avoids unnecessary boilerplate while remaining cleanly modular.
- **"Why does the channel simulator call `/api/v1/chat/messages` instead of `/api/v1/webhooks/whatsapp`?"**
  Calling real webhook endpoints from a browser would either force weakening HMAC/API-key verification or expose webhook secrets in client JS—both unacceptable security anti-patterns.
