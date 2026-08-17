const BASE_URL = "http://localhost:8000";

async function json(res) {
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

export const api = {
  listRuns: () => fetch(`${BASE_URL}/runs`).then(json),
  getRun: (id) => fetch(`${BASE_URL}/runs/${id}`).then(json),
  getAudit: (id) => fetch(`${BASE_URL}/runs/${id}/audit`).then(json),
  getMetrics: (id) => fetch(`${BASE_URL}/runs/${id}/metrics`).then(json),
  pendingApprovals: () => fetch(`${BASE_URL}/pending-approvals`).then(json),
  startRun: (body) =>
    fetch(`${BASE_URL}/runs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(json),
  decideApproval: (stageExecutionId, decision, decidedBy, comment) =>
    fetch(`${BASE_URL}/approvals/${stageExecutionId}/decide`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, decided_by: decidedBy, comment }),
    }).then(json),
};
