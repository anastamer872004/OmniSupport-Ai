/** Live AI X-Ray Inspector displaying latency waterfall, tools, citations, and FinOps. */

import { Activity, BookOpen, Cpu, ShieldAlert, Wrench } from "lucide-react";
import type { AITraceDTO } from "../types/api";

interface TraceXRayPanelProps {
  trace: AITraceDTO | null;
}

export function TraceXRayPanel({ trace }: TraceXRayPanelProps) {
  if (!trace) {
    return (
      <section className="card">
        <div className="card-header">
          <h2 className="card-title">
            <Cpu size={17} /> AI Pipeline X-Ray Inspector
          </h2>
        </div>
        <p className="muted">
          Send a message on the left to inspect real-time dialect detection, query rewriting,
          Hybrid RRF + reranking scores, PostgreSQL tool execution, guardrails, and token FinOps.
        </p>
      </section>
    );
  }

  const maxStageMs = Math.max(...trace.stage_timings.map((s) => s.latency_ms), 0.1);

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <Cpu size={17} /> AI Pipeline X-Ray Inspector
        </h2>
        <div className="pill-row">
          <span className="badge ok">
            {trace.provider} / {trace.model}
          </span>
          {trace.guardrail_flagged && (
            <span className="badge danger">
              <ShieldAlert size={12} /> Guardrail Blocked
            </span>
          )}
          {trace.escalated && <span className="badge warn">Escalated to Human</span>}
        </div>
      </div>

      <div className="pill-row">
        <span className="badge">Dialect: {trace.dialect}</span>
        <span className="badge">Intent: {trace.intent}</span>
        <span className="badge">Urgency: {trace.urgency}</span>
        <span className="badge ok">Confidence: {(trace.confidence * 100).toFixed(0)}%</span>
        <span className="badge">Total: {trace.total_latency_ms.toFixed(2)} ms</span>
        <span className="badge">
          Tokens: {trace.prompt_tokens + trace.completion_tokens} ($
          {trace.estimated_cost_usd.toFixed(5)})
        </span>
      </div>

      {trace.rewritten_query && (
        <div className="xray-section">
          <p className="xray-label">Contextual Query Rewriter</p>
          <div className="code-box" dir="auto">
            {trace.rewritten_query}
          </div>
        </div>
      )}

      <div className="xray-section">
        <p className="xray-label">
          <Activity size={12} /> Per-Stage Latency Breakdown
        </p>
        {trace.stage_timings.map((stage) => (
          <div className="bar-row" key={stage.stage}>
            <span>{stage.stage}</span>
            <div className="bar-track">
              <div
                className="bar-fill"
                style={{ width: `${Math.max(4, (stage.latency_ms / maxStageMs) * 100)}%` }}
              />
            </div>
            <span style={{ textAlign: "right" }}>{stage.latency_ms.toFixed(2)}ms</span>
          </div>
        ))}
      </div>

      {trace.tool_calls.length > 0 && (
        <div className="xray-section">
          <p className="xray-label">
            <Wrench size={12} /> Live Database Tool Calls ({trace.tool_calls.length})
          </p>
          {trace.tool_calls.map((tool, idx) => (
            <div key={`${tool.tool_name}-${idx}`} style={{ marginBottom: "0.5rem" }}>
              <div className="pill-row" style={{ marginBottom: "0.3rem" }}>
                <span className={`badge ${tool.success ? "ok" : "danger"}`}>{tool.tool_name}</span>
                <span className="muted">{tool.latency_ms.toFixed(2)} ms</span>
              </div>
              <pre className="code-box">{JSON.stringify(tool.output, null, 2)}</pre>
            </div>
          ))}
        </div>
      )}

      <div className="xray-section">
        <p className="xray-label">
          <BookOpen size={12} /> Hybrid RAG Citations ({trace.citations.length})
        </p>
        {trace.citations.length === 0 ? (
          <p className="muted">No citations passed relevance threshold (zero fabricated sources).</p>
        ) : (
          trace.citations.map((cite) => (
            <div
              key={cite.chunk_id}
              className="code-box"
              style={{ marginBottom: "0.45rem", fontFamily: "inherit" }}
            >
              <div className="pill-row" style={{ marginBottom: "0.3rem" }}>
                <span className="badge ok">[source:{cite.document_slug}]</span>
                <span className="badge">Rerank: {cite.rerank_score.toFixed(3)}</span>
                <span className="badge">RRF: {cite.rrf_score.toFixed(4)}</span>
                <span className="badge">Dense: {cite.dense_score.toFixed(3)}</span>
                <span className="badge">BM25: {cite.lexical_score.toFixed(2)}</span>
              </div>
              <div dir="auto" className="muted">
                {cite.snippet}
              </div>
            </div>
          ))
        )}
      </div>
    </section>
  );
}
