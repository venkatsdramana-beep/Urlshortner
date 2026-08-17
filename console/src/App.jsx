import { useEffect, useState, useCallback } from "react";
import { api } from "./api";
import "./App.css";

const STAGE_ORDER = ["requirements", "design", "implementation", "testing", "documentation", "release_readiness"];

const STATUS_COLORS = {
  PENDING: "#bbb",
  RUNNING: "#2f6fed",
  RETRYING: "#e08a00",
  PASSED_GATE: "#1f8b4c",
  AWAITING_APPROVAL: "#a259d9",
  FAILED: "#d64545",
  ROLLED_BACK: "#d64545",
  SAFE_STOPPED: "#8b1e1e",
};

function StatusPill({ status }) {
  return (
    <span className="pill" style={{ backgroundColor: STATUS_COLORS[status] || "#999" }}>
      {status}
    </span>
  );
}

function StageTimeline({ stages }) {
  const byName = Object.fromEntries(stages.map((s) => [s.stage_name, s]));
  return (
    <div className="timeline">
      {STAGE_ORDER.map((name, idx) => {
        const stage = byName[name];
        return (
          <div key={name} className="timeline-node">
            <div className="timeline-box">
              <div className="timeline-title">{name.replace("_", " ")}</div>
              {stage ? <StatusPill status={stage.status} /> : <span className="pill">—</span>}
              {stage?.retry_count > 0 && <div className="retry-note">retries: {stage.retry_count}</div>}
            </div>
            {idx < STAGE_ORDER.length - 1 && <div className="timeline-arrow">→</div>}
          </div>
        );
      })}
    </div>
  );
}

