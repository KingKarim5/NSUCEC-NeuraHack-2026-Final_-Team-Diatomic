import { useMemo, useState } from "react";
import { Briefcase, Flag, MessageSquare, MessagesSquare, Search, Truck, Users } from "lucide-react";
import { useData, go } from "../lib/store";
import {
  ACTIONS, CASE_STATUS, CHANNEL, CREW_TYPE, INTENT, LANG, ROLE_COLOR, ROLE_LABEL, ago, dateTime, humanize, severity, signedPct, time,
} from "../lib/format";
import MapView from "../components/MapView";
import { AreaPeek, CauseLine, TriageCard } from "../components/AreaBits";
import { BarList, Sparkline } from "../components/charts";
import { Card, CaseBadge, Chip, Empty, ModeBadge, SectionHeading, SeverityBadge, Skeleton } from "../components/ui";

// ------------------------------------------------------------------ live map
export function MapPage() {
  const { queue } = useData();
  const [sel, setSel] = useState(null);
  return (
    <div className="relative -mx-5 -mt-6 h-[calc(100vh-64px)] lg:-mx-8">
      <MapView className="!rounded-none !border-0 h-full" selected={sel} onSelect={setSel} />
      <div className="glass absolute bottom-4 left-4 top-16 hidden w-[320px] flex-col p-3 lg:flex">
        <div className="card-title px-2 pb-2">Areas by priority</div>
        <div className="flex-1 space-y-2 overflow-y-auto pr-1">
          {!queue && <Skeleton className="h-full" />}
          {queue?.items.map((it) => <TriageCard key={it.dma_id} it={it} active={sel === it.dma_id} onClick={() => setSel(it.dma_id)} />)}
        </div>
      </div>
      {sel && <div className="absolute right-0 top-14"><AreaPeek dma={sel} onClose={() => setSel(null)} /></div>}
    </div>
  );
}

