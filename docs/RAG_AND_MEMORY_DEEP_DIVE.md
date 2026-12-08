# 6. RAG & Memory Deep Dive — `RAG_AND_MEMORY_DEEP_DIVE.md`

This document covers the exact implemented **Hybrid RAG Pipeline** (`backend/app/rag/`) and **Two-Tier Memory Architecture** (`backend/app/ai/memory.py` + CRM tables), including verified bottlenecks and missing capabilities.

---

## Part 1 — Hybrid RAG Architecture

```mermaid
flowchart LR
    subgraph Ingestion["1. Document Ingestion (KnowledgeIngestionService)"]
        DOC["Raw Text / Seed Doc"] --> CHK["RecursiveTextChunker\n(550 chars, 80 overlap)"]
        CHK --> NORM["ArabicTextNormalizer\n(Diacritics + Alef/Yeh/Teh\n+ Arabic-Indic Numerals)"]
        NORM --> EMB["EmbeddingProvider\n(Gemini 256-dim or Hash)"]
        EMB --> DB[("PostgreSQL\ndocument_chunks")]
    end

    subgraph Retrieval["2. Hybrid Retrieval (HybridRAGRetriever)"]
        Q["Rewritten Query"] --> DENSE["Dense Cosine Similarity\n(L2-Normalized 256-dim)"]
        Q --> BM25["OkapiBM25Scorer\n(k1=1.5, b=0.75 +\nArabic Prefix Stemmer)"]
        DB --> DENSE & BM25
        DENSE & BM25 --> RRF["Reciprocal Rank Fusion\nRRF(d) = Σ 1/(60 + rank)"]
        RRF --> RR["CrossSignalReranker\n(RRF + Lexical + Dense\n+ Phrase + Category)"]
        RR --> TOP["Top-K Grounded Citations\n[slug#chunk_index]"]
    end
```

---

### 1. Document Ingestion, Parsing & Chunking (`ingestion.py`, `chunker.py`)
- **Entrypoints:**
  - `POST /api/v1/knowledge/documents` (structured JSON upsert by unique `(tenant_id, slug)`).
  - `POST /api/v1/knowledge/upload-text` (multipart file upload — **Note:** decodes raw `UTF-8` bytes only; supports `.txt`/`.md`, **no binary PDF/DOCX parser** is installed).
- **Atomic Re-indexing (`KnowledgeIngestionService.upsert_document`):** Creates/updates `KnowledgeDocument`, splits and embeds chunks, then atomically replaces all rows in `document_chunks` via `KnowledgeRepository.replace_chunks()`.
- **Chunking Strategy (`RecursiveTextChunker`):**
  - `DEFAULT_CHUNK_SIZE = 550` characters, `DEFAULT_CHUNK_OVERLAP = 80` characters.
  - Splits first on paragraph breaks (`\n\n`), then expands oversized paragraphs using `SENTENCE_SPLIT_RE` (handles English punctuation plus Arabic question mark `\u061F` and newlines), packing units with 80-char trailing overlap to preserve boundary context.
- **Arabic Normalization (`ArabicTextNormalizer` — `backend/app/ai/text_normalizer.py`):**
  - Strips Arabic diacritics and tatweel (`[\u064B-\u065F\u0670\u0640]`).
  - Unifies orthography: `أ/إ/آ/ٱ → ا`, `ى/ئ → ي`, `ة → ه`, `ؤ → و`, and converts Arabic-Indic digits `٠–٩ → 0–9`.
  - Stores verbatim `content` (shown to LLM/user) alongside `normalized_content` (indexed for search) and `metadata_json = {"slug": slug, "category": category}`.

### 2. Embedding Providers (`backend/app/rag/embeddings.py`)
Both providers output L2-normalized **256-dimensional** vectors (`EMBEDDING_DIMENSIONS = 256`, stored via cross-dialect `EmbeddingVector(256)` in `database/types.py`):
1. **`GeminiEmbeddingProvider` (Primary when `GEMINI_API_KEY` is configured):**
   - Uses **`gemini-embedding-001`** with **Matryoshka dimensionality reduction (`output_dimensionality=256`)** for compact `pgvector` storage and strong Arabic/Egyptian/English semantic alignment.
   - Uses task-specific embeddings (`RETRIEVAL_DOCUMENT` on ingest, `RETRIEVAL_QUERY` on search). Automatically falls back to hash embeddings if the API fails.
2. **`DeterministicHashEmbeddingProvider` (Offline / Zero-Credential Fallback):**
   - Maps normalized tokens + 3/4-gram character shingles + bilingual `CONCEPT_LEXICON` anchors via `BLAKE2b` feature hashing into a normalized 256-dim vector. Enables 100% deterministic offline tests and zero-credential Docker boot.

