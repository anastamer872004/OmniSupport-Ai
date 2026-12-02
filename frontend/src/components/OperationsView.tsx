/** FinOps telemetry, omnichannel health, and human escalation queue view. */

import { AlertTriangle, BarChart3, CheckCircle2, Radio, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiClient } from "../services/apiClient";
import type {
  AnalyticsOverviewDTO,
  ChannelInfoDTO,
  EscalationDTO,
} from "../types/api";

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
        <h2 className="card-title">
          <BarChart3 size={18} /> FinOps Telemetry &amp; Human Escalation Operations
        </h2>
        <button type="button" className="btn btn-secondary" onClick={() => void refresh()}>
          <RefreshCw size={14} /> {loading ? "Refreshing..." : "Refresh"}
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {overview && (
        <div className="kpi-grid">
          <div className="card">
            <span className="muted">Conversations</span>
            <p className="kpi-value">{overview.total_conversations}</p>
          </div>
          <div className="card">
            <span className="muted">Avg AI Latency</span>
            <p className="kpi-value">{overview.avg_latency_ms.toFixed(1)} ms</p>
          </div>
          <div className="card">
            <span className="muted">Total Tokens / Cost</span>
            <p className="kpi-value">
              {overview.total_tokens}{" "}
              <span className="muted">(${overview.total_cost_usd.toFixed(4)})</span>
            </p>
          </div>
          <div className="card">
            <span className="muted">Open Escalations</span>
            <p className="kpi-value">{overview.open_escalations}</p>
          </div>
          <div className="card">
            <span className="muted">Guardrail Blocks</span>
            <p className="kpi-value">{overview.guardrail_blocks}</p>
          </div>
        </div>
      )}

      <div className="workbench-grid">
        <section className="card">
          <div className="card-header">
            <h3 className="card-title">
              <AlertTriangle size={16} /> Human Escalation Queue ({escalations.length})
            </h3>
          </div>
          {escalations.length === 0 ? (
            <p className="muted">
              No escalations yet. Trigger an out-of-scope query or human handoff in the Live
              Simulator to watch tickets appear here.
            </p>
          ) : (
            <div style={{ display: "grid", gap: "0.55rem" }}>
              {escalations.map((esc) => (
                <div
                  key={esc.id}
                  className="code-box"
                  style={{ fontFamily: "inherit", display: "grid", gap: "0.4rem" }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                    }}
                  >
                    <span className={`badge ${esc.status === "resolved" ? "ok" : "warn"}`}>
                      {esc.status} · {esc.reason}
                    </span>
                    {esc.status !== "resolved" && (
                      <button
                        type="button"
                        className="btn"
                        style={{ padding: "0.3rem 0.65rem", fontSize: "0.78rem" }}
                        onClick={() => void handleResolve(esc.id)}
                      >
                        <CheckCircle2 size={13} /> Resolve
                      </button>
                    )}
                  </div>
                  <div dir="auto" style={{ fontSize: "0.84rem" }}>
                    {esc.summary}
                  </div>
                  <div className="muted">Confidence: {(esc.confidence_score * 100).toFixed(0)}%</div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card">
          <div className="card-header">
            <h3 className="card-title">
              <Radio size={16} /> Omnichannel Adapters &amp; Distribution
            </h3>
          </div>
          <div style={{ display: "grid", gap: "0.45rem", marginBottom: "1rem" }}>
            {channels.map((ch) => (
              <div
                key={ch.channel}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  padding: "0.5rem 0.7rem",
                  background: "#0d1526",
                  border: "1px solid var(--border)",
                  borderRadius: "8px",
                  fontSize: "0.84rem",
                }}
              >
                <span>
                  <strong>{ch.channel}</strong>{" "}
                  <span className="muted">{ch.webhook_path}</span>
                </span>
                <span className={`badge ${ch.live_outbound_enabled ? "ok" : "warn"}`}>
                  {ch.mode}
                </span>
              </div>
            ))}
          </div>

          {overview && (
            <>
              <p className="xray-label">Dialect Breakdown</p>
              <div className="pill-row" style={{ marginBottom: "0.8rem" }}>
                {Object.entries(overview.dialect_breakdown).map(([k, v]) => (
                  <span className="badge ok" key={k}>
                    {k}: {v}
                  </span>
                ))}
              </div>
              <p className="xray-label">Intent Breakdown</p>
              <div className="pill-row">
                {Object.entries(overview.intent_breakdown).map(([k, v]) => (
                  <span className="badge" key={k}>
                    {k}: {v}
                  </span>
                ))}
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
