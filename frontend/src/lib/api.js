// API base: same origin by default (backend serves the build); VITE_API_BASE for a split deploy.
const BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// Which scenarios this browser has applied ("A,B", or "-" for the baseline). Sent with every call so a
// server with several instances (Vercel) can rebuild the same state from the data files on whichever
// instance answers. A server with one instance ignores it. Only a scenario run or a reset changes it.
const STATE_KEY = "nrw.scenarioState";
let scenarioState = localStorage.getItem(STATE_KEY) || "-";
const STATE_WRITES = /^\/api\/(scenarios\/[A-Za-z]+\/apply|admin\/reset)$/;

export async function api(path, { method = "GET", body, signal } = {}) {
  const headers = { "X-Scenario-State": scenarioState };
  if (body) headers["Content-Type"] = "application/json";
  const res = await fetch(BASE + path, {
    method,
    signal,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const state = res.headers.get("X-Scenario-State");
  if (res.ok && state && method === "POST" && STATE_WRITES.test(path)) {
    scenarioState = state;
    localStorage.setItem(STATE_KEY, state);
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* empty body */
  }
  if (!res.ok) throw new ApiError((data && data.error) || `Request failed (${res.status})`, res.status);
  return data;
}
