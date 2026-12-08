/** Page 8: Knowledge Base & Hybrid RAG Lab — upload docs, manage FAQs & test retrieval. */

import { Database, Plus, Search, Trash2, Upload } from "lucide-react";
import { type ChangeEvent, useEffect, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { KnowledgeDocumentDTO, KnowledgeSearchResponse, RetrievalMode } from "../types/api";

export function KnowledgeBasePage() {
  const [docs, setDocs] = useState<KnowledgeDocumentDTO[]>([]);
  const [query, setQuery] = useState("تبييض الأسنان والتقسيط ValU");
  const [mode, setMode] = useState<RetrievalMode>("hybrid_rrf_rerank");
  const [searchRes, setSearchRes] = useState<KnowledgeSearchResponse | null>(null);
  const [slug, setSlug] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("faq");
  const [content, setContent] = useState("");
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadDocs() {
    try {
      const list = await clinicApi.listKnowledgeDocs();
      setDocs(list);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load KB documents.");
    }
  }

  useEffect(() => {
    void loadDocs();
  }, []);

  async function handleSearch() {
    if (!query.trim()) return;
    try {
      const res = await clinicApi.searchKnowledge(query.trim(), mode, 5);
      setSearchRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed.");
    }
  }

  async function handleAddFaq() {
    if (!title.trim() || !content.trim()) return;
    const cleanSlug = (slug.trim() || title.toLowerCase().replace(/[^a-z0-9]+/g, "-")).slice(0, 64);
    try {
      const res = await clinicApi.upsertKnowledgeDoc({
        slug: cleanSlug,
        title: title.trim(),
        category,
        content: content.trim(),
      });
      setBanner(`Indexed "${title}" (${res.chunks_indexed} vector + lexical chunks).`);
      setSlug("");
      setTitle("");
      setContent("");
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to index document.");
    }
  }

  async function handleFileUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const res = await clinicApi.uploadKnowledgeText(file.name, "uploaded", text);
      setBanner(`Uploaded & indexed "${file.name}" (${res.chunks_indexed} chunks).`);
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Clinic Knowledge Base &amp; Hybrid RAG</h1>
          <p>pgvector dense search + PostgreSQL lexical BM25 + RRF + Reranking with inline citations</p>
        </div>
        <label className="btn btn-primary" style={{ cursor: "pointer" }}>
          <Upload size={14} /> Upload .txt / .md / .pdf
          <input type="file" accept=".txt,.md,.pdf" style={{ display: "none" }} onChange={(e) => void handleFileUpload(e)} />
        </label>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {banner && <div className="success-banner">{banner}</div>}

      <div className="grid-2">
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <h3 className="card-title"><Search size={16} /> Hybrid RAG Retrieval Tester</h3>
          <div className="toolbar-row">
            <input className="input" style={{ flex: 1 }} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Ask in ar-EG, MSA, or English..." />
            <select className="select" style={{ width: "175px" }} value={mode} onChange={(e) => setMode(e.target.value as RetrievalMode)}>
              <option value="hybrid_rrf_rerank">Hybrid RRF + Rerank</option>
              <option value="hybrid_rrf">Hybrid RRF</option>
              <option value="dense_only">Dense Vector Only</option>
              <option value="lexical_only">BM25 Lexical Only</option>
            </select>
            <button type="button" className="btn btn-indigo" onClick={() => void handleSearch()}>Search</button>
          </div>

          {searchRes && (
            <div className="hbar-list">
              {searchRes.hits.map((hit) => (
                <div key={hit.chunk_id} style={{ padding: "0.65rem 0.8rem", background: "var(--bg-inset)", borderRadius: "10px", border: "1px solid var(--border)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.8rem" }}>
                    <strong>{hit.document_title}</strong>
                    <code>[source:{hit.document_slug}]</code>
                  </div>
                  <p style={{ margin: "0.3rem 0", fontSize: "0.79rem", color: "var(--text-secondary)" }}>{hit.snippet}</p>
                  <div style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
                    Dense: {hit.dense_score.toFixed(3)} · Lexical: {hit.lexical_score.toFixed(3)} · RRF: {hit.rrf_score.toFixed(4)} · Rerank: {hit.rerank_score.toFixed(3)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <h3 className="card-title"><Plus size={16} /> Add Clinic FAQ or Policy Document</h3>
          <div className="form-grid">
            <input className="input" placeholder="Document Title" value={title} onChange={(e) => setTitle(e.target.value)} />
            <input className="input" placeholder="Slug (optional)" value={slug} onChange={(e) => setSlug(e.target.value)} />
          </div>
          <select className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="faq">FAQ</option>
            <option value="pricing">Pricing &amp; Value</option>
            <option value="treatments">Treatments &amp; Aftercare</option>
            <option value="clinic_info">Clinic Info</option>
          </select>
          <textarea className="textarea" rows={4} placeholder="Write bilingual Arabic & English clinic policy or FAQ content..." value={content} onChange={(e) => setContent(e.target.value)} />
          <button type="button" className="btn btn-primary" onClick={() => void handleAddFaq()}>
            <Database size={14} /> Index Into Hybrid RAG
          </button>
        </div>
      </div>

      <div className="card">
        <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>Indexed Clinic Documents ({docs.length})</h3>
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Slug</th><th>Title</th><th>Category</th><th>Source</th><th>Action</th></tr>
            </thead>
            <tbody>
              {docs.map((doc) => (
                <tr key={doc.id}>
                  <td><code>{doc.slug}</code></td>
                  <td>{doc.title}</td>
                  <td><span className="pill cyan">{doc.category}</span></td>
                  <td>{doc.source_name}</td>
                  <td>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      onClick={() => void clinicApi.deleteKnowledgeDoc(doc.id).then(loadDocs)}
                    >
                      <Trash2 size={13} /> Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
