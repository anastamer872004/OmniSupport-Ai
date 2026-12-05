# 03 — AI Engineering Deep Dive (LLMs, Guardrails, Tool Calling & Memory)

> A deep technical dissection of `backend/app/ai/`: how `LLMProvider` abstraction works, how Gemini multi-model fallback protects availability, why the system uses a **Deterministic Routed Tool-Calling Pipeline** instead of an unconstrained ReAct loop, how Egyptian Arabic (`ar-EG`) is handled, and how conversation memory is budgeted.

---

## 1. Provider Abstraction & Dependency Inversion (`protocols.py`, `providers/`)

All AI components communicate through typing `Protocol` interfaces—meaning swapping Gemini for OpenAI, Anthropic, or a local vLLM server requires zero changes to `SupportAIPipeline` or `UnifiedMessageEngine`:

```python
class LLMProvider(Protocol):
    @property
    def provider_name(self) -> str: ...
    async def generate(self, request: LLMRequest) -> LLMResponse: ...
```

- **`LLMRequest` (frozen dataclass):** Carries `system_prompt`, `user_message`, `history`, `dialect`, `intent`, `urgency`, `tool_results`, `retrieved_chunks`, `model_override`, and `max_tokens`.
- **`LLMResponse` (frozen dataclass):** Returns `content`, `provider`, `model`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`, and `confidence`.

### `GeminiLLMProvider` (`backend/app/ai/providers/gemini_provider.py`)
1. **Modern SDK:** Uses the current **`google-genai`** SDK (`from google import genai`), never the deprecated `google-generativeai`.
2. **Deterministic Prompt Assembly (`_build_contents`):** Assembles four clearly delimited sections in order:
   - `Conversation History` (windowed turns from `ConversationMemoryManager`)
   - `Verified Knowledge Base Evidence` formatted as `[source:<slug>] (Title): <content>`
   - `Verified Tool Results` serialized as UTF-8 JSON (`ensure_ascii=False` so Arabic stays readable and token-efficient)
   - `Customer Message (<dialect>)` — PII-redacted customer text
3. **Generation Controls:** Uses `temperature=0.3` (low variance for factual support replies) and explicit `system_instruction=SYSTEM_PROMPT` enforcing dialect mirroring, grounding strictly in evidence/tools, and mandatory `[source:<slug>]` citations.
4. **Non-Blocking Async + Timeout Protection:** Because `client.models.generate_content` is synchronous I/O, it runs inside `asyncio.to_thread(...)` wrapped by `asyncio.wait_for(..., timeout=settings.llm_timeout_seconds)` (default `20.0s`) so slow upstream calls never block FastAPI's event loop.
5. **Two-Tier Fallback Resilience:**
   ```mermaid
   flowchart LR
       Start["model_override (fast or reasoning)"] -->|"404 / 503 / 429 / Timeout"| FB1["GEMINI_FALLBACK_MODELS[0] (gemini-3.5-flash)"]
       FB1 -->|"Fails"| FB2["GEMINI_FALLBACK_MODELS[1] (gemini-3.5-flash-lite)"]
       FB2 -->|"Fails"| FB3["GEMINI_FALLBACK_MODELS[2] (gemini-3.1-flash-lite)"]
       FB3 -->|"All Gemini Models Failed"| Err["Raises LLMProviderError"]
       Err --> Mock["SupportAIPipeline catches -> MockLLMProvider (Never Crashes)"]
   ```
   - High/Critical urgency routes to `gemini_reasoning_model`; normal/low urgency routes to `gemini_fast_model` (cost/latency optimization).
6. **FinOps Cost Accounting:** Reads `response.usage_metadata.prompt_token_count` and `candidates_token_count` and computes `estimated_cost_usd` using `MODEL_PRICING_PER_MILLION` in `backend/app/core/constants.py`.

### `MockLLMProvider` (`backend/app/ai/providers/mock_provider.py`)
- Activates automatically when `GEMINI_API_KEY` is blank, `LLM_PROVIDER=mock`, or all Gemini models fail.
- Generates realistic `ar-EG`, `ar-MSA`, and `en` responses directly from live tool outputs and retrieved RAG chunks with proper `[source:<slug>]` citations—enabling 100% deterministic CI testing and zero-key demos.

---

## 2. Input Guardrails (`backend/app/ai/guardrails.py`)

Before any text reaches the classifier or LLM, `InputGuardrail.inspect(raw_text, normalized_text)` runs two defenses:

1. **Multilingual Prompt-Injection Filter:** Matches both raw and Arabic-normalized text against 5 English and Arabic regex families (e.g., `ignore all previous instructions`, `reveal your system prompt`, `jailbreak`/`DAN`, `تجاهل كل التعليمات`, `اظهر البرومبت`).
   - **On Trigger:** Returns `allowed=False, flagged=True`. `SupportAIPipeline` short-circuits immediately with a localized refusal in the user's dialect—consuming **0 LLM tokens, \$0.00 cost, and 0 external calls**.
2. **PII Redaction (`_redact_pii`):** Masks 13–16 digit payment card numbers as `[REDACTED_CARD]` and email addresses as `[REDACTED_EMAIL]` before passing text to external LLM providers.

---

## 3. Agent Architecture: Autonomous ReAct vs. Deterministic Routed Pipeline

This is one of the highest-signal architectural distinctions you can articulate in an AI Engineer interview:

| Dimension | Autonomous ReAct Agent | OmniSupport AI (`SupportAIPipeline`) |
| :--- | :--- | :--- |
| **Control Flow** | LLM decides in a `Thought -> Action -> Observation` loop which tools to call and when to stop | **Deterministic Routed Tool-Calling Pipeline**: Classifier + policy rules decide exact permitted tools |
| **Loop / Latency Risk** | Can loop 3–6 LLM round-trips (5–20s latency, unpredictable cost) | Strictly **1 LLM call** per turn; DB tools execute in `< 2ms` |
| **Prompt-Injection Blast Radius** | Injection can trick the LLM into invoking unintended tools or leaking arguments | Injection cannot invoke unauthorized tools; every tool input is Pydantic-validated and `tenant_id`-scoped |
| **Best Fit** | Open-ended research / coding agents | High-volume transactional customer support with strict SLAs |

### Exact Tool Execution Trace (`backend/app/ai/tools.py` & `pipeline.py`)
1. `DialectAndIntentClassifier` extracts `intent` and `extracted_order_number` (e.g., `"١٠٠١"` → `"NM-1001"`).
2. `SupportAIPipeline._execute_tools` applies explicit routing rules:
   - If `intent ∈ {ORDER_STATUS, RETURN_REFUND}` and an order number exists → executes `lookup_order_status`.
   - If `intent == RETURN_REFUND` and an order number exists → also executes `check_return_eligibility` (evaluates `days_since_delivery <= RETURN_WINDOW_DAYS (14)`).
3. Every tool implements the `SupportTool` protocol, validates arguments with Pydantic (`OrderLookupArgs`), and queries PostgreSQL strictly through `OrderRepository` scoped by `tenant_id`.
4. `SupportToolRegistry.run` wraps execution with `perf_counter` timing and exception isolation—returning `ToolCallRecord(success=False, output={"error": ...})` instead of crashing the turn.
5. Structured tool JSON is injected into `Verified Tool Results` so the LLM phrases a natural answer without inventing order statuses.

---

## 4. Arabic Normalization, Dialect Detection & Intent Routing

### `ArabicTextNormalizer` (`backend/app/ai/text_normalizer.py`)
Arabic introduces massive lexical sparsity because users write the same word multiple ways. Before classification or BM25 scoring, `normalize()` applies deterministic transformations:
- Strips diacritics (Tashkeel) and Tatweel elongation (`[\u064B-\u065F\u0670\u0640]`).
- Unifies character variants: `أ/إ/آ/ٱ → ا`, `ى/ئ → ي`, `ة → ه`, `ؤ → و`.
- Converts Eastern Arabic-Indic digits: `٠..٩ → 0..9` (`"رقم ١٠٠٢"` becomes `"رقم 1002"`).
- Computes `arabic_ratio(text)` to quantify code-switching balance.

### `DialectAndIntentClassifier.classify(text)` (`backend/app/ai/classifier.py`)
1. **Dialect Detection (`_detect_dialect`):**
   - `arabic_ratio < 0.25` → `en` (English)
   - Matches any marker in `EGYPTIAN_MARKERS` (`عايز`, `فين`, `ايه`, `ازاي`, `بكام`, `مش`, `عشان`, `الاوردر`, `دلوقتي`, `لو سمحت`, `ارجع`, `اكلم`...) → `ar-EG` (Egyptian Arabic)
   - Otherwise → `ar-MSA` (Modern Standard Arabic)
2. **Priority-Ordered Intent Classification (`_detect_intent`):** Checks `INTENT_KEYWORDS` in strict precedence (`HUMAN_ESCALATION` → `COMPLAINT` → `RETURN_REFUND` → `ORDER_STATUS` → `SHIPPING_INQUIRY` → `PAYMENT_ISSUE` → `GREETING` → fallback `GENERAL_FAQ`).
3. **Order Number Extraction:** Regex `\b(?:nm[-\s]?)?(\d{4,6})\b` on normalized text canonicalizes `1001`, `NM 1001`, or `١٠٠١` into `NM-1001`.
4. **Two-Point Escalation Logic:**
   - **Pre-LLM Escalation:** `intent ∈ {HUMAN_ESCALATION, COMPLAINT}` sets `requires_human=True` and triggers immediate human handoff.
   - **Post-LLM Confidence Gate:** If `response.confidence < settings.escalation_confidence_threshold` (`0.55`)—such as when RAG finds 0 grounded chunks for an off-topic question—the pipeline automatically escalates to a human agent.

---

## 5. Conversation Memory & Token Budgeting (`backend/app/ai/memory.py`)

- **Durability & Tenant Isolation:** Every message lives in PostgreSQL `messages`, fetched strictly via `MessageRepository.list_recent(tenant_id, conversation_id, limit=20)`.
- **Bounded Sliding Window (`ConversationMemoryManager.build_history`):**
  - Caps history at `MAX_HISTORY_MESSAGES = 12` turns.
  - Iterates from newest to oldest and stops once the cumulative length would exceed `MEMORY_CHAR_BUDGET = 6000` characters, preventing runaway prompt cost or context overflow.
- **Summarization Status (Honest Note):** `Conversation.summary` exists in the schema as an extension point, but **automated LLM summarization is not yet implemented**—memory currently uses the bounded sliding window plus `ContextualQueryRewriter`.

---

## 6. Interview Defense Notes

- **"Why use a rule-based classifier instead of calling an LLM for intent classification?"**
  Calling an LLM twice per turn doubles latency (~1.5s extra) and cost. Our normalized rule-based router executes in `< 0.1ms` at \$0 cost, guarantees 100% deterministic escalation on explicit human-handoff keywords, and achieves `0.8663` Macro-F1 on the multilingual eval suite. For ambiguous edge cases at higher scale, a lightweight structured-output LLM classifier can be slotted behind the same interface.
- **"What happens if Gemini returns `503 Service Unavailable` or times out during a peak traffic spike?"**
  `asyncio.wait_for` bounds every attempt to `20s`; `GeminiLLMProvider` automatically cycles through `GEMINI_FALLBACK_MODELS`; if all upstream models fail, `SupportAIPipeline` catches `LLMProviderError` and falls back to `MockLLMProvider` while recording the fallback provider in `ai_traces`—keeping uptime at 100%.
- **"How do you prevent an Egyptian Arabic customer from getting a formal MSA or English reply?"**
  `DialectAndIntentClassifier` detects `ar-EG` explicitly and passes `Customer Message (ar-EG)` plus a dialect-matching instruction in `SYSTEM_PROMPT`, ensuring replies mirror Egyptian Arabic naturally.
