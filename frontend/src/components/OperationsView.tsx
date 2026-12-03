/** Human Handoff Queue, FinOps Cost Tracking, and Omnichannel Traffic Dashboard. */

import { AlertTriangle, BarChart3, CheckCircle2, Radio, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiClient } from "../services/apiClient";
import type {
  AnalyticsOverviewDTO,
  ChannelInfoDTO,
  EscalationDTO,
} from "../types/api";
import {
  CHANNEL_LABELS,
  DIALECT_LABELS,
  INTENT_LABELS,
  formatLabel,
} from "../utils/displayLabels";

function DistributionBars({
  title,
  entries,
  labelMap,
}: {
  title: string;
  entries: Record<string, number>;
  labelMap: Record<string, string>;
}) {
  const items = Object.entries(entries).sort((a, b) => b[1] - a[1]);
  const maxVal = Math.max(...items.map(([, v]) => v), 1);

  return (
    <div style={{ marginBottom: "0.95rem" }}>
      <p className="xray-label">{title}</p>
      {items.length === 0 ? (
        <p className="muted">No traffic recorded yet.</p>
      ) : (
        items.map(([key, count]) => (
          <div className="bar-row" key={key}>
            <span>{formatLabel(labelMap, key)}</span>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: `${(count / maxVal) * 100}%` }} />
            </div>
            <strong style={{ textAlign: "right" }}>{count}</strong>
          </div>
        ))
      )}
    </div>
  );
}

export function OperationsView() {
  const [overview, setOverview] = useState<AnalyticsOverviewDTO | null>(null);
  const [channels, setChannels] = useState<ChannelInfoDTO[]>([]);
  const [escalations, setEscalations] = useState<EscalationDTO[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, ch, esc] = await Promise.all([
        apiClient.getAnalyticsOverview(),
        apiClient.listChannels(),
        apiClient.listEscalations(),
      ]);
      setOverview(ov);
      setChannels(ch);
      setEscalations(esc);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analytics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function handleResolve(escalationId: string) {
    try {
      await apiClient.resolveEscalation(escalationId);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resolve escalation.");
    }
  }

  return (
    <div>
      <div className="card-header">
        <div>
          <h2 className="card-title">
            <BarChart3 size={18} /> Human Handoff Queue &amp; Cost Analytics
          </h2>
          <p className="card-desc">
            Live PostgreSQL telemetry tracking AI response times, Gemini token spend, blocked
            prompt attacks, and escalated customer tickets.
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => void refresh()}>
          <RefreshCw size={14} /> {loading ? "Refreshing..." : "Refresh Live Data"}
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {overview && (
        <div className="kpi-grid">
          <div className="card">
            <span className="muted">Total Conversations</span>
            <p className="kpi-value">{overview.total_conversations}</p>
            <span className="muted">{overview.total_messages} stored turns</span>
          </div>
          <div className="card">
            <span className="muted">Average AI Response Time</span>
            <p className="kpi-value">{overview.avg_latency_ms.toFixed(0)} ms</p>
            <span className="muted">Across {overview.total_ai_traces} traced turns</span>
          </div>
          <div className="card">
            <span className="muted">Token Usage &amp; Est. Cost</span>
            <p className="kpi-value">${overview.total_cost_usd.toFixed(5)}</p>
            <span className="muted">{overview.total_tokens.toLocaleString()} total tokens</span>
          </div>
          <div className="card">
            <span className="muted">Open Human Escalations</span>
            <p className="kpi-value">{overview.open_escalations}</p>
            <span className="muted">
              Escalation rate: {(overview.escalation_rate * 100).toFixed(0)}%
            </span>
          </div>
          <div className="card">
            <span className="muted">Security Guardrail Blocks</span>
            <p className="kpi-value">{overview.guardrail_blocks}</p>
            <span className="muted">Prompt injections stopped</span>
          </div>
        </div>
      )}

      <div className="workbench-grid">
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <AlertTriangle size={17} /> Human Support Escalation Queue ({escalations.length})
              </h3>
              <p className="card-desc">
                Tickets automatically created when a customer asks for a human or asks an
                off-topic / low-confidence question.
              </p>
            </div>
          </div>
          {escalations.length === 0 ? (
            <p className="muted">
              No escalated tickets yet. Click <strong>Off-Topic Auto Escalation</strong> in Tab 1
              or type <em>&ldquo;عايز اكلم موظف&rdquo;</em> to watch tickets arrive here.
            </p>
          ) : (
            <div style={{ display: "grid", gap: "0.6rem" }}>
              {escalations.map((esc) => (
                <div
                  key={esc.id}
                  className="code-box"
                  style={{ fontFamily: "inherit", display: "grid", gap: "0.45rem" }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: "0.5rem",
                    }}
                  >
                    <span className={`badge ${esc.status === "resolved" ? "ok" : "warn"}`}>
                      {esc.status.toUpperCase()} · {esc.reason.replace(/_/g, " ")}
                    </span>
                    {esc.status !== "resolved" && (
                      <button
                        type="button"
                        className="btn"
                        style={{ padding: "0.32rem 0.7rem", fontSize: "0.78rem" }}
                        onClick={() => void handleResolve(esc.id)}
                      >
                        <CheckCircle2 size={13} /> Mark Resolved
                      </button>
                    )}
                  </div>
                  <div dir="auto" style={{ fontSize: "0.85rem" }}>
                    {esc.summary}
                  </div>
                  <div className="muted">
                    AI Confidence at Escalation: {(esc.confidence_score * 100).toFixed(0)}%
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <Radio size={17} /> Omnichannel Adapters &amp; Traffic Mix
              </h3>
              <p className="card-desc">
                All channels share one normalized webhook engine, memory layer, and AI pipeline.
              </p>
            </div>
          </div>

          <div style={{ display: "grid", gap: "0.45rem", marginBottom: "1.1rem" }}>
            {channels.map((ch) => (
              <div
                key={ch.channel}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "0.55rem 0.75rem",
                  background: "var(--bg-inset)",
                  border: "1px solid var(--border)",
                  borderRadius: "9px",
                  fontSize: "0.83rem",
                }}
              >
                <div>
                  <strong>{CHANNEL_LABELS[ch.channel] ?? ch.channel}</strong>
                  <div className="muted" style={{ fontSize: "0.74rem" }}>
                    Endpoint: <code>{ch.webhook_path}</code>
                    {ch.signature_enforced && " · Auth Verified"}
                  </div>
                  {ch.missing_config.length > 0 && (
                    <div className="muted" style={{ fontSize: "0.72rem", marginTop: "0.18rem" }}>
                      To activate live: <code>{ch.missing_config.join(", ")}</code>
                    </div>
                  )}
                </div>
                <span className={`badge ${ch.live_outbound_enabled ? "ok" : "info"}`}>
                  {ch.live_outbound_enabled ? "Live Mode" : "Safe Simulator"}
                </span>
              </div>
            ))}
          </div>

          {overview && (
            <>
              <DistributionBars
                title="Language & Dialect Mix"
                entries={overview.dialect_breakdown}
                labelMap={DIALECT_LABELS}
              />
              <DistributionBars
                title="Customer Intent Distribution"
                entries={overview.intent_breakdown}
                labelMap={INTENT_LABELS}
              />
              <DistributionBars
                title="Conversations by Channel"
                entries={overview.channel_breakdown}
                labelMap={CHANNEL_LABELS}
              />
            </>
          )}
        </section>
      </div>
    </div>
  );
}
