# 04 — Hybrid RAG Deep Dive (Ingestion, Embeddings, BM25, RRF & Reranking)

> A complete engineering guide to `backend/app/rag/`: how policies are chunked, embedded, retrieved via Hybrid Search + Reciprocal Rank Fusion, filtered against hallucinations by `CrossSignalReranker`, and measured quantitatively via Evals-as-Code.

---

## 1. Core Concept Distinctions (High-Frequency Interview Questions)

| Concept | What It Does | Role in OmniSupport AI |
| :--- | :--- | :--- |
| **RAG** | Fetches up-to-date external facts at query time and injects them into the prompt with citations | Primary policy grounding (`backend/app/rag/`)—policies update in seconds with zero retraining |
| **Fine-Tuning** | Modifies model weights to shift tone/format—expensive and stale for changing prices/policies | Not used (wrong tool for dynamic store policies) |
| **Short-Term Memory** | Recent turns of the active conversation | `messages` table → `ConversationMemoryManager` (12 turns / 6k chars) |
| **Long-Term Knowledge** | Persistent tenant policy corpus | `knowledge_documents` + `document_chunks` |
| **Dense (Semantic) Search** | Cosine similarity over embeddings; bridges synonyms & languages (*"تقسيط فاليو"* ↔ *"ValU installments"*) | `GeminiEmbeddingProvider` (`256-dim`) or offline deterministic fallback |
| **Lexical (BM25) Search** | Exact/stemmed term frequency + IDF; excels at numbers, SKUs, and brand names (`"14"`, `"1500"`, `"CIB"`) | `MultilingualTokenizer` + `OkapiBM25Scorer` ($k_1=1.5, b=0.75$) |
| **Hybrid Search + Reranking** | Fuses Dense + BM25 via RRF ($k=60$), then applies calibrated cross-signal filtering | `HybridRAGRetriever` + `CrossSignalReranker` (`0.24` cutoff) |

---

## 2. Stage-by-Stage Implementation in `backend/app/rag/`

### Stage A — Document Ingestion & Recursive Chunking (`ingestion.py`, `chunker.py`)
> **Honest Scope Note:** Native **PDF / DOCX / OCR parsing is not implemented**. Documents enter as UTF-8 text/Markdown via `POST /api/v1/knowledge/documents` (`KnowledgeDocumentCreate`, max `25,000` chars) or the 10-policy NileMart seed corpus (`seed_knowledge.py`).

- **`RecursiveTextChunker` (`chunker.py`):**
  - Constants: `DEFAULT_CHUNK_SIZE = 550` chars, `DEFAULT_CHUNK_OVERLAP = 80` chars.
  - Algorithm: Splits on paragraph breaks (`\n\n`) → if any paragraph exceeds `550` chars, splits on sentence boundaries `(?<=[.!?\u061F\n])\s+` (handles both `?` and Arabic `؟`) → packs units while carrying the trailing `80` chars as overlap into the next chunk → computes `normalized_content` via `ArabicTextNormalizer.normalize`.
  - **Why `550 / 80`?** Short enough to keep one policy rule cleanly isolated (high retrieval precision), with enough overlap so a number like `"14 days"` or `"48 hours"` never loses its surrounding condition across a chunk boundary.
- **`KnowledgeIngestionService.upsert_document` (`ingestion.py`):**
  - Performs idempotent upsert keyed by `(tenant_id, slug)`, batch-embeds all chunks in one `embed_texts()` call, and atomically swaps old chunks for new ones via `KnowledgeRepository.replace_chunks`.

### Stage B — Multilingual Embeddings (`embeddings.py`)
- Fixed vector dimension: **`EMBEDDING_DIMENSIONS = 256`** (Matryoshka Representation Learning compact size—cuts storage and memory footprint by 3–12× compared to 768–3072 dims with negligible accuracy loss on FAQ corpora).
- **`GeminiEmbeddingProvider`:** Calls `google-genai` `embed_content` with `gemini-embedding-001`, `output_dimensionality=256`, asymmetric `task_type="RETRIEVAL_DOCUMENT"` at index time and `"RETRIEVAL_QUERY"` at query time, followed by L2 normalization. Automatically falls back to the offline provider on timeout or API failure.
- **`DeterministicMultilingualEmbeddingProvider`:** Zero-credential offline fallback (used in unit/CI tests) combining Blake2b feature hashing of words + character 3-grams + a 10-domain `CONCEPT_LEXICON` bridging `ar-EG`, `ar-MSA`, and `en`.

