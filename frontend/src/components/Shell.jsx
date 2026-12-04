import { useEffect, useMemo, useRef, useState } from "react";
import {
  Briefcase, ChevronRight, CircleAlert, Clock3, FlaskConical, Languages, Loader2, RotateCcw, LayoutDashboard, ListOrdered, Map as MapIcon,
  MessagesSquare, Moon, Search, ShieldAlert, Sun, Truck, TrendingDown, TrendingUp, UserRound, WifiOff, X,
} from "lucide-react";
import { useData, go } from "../lib/store";
import { dateTime, severity } from "../lib/format";
import { scenarioMeta } from "../lib/scenarios";

const NAV = [
  { page: "command", label: "Command", icon: LayoutDashboard },
  { page: "map", label: "Live map", icon: MapIcon },
  { page: "triage", label: "Triage", icon: ListOrdered },
  { page: "cases", label: "Cases", icon: Briefcase },
  { page: "crews", label: "Crews", icon: Truck },
  { page: "voices", label: "Citizen voice", icon: MessagesSquare },
  { page: "scenarios", label: "Scenarios", icon: FlaskConical },
];

export const ROLES = {
  coordinator: "Control-room coordinator",
  crew_lead: "Crew / leak-detection lead",
  nrw_analyst: "NRW analyst",
};

export function Sidebar({ page }) {
  const { t, queue, cases } = useData();
  const openCases = cases.filter((c) => !["closed", "resolved", "false_positive"].includes(c.status)).length;
  const review = queue?.review_required_count || 0;
  return (
    <aside className="relative z-20 hidden w-[84px] shrink-0 flex-col items-center border-r border-white/[0.06] bg-ink-950/60 py-5 backdrop-blur-xl md:flex">
      <a href="#/" className="mb-7 grid h-11 w-11 place-items-center rounded-2xl bg-ink-800 shadow-[0_0_30px_-6px_rgba(34,211,238,0.6)] ring-1 ring-cyan-300/20">
        <img src="/logo.svg" alt="NRW Command" className="h-8 w-8" />
      </a>
      <nav className="flex flex-1 flex-col items-center gap-1.5">
        {NAV.map((n) => {
          const active = page === n.page || (page === "area" && n.page === "triage");
          const badge = n.page === "triage" ? review : n.page === "cases" ? openCases : 0;
          return (
            <a
              key={n.page}
              href={`#/${n.page === "command" ? "" : n.page}`}
              className={`group relative flex w-[70px] flex-col items-center gap-1 rounded-xl px-1 py-2.5 text-[0.62rem] font-semibold tracking-wide transition ${
                active ? "bg-cyan-400/10 text-cyan-200" : "text-fg-3 hover:bg-white/[0.04] hover:text-fg"
              }`}
            >
              {active && <span className="absolute -left-[7px] top-1/2 h-7 w-1 -translate-y-1/2 rounded-full bg-gradient-to-b from-cyan-300 to-violet-400" />}
              <n.icon size={19} strokeWidth={active ? 2.2 : 1.8} />
              <span className="text-center leading-tight">{t(n.label)}</span>
              {badge > 0 && (
                <span className="absolute right-2 top-1.5 grid h-4 min-w-4 place-items-center rounded-full bg-violet-500 px-1 text-[0.58rem] text-[#fff]">{badge}</span>
              )}
            </a>
          );
        })}
      </nav>
    </aside>
  );
}

export function MobileNav({ page }) {
  const { t } = useData();
  return (
    <nav className="fixed inset-x-0 bottom-0 z-30 flex justify-around border-t border-white/10 bg-ink-950/90 py-2 backdrop-blur md:hidden">
      {NAV.map((n) => (
        <a key={n.page} href={`#/${n.page === "command" ? "" : n.page}`} className={`flex flex-col items-center gap-0.5 text-[0.6rem] ${page === n.page ? "text-cyan-300" : "text-fg-3"}`}>
          <n.icon size={18} />
          {t(n.label)}
        </a>
      ))}
    </nav>
  );
}

