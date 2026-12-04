import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { makeT } from "./i18n";
import { applyPalette } from "./format";

const Ctx = createContext(null);
const POLL_MS = 5000;

function loadOperator() {
  try {
    return JSON.parse(localStorage.getItem("nrw.operator")) || null;
  } catch {
    return null;
  }
}

// One live store: the queue is polled (cheap - the server caches it per snapshot); when the snapshot
// changes the overview, map and cases are refreshed and rank changes become notifications.
export function DataProvider({ children }) {
  const [queue, setQueue] = useState(null);
  const [overview, setOverview] = useState(null);
  const [mapData, setMapData] = useState(null);
  const [cases, setCases] = useState([]);
  const [scenarios, setScenarios] = useState([]);
  const [lastScenario, setLastScenario] = useState(null);
  const [uiConfig, setUiConfig] = useState(null);
  const [error, setError] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [operator, setOperatorState] = useState(loadOperator);
  const [lang, setLang] = useState(() => localStorage.getItem("nrw.lang") || "en");
  const [theme, setTheme] = useState(() => (localStorage.getItem("nrw.theme") === "light" ? "light" : "dark"));
  applyPalette(theme); // chart/series colours must match the theme before children render
  const lastGen = useRef(null);
  const lastRanks = useRef(null);

  const toast = useCallback((t) => {
    const id = Math.random().toString(36).slice(2);
    setToasts((x) => [...x.slice(-3), { id, ...t }]);
    setTimeout(() => setToasts((x) => x.filter((y) => y.id !== id)), t.ttl || 6000);
  }, []);

  const refreshSide = useCallback(async () => {
    const [o, m, c, s] = await Promise.allSettled([
      api("/api/overview"), api("/api/map"), api("/api/cases"), api("/api/scenarios"),
    ]);
    if (o.status === "fulfilled") setOverview(o.value);
    if (m.status === "fulfilled") setMapData(m.value);
    if (c.status === "fulfilled") setCases(Array.isArray(c.value) ? c.value : []);
    if (s.status === "fulfilled") setScenarios(Array.isArray(s.value) ? s.value : []);
  }, []);

  const poll = useCallback(async () => {
    try {
      const q = await api("/api/queue");
      setError(null);
      const gen = `${q.generated_at}|${q.as_of}`;
      if (gen !== lastGen.current) {
        const prev = lastRanks.current;
        const ranks = Object.fromEntries(q.items.map((i) => [i.dma_id, i.rank]));
        if (prev) {
          const moved = q.items.filter((i) => prev[i.dma_id] && prev[i.dma_id] !== i.rank && i.rank <= 5);
          moved.slice(0, 3).forEach((i) =>
            toast({
              kind: prev[i.dma_id] > i.rank ? "up" : "down",
              title: `${i.name} ${prev[i.dma_id] > i.rank ? "moved up" : "moved down"} to #${i.rank}`,
              body: i.headline,
              href: `#/area/${i.dma_id}`,
            }));
        }
        lastRanks.current = ranks;
        lastGen.current = gen;
        setQueue(q);
        refreshSide();
      } else {
        setQueue((old) => (old && old.read_only === q.read_only && old.fallback === q.fallback ? old : q));
      }
    } catch (e) {
      setError(e.message || "Connection lost");
    }
  }, [refreshSide, toast]);

  useEffect(() => {
    api("/api/config").then(setUiConfig).catch(() => setUiConfig({ map: { style_url: null } }));
    poll();
    const t = setInterval(poll, POLL_MS);
    return () => clearInterval(t);
  }, [poll]);

  // Scenario replay: by default every run starts from the normal baseline, so the effect of one
  // scenario is visible on its own. "BC" replays two scenarios together on the same baseline.
  const runScenario = useCallback(async (sid, { fresh = true } = {}) => {
    const before = queue;
    if (fresh) await api("/api/admin/reset", { method: "POST", body: {} });
    const res = await api(`/api/scenarios/${sid}/apply`, { method: "POST", body: {} });
    const runs = Array.isArray(res) ? res : [res];
    lastGen.current = null;
    lastRanks.current = null; // the scenario result panel lists rank changes; no toast burst
    await poll();
    const result = { sid, at: Date.now(), runs, before: before?.items || [] };
    setLastScenario(result);
    return result;
  }, [poll, queue]);
  const resetBaseline = useCallback(async () => {
    await api("/api/admin/reset", { method: "POST", body: {} });
    lastGen.current = null;
    setLastScenario(null);
    await poll();
  }, [poll]);

  const setOperator = useCallback((op) => {
    localStorage.setItem("nrw.operator", JSON.stringify(op));
    setOperatorState(op);
  }, []);
  const switchLang = useCallback((l) => {
    localStorage.setItem("nrw.lang", l);
    setLang(l);
  }, []);
  useEffect(() => { document.documentElement.lang = lang === "bn" ? "bn" : "en"; }, [lang]);
  const toggleTheme = useCallback(() => {
    setTheme((t) => {
      const next = t === "light" ? "dark" : "light";
      localStorage.setItem("nrw.theme", next);
      return next;
    });
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "light" ? "#f3f6fb" : "#050a17");
  }, [theme]);

  const value = useMemo(() => {
    const areas = Object.fromEntries((overview?.areas || []).map((a) => [a.dma_id, a]));
    return {
      queue, overview, areas, mapData, cases, scenarios, lastScenario, runScenario, resetBaseline,
      uiConfig, error, toasts, operator, lang, theme,
      t: makeT(lang), setOperator, switchLang, toggleTheme, toast, refresh: () => { lastGen.current = null; return poll(); },
      dismissToast: (id) => setToasts((x) => x.filter((y) => y.id !== id)),
    };
  }, [queue, overview, mapData, cases, scenarios, lastScenario, runScenario, resetBaseline, uiConfig, error, toasts, operator, lang, theme, setOperator, switchLang, toggleTheme, toast, poll]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useData = () => useContext(Ctx);

// minimal hash router: #/  #/map  #/triage  #/area/DMA-X  #/cases  #/crews  #/voices
export function useRoute() {
  const parse = () => {
    const h = window.location.hash.replace(/^#\/?/, "");
    const [page, ...rest] = h.split("/");
    return { page: page || "command", param: rest.join("/") || null };
  };
  const [route, setRoute] = useState(parse);
  useEffect(() => {
    const on = () => {
      setRoute(parse());
      document.getElementById("main-scroll")?.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

export const go = (path) => {
  window.location.hash = path;
};