### Stage C — Storage, Indexes & Current Execution Mode (`models/knowledge.py`)
- Tables: `knowledge_documents` (metadata + full source text) and `document_chunks` (`content`, `normalized_content`, `embedding vector(256)`, `token_count`).
- Migration `0002_rag_knowledge_base.py` provisions PostgreSQL indexes: `ix_doc_chunks_embedding_hnsw` (`HNSW` cosine) and `ix_doc_chunks_fts` (`GIN to_tsvector`).
- **Accurate Implementation Detail:** Today, `HybridRAGRetriever.retrieve` loads active tenant chunks via `KnowledgeRepository.list_active_chunks_with_docs` and computes Cosine Similarity + Okapi BM25 in Python. This delivers `< 25ms` latency up to ~5,000 chunks and guarantees **identical math between SQLite CI tests and PostgreSQL**. Above ~50k chunks per tenant, the retrieval candidate fetch should move into SQL (`ORDER BY embedding <=> :q LIMIT 30` + `ts_rank_cd`).

### Stage D — Contextual Query Rewriting (`query_rewriter.py`)
Follow-up questions like *"طب وبكام ده؟"* (*"And how much is that?"*) or *"How long does it take?"* lack standalone keywords.
- **`ContextualQueryRewriter.rewrite(query, history)`:** If the query has `<= 5` tokens or contains follow-up markers (`طب`, `وبكام`, `ده`, `it`, `that`, `how long`...), appends the first 6 informative tokens from the previous user turn in parentheses—e.g. `"طب وبكام ده؟ (توصيل سريع نفس يوم قاهره)"`—and logs `rewritten_query` to `ai_traces` for X-Ray visibility.

### Stage E — Arabic Light Stemming + Okapi BM25 + RRF (`bm25.py`, `retriever.py`)
- **`MultilingualTokenizer`:** Normalizes Arabic, strips common stopwords **and** boilerplate corpus words (`policy`, `nilemart`, `سياسة`) so off-topic questions like *"What is NileMart's flight booking policy?"* cannot trigger false BM25 hits on generic words.
- **Arabic Light Prefix Stemming:** Strips `وال`, `بال`, `كال`, `فال`, `لل`, `ال` only when the remaining stem is `>= 3` characters (`"الشحن" → "شحن"`, `"والاسترجاع" → "استرجاع"`).
- **Okapi BM25:** Computes term-saturation + length-normalized lexical scores with $k_1 = 1.5, b = 0.75$.
- **Reciprocal Rank Fusion (`_fuse_rrf`):** Combines dense rank $r_d(c)$ and lexical rank $r_l(c)$ without fragile score-scale normalization:
  $$\text{RRF}(c) = \frac{1}{60 + r_d(c)} + \frac{1}{60 + r_l(c)}$$
- Supports 4 switchable modes (`RetrievalMode`) for live A/B comparison in the Knowledge Lab: `dense_only`, `lexical_only`, `hybrid_rrf`, and `hybrid_rrf_rerank`.

### Stage F — Anti-Hallucination `CrossSignalReranker` (`reranker.py`)
Takes the top `max(top_k * 3, 8)` RRF candidates and computes a calibrated relevance score in `[0, 1]`:
- Weighted signals: `0.35 * dense + 0.30 * token_coverage + 0.25 * concept_overlap + 0.10 * (rrf_norm * evidence_signal) + 0.08 * intent_boost`.
- **Hard Hallucination Gate:** If `token_coverage < 0.16`, `concept_overlap == 0`, and `dense < 0.38`, the candidate is clamped to `0.15 * dense`. Any chunk scoring below **`MIN_RELEVANCE_THRESHOLD = 0.24`** is dropped entirely.
- **Why RRF is gated by `evidence_signal`:** Raw RRF always assigns rank #1 to *some* document—even for completely off-topic queries! Gating the RRF term by actual lexical/semantic evidence eliminated off-topic false positives completely.

---

## 3. Complete RAG Pipeline Diagram

