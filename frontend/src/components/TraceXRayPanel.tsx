/** Step-by-step AI Decision Inspector (Live X-Ray) explaining every pipeline stage. */

import {
  Activity,
  BookOpen,
  CheckCircle2,
  Cpu,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import type { AITraceDTO } from "../types/api";
import {
  DIALECT_LABELS,
  INTENT_LABELS,
  STAGE_LABELS,
  TOOL_LABELS,
  formatLabel,
} from "../utils/displayLabels";

interface TraceXRayPanelProps {
  trace: AITraceDTO | null;
}

const PREVIEW_STAGES = Object.entries(STAGE_LABELS);

export function TraceXRayPanel({ trace }: TraceXRayPanelProps) {
  if (!trace) {
    return (
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              <Cpu size={18} /> AI Decision Inspector (Live X-Ray)
            </h2>
            <p className="card-desc">
              Every customer message runs through these 6 observable stages. Send a message on the
              left to see live timings, tools, RAG scores, and token cost.
            </p>
          </div>
        </div>
        <div className="pipeline-steps">
          {PREVIEW_STAGES.map(([key, meta]) => (
            <div className="stage-tile" key={key}>
              <div className="stage-tile-title">
                <span>{meta.title}</span>
              </div>
              <div className="stage-tile-hint">{meta.hint}</div>
            </div>
          ))}
        </div>
      </section>
    );
  }

  const totalTokens = trace.prompt_tokens + trace.completion_tokens;
  const confidencePct = Math.round(trace.confidence * 100);

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h2 className="card-title">
            <Cpu size={18} /> AI Decision Inspector (Live X-Ray)
          </h2>
          <p className="card-desc">
            Transparent audit trail for the selected AI response (click any reply bubble to switch).
          </p>
        </div>
        <div className="pill-row">
          <span className="badge info">
            {trace.provider} · {trace.model}
          </span>
          {trace.guardrail_flagged ? (
            <span className="badge danger">
              <ShieldAlert size={12} /> Security Guardrail Blocked
            </span>
          ) : (
            <span className="badge ok">
              <ShieldCheck size={12} /> Guardrail Passed
            </span>
          )}
          {trace.escalated && <span className="badge warn">Escalated to Human Agent</span>}
        </div>
      </div>

      <div className="pill-row" style={{ marginBottom: "0.7rem" }}>
        <span className="badge">Language: {formatLabel(DIALECT_LABELS, trace.dialect)}</span>
        <span className="badge">Intent: {formatLabel(INTENT_LABELS, trace.intent)}</span>
        <span className="badge">Urgency: {trace.urgency.toUpperCase()}</span>
        <span className="badge">Total Time: {trace.total_latency_ms.toFixed(1)} ms</span>
        <span className="badge">
          Usage: {totalTokens} tokens (${trace.estimated_cost_usd.toFixed(5)})
        </span>
      </div>

      <div className="bar-row" style={{ gridTemplateColumns: "150px 1fr 48px" }}>
        <span className="muted">Answer Confidence</span>
        <div className="bar-track">
          <div className="bar-fill" style={{ width: `${confidencePct}%` }} />
        </div>
        <strong style={{ textAlign: "right", fontSize: "0.8rem" }}>{confidencePct}%</strong>
      </div>

      <div className="xray-section">
        <p className="xray-label">
          <Activity size={13} /> Pipeline Execution Steps (Latency Breakdown)
        </p>
        <div className="pipeline-steps">
          {trace.stage_timings.map((stage) => {
            const info = STAGE_LABELS[stage.stage] ?? { title: stage.stage, hint: "" };
            return (
              <div className="stage-tile" key={stage.stage}>
                <div className="stage-tile-title">
                  <span>{info.title}</span>
                  <span style={{ color: "#22d3ee" }}>{stage.latency_ms.toFixed(1)}ms</span>
                </div>
                {info.hint && <div className="stage-tile-hint">{info.hint}</div>}
              </div>
            );
          })}
        </div>
      </div>

      {trace.rewritten_query && (
        <div className="xray-section">
          <p className="xray-label">
            <Sparkles size={13} /> Search Query Sent to Knowledge Base (After Memory Rewrite)
          </p>
          <div className="code-box" dir="auto">
            {trace.rewritten_query}
          </div>
        </div>
      )}

      {trace.tool_calls.length > 0 && (
        <div className="xray-section">
          <p className="xray-label">
            <Wrench size={13} /> Live PostgreSQL Tool Calls ({trace.tool_calls.length})
          </p>
          {trace.tool_calls.map((tool, idx) => (
            <div key={`${tool.tool_name}-${idx}`} style={{ marginBottom: "0.55rem" }}>
              <div className="pill-row" style={{ marginBottom: "0.3rem" }}>
                <span className={`badge ${tool.success ? "ok" : "danger"}`}>
                  <CheckCircle2 size={12} /> {formatLabel(TOOL_LABELS, tool.tool_name)}
                </span>
                <span className="muted">{tool.latency_ms.toFixed(2)} ms</span>
              </div>
              <pre className="code-box">{JSON.stringify(tool.output, null, 2)}</pre>
            </div>
          ))}
        </div>
      )}

      <div className="xray-section">
        <p className="xray-label">
          <BookOpen size={13} /> Retrieved Knowledge Base Evidence ({trace.citations.length})
        </p>
        {trace.citations.length === 0 ? (
          <p className="muted">
            No knowledge chunks passed the reranker confidence threshold—preventing hallucinated
            citations.
          </p>
        ) : (
          trace.citations.map((cite) => (
            <div
              key={cite.chunk_id}
              className="code-box"
              style={{ marginBottom: "0.5rem", fontFamily: "inherit" }}
            >
              <div className="pill-row" style={{ marginBottom: "0.35rem" }}>
                <span className="badge ok">Source: {cite.document_slug}</span>
                <span className="badge info">
                  Final Rerank: {(cite.rerank_score * 100).toFixed(0)}%
                </span>
                <span className="badge">Vector: {cite.dense_score.toFixed(2)}</span>
                <span className="badge">Arabic BM25: {cite.lexical_score.toFixed(1)}</span>
                <span className="badge">RRF: {cite.rrf_score.toFixed(4)}</span>
              </div>
              <div style={{ fontWeight: 600, fontSize: "0.82rem", marginBottom: "0.2rem" }}>
                {cite.document_title}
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
