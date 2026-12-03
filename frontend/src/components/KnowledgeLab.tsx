/** Interactive Knowledge Search Lab comparing Vector, Arabic BM25, RRF, and Reranking. */

import { Database, Plus, Search, Trash2 } from "lucide-react";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { apiClient } from "../services/apiClient";
import type {
  KnowledgeDocumentDTO,
  KnowledgeSearchHitDTO,
  RetrievalMode,
} from "../types/api";
import { RETRIEVAL_MODE_INFO } from "../utils/displayLabels";

const QUICK_SEARCH_TESTS = [
  {
    label: "Alexandria Shipping (Egyptian Arabic)",
    query: "مصاريف الشحن للإسكندرية بكام وبياخد كام يوم؟",
    mode: "hybrid_rrf_rerank" as RetrievalMode,
  },
  {
    label: "Off-Topic Test: Vector Only (Shows False Match)",
    query: "Can I book an airline flight to Tokyo?",
    mode: "dense_only" as RetrievalMode,
  },
  {
    label: "Off-Topic Test: Hybrid + Rerank (Blocks False Match)",
    query: "Can I book an airline flight to Tokyo?",
    mode: "hybrid_rrf_rerank" as RetrievalMode,
  },
  {
    label: "1-Year Warranty (MSA Arabic)",
    query: "هل يوجد ضمان سنة على الأجهزة الإلكترونية؟",
    mode: "hybrid_rrf_rerank" as RetrievalMode,
  },
];