function NewRunForm({ onStarted }) {
  const [requirementText, setRequirementText] = useState(
    "Add input validation to the URL shortener so blank or malformed URLs are rejected."
  );
  const [scenarioType, setScenarioType] = useState("greenfield");
  const [injectFailure, setInjectFailure] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const body = { requirement_text: requirementText, scenario_type: scenarioType };
      if (injectFailure) body.inject_failure_stage = injectFailure;
      const result = await api.startRun(body);
      onError(null);
      onStarted(result.run.id);
    } catch (e) {
      onError(`Failed to start run: ${e.message || e}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="new-run-form" onSubmit={submit}>
      <h3>Start a new run</h3>
      <textarea
        value={requirementText}
        onChange={(e) => setRequirementText(e.target.value)}
        rows={3}
      />
      <div className="form-row">
        <label>
          Scenario
          <select value={scenarioType} onChange={(e) => setScenarioType(e.target.value)}>
            <option value="greenfield">greenfield</option>
            <option value="brownfield">brownfield</option>
            <option value="ambiguous">ambiguous</option>
          </select>
        </label>
        <label>
          Inject failure at (demo)
          <select value={injectFailure} onChange={(e) => setInjectFailure(e.target.value)}>
            <option value="">— none —</option>
            {STAGE_ORDER.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={busy}>{busy ? "Starting…" : "Start run"}</button>
      </div>
    </form>
  );
}

function ApprovalCard({ stage, onDecide }) {
  const [comment, setComment] = useState("");
  return (
    <div className="approval-card">
      <div className="approval-header">Approval needed — {stage.stage_name}</div>
      <pre className="approval-summary">
        {JSON.stringify(stage.output_artifact, null, 2)}
      </pre>
      <input
        placeholder="optional comment"
        value={comment}
        onChange={(e) => setComment(e.target.value)}
      />
      <div className="approval-buttons">
        <button className="approve" onClick={() => onDecide(stage.id, "approved", comment)}>
          Approve
        </button>
        <button className="reject" onClick={() => onDecide(stage.id, "rejected", comment)}>
          Reject
        </button>
      </div>
    </div>
  );
}

function MetricsPanel({ metrics }) {
  if (!metrics) return null;
  return (
    <div className="metrics-panel">
      <h3>Metrics</h3>
      <div className="metrics-grid">
        <div><span className="metric-value">{(metrics.success_rate * 100).toFixed(0)}%</span><span className="metric-label">success rate</span></div>
        <div><span className="metric-value">{metrics.retry_count}</span><span className="metric-label">retries</span></div>
        <div><span className="metric-value">{metrics.rollback_count}</span><span className="metric-label">rollbacks</span></div>
        <div><span className="metric-value">{metrics.total_latency_ms ?? "—"}</span><span className="metric-label">latency (ms)</span></div>
      </div>
    </div>
  );
}

function AuditLog({ events }) {
  return (
    <div className="audit-log">
      <h3>Audit log</h3>
      <table>
        <thead>
          <tr><th>Time</th><th>Event</th><th>Detail</th></tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.id}>
              <td>{new Date(e.created_at).toLocaleTimeString()}</td>
              <td>{e.event_type}</td>
              <td className="audit-payload">{JSON.stringify(e.payload)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function App() {
  const [runs, setRuns] = useState([]);
  const [selectedRunId, setSelectedRunId] = useState(null);
  const [runDetail, setRunDetail] = useState(null);
  const [audit, setAudit] = useState([]);
  const [metrics, setMetrics] = useState(null);
  const [error, setError] = useState(null);

  const refreshRuns = useCallback(async () => {
    try {
      const list = await api.listRuns();
      setRuns(list);
      if (!selectedRunId && list.length > 0) setSelectedRunId(list[0].id);
    } catch (e) {
      setError(String(e));
    }
  }, [selectedRunId]);

  const refreshSelected = useCallback(async () => {
    if (!selectedRunId) return;
    try {
      const [detail, auditEvents] = await Promise.all([
        api.getRun(selectedRunId),
        api.getAudit(selectedRunId),
      ]);
      setRunDetail(detail);
      setAudit(auditEvents);
      if (detail.run.status === "COMPLETED" || detail.run.status === "ROLLED_BACK" || detail.run.status === "SAFE_STOPPED") {
        setMetrics(await api.getMetrics(selectedRunId));
      }
    } catch (e) {
      setError(String(e));
    }
  }, [selectedRunId]);

  useEffect(() => {
    refreshRuns();
    const t = setInterval(refreshRuns, 3000);
    return () => clearInterval(t);
  }, [refreshRuns]);

  useEffect(() => {
    refreshSelected();
    const t = setInterval(refreshSelected, 2000);
    return () => clearInterval(t);
  }, [refreshSelected]);

  async function handleDecide(stageExecutionId, decision, comment) {
    await api.decideApproval(stageExecutionId, decision, "console-user", comment);
    await refreshSelected();
    await refreshRuns();
  }

  const pendingStage = runDetail?.stages.find((s) => s.status === "AWAITING_APPROVAL");

  return (
    <div className="app">
      <header>
        <h1>Agentic SDLC Orchestrator — Console</h1>
        {error && <div className="error-banner">{error}</div>}
      </header>

      <div className="layout">
        <aside className="sidebar">
          <NewRunForm
            onStarted={(id) => { setSelectedRunId(id); refreshRuns(); }}
            onError={(msg) => setError(msg)}
          />
          <h3>Runs</h3>
          <ul className="run-list">
            {runs.map((r) => (
              <li
                key={r.id}
                className={r.id === selectedRunId ? "selected" : ""}
                onClick={() => setSelectedRunId(r.id)}
              >
                <div className="run-req">{r.requirement_text.slice(0, 46)}…</div>
                <div className="run-meta">
                  <span className="scenario-tag">{r.scenario_type}</span>
                  <StatusPill status={r.status} />
                </div>
              </li>
            ))}
          </ul>
        </aside>

        <main>
          {runDetail ? (
            <>
              <h2>{runDetail.run.requirement_text}</h2>
              <StageTimeline stages={runDetail.stages} />

              {pendingStage && <ApprovalCard stage={pendingStage} onDecide={handleDecide} />}

              <MetricsPanel metrics={metrics} />
              <AuditLog events={audit} />
            </>
          ) : (
            <p>Select or start a run.</p>
          )}
        </main>
      </div>
    </div>
  );
}
