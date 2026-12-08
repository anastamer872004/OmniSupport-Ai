# PART 5 — Complete RAG & Memory Architecture (`06_RAG_AND_MEMORY.md`)

End-to-end trace of a clinic policy document from ingestion (`POST /api/v1/knowledge/documents`) to grounded inline `[source:<slug>]` citations inside a multilingual patient response, followed by our **Two-Tier Memory Architecture** and honest scaling limitations.

---

## 1. Document-to-Answer Hybrid RAG Flow

```mermaid
flowchart LR
    subgraph Ingest["1. Ingestion (KnowledgeIngestionService)"]
        A["Raw Policy Text\n(Arabic / English)"] --> B["RecursiveTextChunker\n(550 chars, 80 overlap)"]
        B --> C["ArabicTextNormalizer\n(Diacritics + Alef/Yeh/Teh\n+ Arabic-Indic Digits)"]
        C --> D["EmbeddingProvider\n(gemini-embedding-001 256d\nor BLAKE2b Hash 256d)"]
        D --> E[("PostgreSQL\nknowledge_documents\n+ document_chunks")]
    end

    subgraph Search["2. Hybrid Retrieval (HybridRAGRetriever)"]
        Q["Patient Query +\nContextualQueryRewriter"] --> V["Dense Cosine Similarity\n(256-dim Dot Product)"]
        Q --> L["OkapiBM25Scorer\n(k1=1.5, b=0.75 +\nArabic Prefix Stemmer)"]
        E --> V & L
        V & L --> RRF["Reciprocal Rank Fusion\n1/(60+r_dense) + 1/(60+r_bm25)"]
        RRF --> RR["CrossSignalReranker\n(5-Signal Weighted Score)"]
        RR --> TOP["Top-3 Citations\n[source:slug] -> LLM"]
    end
```

---

## 2. Stage-by-Stage Implementation (`backend/app/rag/`)

### 2.1 Ingestion, Parsing & Atomic Re-Indexing (`knowledge.py`, `rag/ingestion.py`)
- **Two Entrypoints:**
  1. `POST /api/v1/knowledge/documents`: Structured JSON upsert keyed by unique `(tenant_id, slug)`.
  2. `POST /api/v1/knowledge/upload-text`: Decodes raw request body via `raw_bytes.decode("utf-8", errors="ignore")` (`knowledge.py:95-96`). **Limitation:** Supports `.txt`/`.md` UTF-8 text only—no binary PDF/DOCX parser (`pypdf`/`python-docx`) is installed.
- **Atomic Chunk Replacement (`ingestion.py:63-80`):** Splits content, embeds chunks, then calls `KnowledgeRepository.replace_chunks(tenant_id, doc.id, orm_chunks)` to delete old chunks and insert new ones inside a single transaction—preventing mixed stale/fresh chunks.

### 2.2 Recursive Chunking & Arabic Normalization (`rag/chunker.py`, `ai/text_normalizer.py`)
- **`RecursiveTextChunker`:** `DEFAULT_CHUNK_SIZE = 550` chars, `DEFAULT_CHUNK_OVERLAP = 80` chars. Splits on paragraph breaks (`\n\n`), breaks oversized paragraphs on sentence boundaries (`SENTENCE_SPLIT_RE` supports Arabic question mark `\u061F`), and carries an 80-char trailing overlap across chunk boundaries.
- **`ArabicTextNormalizer`:** Strips Arabic diacritics/tatweel (`[\u064B-\u065F\u0670\u0640]`), unifies `أ/إ/آ/ٱ → ا`, `ى/ئ → ي`, `ة → ه`, `ؤ → و`, and converts Arabic-Indic digits `٠–٩ → 0–9`. Verbatim `content` is displayed to the LLM while `normalized_content` powers search.

### 2.3 Matryoshka 256-Dim Embeddings (`rag/embeddings.py`, `database/types.py`)
- Standardized vector width: **`EMBEDDING_DIMENSIONS = 256`** stored via cross-dialect `EmbeddingVector(256)` (`pgvector.Vector(256)` on PostgreSQL, `JSON` on SQLite).
- **`GeminiEmbeddingProvider`:** Calls `gemini-embedding-001` with `output_dimensionality=256` (Matryoshka), task-specific hints (`RETRIEVAL_DOCUMENT` vs `RETRIEVAL_QUERY`), and L2 normalization. Auto-falls back to hash embeddings on API errors.
- **`DeterministicHashEmbeddingProvider`:** Hashes normalized tokens + 3/4-gram character shingles + bilingual `CONCEPT_LEXICON` via `BLAKE2b` into a normalized 256-dim vector for 100% offline deterministic testing.

