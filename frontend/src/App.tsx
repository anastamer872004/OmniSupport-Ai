/** Root OmniSupport AI Admin Dashboard & Interactive AI X-Ray Console. */

import { BarChart3, Bot, Database, MessageSquare } from "lucide-react";
import { useState } from "react";
import { ChatWorkbench } from "./components/ChatWorkbench";
import { KnowledgeLab } from "./components/KnowledgeLab";
import { OperationsView } from "./components/OperationsView";
import { TraceXRayPanel } from "./components/TraceXRayPanel";
import type { AITraceDTO } from "./types/api";

type ActiveTab = "workbench" | "knowledge" | "operations";

export function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("workbench");
  const [selectedTrace, setSelectedTrace] = useState<AITraceDTO | null>(null);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-badge">
            <Bot size={19} />
          </div>
          <div>
            <h1>OmniSupport AI</h1>
            <p>Multilingual Omnichannel Support · Hybrid RAG · AI X-Ray Console</p>
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            type="button"
            className={`tab-btn ${activeTab === "workbench" ? "active" : ""}`}
            onClick={() => setActiveTab("workbench")}
          >
            <MessageSquare size={15} /> Live Simulator &amp; X-Ray
          </button>
          <button
            type="button"
            className={`tab-btn ${activeTab === "knowledge" ? "active" : ""}`}
            onClick={() => setActiveTab("knowledge")}
          >
            <Database size={15} /> Hybrid RAG Lab
          </button>
          <button
            type="button"
            className={`tab-btn ${activeTab === "operations" ? "active" : ""}`}
            onClick={() => setActiveTab("operations")}
          >
            <BarChart3 size={15} /> FinOps &amp; Escalations
          </button>
        </nav>
      </header>

      <main className="main-content">
        {activeTab === "workbench" && (
          <div className="workbench-grid">
            <ChatWorkbench onTraceSelected={setSelectedTrace} />
            <TraceXRayPanel trace={selectedTrace} />
          </div>
        )}
        {activeTab === "knowledge" && <KnowledgeLab />}
        {activeTab === "operations" && <OperationsView />}
      </main>
    </div>
  );
}
