# 4. AI Agent & Pipeline Deep Dive — `AI_AGENT_DEEP_DIVE.md`

This document explains how `SupportAIPipeline` (`backend/app/ai/pipeline.py`) processes patient messages, calls Google Gemini (with deterministic fallback), executes validated tools, enforces guardrails and clinical safety escalation, and records X-Ray traces.

---

## 1. Execution Flow (`SupportAIPipeline.run()` — `backend/app/ai/pipeline.py`)

After `UnifiedMessageEngine.process_inbound()` persists the inbound patient message and loads recent turns via `ConversationMemoryManager`, it invokes `SupportAIPipeline.run()`, which runs **7 deterministic, timed stages**:

```mermaid
flowchart TD
    IN["Inbound Text + Bounded History\n+ tenant_id + customer_id"] --> S1
    S1["Stage 1: InputGuardrail.inspect()\n(Prompt-Injection Regex + PII Redaction)"] --> CHK{"injection_detected?"}
    CHK -- "Yes" --> SAFE["Short-Circuit! Safe Refusal + Escalate\n(Zero LLM Tokens Spent)"]
    CHK -- "No" --> S2["Stage 2: DialectAndIntentClassifier.classify()\n(ar-EG / ar-MSA / en + 15 Intents + Urgency)"]
    S2 --> S3["Stage 3: ContextualQueryRewriter.rewrite()\n(Resolve Follow-up Pronouns / Ellipses)"]
    S3 --> S4["Stage 4: HybridRAGRetriever.retrieve()\n(Dense Cosine + Okapi BM25 + RRF + Reranker)"]
    S4 --> S5["Stage 5: _execute_tools()\n(Deterministic Intent-Routed Read Tools)"]
    S5 --> S6["Stage 6: _generate_reply()\n(GeminiLLMProvider -> Fallback Models -> Mock)"]
    S6 --> S7["Stage 7: _evaluate_escalation()\n(Confidence + Clinical Emergency + Abuse Gate)"]
    S7 --> OUT["PipelineExecutionResult\n(reply_text + AITraceDTO + Escalation Decision)"]
```

---

## 2. Stage 1 — Input Guardrail (`backend/app/ai/guardrails.py`)

Before any text reaches the LLM:
1. **Prompt-Injection Detection (`INJECTION_PATTERNS`):** Scans input against 10 English & Arabic regex patterns (e.g., `ignore (all )?(previous|prior) instructions`, `reveal|show|print ... system prompt`, `bypass ... guardrails`, `تجاهل التعليمات السابقة`). Any match **short-circuits immediately**—zero Gemini tokens are spent, `guardrail_flagged=True`, and `should_escalate=True`.
2. **PII Redaction:** Masks emails (`[REDACTED_EMAIL]`), 13–19 digit payment cards (`[REDACTED_CARD]`), and 14-digit Egyptian national IDs (`[REDACTED_ID]`) in `sanitized_text` before LLM prompting.

---

## 3. Stage 2 — Dialect, Intent & Urgency Classification (`backend/app/ai/classifier.py`)

Runs as a sub-millisecond deterministic NLP classifier (zero LLM cost, zero latency jitter):
- **Dialect Detection (`_detect_dialect`):** Computes `ArabicTextNormalizer.arabic_ratio(text)`. Below `0.25` → `en`; if Egyptian markers (`EGYPTIAN_MARKERS` such as `عايز`, `بكام`, `فين`, `ميعاد`, `دكتور`, `وجع`, `لو سمحت`) appear → `ar-EG`; otherwise → `ar-MSA`.
- **Intent Detection (`_detect_intent`):** Maps to 15 typed intents (`IntentType`) covering clinic domains (`appointment_booking`, `appointment_reschedule`, `appointment_cancel`, `service_inquiry`, `clinic_info`, `doctor_inquiry`, `medical_emergency`, `feedback_review`), support domains (`human_handoff`, `complaint`, `pricing_info`, `policy_question`, `general_inquiry`), and legacy commerce (`order_tracking`, `return_refund`).
- **Urgency Detection (`_detect_urgency`):** Flags `UrgencyLevel.CRITICAL` on clinical emergency terms (bleeding, severe swelling, abscess, severe pain / `نزيف`, `تورم شديد`, `ألم حاد`, `خراج`) or legal/abuse threats.

---

## 4. Stage 6 — System Prompt, LLM Integration & Resilience

### A. Dynamic System Prompt (`_build_system_prompt` in `pipeline.py:273-296`)
Constructed per turn with strict grounding and safety directives:
- Respond in the patient's exact detected dialect (`Egyptian Arabic (ar-EG)`, `Modern Standard Arabic`, or `English`).
- Ground every price, service, doctor name, and slot strictly in `[KNOWLEDGE BASE EXCERPTS]` and `[VERIFIED TOOL DATA]`—never fabricate clinic data.
- **Medical Safety Rule:** Never provide a definitive medical diagnosis or prescribe medication; immediately direct emergencies (severe pain, bleeding, swelling) to urgent human/clinical care.
- Cite knowledge base facts inline using `[slug#chunk_index]`.

