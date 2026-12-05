# 10 — End-to-End Execution Flows (5 Complete Traced Scenarios)

> Five realistic end-to-end execution traces (using mock customer data) mapping exact function calls, database state changes, error paths, and corresponding automated tests.

---

## Scenario 1 — WhatsApp Order Tracking + Webhook Idempotency

```mermaid
sequenceDiagram
    participant U as Customer (WhatsApp)
    participant E as Evolution API
    participant W as webhooks.py
    participant M as UnifiedMessageEngine
    participant P as SupportAIPipeline
    participant DB as PostgreSQL
    participant G as Gemini API

    U->>E: "لو سمحت فين الأوردر رقم ١٠٠١؟"
    E->>W: POST /api/v1/webhooks/whatsapp (header: apikey)
    W->>W: WhatsAppEvolutionAdapter.verify_signature() + parse_inbound()
    W->>M: process_inbound(NormalizedInboundMessage)
    M->>DB: Resolve tenant + check idempotency + upsert customer & conv
    M->>P: process(user_text, history, tool_registry, knowledge_repo)
    P->>DB: OrderLookupTool.execute("NM-1001") + HybridRAGRetriever
    P->>G: GeminiLLMProvider.generate()
    G-->>P: Grounded ar-EG reply + tokens + USD cost
    M->>DB: Save reply + AITrace + COMMIT
    W->>E: WhatsAppEvolutionAdapter.send_reply()
```

- **Mock Webhook Input:** `{"event":"messages.upsert","data":{"key":{"remoteJid":"201000000001@s.whatsapp.net","fromMe":false,"id":"WA-MOCK-1"},"message":{"conversation":"لو سمحت فين الأوردر رقم ١٠٠١؟"}}}`
- **Call Chain:** `receive_channel_webhook` → `verify_signature` → `parse_inbound` → `process_inbound` → `ArabicTextNormalizer.normalize` (`١٠٠١ → 1001`) → `InputGuardrail.inspect` → `DialectAndIntentClassifier.classify` (`ar-EG`, `order_status`, `NM-1001`) → `OrderLookupTool.execute` → `GeminiLLMProvider.generate` → `send_reply`.
- **Database Side Effects:** 1 row in `customers`, 1 in `conversations`, 2 in `messages` (customer + assistant), 1 in `ai_traces`.
- **Error & Retry Handling:** Wrong `apikey` → `401 Unauthorized`. Re-delivery of `WA-MOCK-1` → `duplicate=True`, returns `200 OK`, and **skips `send_reply()`**.
- **Automated Test:** `tests/integration/test_webhooks_and_analytics.py::test_channels_list_and_whatsapp_webhook_with_idempotency`.

---

## Scenario 2 — Egyptian Arabic Return Policy Query (Hybrid RAG + Citations)

```mermaid
sequenceDiagram
    participant C as Customer (Web Chat)
    participant API as chat.py
    participant P as SupportAIPipeline
    participant RAG as HybridRAGRetriever
    participant RR as CrossSignalReranker
    participant G as Gemini API

    C->>API: "عايز ارجع المنتج، فلوسي بترجع ازاي على انستاباي؟"
    API->>P: process(...)
    P->>RAG: retrieve(mode=HYBRID_RRF_RERANK, intent=return_refund)
    RAG->>RAG: Dense (256-dim) + Arabic Light-Stemmed BM25 -> RRF (k=60)
    RAG->>RR: rerank(candidates, top_k=3, threshold=0.24)
    RR-->>P: [return-refund-policy (rerank_score ~0.88)]
    P->>G: SYSTEM_PROMPT + [source:return-refund-policy] + Query
    G-->>API: Egyptian Arabic reply citing [source:return-refund-policy]
```

- **Execution Details:** No order ID is present so `_execute_tools` returns `[]`, while `_retrieve_knowledge` surfaces `return-refund-policy` as citation #1.
- **Database Side Effects:** `ai_traces.citations_json` records `dense_score`, `lexical_score`, `rrf_score`, `rerank_score`, and `snippet` for inspection in `TraceXRayPanel`.
- **Automated Test:** `tests/integration/test_rag_and_eval_gates.py::test_chat_endpoint_returns_grounded_citations_and_escalates_unanswerable`.

---

## Scenario 3 — Multi-Turn Follow-Up Memory & Contextual Query Rewriting