### 2.4 Hybrid Retrieval: Cosine + Okapi BM25 + RRF + Reranking (`retriever.py`, `bm25.py`, `reranker.py`)
1. **Dense Vector Score:** Dot product of L2-normalized `query_vector` and `chunk.embedding` (= exact Cosine Similarity).
2. **Lexical Score (`OkapiBM25Scorer`, `k1=1.5, b=0.75`):** `MultilingualTokenizer` removes English/Arabic/Egyptian stopwords (`عايز`, `عاوز`, `ايه`, `ازاي`, `ده`, `دي`) and applies light Arabic prefix stemming (`وال`, `بال`, `كال`, `فال`, `لل`, `ال`, keeping stems `>= 3` chars).
3. **Reciprocal Rank Fusion (`RRF`):**
   $$\text{RRF}(d) = \frac{1}{60 + \text{rank}_{\text{dense}}(d)} + \frac{1}{60 + \text{rank}_{\text{bm25}}(d)}$$
   Combines rank orders cleanly without fragile scale calibration between `[0, 1]` cosine and unbounded BM25 scores.
4. **Cross-Signal Reranker (`CrossSignalReranker`):** Combines `0.45*RRF_norm + 0.25*lexical_overlap + 0.15*dense + 0.10*phrase_bonus + 0.05*category_bonus`.
5. **Context Injection & Citations:** Top `3` passages enter the prompt with `[source:<slug>]` and are persisted to `ai_traces.citations_json`.

---

## 3. Two-Tier Memory Architecture

### A. Short-Term Conversational Memory (`ConversationMemoryManager` — `backend/app/ai/memory.py`)
- Reads chronological turns from PostgreSQL `messages` (`MessageRepository.list_recent()`).
- **Strict Context Bounds (`core/constants.py:9-10`):** Caps history at **`MAX_HISTORY_MESSAGES = 12`** and **`MEMORY_CHAR_BUDGET = 6000`** characters (retaining newest turns first) to control token cost and latency.
- **Follow-Up Query Rewriting (`ContextualQueryRewriter` — `rag/query_rewriter.py`):** Detects short (`<= 5` tokens) or elliptical follow-ups (`it`, `that`, `how much`, `طب`, `وبكام`, `امتي`, `عليه`) and appends up to `6` salient tokens from the previous user message before retrieval.

### B. Long-Term Persistent Patient Memory (PostgreSQL CRM)
Survives across months and channels: `customers.preferences_json` + `customer_notes` (written by staff or `SaveCustomerNoteTool`), automatically loaded into chat context via `GetCustomerProfileTool`.

---

## 4. Honest Limitations & Practical Testing

- **Python-Side RAG Scoring:** `KnowledgeRepository.list_active_chunks_with_docs()` loads active tenant chunks into Python for SQLite test parity, bypassing PostgreSQL HNSW/GIN indexes created in Migration `0002`. Fast below `~1,000` chunks/tenant; push `<=>` HNSW + `ts_rank_cd` into SQL at scale.
- **Unpopulated `conversations.summary`:** Schema column exists without an automated LLM summarizer yet.
- **Legacy Offline Lexicon:** `CONCEPT_LEXICON` (`embeddings.py`) and `INTENT_CATEGORY_MAP` (`reranker.py`) still favor e-commerce keywords; live `gemini-embedding-001` covers dental queries accurately.
- **No Redis Memory Cache:** Recent history queries PostgreSQL each turn.

```powershell
# Compare Hybrid RRF + Rerank retrieval directly
$q = @{ tenant_slug="nile-dental"; query="What is your cancellation policy if I cancel 1 hour before?"; top_k=3; mode="hybrid_rrf_rerank" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/knowledge/search" -ContentType "application/json" -Body $q | ConvertTo-Json -Depth 5
```