```mermaid
flowchart TD
    Doc["Policy Text (POST /knowledge/documents)"] --> Ch["RecursiveTextChunker (550 chars / 80 overlap)"]
    Ch --> Norm["ArabicTextNormalizer"]
    Norm --> Emb["EmbeddingProvider (256-dim L2-Normalized)"]
    Emb --> PG[("PostgreSQL document_chunks (pgvector + normalized_content)")]

    Q["Customer Query (ar-EG / ar-MSA / EN)"] --> RW["ContextualQueryRewriter (+ History)"]
    RW --> D["Dense Search (Cosine Similarity)"]
    RW --> L["Lexical Search (Arabic Light Stemmer + Okapi BM25)"]
    PG --> D & L
    D & L --> RRF["Reciprocal Rank Fusion (k=60)"]
    RRF --> RR["CrossSignalReranker (Cutoff >= 0.24)"]
    RR -->|"0 hits (Unanswerable)"| Esc["Low Confidence -> Human Escalation (0 Citations)"]
    RR -->|"Top 3 hits"| Aug["Prompt Augmentation [source:slug]"]
    Aug --> LLM["GeminiLLMProvider -> Grounded Cited Answer"]
```

---

## 4. Concrete Walkthrough: Egyptian Arabic Return Policy Query

Assume the store indexed its return policy text under `slug: return-refund-policy` (if starting from a PDF, text is extracted externally and posted to `POST /api/v1/knowledge/documents`):
1. **Indexed Chunk:** `normalized_content` stores `"ارجاع استبدال 14 يوم انستاباي 48 ساعه فيزا 5 7 ايام..."` alongside its `256-dim` embedding vector.
2. **Customer Query:** `"عايز ارجع المنتج، فلوسي بترجع ازاي على انستاباي لو دفعت كاش؟"`
3. **Classification:** `dialect=ar-EG`, `intent=return_refund`, `order_number=None`.
4. **Hybrid Retrieval:**
   - **Dense:** Matches semantic meaning of cash-on-delivery refund via InstaPay → ranks `return-refund-policy` #1.
   - **BM25:** Light-stemmed tokens `["رجع", "منتج", "فلوسي", "انستاباي", "كاش"]` hit `return-refund-policy` #1.
   - **RRF + Reranker:** High dense + token coverage + `concept_returns` + `intent_boost` yields score `> 0.80` (well above `0.24`).
5. **Augmented Prompt & Grounded Reply:** `GeminiLLMProvider` receives `[source:return-refund-policy]` and responds in Egyptian Arabic explaining the 48-hour InstaPay COD refund rule while appending `[source:return-refund-policy]`.
6. **Out-of-Scope Comparison:** If the customer asks *"Can I book a flight to Tokyo?"*, `token_coverage=0`, `concept_overlap=0`, `dense < 0.38` → Reranker filters out all candidates → `citations=[]` → confidence drops below `0.55` → automatic Human Escalation with zero hallucinated policies.

---

## 5. Evals-as-Code Ablation Results (`backend/app/evaluation/`)

Running `python -m app.evaluation.runner` evaluates 24 golden multilingual test cases (`EN`, `ar-MSA`, `ar-EG`, follow-ups, adversarial injections, and unanswerable queries) enforced as CI gates:

| Retrieval Mode | Recall@3 | MRR | NDCG@3 | Unanswerable FP Rate |
| :--- | :---: | :---: | :---: | :---: |
| `dense_only` | `1.00` | High | High | `1.00` (always returns top-K!) |
| `hybrid_rrf` | `1.00` | Higher | Higher | `1.00` (RRF alone has no relevance floor) |
| **`hybrid_rrf_rerank` (Production)** | **`1.00`** | **`0.975`** | **`0.9815`** | **`0.00` (Zero off-topic hallucinations)** |

Additional verified pipeline gates: **Citation Faithfulness = 100%**, **Guardrail Block Rate = 100%**, **Escalation Precision & Recall = 100%**.

---

## 6. Interview Defense Notes

- **"Why use Reciprocal Rank Fusion ($k=60$) instead of weighted average of Cosine and BM25 scores?"**
  Cosine similarity lives in `[-1, 1]` while BM25 scores are unbounded `[0, ∞)` and vary wildly with query length. RRF fuses *ranks* rather than raw magnitudes, making it hyperparameter-stable across English and Arabic queries.
- **"Why wasn't Hybrid RRF alone enough to stop hallucinations?"**
  Because both Dense top-K and RRF always emit ranked results even when nothing in the knowledge base answers the question (`Unanswerable FP Rate = 1.00`). Adding `CrossSignalReranker` with boilerplate stopwords and an evidence-gated `0.24` cutoff dropped false positives to `0.00` without hurting `Recall@3`.
- **"When would you replace Python-side scoring with SQL `pgvector` HNSW?"**
  Once a single tenant exceeds ~20k–50k chunks. Migration `0002` already defines `ix_doc_chunks_embedding_hnsw` and `ix_doc_chunks_fts` so switching the candidate generator to SQL `ORDER BY embedding <=> :q LIMIT 30` requires zero schema migration.