```mermaid
sequenceDiagram
    participant C as Customer (Turn 2)
    participant M as UnifiedMessageEngine
    participant DB as PostgreSQL
    participant Mem as ConversationMemoryManager
    participant RW as ContextualQueryRewriter
    participant RAG as HybridRAGRetriever

    C->>M: Turn 2: "طب وبكام ده؟" (same conversation_id)
    M->>DB: MessageRepository.list_recent(tenant_id, conv_id, limit=20)
    DB-->>M: [Turn 1 User: "هل عندكم توصيل سريع في نفس اليوم للقاهرة؟", Turn 1 Bot: "..."]
    M->>Mem: build_history(prior_messages) -> bounded <= 12 msgs / 6000 chars
    Mem-->>RW: history
    RW->>RW: rewrite("طب وبكام ده؟", history) -> "طب وبكام ده؟ (توصيل سريع نفس يوم قاهره)"
    RW->>RAG: retrieve(rewritten_query)
    RAG-->>M: [express-same-day (120 EGP)]
```

- **Why Order Matters:** `UnifiedMessageEngine` fetches `prior_messages` **before** inserting Turn 2's customer message, preventing self-duplication in history. `ai_traces.rewritten_query` persists the expanded query for X-Ray debugging.
- **Automated Tests:** `tests/unit/test_rag_components.py::test_contextual_query_rewriter_enriches_egyptian_followup` and `ctx_followup_19`/`20` in `EvaluationRunner`.

---

## Scenario 4 — Safe Database Tool Calling (14-Day Return Window Enforcement)

```mermaid
sequenceDiagram
    participant C as Customer
    participant P as SupportAIPipeline
    participant Reg as SupportToolRegistry
    participant T1 as OrderLookupTool
    participant T2 as ReturnEligibilityTool
    participant DB as PostgreSQL orders

    C->>P: "عايز ارجع الاوردر رقم NM-1003"
    P->>P: classify() -> intent=return_refund, order_number="NM-1003"
    P->>Reg: run("lookup_order_status", {"order_number":"NM-1003"})
    Reg->>T1: OrderLookupArgs validate -> OrderRepository.get_by_order_number
    T1->>DB: SELECT ... WHERE tenant_id=$1 AND order_number='NM-1003'
    DB-->>T1: status="delivered", delivered_at=(now - 25 days)
    P->>Reg: run("check_return_eligibility", {"order_number":"NM-1003"})
    Reg->>T2: days_since_delivery=25 > RETURN_WINDOW_DAYS(14)
    T2-->>P: {"eligible": false, "reason": "return_window_expired"}
```

- **Fault Isolation:** If Pydantic validation fails or a DB error occurs, `SupportToolRegistry.run` captures it as `ToolCallRecord(success=False, output={"error": ...})` so the pipeline still produces a safe response instead of returning `500`.
- **Automated Test:** `tests/unit/test_ai_pipeline.py::test_pipeline_checks_return_eligibility_for_eligible_and_expired_orders`.

---

## Scenario 5 — Unanswerable Query → Auto-Escalation → Non-Blocking n8n Alert

```mermaid
sequenceDiagram
    participant C as Customer (Telegram)
    participant Poll as TelegramPollingWorker
    participant M as UnifiedMessageEngine
    participant P as SupportAIPipeline
    participant DB as PostgreSQL
    participant N as EscalationWebhookNotifier
    participant N8N as n8n Workflow 02

    C->>Poll: "Can I book an airline flight to Tokyo?"
    Poll->>M: process_inbound(...)
    M->>P: process(...) -> Reranker drops all chunks (< 0.24) -> confidence < 0.55
    P-->>M: escalated=True, escalation_reason="low_confidence_0.48"
    M->>DB: conversation.status='escalated' + INSERT escalations + COMMIT
    M->>N: notify(event="omnisupport.escalation.created", ...)
    N->>N8N: POST /webhook/omnisupport-escalation (5s timeout, non-blocking)
    Poll->>C: TelegramBotAdapter.send_reply(localized handoff message)
```

- **Resilience Guarantee:** Even if host n8n is offline, the escalation ticket is already durably committed in PostgreSQL and appears immediately in the Operations tab (`GET /api/v1/escalations`) until resolved (`PATCH /api/v1/escalations/{id}`).
- **Automated Test:** `tests/integration/test_webhooks_and_analytics.py::test_telegram_escalation_analytics_and_ticket_resolution`.

---

## Interview Defense Notes

- **"Walk me through what happens from the instant a WhatsApp message hits your server to the customer receiving a reply."**
  Use Scenario 1 above as a crisp 6-beat narrative: (1) Constant-time `apikey` verification + `fromMe`/group filtering, (2) `NormalizedInboundMessage` + DB idempotency check, (3) Prior history fetch before saving inbound turn, (4) 6-stage `SupportAIPipeline` (Guardrail → Arabic normalization/intent → Query rewrite → Pydantic DB tools → Hybrid RAG + Reranker → Gemini with fallback), (5) Single atomic PostgreSQL commit + post-commit n8n escalation push, (6) Outbound `sendText` with fault isolation.