// ------------------------------------------------------------------ triage
const FILTERS = [
  ["all", "All areas"], ["review", "Needs human check"], ["verification_first", "Verify first"], ["degraded", "Sensor delayed"], ["crew", "Needs a crew"],
];
export function Triage() {
  const { queue, areas, t } = useData();
  const [f, setF] = useState("all");
  const [q, setQ] = useState("");
  const rows = useMemo(() => (queue?.items || []).filter((i) =>
    (f === "all" || (f === "review" && i.review_required) || (f === "crew" && i.next_step.crew_type) || i.mode === f)
    && `${i.name} ${i.dma_id}`.toLowerCase().includes(q.toLowerCase())), [queue, f, q]);
  return (
    <div>
      <SectionHeading eyebrow="Ranked by priority" title={t("Triage")}>
        <div className="relative w-64">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-3" />
          <input className="input !pl-8" placeholder="Filter areas" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      </SectionHeading>
      <div className="mb-5 flex flex-wrap gap-2">
        {FILTERS.map(([k, l]) => (
          <button key={k} onClick={() => setF(k)} className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${f === k ? "border-cyan-400/50 bg-cyan-400/15 text-cyan-100" : "border-white/10 text-fg-2 hover:bg-white/5"}`}>
            {l} {k !== "all" && <span className="ml-1 text-fg-3">{(queue?.items || []).filter((i) => (k === "review" ? i.review_required : k === "crew" ? i.next_step.crew_type : i.mode === k)).length}</span>}
          </button>
        ))}
      </div>
      <div className="space-y-3">
        {!queue && [0, 1, 2].map((i) => <Skeleton key={i} className="h-32" />)}
        {queue && !rows.length && <Empty title="No areas match this filter" />}
        {rows.map((it) => {
          const a = areas[it.dma_id];
          const s = severity(it.priority);
          const maxC = Math.max(...Object.values(it.factors).map((x) => x.contribution || 0), 1);
          return (
            <button key={it.dma_id} onClick={() => go(`/area/${it.dma_id}`)} className="glass glass-hover grid w-full gap-4 p-4 text-left animate-float-in md:grid-cols-12 md:items-center">
              <div className="flex items-center gap-4 md:col-span-4">
                <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl text-lg font-bold text-ink-950" style={{ background: s.hex, boxShadow: `0 0 24px -6px ${s.hex}` }}>{it.rank}</div>
                <div className="min-w-0">
                  <div className="flex items-center gap-2"><span className="truncate text-[1.02rem] font-semibold">{it.name}</span>{it.review_required && <Flag size={13} className="text-violet-300" />}</div>
                  <div className="mt-1 flex flex-wrap gap-1.5"><SeverityBadge priority={it.priority} /><ModeBadge mode={it.mode} /></div>
                </div>
              </div>
              <div className="space-y-1.5 md:col-span-3">
                <CauseLine d={it.diagnosis} />
                <div className="text-xs text-fg-3">{ACTIONS[it.next_step.key] || it.next_step.action}</div>
                {it.case && <div className="flex items-center gap-1.5 text-xs text-fg-3"><Briefcase size={11} />{it.case.case_id} <CaseBadge status={it.case.status} /></div>}
              </div>
              <div className="space-y-1.5 md:col-span-3" title="What drives the rank">
                {Object.entries(it.factors).map(([k, x]) => (
                  <div key={k} className="flex items-center gap-2 text-[0.68rem] text-fg-3">
                    <span className="w-24 truncate">{ROLE_LABEL[k]}</span>
                    <div className="h-1.5 flex-1 rounded-r-[3px] bg-white/[0.05]"><div className="h-1.5 rounded-r-[3px]" style={{ width: `${((x.contribution || 0) / maxC) * 100}%`, background: ROLE_COLOR[k], opacity: x.available === false ? 0.3 : 1 }} /></div>
                  </div>
                ))}
              </div>
              <div className="flex items-center justify-between gap-3 md:col-span-2 md:flex-col md:items-end">
                <div className="text-right"><div className="num text-2xl font-bold leading-none">{Math.round(it.priority)}</div><div className="text-[0.6rem] uppercase tracking-wider text-fg-3">confidence {Math.round(it.confidence * 100)}%</div></div>
                {a?.spark?.length > 1 && <div className="flex items-center gap-2 text-[0.68rem] text-fg-3"><Sparkline values={a.spark} width={84} height={26} /><span className="num">{signedPct(a.night_flow_pct)}</span></div>}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ cases board
const COLS = [
  { key: "new", label: "New", st: ["new"] },
  { key: "assigned", label: "Assigned", st: ["assigned", "acknowledged"] },
  { key: "in_progress", label: "In progress", st: ["in_progress"] },
  { key: "escalated", label: "Escalated", st: ["escalated"] },
  { key: "done", label: "Done", st: ["resolved", "closed", "false_positive"] },
];
export function Cases() {
  const { cases, queue, t } = useData();
  const names = Object.fromEntries((queue?.items || []).map((i) => [i.dma_id, i]));
  const crews = Object.fromEntries((queue?.crews || []).map((c) => [c.crew_id, c.crew_name]));
  return (
    <div>
      <SectionHeading eyebrow="Every decision has an owner" title={t("Cases")} />
      <div className="grid gap-4 lg:grid-cols-5">
        {COLS.map((col) => {
          const list = cases.filter((c) => col.st.includes(c.status));
          return (
            <div key={col.key} className="rounded-2xl border border-white/[0.06] bg-white/[0.015] p-3">
              <div className="mb-3 flex items-center justify-between px-1">
                <span className="text-xs font-semibold uppercase tracking-wider text-fg-2">{col.label}</span>
                <span className="grid h-5 min-w-5 place-items-center rounded-full bg-white/[0.07] px-1.5 text-[0.65rem]">{list.length}</span>
              </div>
              <div className="space-y-2.5">
                {list.map((c) => {
                  const it = names[c.dma_id];
                  return (
                    <a key={c.case_id} href={`#/area/${c.dma_id}`} className="glass glass-hover block p-3 animate-float-in">
                      <div className="flex items-center justify-between"><span className="font-mono text-[0.68rem] text-fg-3">{c.case_id}</span>{c.review_required ? <Flag size={12} className="text-violet-300" /> : null}</div>
                      <div className="mt-1 font-semibold leading-tight">{it?.name || c.dma_id}</div>
                      <div className="mt-1.5 flex flex-wrap gap-1"><CaseBadge status={c.status} />{it && <SeverityBadge priority={it.priority} />}</div>
                      <div className="mt-2 line-clamp-2 text-[0.75rem] text-fg-3">{c.next_step}</div>
                      <div className="mt-2 flex items-center gap-1.5 border-t border-white/[0.06] pt-2 text-[0.72rem] text-fg-2">
                        <Users size={11} />{c.owner || "No owner yet"}{c.assigned_to ? ` → ${crews[c.assigned_to] || c.assigned_to}` : ""}
                      </div>
                    </a>
                  );
                })}
                {!list.length && <div className="py-6 text-center text-xs text-fg-3">Nothing here</div>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ crews
export function Crews() {
  const { queue, t } = useData();
  if (!queue) return <Skeleton className="h-96" />;
  const now = new Date(queue.as_of);
  const waiting = queue.dispatch_plan.filter((d) => d.status?.startsWith("waiting"));
  return (
    <div>
      <SectionHeading eyebrow="Suggestions only - a coordinator approves every assignment" title={t("Crews")}>
        <div className="glass px-4 py-2.5 text-sm">
          <span className="text-fg-3">This shift's plan: </span>
          <b>{queue.dispatch_meta?.assigned ?? 0}</b><span className="text-fg-3"> of </span><b>{queue.dispatch_meta?.jobs ?? 0}</b><span className="text-fg-3"> jobs matched to a free crew</span>
        </div>
      </SectionHeading>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {queue.crews.map((c) => {
          const [a, b] = c.shift.split(" -> ").map((x) => new Date(x));
          const prog = Math.max(0, Math.min(1, (now - a) / (b - a)));
          const jobs = queue.dispatch_plan.filter((d) => d.suggested_crew?.crew_id === c.crew_id);
          const free = c.on_shift && c.status === "available";
          return (
            <div key={c.crew_id} className="glass p-5 animate-float-in">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className={`grid h-11 w-11 place-items-center rounded-xl ${free ? "bg-emerald-400/15 text-emerald-300" : "bg-white/[0.05] text-fg-3"}`}><Truck size={20} /></div>
                  <div><div className="font-semibold">{c.crew_name}</div><div className="text-xs text-fg-3">{CREW_TYPE[c.crew_type] || humanize(c.crew_type)}</div></div>
                </div>
                <Chip tone={free ? "green" : c.on_shift ? "amber" : "slate"}>{c.on_shift ? (c.status === "available" ? "On shift" : humanize(c.status)) : "Off shift"}</Chip>
              </div>
              <div className="mt-4">
                <div className="mb-1 flex justify-between text-[0.7rem] text-fg-3"><span>{time(a)}</span><span>shift</span><span>{time(b)}</span></div>
                <div className="relative h-2 rounded-full bg-white/[0.06]">
                  <div className={`absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-cyan-400/60 to-violet-400/60 ${c.on_shift ? "" : "opacity-25"}`} style={{ width: `${prog * 100}%` }} />
                  {c.on_shift && <div className="absolute -top-1 h-4 w-1 rounded-full bg-white shadow-[0_0_8px_white]" style={{ left: `calc(${prog * 100}% - 2px)` }} title="now" />}
                </div>
              </div>
              <div className="mt-4 text-[0.68rem] font-semibold uppercase tracking-wider text-fg-3">Suggested jobs · {c.capacity_left} slot{c.capacity_left === 1 ? "" : "s"} left</div>
              <div className="mt-2 space-y-2">
                {jobs.map((j) => {
                  const it = queue.items.find((i) => i.dma_id === j.dma_id);
                  return (
                    <a key={j.dma_id} href={`#/area/${j.dma_id}`} className="flex items-center gap-2.5 rounded-xl border border-white/[0.07] bg-white/[0.02] p-2.5 text-sm hover:bg-white/[0.05]">
                      <span className="grid h-6 w-6 place-items-center rounded-md text-[0.7rem] font-bold text-ink-950" style={{ background: severity(it?.priority).hex }}>{j.rank}</span>
                      <span className="flex-1 truncate">{it?.name}</span>
                      <span className="text-[0.68rem] text-fg-3">{j.status.includes("review") ? "needs review" : "awaiting approval"}</span>
                    </a>
                  );
                })}
                {!jobs.length && <div className="text-sm text-fg-3">{free ? "Free - no job suggested." : "Not available this shift."}</div>}
              </div>
            </div>
          );
        })}
      </div>
      {waiting.length > 0 && (
        <Card className="mt-6" title="Waiting for a crew" icon={Truck}>
          <div className="space-y-2">
            {waiting.map((w) => {
              const it = queue.items.find((i) => i.dma_id === w.dma_id);
              return (
                <a key={w.dma_id} href={`#/area/${w.dma_id}`} className="flex items-center gap-3 rounded-xl border border-white/[0.06] p-3 text-sm hover:bg-white/[0.03]">
                  <SeverityBadge priority={it?.priority} /><span className="flex-1 font-medium">{it?.name}</span>
                  <span className="text-xs text-fg-3">needs {CREW_TYPE[w.needs] || w.needs} · none free this shift</span>
                </a>
              );
            })}
          </div>
        </Card>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ citizen voice
export function Voices() {
  const { overview, queue, t } = useData();
  const v = overview?.voices || [];
  const counts = (key, labels) => {
    const m = {};
    v.forEach((x) => (Array.isArray(x[key]) ? x[key] : [x[key]]).forEach((k) => { if (k) m[k] = (m[k] || 0) + x.size; }));
    return Object.entries(m).sort((a, b) => b[1] - a[1]).map(([k, n], i) => ({ key: k, label: labels[k] || k, value: n, color: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef"][i % 7] }));
  };
  const raw = v.reduce((s, x) => s + x.size, 0);
  const intents = counts("intent", INTENT);
  const channels = counts("channels", CHANNEL);
  const langs = counts("language", LANG);
  const maxOf = (r) => Math.max(...r.map((x) => x.value), 1);
  return (
    <div>
      <SectionHeading eyebrow="Bangla · English · Banglish - reposts merged" title={t("Citizen voice")}>
        <div className="glass px-4 py-2.5 text-sm"><b>{raw}</b> <span className="text-fg-3">reports →</span> <b>{v.length}</b> <span className="text-fg-3">independent voices</span></div>
      </SectionHeading>
      <div className="grid gap-6 xl:grid-cols-12">
        <div className="space-y-3 xl:col-span-8">
          {!overview && <Skeleton className="h-64" />}
          {overview && !v.length && <Empty icon={MessagesSquare} title="No citizen reports in the last 48 hours" />}
          {v.map((x) => (
            <a key={x.cluster_id} href={`#/area/${x.dma_id}`} className="glass glass-hover block p-4 animate-float-in">
              <div className="flex flex-wrap items-center gap-1.5">
                <Chip tone="aqua">{INTENT[x.intent] || x.intent}</Chip>
                {x.channels.map((c) => <Chip key={c}>{CHANNEL[c] || c}</Chip>)}
                {x.size > 1 && <Chip tone="violet">{x.size} reports merged</Chip>}
                <span className="ml-auto text-xs text-fg-3">{ago(x.ts, queue?.as_of)}</span>
              </div>
              <p className={`mt-2.5 text-[1.02rem] leading-relaxed ${x.language === "bn" ? "bn" : ""}`}>“{x.text}”</p>
              <div className="mt-2 flex items-center gap-2 text-xs text-fg-3"><MessageSquare size={12} />{x.area} · {LANG[x.language] || x.language} · {dateTime(x.ts)}</div>
            </a>
          ))}
        </div>
        <div className="space-y-6 xl:col-span-4">
          <Card title="What people report"><BarList rows={intents} max={maxOf(intents)} format={(n) => n} /></Card>
          <Card title="How they reach us"><BarList rows={channels} max={maxOf(channels)} format={(n) => n} /></Card>
          <Card title="Language"><BarList rows={langs} max={maxOf(langs)} format={(n) => n} /></Card>
        </div>
      </div>
    </div>
  );
}