export function KnowledgeLab() {
  const [docs, setDocs] = useState<KnowledgeDocumentDTO[]>([]);
  const [query, setQuery] = useState("مصاريف الشحن للإسكندرية بكام وبياخد كام يوم؟");
  const [mode, setMode] = useState<RetrievalMode>("hybrid_rrf_rerank");
  const [hits, setHits] = useState<KnowledgeSearchHitDTO[]>([]);
  const [hasSearched, setHasSearched] = useState(false);
  const [searching, setSearching] = useState(false);
  const [slug, setSlug] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("shipping");
  const [content, setContent] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadDocuments = useCallback(async () => {
    try {
      setDocs(await apiClient.listKnowledgeDocuments());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents.");
    }
  }, []);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  async function runSearch(searchQuery: string, searchMode: RetrievalMode) {
    if (!searchQuery.trim()) return;
    setSearching(true);
    setError(null);
    try {
      const resp = await apiClient.searchKnowledge(searchQuery.trim(), searchMode, 4);
      setHits(resp.hits);
      setHasSearched(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setSearching(false);
    }
  }

  function handleSearchSubmit(event: FormEvent) {
    event.preventDefault();
    void runSearch(query, mode);
  }

  async function handleIngest(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const cleanSlug = slug.trim().toLowerCase();
      await apiClient.upsertKnowledgeDocument({
        slug: cleanSlug,
        title: title.trim(),
        category: category.trim(),
        content: content.trim(),
      });
      setNotice(`Indexed "${cleanSlug}" into PostgreSQL pgvector + Arabic BM25.`);
      setSlug("");
      setTitle("");
      setContent("");
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ingestion failed.");
    }
  }

  async function handleDelete(documentId: string, docSlug: string) {
    setError(null);
    setNotice(null);
    try {
      await apiClient.deleteKnowledgeDocument(documentId);
      setNotice(`Removed "${docSlug}" and its vector chunks.`);
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
    }
  }

  const modeMeta = RETRIEVAL_MODE_INFO[mode];

  return (
    <div className="workbench-grid">
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              <Search size={18} /> Hybrid RAG Retrieval Playground
            </h2>
            <p className="card-desc">
              Compare how Vector Search, Arabic BM25, Reciprocal Rank Fusion, and Reranking rank
              the exact same customer query.
            </p>
          </div>
          <select
            className="select"
            aria-label="Search strategy"
            value={mode}
            onChange={(e) => setMode(e.target.value as RetrievalMode)}
          >
            {(Object.keys(RETRIEVAL_MODE_INFO) as RetrievalMode[]).map((key) => (
              <option key={key} value={key}>
                {RETRIEVAL_MODE_INFO[key].label}
              </option>
            ))}
          </select>
        </div>

        <div className="info-callout">
          <strong>{modeMeta.label}:</strong> {modeMeta.description}
        </div>

        <div className="pill-row" style={{ marginBottom: "0.75rem" }}>
          {QUICK_SEARCH_TESTS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              className="btn btn-secondary"
              style={{ fontSize: "0.74rem", padding: "0.35rem 0.65rem" }}
              disabled={searching}
              onClick={() => {
                setQuery(preset.query);
                setMode(preset.mode);
                void runSearch(preset.query, preset.mode);
              }}
            >
              {preset.label}
            </button>
          ))}
        </div>

        {error && <div className="error-banner">{error}</div>}

        <form className="composer" onSubmit={handleSearchSubmit} style={{ marginBottom: "0.95rem" }}>
          <input
            className="input"
            dir="auto"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Test any Arabic, Egyptian Arabic, or English search query..."
          />
          <button type="submit" className="btn" disabled={searching}>
            {searching ? "Searching..." : "Run Search"}
          </button>
        </form>

        {!hasSearched ? (
          <p className="muted">
            Click one of the quick comparison buttons above (try both <strong>Off-Topic</strong>{" "}
            buttons back-to-back!) to see how Reranking blocks irrelevant matches.
          </p>
        ) : hits.length === 0 ? (
          <div className="success-banner">
            <strong>0 matching chunks returned.</strong> The reranker detected this query is
            unrelated to store policies, preventing hallucinated citations and triggering human
            escalation.
          </div>
        ) : (
          hits.map((hit, idx) => (
            <div
              key={hit.chunk_id}
              className="code-box"
              style={{ marginBottom: "0.6rem", fontFamily: "inherit" }}
            >
              <div className="pill-row" style={{ marginBottom: "0.35rem" }}>
                <span className="badge ok">
                  Rank #{idx + 1} · {hit.document_slug}
                </span>
                <span className="badge info">
                  Final Rerank: {(hit.rerank_score * 100).toFixed(0)}%
                </span>
                <span className="badge">Vector: {hit.dense_score.toFixed(2)}</span>
                <span className="badge">Arabic BM25: {hit.lexical_score.toFixed(1)}</span>
                <span className="badge">RRF: {hit.rrf_score.toFixed(4)}</span>
              </div>
              <div style={{ fontWeight: 600, fontSize: "0.85rem", marginBottom: "0.2rem" }}>
                {hit.document_title}
              </div>
              <div dir="auto" className="muted">
                {hit.snippet}
              </div>
            </div>
          ))
        )}
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              <Database size={18} /> Store Knowledge Base ({docs.length} Indexed Policies)
            </h2>
            <p className="card-desc">
              Add or update a policy below—it is automatically chunked, Arabic-normalized, and
              embedded into PostgreSQL pgvector in real time.
            </p>
          </div>
        </div>

        {notice && <div className="success-banner">{notice}</div>}

        <form
          onSubmit={handleIngest}
          style={{ display: "grid", gap: "0.55rem", marginBottom: "1rem" }}
        >
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.55rem" }}>
            <input
              className="input"
              placeholder="Document ID slug (e.g. ramadan-shipping)"
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              required
            />
            <input
              className="input"
              placeholder="Category (e.g. shipping, returns, loyalty)"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              required
            />
          </div>
          <input
            className="input"
            placeholder="Policy Title (e.g. Ramadan Free Delivery Offer)"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            required
          />
          <textarea
            className="textarea"
            rows={3}
            dir="auto"
            placeholder="Write policy details in English, Arabic, or both..."
            value={content}
            onChange={(e) => setContent(e.target.value)}
            required
          />
          <button type="submit" className="btn">
            <Plus size={15} /> Save, Chunk &amp; Embed Policy
          </button>
        </form>

        <div style={{ display: "grid", gap: "0.45rem", maxHeight: "340px", overflowY: "auto" }}>
          {docs.map((doc) => (
            <div
              key={doc.id}
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                padding: "0.6rem 0.75rem",
                background: "var(--bg-inset)",
                border: "1px solid var(--border)",
                borderRadius: "9px",
              }}
            >
              <div>
                <div style={{ fontSize: "0.85rem", fontWeight: 600 }}>{doc.title}</div>
                <div className="muted">
                  Source ID: <code>{doc.slug}</code> · Category: {doc.category}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-secondary"
                aria-label={`Delete ${doc.slug}`}
                onClick={() => void handleDelete(doc.id, doc.slug)}
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