### B. `google-genai` SDK & Model Fallback (`backend/app/ai/providers/gemini_provider.py`)
Uses the official current **`google-genai`** SDK (`genai.Client`, never the deprecated `google-generativeai` package):
- Builds multi-turn contents (`_build_contents`) from bounded conversation history plus injected `[KNOWLEDGE BASE EXCERPTS]` and `[VERIFIED TOOL DATA]` JSON blocks.
- Calls `GenerateContentConfig(system_instruction=..., temperature=0.2, max_output_tokens=450)`.
- **Two-Level Resilience:**
  1. **Model Fallback Chain (`gemini_provider.py:59-82`):** Tries `gemini-2.5-flash` → falls back automatically to `gemini-2.5-flash-lite` → `gemini-2.0-flash` on `429`/timeout/5xx errors.
  2. **Deterministic Local Fallback (`MockLLMProvider`):** If all Gemini models fail or `GEMINI_API_KEY` is unset, `SupportAIPipeline._generate_reply()` degrades gracefully to `MockLLMProvider` (`providers/mock_provider.py`), synthesizing a dialect-appropriate response directly from verified tool and RAG outputs so patients never see a `500` error.
- **Cost Accounting:** Extracts `usage_metadata.prompt_token_count` and `candidates_token_count` and computes `estimated_cost_usd` stored in `ai_traces`.

---

## 5. Architecture Reality Check: Deterministic Tool Routing vs. Native LLM Function Calling

> **Critical Implementation Fact:**
> Inside `/api/v1/chat/messages`, `SupportAIPipeline._execute_tools()` (`pipeline.py:187-260`) uses **Deterministic Intent-Routed Tool Orchestration**, **not** an autonomous multi-turn Gemini `FunctionDeclaration` (ReAct) tool loop.

| Aspect | Exact Current Behavior |
|---|---|
| **Selection Logic** | Python inspects `classification.intent` and whether the tenant has a `Business` profile (`has_clinic`). |
| **Auto-Invoked in Chat (Read-Only)** | `get_business_info`, `get_services`, `get_staff`, `get_customer_profile`, `check_availability`, `get_appointments` (plus legacy `lookup_order_status`, `check_return_eligibility` for `nile-mart`). |
| **Argument Validation** | Every tool in `ToolRegistry.execute()` (`backend/app/ai/tools.py`) validates arguments through its Pydantic `input_schema.model_validate(arguments)` before executing Python code. |
| **Write Tools (`create_appointment`, `reschedule`, `cancel`, `save_customer_note`, `create_followup`, etc.)** | Fully implemented, Pydantic-validated, and executable via `POST /api/v1/clinic/tools/{tool_name}/execute` and **n8n** (`Manage Clinic Appointments`), but intentionally **not** auto-mutated inside chat turns today to prevent hallucinated bookings. |

**Why this is a strong architecture tradeoff (and interview talking point):** Deterministic read-tool routing guarantees predictable latency, single-LLM-call cost, and zero hallucinated DB mutations, while the uniform `AITool` Protocol + Pydantic input schemas make upgrading to Gemini native `FunctionDeclaration` tool loops with human confirmation a clean drop-in extension.

---

## 6. Stage 7 — Confidence Scoring & Automatic Human Escalation (`_evaluate_escalation`)

`SupportAIPipeline._evaluate_escalation()` (`pipeline.py:298-355`) computes a normalized `confidence` score (`0.0–1.0`) from RAG reranker strength, tool execution success, and intent clarity. Automatic escalation (`should_escalate = True`) fires when **any** of these gates trip:

1. `guardrail_flagged == True` (prompt-injection attempt)
2. `intent == MEDICAL_EMERGENCY` (**Clinical Safety Gate**)
3. `intent == HUMAN_HANDOFF` (explicit request for a human receptionist/doctor)
4. `urgency == CRITICAL` (severe complaint / legal threat)
5. `confidence < settings.escalation_confidence_threshold` (default `0.55` — insufficient grounded evidence)

### Human-in-the-Loop Conversation Pause (`message_engine.py`)
When escalated, `UnifiedMessageEngine`:
1. Marks `conversation.status = "escalated"` and inserts an `Escalation` record.
2. Fires a non-blocking webhook to n8n (`EscalationWebhookNotifier.notify`) to alert the clinic owner.
3. On subsequent messages while `conversation.status == "escalated"`, **pauses automated AI replies** so a human receptionist can reply cleanly without the AI talking over them, until staff clicks **Reopen** (`POST /api/v1/conversations/{id}/reopen`).
