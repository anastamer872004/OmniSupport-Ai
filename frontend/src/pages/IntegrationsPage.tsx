/** Page 11: Integrations — WhatsApp, Telegram, Messenger, Web Chat, Email, n8n & Gemini. */

import { Plug, Power, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { IntegrationConfigDTO } from "../types/clinic";

export function IntegrationsPage() {
  const [items, setItems] = useState<IntegrationConfigDTO[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    try {
      setItems(await clinicApi.listIntegrations());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load integrations.");
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function handleToggle(item: IntegrationConfigDTO) {
    await clinicApi.updateIntegration(item.provider, !item.is_enabled);
    await loadAll();
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Communication Channels &amp; Platform Integrations</h1>
          <p>Zero secrets exposed to browser — configure API keys securely in backend <code>.env</code></p>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="grid-3">
        {items.map((item) => (
          <div className="card" key={item.id} style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
              <div>
                <h3 className="card-title"><Plug size={15} /> {item.display_name}</h3>
                <span className="pill slate" style={{ marginTop: "0.35rem" }}>{item.category}</span>
              </div>
              <span
                className={`pill ${
                  item.status.includes("connect") || item.status === "active" || item.status === "ready"
                    ? "green"
                    : "amber"
                }`}
              >
                {item.status.replace(/_/g, " ")}
              </span>
            </div>

            <div style={{ background: "var(--bg-inset)", padding: "0.65rem 0.75rem", borderRadius: "9px", fontSize: "0.77rem", color: "var(--text-secondary)" }}>
              {Object.entries(item.config_json).map(([k, v]) => (
                <div key={k}>
                  <span style={{ color: "var(--text-muted)" }}>{k}:</span> <code>{String(v)}</code>
                </div>
              ))}
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: "auto" }}>
              <span style={{ fontSize: "0.77rem", color: "var(--text-muted)" }}>
                {item.is_enabled ? "Enabled for clinic" : "Disabled"}
              </span>
              <button
                type="button"
                className={`btn btn-sm ${item.is_enabled ? "btn-danger" : "btn-primary"}`}
                onClick={() => void handleToggle(item)}
              >
                <Power size={13} /> {item.is_enabled ? "Disable" : "Enable"}
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="card">
        <h3 className="card-title" style={{ marginBottom: "0.5rem" }}>
          <ShieldAlert size={16} /> External Credential Setup Checklist (.env)
        </h3>
        <p className="card-desc">
          To switch from safe simulated outbound delivery to live patient messaging, configure{" "}
          <code>OUTBOUND_DELIVERY_ENABLED=true</code> along with <code>EVOLUTION_API_KEY</code> (WhatsApp),{" "}
          <code>TELEGRAM_BOT_TOKEN</code> (Telegram), <code>META_ACCESS_TOKEN</code> (Messenger), and{" "}
          <code>GEMINI_API_KEY</code> (Google Gemini AI) in your local <code>.env</code> file.
        </p>
      </div>
    </>
  );
}
