/** Page 3: AI Agent Configuration — system instructions, 16 tools toggle & live tool runner. */

import { Bot, Play, Save, ShieldCheck, Wrench } from "lucide-react";
import { useEffect, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { AgentConfigResponse } from "../types/clinic";

export function AIAgentPage() {
  const [data, setData] = useState<AgentConfigResponse | null>(null);
  const [agentName, setAgentName] = useState("");
  const [personality, setPersonality] = useState("");
  const [instructions, setInstructions] = useState("");
  const [context, setContext] = useState("");
  const [threshold, setThreshold] = useState(0.55);
  const [modelPref, setModelPref] = useState("gemini-3.5-flash");
  const [enabledTools, setEnabledTools] = useState<string[]>([]);
  const [testTool, setTestTool] = useState("get_services");
  const [testArgs, setTestArgs] = useState("{}");
  const [toolResult, setToolResult] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void clinicApi
      .getAgentConfig()
      .then((res) => {
        setData(res);
        setAgentName(res.ai_config.agent_name ?? "Noor AI");
        setPersonality(res.ai_config.personality ?? "");
        setInstructions(res.ai_config.system_instructions ?? "");
        setContext(res.ai_config.business_context ?? "");
        setThreshold(res.ai_config.escalation_confidence_threshold ?? 0.55);
        setModelPref(res.ai_config.llm_model_preference ?? "gemini-3.5-flash");
        setEnabledTools(res.ai_config.enabled_tools ?? res.available_tools.map((t) => t.name));
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load AI config."));
  }, []);

  function toggleTool(name: string) {
    setEnabledTools((prev) =>
      prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name]
    );
  }

  async function handleSave() {
    setError(null);
    setStatusMsg(null);
    try {
      const updated = await clinicApi.updateAgentConfig({
        agent_name: agentName,
        personality,
        system_instructions: instructions,
        business_context: context,
        escalation_confidence_threshold: threshold,
        llm_model_preference: modelPref,
        enabled_tools: enabledTools,
      });
      setData(updated);
      setStatusMsg("AI Agent configuration & 16-tool permissions saved to PostgreSQL.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save AI config.");
    }
  }

  async function handleRunTool() {
    setError(null);
    try {
      const parsed = JSON.parse(testArgs) as Record<string, unknown>;
      const result = await clinicApi.executeTool(testTool, parsed);
      setToolResult(JSON.stringify(result, null, 2));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tool test failed (check JSON syntax).");
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>AI Clinic Employee Configuration</h1>
          <p>Tune system instructions, clinical escalation rules, and all 16 callable backend tools</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => void handleSave()}>
          <Save size={15} /> Save AI Configuration
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {statusMsg && <div className="success-banner">{statusMsg}</div>}

      <div className="grid-2">
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
          <h3 className="card-title"><Bot size={16} /> Persona &amp; Clinical Safety Rules</h3>
          <div className="form-grid">
            <div className="field-group">
              <label>Agent Name</label>
              <input className="input" value={agentName} onChange={(e) => setAgentName(e.target.value)} />
            </div>
            <div className="field-group">
              <label>Preferred LLM Model</label>
              <select className="select" value={modelPref} onChange={(e) => setModelPref(e.target.value)}>
                <option value="gemini-3.5-flash">gemini-3.5-flash</option>
                <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite</option>
                <option value="mock-multilingual-v1">mock-multilingual-v1 (Offline)</option>
              </select>
            </div>
          </div>
          <div className="field-group">
            <label>Personality Tone</label>
            <input className="input" value={personality} onChange={(e) => setPersonality(e.target.value)} />
          </div>
          <div className="field-group">
            <label>Business Context</label>
            <input className="input" value={context} onChange={(e) => setContext(e.target.value)} />
          </div>
          <div className="field-group">
            <label>System Instructions (Multilingual ar-EG, MSA, EN)</label>
            <textarea
              className="textarea"
              rows={5}
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
            />
          </div>
          <div className="field-group">
            <label>
              <ShieldCheck size={14} style={{ verticalAlign: "middle" }} /> Human Escalation Confidence Threshold:{" "}
              <strong>{Math.round(threshold * 100)}%</strong>
            </label>
            <input
              type="range"
              min={0.2}
              max={0.9}
              step={0.05}
              value={threshold}
              onChange={(e) => setThreshold(Number(e.target.value))}
            />
          </div>
        </div>

        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
          <h3 className="card-title"><Wrench size={16} /> Live 16-Tool Execution Sandbox</h3>
          <p className="card-desc">Invoke any validated clinic tool directly against PostgreSQL</p>
          <div className="field-group">
            <label>Select Tool</label>
            <select className="select" value={testTool} onChange={(e) => setTestTool(e.target.value)}>
              {(data?.available_tools ?? []).map((t) => (
                <option key={t.name} value={t.name}>{t.name} ({t.category})</option>
              ))}
            </select>
          </div>
          <div className="field-group">
            <label>JSON Arguments</label>
            <textarea
              className="textarea"
              rows={3}
              value={testArgs}
              onChange={(e) => setTestArgs(e.target.value)}
            />
          </div>
          <button type="button" className="btn btn-indigo" onClick={() => void handleRunTool()}>
            <Play size={14} /> Execute Tool Live
          </button>
          {toolResult && (
            <pre
              style={{
                background: "var(--bg-inset)",
                border: "1px solid var(--border)",
                borderRadius: "10px",
                padding: "0.75rem",
                fontSize: "0.76rem",
                maxHeight: "230px",
                overflow: "auto",
                margin: 0,
              }}
            >
              {toolResult}
            </pre>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">16 Registered Functional Tools ({enabledTools.length}/16 Enabled)</h3>
            <p className="card-desc">Every tool enforces Pydantic input schemas, tenant isolation, and backend validation</p>
          </div>
        </div>
        <div className="grid-3">
          {(data?.available_tools ?? []).map((tool) => {
            const active = enabledTools.includes(tool.name);
            return (
              <div
                key={tool.name}
                style={{
                  padding: "0.78rem",
                  borderRadius: "11px",
                  border: `1px solid ${active ? "rgba(16,185,129,0.45)" : "var(--border)"}`,
                  background: active ? "rgba(16,185,129,0.06)" : "var(--bg-inset)",
                  display: "flex",
                  flexDirection: "column",
                  gap: "0.35rem",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <code style={{ fontSize: "0.8rem", color: "#6ee7b7" }}>{tool.name}</code>
                  <input type="checkbox" checked={active} onChange={() => toggleTool(tool.name)} />
                </div>
                <span className="pill slate" style={{ width: "fit-content" }}>{tool.category}</span>
                <p style={{ margin: 0, fontSize: "0.77rem", color: "var(--text-muted)" }}>{tool.description}</p>
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
}
