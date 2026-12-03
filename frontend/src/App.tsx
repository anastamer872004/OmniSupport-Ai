/** Root OmniSupport AI Console with live infrastructure status and clear navigation. */

import { BarChart3, Bot, Database, MessageSquare } from "lucide-react";
import { useEffect, useState } from "react";
import { ChatWorkbench } from "./components/ChatWorkbench";
import { KnowledgeLab } from "./components/KnowledgeLab";
import { OperationsView } from "./components/OperationsView";
import { TraceXRayPanel } from "./components/TraceXRayPanel";
import { apiClient } from "./services/apiClient";
import type { AITraceDTO, HealthResponseDTO } from "./types/api";

type ActiveTab = "workbench" | "knowledge" | "operations";

export function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("workbench");
  const [selectedTrace, setSelectedTrace] = useState<AITraceDTO | null>(null);
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthResponseDTO | null>(null);

  useEffect(() => {
    void apiClient
      .getReadiness()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  function handleTraceSelected(trace: AITraceDTO | null, messageId?: string) {
    setSelectedTrace(trace);
    setSelectedMessageId(messageId ?? null);
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-badge">
            <Bot size={20} />
          </div>
          <div>
            <h1>OmniSupport AI</h1>
            <p>Multilingual Customer Support Platform · Egyptian Arabic, MSA &amp; English</p>
          </div>
        </div>

        <div className="status-strip" aria-label="Live backend services">
          {health ? (
            health.components.map((comp) => (
              <span className="status-pill" key={comp.name}>
                <span className={`pulse-dot ${comp.healthy ? "" : "off"}`} />
                {comp.name === "database" && "PostgreSQL pgvector"}
                {comp.name === "redis" && "Redis"}
                {comp.name === "llm_provider" &&
                  (comp.detail.includes("gemini") ? "Gemini AI Live" : "Offline Mock AI")}
              </span>
            ))
          ) : (
            <span className="status-pill">
              <span className="pulse-dot off" /> Checking backend...
            </span>
          )}
        </div>
      </header>

      <div className="nav-bar">
        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            type="button"
            className={`tab-btn ${activeTab === "workbench" ? "active" : ""}`}
            onClick={() => setActiveTab("workbench")}
          >
            <MessageSquare size={17} />
            <span>
              <span className="tab-title">Customer Chat &amp; AI Inspector</span>
              <span className="tab-subtitle">Simulate 4 channels &amp; inspect AI X-Ray</span>
            </span>
          </button>

          <button
            type="button"
            className={`tab-btn ${activeTab === "knowledge" ? "active" : ""}`}
            onClick={() => setActiveTab("knowledge")}
          >
            <Database size={17} />
            <span>
              <span className="tab-title">Knowledge Search Lab (Hybrid RAG)</span>
              <span className="tab-subtitle">Compare Vector, BM25, RRF &amp; manage policies</span>
            </span>
          </button>

          <button
            type="button"
            className={`tab-btn ${activeTab === "operations" ? "active" : ""}`}
            onClick={() => setActiveTab("operations")}
          >
            <BarChart3 size={17} />
            <span>
              <span className="tab-title">Human Handoff &amp; Cost Dashboard</span>
              <span className="tab-subtitle">Token FinOps, guardrails &amp; escalation queue</span>
            </span>
          </button>
        </nav>

        <div className="demo-hint-bar">
          <strong>NileMart Demo Data:</strong> Orders <code>NM-1001</code> (Out for Delivery),{" "}
          <code>NM-1002</code> (Eligible Return), <code>NM-1003</code> (Expired Return),{" "}
          <code>NM-1004</code> (Processing)
        </div>
      </div>

      <main className="main-content">
        {activeTab === "workbench" && (
          <div className="workbench-grid">
            <ChatWorkbench
              selectedTraceId={selectedMessageId}
              onTraceSelected={handleTraceSelected}
            />
            <TraceXRayPanel trace={selectedTrace} />
          </div>
        )}
        {activeTab === "knowledge" && <KnowledgeLab />}
        {activeTab === "operations" && <OperationsView />}
      </main>
    </div>
  );
}
