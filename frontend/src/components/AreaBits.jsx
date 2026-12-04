import { ArrowRight, Flag, MessageSquare, Users, X } from "lucide-react";
import { useData } from "../lib/store";
import { ACTIONS, SERIES, cause, num, severity, signedPct } from "../lib/format";
import { Sparkline } from "./charts";
import { ModeBadge, SeverityBadge } from "./ui";

export function CauseLine({ d, compact = false }) {
  if (!d) return null;
  const c = cause(d.top);
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="h-2 w-2 shrink-0 rounded-[3px]" style={{ background: c.color }} />
      <span className="text-fg-2">Likely</span>
      <span className="font-semibold text-fg">{compact ? c.short : c.label}</span>
      <span className="num text-fg-3">{Math.round(d.top_p * 100)}%</span>
      {d.ambiguous && <span className="chip !py-0 border-violet-400/30 bg-violet-400/10 text-violet-200">unclear</span>}
    </div>
  );
}

export function TriageCard({ it, active, onClick }) {
  const { areas } = useData();
  const a = areas[it.dma_id];
  const s = severity(it.priority);
  return (
    <button
      onClick={onClick}
      className={`glass-hover w-full rounded-2xl border p-3.5 text-left transition ${active ? "border-cyan-400/50 bg-cyan-400/[0.06]" : "border-white/[0.07] bg-white/[0.02] hover:bg-white/[0.04]"}`}
    >
      <div className="flex items-start gap-3">
        <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-sm font-bold text-on-accent" style={{ background: s.hex, boxShadow: `0 0 18px -4px ${s.hex}` }}>
          {it.rank}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate font-semibold">{it.name}</span>
            {it.review_required && <Flag size={12} className="shrink-0 text-violet-300" aria-label="needs human review" />}
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
            <span className="text-[0.7rem] text-fg-3">{it.dma_id}</span>
            <ModeBadge mode={it.mode} />
          </div>
        </div>
        <div className="text-right">
          <div className="num text-lg font-bold leading-none">{Math.round(it.priority)}</div>
          <div className="text-[0.6rem] uppercase tracking-wider text-fg-3">priority</div>
        </div>
      </div>
      <div className="mt-3 flex items-end justify-between gap-3">
        <div className="min-w-0 space-y-1.5">
          <CauseLine d={it.diagnosis} compact />
          <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 whitespace-nowrap text-[0.7rem] text-fg-3">
            {a?.night_flow_pct != null && <span>Night flow <b className="num text-fg-2">{signedPct(a.night_flow_pct)}</b></span>}
            {a?.reports_raw > 0 && <span className="flex items-center gap-1"><MessageSquare size={11} />{a.reports_raw} ({a.reports_independent} indep.)</span>}
          </div>
        </div>
        {a?.spark?.length > 1 && <Sparkline values={a.spark} color={SERIES[0]} width={96} height={30} />}
      </div>
    </button>
  );
}

export function AreaPeek({ dma, onClose }) {
  const { queue, areas } = useData();
  const it = queue?.items.find((i) => i.dma_id === dma);
  if (!it) return null;
  const a = areas[dma];
  const d = it.diagnosis;
  return (
    <div className="glass animate-float-in absolute right-3 top-3 z-10 w-[330px] max-w-[calc(100%-1.5rem)] p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-[0.65rem] font-semibold uppercase tracking-widest text-fg-3">Rank #{it.rank} · {it.dma_id}</div>
          <div className="mt-0.5 text-lg font-bold leading-tight">{it.name}</div>
        </div>
        <button onClick={onClose} className="rounded-lg p-1 text-fg-3 hover:bg-white/5 hover:text-fg"><X size={16} /></button>
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <SeverityBadge priority={it.priority} />
        <ModeBadge mode={it.mode} />
        {it.review_required && <span className="chip border-violet-400/30 bg-violet-400/10 text-violet-200"><Flag size={11} />Human check</span>}
      </div>
      <div className="mt-3"><CauseLine d={d} /></div>
      <p className="mt-2 line-clamp-3 text-[0.8rem] leading-relaxed text-fg-2">{it.narrative}</p>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center">
        <Stat label="Priority" value={Math.round(it.priority)} />
        <Stat label="Confidence" value={`${Math.round(it.confidence * 100)}%`} />
        <Stat label="People" value={a?.population ? `${Math.round(a.population / 1000)}k` : "-"} icon={Users} />
      </div>
      <div className="mt-3 rounded-xl border border-cyan-400/20 bg-cyan-400/[0.06] p-2.5 text-[0.8rem]">
        <div className="text-[0.6rem] font-semibold uppercase tracking-widest text-cyan-300/80">Next step</div>
        <div className="mt-0.5 text-fg">{ACTIONS[it.next_step.key] || it.next_step.action}</div>
      </div>
      <a href={`#/area/${dma}`} className="btn btn-primary mt-3 w-full">Open full analysis <ArrowRight size={15} /></a>
    </div>
  );
}

function Stat({ label, value }) {
  return (
    <div className="rounded-xl border border-white/[0.07] bg-white/[0.03] py-2">
      <div className="num text-base font-bold">{value}</div>
      <div className="text-[0.6rem] uppercase tracking-wider text-fg-3">{label}</div>
    </div>
  );
}

export const lossMid = (it) => (it.nrw_band_kl_day ? (it.nrw_band_kl_day[0] + it.nrw_band_kl_day[1]) / 2 : 0);
export { num };
