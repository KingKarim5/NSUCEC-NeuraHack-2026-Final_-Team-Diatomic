const RAW_BASE = import.meta.env.VITE_API_BASE_URL;
const API_BASE = RAW_BASE === undefined ? 'http://127.0.0.1:8000' : RAW_BASE;

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body.detail || JSON.stringify(body);
    } catch {
      // ignore json parse failure
    }
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  baseUrl: API_BASE,
  getHealth: () => request('/health'),
  getMetrics: () => request('/metrics'),
  getQueue: () => request('/api/queue'),
  getDmaDetail: (dmaId) => request(`/api/dmas/${encodeURIComponent(dmaId)}`),
  getMap: () => request('/api/map'),
  getCrews: () => request('/api/crews'),
  getCases: () => request('/api/cases'),
  createCase: (payload) =>
    request('/api/cases', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateCase: (caseId, payload) =>
    request(`/api/cases/${encodeURIComponent(caseId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  getCaseAudit: (caseId) => request(`/api/cases/${encodeURIComponent(caseId)}/audit`),
  getCaseAuditDownloadUrl: (caseId) =>
    `${API_BASE}/api/cases/${encodeURIComponent(caseId)}/audit?download=true`,
  replayScenario: (scenarioId, resetFirst = false) =>
    request(
      `/api/scenarios/${encodeURIComponent(scenarioId)}/replay${resetFirst ? '?reset_first=true' : ''}`,
      { method: 'POST' }
    ),
  getIngestErrors: (limit = 100) => request(`/api/ingest/errors?limit=${limit}`),
  toggleRole: (role, enabled) =>
    request('/api/resilience/toggle-role', {
      method: 'POST',
      body: JSON.stringify({ role, enabled }),
    }),
};
