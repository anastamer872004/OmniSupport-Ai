/** Interactive Hybrid RAG Retrieval Lab and Knowledge Document manager. */

import { Database, Plus, Search, Trash2 } from "lucide-react";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { apiClient } from "../services/apiClient";
import type {
  KnowledgeDocumentDTO,
  KnowledgeSearchHitDTO,
  RetrievalMode,
} from "../types/api";

export function KnowledgeLab() {
  const [docs, setDocs] = useState<KnowledgeDocumentDTO[]>([]);
  const [query, setQuery] = useState("مصاريف الشحن للإسكندرية بكام؟");
  const [mode, setMode] = useState<RetrievalMode>("hybrid_rrf_rerank");
  const [hits, setHits] = useState<KnowledgeSearchHitDTO[]>([]);
  const [searching, setSearching] = useState(false);
  const [slug, setSlug] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("shipping");
  const [content, setContent] = useState("");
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

  async function handleSearch(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError(null);
    try {
      const resp = await apiClient.searchKnowledge(query.trim(), mode, 4);
      setHits(resp.hits);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setSearching(false);
    }
  }

  async function handleIngest(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await apiClient.upsertKnowledgeDocument({
        slug: slug.trim().toLowerCase(),
        title: title.trim(),
        category: category.trim(),
        content: content.trim(),
      });
      setSlug("");
      setTitle("");
      setContent("");
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ingestion failed.");
    }
  }

  async function handleDelete(documentId: string) {
    setError(null);
    try {
      await apiClient.deleteKnowledgeDocument(documentId);
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
    }
  }

  return (
    <div className="workbench-grid">
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">
            <Search size={17} /> Hybrid RAG Retrieval Playground
          </h2>
          <select
            className="select"
            aria-label="Retrieval mode"
            value={mode}
            onChange={(e) => setMode(e.target.value as RetrievalMode)}
          >
            <option value="hybrid_rrf_rerank">Hybrid RRF + Rerank (Recommended)</option>
            <option value="hybrid_rrf">Hybrid RRF (k=60)</option>
            <option value="dense_only">Dense Only (pgvector cosine)</option>
            <option value="lexical_only">Lexical Only (Arabic BM25)</option>
          </select>
        </div>

        {error && <div className="error-banner">{error}</div>}

        <form className="composer" onSubmit={handleSearch} style={{ marginBottom: "0.9rem" }}>
          <input
            className="input"
            dir="auto"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Test EN / ar-MSA / ar-EG retrieval query..."
          />
          <button type="submit" className="btn" disabled={searching}>
            {searching ? "Searching..." : "Search"}
          </button>
        </form>

        {hits.length === 0 ? (
          <p className="muted">
            Run a search above to compare dense cosine, Arabic BM25, Reciprocal Rank Fusion, and
            reranking scores side by side.
          </p>
        ) : (
          hits.map((hit, idx) => (
            <div
              key={hit.chunk_id}
              className="code-box"
              style={{ marginBottom: "0.55rem", fontFamily: "inherit" }}
            >
              <div className="pill-row" style={{ marginBottom: "0.35rem" }}>
                <span className="badge ok">#{idx + 1} {hit.document_slug}</span>
                <span className="badge">Rerank: {hit.rerank_score.toFixed(3)}</span>
                <span className="badge">RRF: {hit.rrf_score.toFixed(4)}</span>
                <span className="badge">Dense: {hit.dense_score.toFixed(3)}</span>
                <span className="badge">BM25: {hit.lexical_score.toFixed(2)}</span>
              </div>
              <div style={{ fontWeight: 600, fontSize: "0.84rem", marginBottom: "0.2rem" }}>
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
          <h2 className="card-title">
            <Database size={17} /> Indexed Knowledge Base ({docs.length} docs)
          </h2>
        </div>

        <form
          onSubmit={handleIngest}
          style={{ display: "grid", gap: "0.5rem", marginBottom: "1rem" }}
        >
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem" }}>
            <input
              className="input"
              placeholder="slug (e.g. vip-shipping)"
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              required
            />
            <input
              className="input"
              placeholder="category (e.g. shipping)"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              required
            />
          </div>
          <input
            className="input"
            placeholder="Document Title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            required
          />
          <textarea
            className="textarea"
            rows={3}
            dir="auto"
            placeholder="Bilingual or Arabic/English policy text (auto-chunked & embedded)..."
            value={content}
            onChange={(e) => setContent(e.target.value)}
            required
          />
          <button type="submit" className="btn">
            <Plus size={15} /> Upsert &amp; Re-Embed Document
          </button>
        </form>

        <div style={{ display: "grid", gap: "0.45rem", maxHeight: "300px", overflowY: "auto" }}>
          {docs.map((doc) => (
            <div
              key={doc.id}
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                padding: "0.55rem 0.7rem",
                background: "#0d1526",
                border: "1px solid var(--border)",
                borderRadius: "8px",
              }}
            >
              <div>
                <div style={{ fontSize: "0.85rem", fontWeight: 600 }}>{doc.title}</div>
                <div className="muted">
                  <code>{doc.slug}</code> · {doc.category}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-secondary"
                aria-label={`Delete ${doc.slug}`}
                onClick={() => void handleDelete(doc.id)}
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
