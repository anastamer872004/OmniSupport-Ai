/** Page 7: n8n Workflows — all 16 modular workflows, execution history & error inspection. */

import { ExternalLink, Play, RefreshCw, Workflow } from "lucide-react";
import { useEffect, useState } from "react";
import { clinicApi } from "../services/clinicApi";
import type { WorkflowExecutionDTO, WorkflowRegistryDTO } from "../types/clinic";

export function WorkflowsPage() {
  const [workflows, setWorkflows] = useState<WorkflowRegistryDTO[]>([]);
  const [executions, setExecutions] = useState<WorkflowExecutionDTO[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    try {
      const [wfs, execs] = await Promise.all([
        clinicApi.listWorkflows(),
        clinicApi.listWorkflowExecutions(),
      ]);
      setWorkflows(wfs);
      setExecutions(execs);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workflows.");
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function handleToggle(wf: WorkflowRegistryDTO) {
    await clinicApi.toggleWorkflow(wf.id, !wf.is_active);
    await loadAll();
  }

  async function handleTestRun(wf: WorkflowRegistryDTO) {
    await clinicApi.triggerWorkflowRun(wf.id, "success");
    await loadAll();
  }

  const activeCount = workflows.filter((w) => w.is_active).length;
  const failedRuns = executions.filter((e) => e.status === "failed").length;

  return (
    <>
      <div className="page-header">
        <div>
          <h1>n8n Automation Workflows (16 Modular Flows)</h1>
          <p>Monitor status, execution telemetry, error logs, and open workflows directly in n8n</p>
        </div>
        <div className="toolbar-row">
          <a href="http://localhost" target="_blank" rel="noreferrer" className="btn btn-indigo">
            <ExternalLink size={14} /> Open Local n8n (:80)
          </a>
          <button type="button" className="btn" onClick={() => void loadAll()}>
            <RefreshCw size={14} /> Refresh
          </button>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="kpi-grid-4">
        <div className="kpi-card">
          <div className="kpi-top"><span>Modular Workflows</span><Workflow size={15} /></div>
          <div className="kpi-value">{workflows.length}</div>
          <div className="kpi-sub">{activeCount} active · importable from n8n/workflows/</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top"><span>Recorded Executions</span></div>
          <div className="kpi-value">{executions.length}</div>
          <div className="kpi-sub">Tracked via FastAPI backend telemetry</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-top"><span>Failed Runs</span></div>
          <div className="kpi-value" style={{ color: failedRuns > 0 ? "#fca5a5" : "#6ee7b7" }}>{failedRuns}</div>
          <div className="kpi-sub">Inspect stack/error messages below</div>
        </div>
      </div>

      <div className="card">
        <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>Workflow Registry</h3>
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Workflow</th><th>Category</th><th>Webhook / JSON</th><th>Status</th><th>Last Run</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {workflows.map((wf) => (
                <tr key={wf.id}>
                  <td>
                    <strong>{wf.name}</strong>
                    <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>{wf.description}</div>
                  </td>
                  <td><span className="pill blue">{wf.category}</span></td>
                  <td>
                    <code style={{ fontSize: "0.74rem" }}>{wf.json_filename}</code>
                  </td>
                  <td>
                    <button
                      type="button"
                      className={`pill ${wf.is_active ? "green" : "slate"}`}
                      style={{ cursor: "pointer" }}
                      onClick={() => void handleToggle(wf)}
                    >
                      {wf.is_active ? "Active" : "Inactive"}
                    </button>
                  </td>
                  <td>
                    {wf.last_execution ? (
                      <span className={`pill ${wf.last_execution.status === "failed" ? "red" : "green"}`}>
                        {wf.last_execution.status} ({wf.last_execution.duration_ms}ms)
                      </span>
                    ) : "—"}
                  </td>
                  <td>
                    <div className="toolbar-row">
                      <button type="button" className="btn btn-sm" onClick={() => void handleTestRun(wf)}>
                        <Play size={12} /> Test
                      </button>
                      <a href={wf.n8n_editor_url} target="_blank" rel="noreferrer" className="btn btn-sm">
                        <ExternalLink size={12} /> n8n
                      </a>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h3 className="card-title" style={{ marginBottom: "0.75rem" }}>Execution History &amp; Error Inspector</h3>
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Workflow</th><th>Trigger</th><th>Status</th><th>Duration</th><th>Error Details</th><th>Time</th></tr>
            </thead>
            <tbody>
              {executions.slice(0, 20).map((ex) => (
                <tr key={ex.id}>
                  <td>{ex.workflow_name}</td>
                  <td><span className="pill slate">{ex.trigger_source}</span></td>
                  <td><span className={`pill ${ex.status === "failed" ? "red" : "green"}`}>{ex.status}</span></td>
                  <td>{ex.duration_ms.toFixed(1)} ms</td>
                  <td style={{ color: ex.error_message ? "#fca5a5" : "var(--text-muted)", fontSize: "0.79rem" }}>
                    {ex.error_message ?? "No errors"}
                  </td>
                  <td style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>{new Date(ex.started_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