### 3. Hybrid Search, RRF Fusion, Reranking & Citations (`retriever.py`, `bm25.py`, `reranker.py`)
1. **Dense Vector Score:** Dot product of L2-normalized `query_vector` and `chunk.embedding` (= exact Cosine Similarity).
2. **Lexical Score (`OkapiBM25Scorer`):**
   - `MultilingualTokenizer` normalizes text, removes English/Arabic/Egyptian stopwords (`عايز`, `عاوز`, `ايه`, `ازاي`, `ده`, `دي`), and applies light Arabic prefix stemming (`وال`, `بال`, `كال`, `فال`, `لل`, `ال`, retaining stems `>= 3` chars).
   - Scores every tenant chunk using Okapi BM25 (`k1 = 1.5, b = 0.75`).
3. **Reciprocal Rank Fusion (`_fuse_ranks`):**
   $$\text{RRF}(d) = \frac{1}{60 + \text{rank}_{\text{dense}}(d)} + \frac{1}{60 + \text{rank}_{\text{bm25}}(d)}$$
   Rank-based fusion avoids brittle scale calibration between `[0, 1]` cosine scores and unbounded BM25 scores.
4. **Cross-Signal Reranker (`CrossSignalReranker`):**
   Re-scores fused candidates using a weighted combination: `0.45 * RRF_norm + 0.25 * lexical_overlap + 0.15 * dense_score + 0.10 * phrase_bonus + 0.05 * category_bonus`.
5. **Context Construction & Inline Citations (`pipeline.py`):**
   Top `k=4` passages are formatted as `[slug#chunk_index] (Title): snippet` inside the prompt, instructing Gemini to emit inline `[slug#chunk_index]` citations, and stored in `ai_traces.citations_json`.

---

## Part 2 — Two-Tier Memory Architecture

### 1. Short-Term Conversational Memory (`ConversationMemoryManager` — `backend/app/ai/memory.py`)
- **Storage:** PostgreSQL `messages` table (`MessageRepository.list_recent()`).
- **Hard Context Bounds:** Keeps at most **`MAX_HISTORY_MESSAGES = 12`** recent messages (6 turns) and truncates from newest-to-oldest at **`MEMORY_CHAR_BUDGET = 6000`** characters to protect token cost and context window limits.
- **Follow-Up Resolution (`ContextualQueryRewriter` — `backend/app/rag/query_rewriter.py`):**
  When a patient sends a short (`<= 5` tokens) or elliptical follow-up containing cues (`it`, `that`, `how much`, `طب`, `وبكام`, `امتي`, `عليه`), the rewriter appends up to `6` salient tokens from the previous user message before running Hybrid RAG (e.g., `"How long does it take? (teeth whitening)"`).

### 2. Long-Term Persistent Patient Memory (CRM Tables in PostgreSQL)
Persists indefinitely across separate conversations and channels:
- **`customers.preferences_json` & `customers.tags_json`** (e.g., evening slot preference, VIP/orthodontics tags).
- **`customer_notes`** (clinical/behavioral notes authored by staff or AI, e.g., anesthetic allergy).
- Automatically injected into chat prompts via `get_customer_profile` in Stage 5.

---

## Part 3 — Honest Limitations & Production Upgrade Path

| Limitation | Exact Cause in Current Code | Recommended Production Upgrade |
|---|---|---|
| **Python-Side RAG Scoring** | `KnowledgeRepository.list_active_chunks_with_docs()` loads active tenant chunks into Python for Cosine & BM25 (for SQLite test parity), bypassing the PostgreSQL HNSW/GIN indexes created in Migration `0002`. | Above ~1,000 chunks/tenant, push Top-30 dense (`ORDER BY embedding <=> :q LIMIT 30`) and lexical (`ts_rank_cd(...) LIMIT 30`) into PostgreSQL SQL, then fuse/rerank the merged Top-60 in Python. |
| **Legacy Offline Concept Lexicon** | `CONCEPT_LEXICON` (`embeddings.py`) and `INTENT_CATEGORY_MAP` (`reranker.py`) still contain e-commerce terms (`shipping/returns/warranty`); clinic retrieval relies on live `gemini-embedding-001` + BM25. | Add dental/clinic concept clusters (`whitening/تبييض`, `root_canal/عصب`, `implant/زراعة`, `cancellation/الغاء`) for offline hash fallback parity. |
| **No Auto Conversation Summarization** | `conversations.summary` column exists in DB but is never populated automatically when threads exceed 12 messages. | Add an async summarization job triggered every N turns to compress older history into `conversations.summary`. |
| **No Semantic History Retrieval** | Past chat messages are not embedded; cross-session memory relies strictly on structured `customer_notes` and `preferences_json`. | Optionally embed conversation summaries per customer for long-horizon recall. |
| **No Binary PDF/DOCX Parsing** | `/knowledge/upload-text` reads raw UTF-8 text only. | Add `pypdf` / `python-docx` extraction before `RecursiveTextChunker`. |
| **No Redis Memory Cache** | Recent messages are fetched directly from PostgreSQL each turn. | Cache hot conversation windows in `omnisupport_redis` with write-through invalidation. |
