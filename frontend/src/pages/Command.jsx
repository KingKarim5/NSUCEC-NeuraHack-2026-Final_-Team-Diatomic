import { useMemo, useState } from "react";
import { Activity, ArrowRight, Droplets, Flag, FlaskConical, MessagesSquare, Radio, Siren, Truck, Waves } from "lucide-react";
import { useData, go } from "../lib/store";
import { CREW_TYPE, dateTime, greeting, num, plain, severity } from "../lib/format";
import MapView from "../components/MapView";
import { AreaPeek, TriageCard, lossMid } from "../components/AreaBits";
import { Card, CaseBadge, CountUp, Empty, SeverityBadge, Skeleton } from "../components/ui";

export default function Command() {
  const { queue, overview, operator, t } = useData();
  const [sel, setSel] = useState(null);

  const k = useMemo(() => {
    if (!queue) return null;
    const items = queue.items;
    const act = items.filter((i) => i.priority >= 30).length;
    const raw = (overview?.areas || []).reduce((s, a) => s + (a.reports_raw || 0), 0);
    const ind = (overview?.areas || []).reduce((s, a) => s + (a.reports_independent || 0), 0);
    const lo = items.reduce((s, i) => s + (i.nrw_band_kl_day?.[0] || 0), 0);
    const hi = items.reduce((s, i) => s + (i.nrw_band_kl_day?.[1] || 0), 0);
    const free = queue.crews.filter((c) => c.on_shift && c.status === "available" && c.capacity_left > 0).length;
    const onShift = queue.crews.filter((c) => c.on_shift).length;
    return { act, total: items.length, review: queue.review_required_count, raw, ind, loss: items.reduce((s, i) => s + lossMid(i), 0), lo, hi, free, onShift };
  }, [queue, overview]);

  const signals = useMemo(() => {
    if (!queue) return [];
    return queue.items
      .filter((i) => i.priority >= 15)
      .flatMap((i) => (i.patterns || []).slice(0, 2).map((p) => ({ it: i, p })))
      .slice(0, 8);
  }, [queue]);

  return (
    <div className="space-y-6">
      {/* hero */}
      <div className="flex flex-wrap items-end justify-between gap-4 animate-float-in">
        <div>
          <div className="mb-1 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.2em] text-cyan-300/80">
            <Radio size={13} className="animate-pulse" /> {t("Live")} · {queue ? dateTime(queue.as_of) : "…"} BST
          </div>
          <h1 className="text-[2rem] font-bold tracking-tight">
            {greeting(queue?.as_of)}{operator?.name ? `, ${operator.name.split(" ")[0]}` : ""}.
          </h1>
          <p className="mt-1 max-w-2xl text-fg-2">
            {queue
              ? k.review
                ? <>There {k.act === 1 ? "is" : "are"} <b className="text-fg">{k.act} area{k.act === 1 ? "" : "s"}</b> to act on, and <b className="text-fg">{k.review}</b> need{k.review === 1 ? "s" : ""} a human check before any crew moves.</>
                : <>There {k.act === 1 ? "is" : "are"} <b className="text-fg">{k.act} area{k.act === 1 ? "" : "s"}</b> to act on. Every crew assignment still waits for your approval.</>
              : "Loading the network picture…"}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a href="#/scenarios" className="btn btn-ghost"><FlaskConical size={15} /> Replay a scenario</a>
          <a href="#/triage" className="btn btn-ghost">Open triage queue <ArrowRight size={15} /></a>
        </div>
      </div>

      {/* KPI strip */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Kpi accent="#dc3c3d" icon={Siren} label={t("Areas to act on")} value={k?.act} sub={k ? `of ${k.total} areas monitored` : ""} />
        <Kpi accent="#a78bfa" icon={Flag} label={t("Need a human check")} value={k?.review} sub="before any crew is sent" />
        <Kpi accent="#22d3ee" icon={MessagesSquare} label={t("Citizen reports")} value={k?.raw} sub={k ? `${k.ind} independent after merging reposts` : ""} />
        <Kpi accent="#338ced" icon={Droplets} label={t("Suspected loss")} value={k ? Math.round(k.loss) : null} unit="kL/day" sub={k && k.hi ? `range ${num(k.lo)}–${num(k.hi)} kL/day` : "no excess loss detected"} />
        <Kpi accent="#0aac23" icon={Truck} label={t("Crews free now")} value={k?.free} sub={k ? `${k.onShift} crews on shift` : ""} />
      </div>

      {/* map + queue */}
      <div className="grid gap-6 xl:grid-cols-12">
        <div className="relative xl:col-span-8">
          <MapView className="h-[540px]" compact selected={sel} onSelect={setSel} />
          {sel && <AreaPeek dma={sel} onClose={() => setSel(null)} />}
        </div>
        <Card className="xl:col-span-4" title={t("Triage queue")} icon={Activity} bodyClass="p-3 pt-3" action={<a href="#/triage" className="text-xs font-semibold text-cyan-300 hover:text-cyan-200">See all</a>}>
          <div className="max-h-[480px] space-y-2.5 overflow-y-auto pr-1">
            {!queue && [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}
            {queue?.items.map((it) => (
              <TriageCard key={it.dma_id} it={it} active={sel === it.dma_id} onClick={() => (sel === it.dma_id ? go(`/area/${it.dma_id}`) : setSel(it.dma_id))} />
            ))}
          </div>
        </Card>
      </div>

      {/* signals + crews */}
      <div className="grid gap-6 xl:grid-cols-12">
        <Card className="xl:col-span-7" title={t("Latest signals")} icon={Waves} bodyClass="px-2 pb-3 pt-2">
          {!signals.length ? <Empty title="No unusual signals" /> : (
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-[0.68rem] uppercase tracking-wider text-fg-3">
                  <th className="px-3 py-2 font-semibold">Area</th><th className="px-3 py-2 font-semibold">Signal</th>
                  <th className="px-3 py-2 font-semibold">Priority</th><th className="hidden px-3 py-2 font-semibold sm:table-cell">Case</th>
                </tr>
              </thead>
              <tbody>
                {signals.map(({ it, p }, i) => (
                  <tr key={i} onClick={() => go(`/area/${it.dma_id}`)} className="cursor-pointer border-t border-white/[0.05] hover:bg-white/[0.03]">
                    <td className="px-3 py-2.5"><div className="font-semibold">{it.name}</div><div className="text-[0.7rem] text-fg-3">{it.dma_id}</div></td>
                    <td className="px-3 py-2.5"><div className="text-fg">{p.label}</div><div className="line-clamp-1 text-[0.72rem] text-fg-3">{plain(p.evidence?.[0])}</div></td>
                    <td className="px-3 py-2.5"><SeverityBadge priority={it.priority} /></td>
                    <td className="hidden px-3 py-2.5 sm:table-cell">{it.case ? <CaseBadge status={it.case.status} /> : <span className="text-fg-3">-</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
        <Card className="xl:col-span-5" title={t("Crews on shift")} icon={Truck} action={<a href="#/crews" className="text-xs font-semibold text-cyan-300 hover:text-cyan-200">Crew board</a>}>
          <div className="space-y-2.5">
            {!queue && <Skeleton className="h-40" />}
            {queue?.crews.map((c) => {
              const job = queue.dispatch_plan.find((d) => d.suggested_crew?.crew_id === c.crew_id);
              const it = job && queue.items.find((i) => i.dma_id === job.dma_id);
              return (
                <div key={c.crew_id} className="flex items-center gap-3 rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
                  <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${c.on_shift && c.status === "available" ? "bg-emerald-400 shadow-[0_0_10px_#34d399]" : "bg-slate-500"}`} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-semibold">{c.crew_name}</div>
                    <div className="text-[0.72rem] text-fg-3">{CREW_TYPE[c.crew_type] || c.crew_type.replaceAll("_", " ")} · {c.on_shift ? (c.status === "available" ? "on shift" : c.status) : "off shift"}</div>
                  </div>
                  {it ? (
                    <a href={`#/area/${it.dma_id}`} className="chip border-cyan-400/30 bg-cyan-400/10 text-cyan-100" style={{ borderColor: `${severity(it.priority).hex}55` }}>
                      Suggested: {it.name.split(" ")[0]}
                    </a>
                  ) : <span className="text-[0.72rem] text-fg-3">{c.on_shift ? "free" : "—"}</span>}
                </div>
              );
            })}
          </div>
        </Card>
      </div>
    </div>
  );
}

function Kpi({ icon: Icon, label, value, unit, sub, accent }) {
  return (
    <div className="glass relative overflow-hidden p-4 animate-float-in">
      <div className="absolute inset-x-0 top-0 h-[3px]" style={{ background: `linear-gradient(90deg, ${accent}, transparent)` }} />
      <div className="absolute -right-6 -top-6 h-24 w-24 rounded-full opacity-20 blur-2xl" style={{ background: accent }} />
      <div className="flex items-center gap-2 text-[0.72rem] font-semibold uppercase tracking-wider text-fg-2">
        <Icon size={14} style={{ color: accent }} /> {label}
      </div>
      <div className="mt-2.5 flex items-baseline gap-1.5">
        <span className="text-[2.1rem] font-bold leading-none tracking-tight">{value == null ? <Skeleton className="h-8 w-14" /> : <CountUp value={value} />}</span>
        {unit && value != null && <span className="text-sm text-fg-3">{unit}</span>}
      </div>
      <div className="mt-1.5 truncate text-xs text-fg-3">{sub}</div>
    </div>
  );
}