export function Topbar({ onOperator }) {
  const { queue, t, lang, switchLang, operator, error, theme, toggleTheme } = useData();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const boxRef = useRef(null);
  const hits = useMemo(() => {
    const s = q.trim().toLowerCase();
    if (!s || !queue) return [];
    return queue.items.filter((i) => `${i.name} ${i.dma_id} ${i.zone_code}`.toLowerCase().includes(s)).slice(0, 6);
  }, [q, queue]);
  useEffect(() => {
    const k = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); boxRef.current?.focus(); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);

  return (
    <header className="sticky top-0 z-20 flex items-center gap-4 border-b border-white/[0.06] bg-ink-900/70 px-5 py-3 backdrop-blur-xl lg:px-8">
      <div className="flex min-w-0 items-center gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="text-[1.02rem] font-bold tracking-tight">NRW <span className="gradient-text">Command</span></span>
            <span className="hidden rounded-md border border-white/10 px-1.5 py-0.5 text-[0.6rem] font-semibold uppercase tracking-widest text-fg-3 sm:inline">Dhaka WASA</span>
          </div>
          <div className="bn hidden text-[0.7rem] text-fg-3 sm:block">প্রতিটি ফোঁটার হিসাব · every drop accounted for</div>
        </div>
      </div>

      <div className="relative ml-auto w-full max-w-sm">
        <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-fg-3" />
        <input
          ref={boxRef}
          value={q}
          onChange={(e) => { setQ(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => { if (e.key === "Enter" && hits[0]) { go(`/area/${hits[0].dma_id}`); setQ(""); } }}
          placeholder={`${t("Search areas")}…`}
          className="input !rounded-xl !py-2 !pl-9 !pr-14"
        />
        <kbd className="pointer-events-none absolute right-2.5 top-1/2 hidden -translate-y-1/2 rounded border border-white/10 px-1.5 text-[0.6rem] text-fg-3 sm:block">Ctrl K</kbd>
        {open && hits.length > 0 && (
          <div className="absolute inset-x-0 top-full mt-2 overflow-hidden rounded-xl border border-white/10 bg-ink-800/95 shadow-2xl backdrop-blur">
            {hits.map((h) => (
              <button key={h.dma_id} onMouseDown={() => { go(`/area/${h.dma_id}`); setQ(""); }} className="flex w-full items-center gap-3 px-3 py-2.5 text-left text-sm hover:bg-white/5">
                <span className="grid h-6 w-6 place-items-center rounded-md text-[0.7rem] font-bold text-on-accent" style={{ background: severity(h.priority).hex }}>{h.rank}</span>
                <span className="flex-1">{h.name}<span className="ml-2 text-xs text-fg-3">{h.dma_id}</span></span>
                <ChevronRight size={14} className="text-fg-3" />
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="hidden items-center gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-3 py-1.5 lg:flex" title="Time of the latest data received">
        {error ? <WifiOff size={14} className="text-rose-300" /> : (
          <span className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" /><span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-400" /></span>
        )}
        <div className="leading-tight">
          <div className="text-[0.6rem] uppercase tracking-widest text-fg-3">{error ? "Reconnecting" : t("Data as of")}</div>
          <div className="num text-xs font-semibold">{queue ? dateTime(queue.as_of) : "—"} BST</div>
        </div>
      </div>

      <button
        onClick={toggleTheme}
        className="btn btn-ghost !px-2.5 !py-2"
        title={theme === "light" ? "Switch to dark mode" : "Switch to light mode"}
        aria-label={theme === "light" ? "Switch to dark mode" : "Switch to light mode"}
      >
        {theme === "light" ? <Moon size={15} /> : <Sun size={15} />}
      </button>

      <button onClick={() => switchLang(lang === "en" ? "bn" : "en")} className="btn btn-ghost !px-2.5 !py-2" title="English / বাংলা">
        <Languages size={15} />
        <span className={lang === "bn" ? "bn" : ""}>{lang === "en" ? "বাংলা" : "EN"}</span>
      </button>

      <button onClick={onOperator} className="flex items-center gap-2.5 rounded-xl border border-white/10 bg-white/[0.03] py-1 pl-1 pr-3 hover:bg-white/[0.06]">
        <span className="grid h-8 w-8 place-items-center rounded-lg bg-gradient-to-br from-cyan-400 to-violet-500 text-sm font-bold text-on-accent">
          {operator?.name ? operator.name.trim()[0].toUpperCase() : <UserRound size={16} />}
        </span>
        <span className="hidden text-left leading-tight sm:block">
          <span className="block text-xs font-semibold">{operator?.name || "Sign in"}</span>
          <span className="block text-[0.65rem] text-fg-3">{operator ? ROLES[operator.role]?.split(" ")[0] + " on duty" : "who is on duty?"}</span>
        </span>
      </button>
    </header>
  );
}

// User-facing status: only states an operator must know about, in plain words.
export function StatusRibbon() {
  const { queue, error, scenarios, resetBaseline, toast } = useData();
  const [resetting, setResetting] = useState(false);
  if (!queue && !error) return null;
  const msgs = [];
  const active = (scenarios || []).filter((s) => s.applied);
  if (active.length) {
    const label = active.map((s) => `${s.id} · ${scenarioMeta(s.id, s.title).title}`).join("  +  ");
    msgs.push({
      tone: "cyan", icon: FlaskConical, text: `Scenario replay running: ${label}. Everything on screen shows how the system responds.`,
      action: (
        <button
          disabled={resetting}
          onClick={async () => {
            setResetting(true);
            try { await resetBaseline(); } catch (e) { toast({ kind: "error", title: "Could not reset", body: e.message }); }
            setResetting(false);
          }}
          className="btn btn-ghost ml-auto !py-1.5 !text-xs"
        >
          {resetting ? <Loader2 size={13} className="animate-spin" /> : <RotateCcw size={13} />} Back to normal
        </button>
      ),
    });
  }
  if (error) msgs.push({ tone: "rose", icon: WifiOff, text: "Connection to the control-room server lost - showing the last data received. Retrying…" });
  if (queue?.read_only) msgs.push({ tone: "rose", icon: ShieldAlert, text: "Records are temporarily read-only. You can review everything; case updates will be available again shortly." });
  if (queue?.fallback) msgs.push({ tone: "rose", icon: CircleAlert, text: "Automatic analysis is limited right now. Areas are ordered by simple rules - every item needs a manual review." });
  const missing = Object.entries(queue?.failed_roles || {}).length;
  if (missing && !queue?.fallback) msgs.push({ tone: "amber", icon: CircleAlert, text: "One information source is unavailable. The ranking uses the remaining sources and confidence is reduced." });
  const deg = queue?.degraded_dmas || [];
  if (deg.length) {
    const names = queue.items.filter((i) => deg.includes(i.dma_id)).map((i) => i.name);
    msgs.push({ tone: "violet", icon: Clock3, text: `Sensor data delayed in ${names.join(", ")}. Last known readings are used and confidence is lowered.` });
  }
  const late = (queue?.items || []).filter((i) => i.late_hours);
  if (late.length) msgs.push({ tone: "amber", icon: Clock3, text: `${late.length} area${late.length > 1 ? "s have" : " has"} no new meter reading for over a day - shown with the time of the last reading.` });
  if (!msgs.length) return null;
  const tone = { cyan: "border-cyan-400/30 bg-cyan-400/10 text-cyan-100", rose: "border-rose-400/30 bg-rose-500/10 text-rose-100", amber: "border-amber-400/30 bg-amber-400/10 text-amber-100", violet: "border-violet-400/30 bg-violet-500/10 text-violet-100" };
  return (
    <div className="space-y-2 px-5 pt-4 lg:px-8">
      {msgs.map((m, i) => (
        <div key={i} className={`flex items-center gap-3 rounded-xl border px-4 py-2.5 text-sm ${tone[m.tone]}`}>
          <m.icon size={16} className="shrink-0" /> <span>{m.text}</span>{m.action}
        </div>
      ))}
    </div>
  );
}

export function Toasts() {
  const { toasts, dismissToast } = useData();
  return (
    <div className="fixed bottom-20 right-5 z-50 flex w-[340px] flex-col gap-2 md:bottom-5">
      {toasts.map((t) => (
        <div key={t.id} className="glass animate-float-in flex gap-3 p-3.5" role="status">
          <div className={`grid h-8 w-8 shrink-0 place-items-center rounded-lg ${t.kind === "up" ? "bg-rose-500/15 text-rose-300" : t.kind === "down" ? "bg-emerald-500/15 text-emerald-300" : t.kind === "error" ? "bg-rose-500/15 text-rose-300" : "bg-cyan-400/15 text-cyan-300"}`}>
            {t.kind === "up" ? <TrendingUp size={16} /> : t.kind === "down" ? <TrendingDown size={16} /> : <CircleAlert size={16} />}
          </div>
          <a href={t.href || undefined} className="min-w-0 flex-1" onClick={() => dismissToast(t.id)}>
            <div className="text-sm font-semibold">{t.title}</div>
            {t.body && <div className="mt-0.5 line-clamp-2 text-xs text-fg-2">{t.body}</div>}
          </a>
          <button onClick={() => dismissToast(t.id)} className="text-fg-3 hover:text-fg"><X size={14} /></button>
        </div>
      ))}
    </div>
  );
}

export function OperatorModal({ onClose }) {
  const { operator, setOperator } = useData();
  const [name, setName] = useState(operator?.name || "");
  const [role, setRole] = useState(operator?.role || "coordinator");
  const valid = /^[\w .\-@ঀ-৿]{2,60}$/u.test(name.trim());
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-ink-950/70 p-4 backdrop-blur-sm" onClick={operator ? onClose : undefined}>
      <div className="glass animate-float-in w-full max-w-md p-7" onClick={(e) => e.stopPropagation()}>
        <img src="/logo.svg" alt="" className="mb-4 h-12 w-12" />
        <h2 className="text-xl font-bold">Who is on duty?</h2>
        <p className="mt-1 text-sm text-fg-2">Every decision in a case is recorded under your name. Nothing is ever dispatched automatically.</p>
        <label className="mt-5 block text-xs font-semibold uppercase tracking-wider text-fg-3">Your name</label>
        <input autoFocus className="input mt-1.5" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Rahim Uddin" onKeyDown={(e) => e.key === "Enter" && valid && (setOperator({ name: name.trim(), role }), onClose())} />
        <label className="mt-4 block text-xs font-semibold uppercase tracking-wider text-fg-3">Role</label>
        <div className="mt-1.5 grid gap-2">
          {Object.entries(ROLES).map(([k, v]) => (
            <button key={k} onClick={() => setRole(k)} className={`rounded-xl border px-3.5 py-2.5 text-left text-sm transition ${role === k ? "border-cyan-400/50 bg-cyan-400/10" : "border-white/10 hover:bg-white/[0.04]"}`}>
              <div className="font-semibold">{v}</div>
              <div className="text-xs text-fg-3">{k === "coordinator" ? "Assign crews, escalate, close cases" : k === "crew_lead" ? "Acknowledge, start and resolve field jobs" : "Review data issues, mark false alarms"}</div>
            </button>
          ))}
        </div>
        <button disabled={!valid} onClick={() => { setOperator({ name: name.trim(), role }); onClose(); }} className="btn btn-primary mt-6 w-full !py-3">Start shift</button>
      </div>
    </div>
  );
}
