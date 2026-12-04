import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowRight, ArrowUp, CheckCircle2, Inbox, Loader2, MapPin, Play, RotateCcw, Sparkles } from "lucide-react";
import { useData } from "../lib/store";
import { SCENARIO_META, dataLabel, scenarioMeta } from "../lib/scenarios";
import { Card, CaseBadge, ModeBadge, SectionHeading, SeverityBadge, Skeleton } from "../components/ui";

export default function Scenarios() {
  const { scenarios, queue, cases, lastScenario, runScenario, resetBaseline, toast, t } = useData();
  const [busy, setBusy] = useState(null);
  const [fresh, setFresh] = useState(true);
  const names = useMemo(() => Object.fromEntries((queue?.items || []).map((i) => [i.dma_id, i.name])), [queue]);
  const active = scenarios.filter((s) => s.applied).map((s) => s.id);

  // A-E from the data pack, plus the B+C combination when both exist
  const cards = useMemo(() => {
    const list = scenarios.map((s) => ({ ...s, meta: scenarioMeta(s.id, s.title) }));
    const b = scenarios.find((s) => s.id === "B");
    const c = scenarios.find((s) => s.id === "C");
    if (b && c) {
      list.push({
        id: "BC", meta: SCENARIO_META.BC, applied: b.applied && c.applied,
        areas: [...new Set([...(b.areas || []), ...(c.areas || [])])].sort(),
        data: [...(b.data || []), ...(c.data || [])],
      });
    }
    return list;
  }, [scenarios]);

  // bring the result into view once it has rendered
  useEffect(() => {
    if (!lastScenario) return;
    const id = requestAnimationFrame(() =>
      document.getElementById("scenario-result")?.scrollIntoView({ behavior: "smooth", block: "start" }));
    return () => cancelAnimationFrame(id);
  }, [lastScenario?.at]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (id) => {
    setBusy(id);
    try {
      const res = await runScenario(id, { fresh });
      toast({ kind: "info", title: `Scenario ${id.split("").join(" + ")} is running`, body: "See what changed below, or open any area to follow it." });
      return res;
    } catch (e) {
      toast({ kind: "error", title: "Could not run the scenario", body: e.status === 401 ? "Scenario replay is locked on this server." : e.message, ttl: 8000 });
    } finally {
      setBusy(null);
    }
  };
  const reset = async () => {
    setBusy("reset");
    try {
      await resetBaseline();
      toast({ kind: "info", title: "Back to the normal baseline", body: "All scenario data and case changes were cleared." });
    } catch (e) {
      toast({ kind: "error", title: "Could not reset", body: e.message });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div>
      <SectionHeading eyebrow="Replay the brief's situations" title={t("Scenarios")}>
        <div className="flex flex-wrap items-center gap-3">
          <span className={`chip !py-1.5 !px-3 ${active.length ? "border-cyan-400/40 bg-cyan-400/10 text-cyan-100" : ""}`}>
            <span className={`h-2 w-2 rounded-full ${active.length ? "bg-cyan-400 animate-pulse" : "bg-emerald-400"}`} />
            {active.length ? `Now showing: scenario ${active.join(" + ")}` : "Now showing: normal baseline"}
          </span>
          <button onClick={reset} disabled={!!busy} className="btn btn-ghost">
            {busy === "reset" ? <Loader2 size={15} className="animate-spin" /> : <RotateCcw size={15} />} Back to normal baseline
          </button>
        </div>
      </SectionHeading>

      <div className="glass mb-6 flex flex-wrap items-center justify-between gap-4 p-4 animate-float-in">
        <p className="max-w-3xl text-sm text-fg-2">
          Each scenario feeds a burst of new data into the live system. Run one, then watch the queue, map and area
          pages react within seconds - exactly as they would in the control room. Nothing is dispatched automatically.
        </p>
        <label className="flex cursor-pointer items-center gap-2 text-sm text-fg-2">
          <input type="checkbox" checked={fresh} onChange={(e) => setFresh(e.target.checked)} className="accent-cyan-500" />
          Start each run from the normal baseline
        </label>
      </div>

      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        {!scenarios.length && [0, 1, 2].map((i) => <Skeleton key={i} className="h-80" />)}
        {cards.map((s) => (
          <ScenarioCard key={s.id} s={s} names={names} busy={busy} onRun={() => run(s.id)} lastRun={lastScenario?.sid === s.id} />
        ))}
      </div>

      <div id="scenario-result" className="scroll-mt-6">
        {lastScenario && queue && <Result result={lastScenario} queue={queue} cases={cases} />}
      </div>
    </div>
  );
}

function ScenarioCard({ s, names, busy, onRun, lastRun }) {
  const m = s.meta;
  const Icon = m.icon;
  return (
    <div className={`glass glass-hover relative flex flex-col overflow-hidden p-5 animate-float-in ${s.applied ? "!border-cyan-400/50" : ""}`}>
      <div className="absolute inset-x-0 top-0 h-[3px]" style={{ background: `linear-gradient(90deg, ${m.accent}, transparent)` }} />
      <div className="absolute -right-8 -top-8 h-28 w-28 rounded-full opacity-15 blur-2xl" style={{ background: m.accent }} />
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl text-base font-bold text-on-accent" style={{ background: m.accent, boxShadow: `0 0 22px -6px ${m.accent}` }}>
            {s.id.length > 1 ? s.id.split("").join("+") : s.id}
          </div>
          <div>
            <div className="text-[0.65rem] font-semibold uppercase tracking-widest text-fg-3">{m.tag}</div>
            <div className="text-lg font-bold leading-tight">{m.title}</div>
          </div>
        </div>
        <Icon size={20} style={{ color: m.accent }} className="shrink-0" />
      </div>

      <div className="mt-4 text-[0.65rem] font-semibold uppercase tracking-wider text-fg-3">What arrives</div>
      <p className="mt-1 text-sm text-fg-2">{m.arrives}</p>
      {!!s.data?.length && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {s.data.map((d, i) => <span key={i} className="chip"><Inbox size={11} />{dataLabel(d.entity, d.rows)}</span>)}
        </div>
      )}

      {!!m.expect.length && (
        <>
          <div className="mt-4 text-[0.65rem] font-semibold uppercase tracking-wider text-fg-3">What the system should do</div>
          <ul className="mt-1.5 space-y-1.5">
            {m.expect.map((e) => (
              <li key={e} className="flex gap-2 text-sm"><CheckCircle2 size={15} className="mt-0.5 shrink-0 text-emerald-300" />{e}</li>
            ))}
          </ul>
        </>
      )}

      {!!s.areas?.length && (
        <div className="mt-4 flex flex-wrap items-center gap-1.5">
          <MapPin size={13} className="text-fg-3" />
          {s.areas.map((d) => (
            <a key={d} href={`#/area/${d}`} className="chip hover:!border-cyan-400/40 hover:text-fg">{names[d] || d}</a>
          ))}
        </div>
      )}

      <div className="mt-auto flex items-center gap-2 pt-5">
        <button onClick={onRun} disabled={!!busy} className="btn btn-primary flex-1">
          {busy === s.id ? <><Loader2 size={15} className="animate-spin" /> Running…</> : <><Play size={15} /> Run scenario</>}
        </button>
        {s.applied && <span className="chip border-cyan-400/40 bg-cyan-400/10 text-cyan-100"><Sparkles size={11} />{lastRun ? "Just ran" : "Active"}</span>}
      </div>
    </div>
  );
}

// What changed: "before" is the state the scenario started from (per area, the earliest value the
// server reported across the runs), "after" is the live queue right now.
function Result({ result, queue, cases }) {
  // newest case per area, so a case that just closed (scenario E) is still shown
  const caseOf = (d) => cases.filter((c) => c.dma_id === d).sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)))[0];
  const meta = scenarioMeta(result.sid, result.runs[0]?.title);
  const received = {};
  let rejected = 0;
  for (const r of result.runs) for (const i of r.ingest || []) {
    received[i.entity] = (received[i.entity] || 0) + (i.accepted || 0);
    rejected += i.rejected || 0;
  }
  const before = {};
  for (const r of result.runs) for (const c of r.rank_changes || []) if (!(c.dma_id in before)) before[c.dma_id] = c.before;
  const rows = Object.entries(before)
    .map(([d, b]) => ({ it: queue.items.find((i) => i.dma_id === d), b }))
    .filter((x) => x.it)
    .filter(({ it, b }) => !b || b[0] !== it.rank || Math.round(b[1]) !== Math.round(it.priority) || Math.round(b[2] * 100) !== Math.round(it.confidence * 100))
    .sort((x, y) => Math.abs(y.it.priority - (y.b?.[1] ?? 0)) - Math.abs(x.it.priority - (x.b?.[1] ?? 0)));

  return (
    <Card className="mt-6 animate-float-in" title={`What changed - ${meta.title}`} icon={Sparkles}
      action={<span className="text-xs text-fg-3">compared with the moment before the scenario arrived</span>}>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
        <span className="text-fg-2">Received:</span>
        {Object.entries(received).map(([e, n]) => <span key={e} className="chip border-cyan-400/30 bg-cyan-400/10 text-cyan-100">+{dataLabel(e, n)}</span>)}
        {rejected > 0 && <span className="chip border-rose-400/35 bg-rose-500/10 text-rose-200">{rejected} rejected as invalid</span>}
      </div>
      {!rows.length ? <p className="text-sm text-fg-3">No area changed rank, priority or confidence.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead>
              <tr className="text-left text-[0.68rem] uppercase tracking-wider text-fg-3">
                <th className="px-3 py-2 font-semibold">Area</th>
                <th className="px-3 py-2 font-semibold">Rank</th>
                <th className="px-3 py-2 font-semibold">Priority</th>
                <th className="px-3 py-2 font-semibold">Confidence</th>
                <th className="px-3 py-2 font-semibold">Now</th>
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {rows.map(({ it, b }) => (
                <tr key={it.dma_id} className="border-t border-white/[0.06]">
                  <td className="px-3 py-3"><div className="font-semibold">{it.name}</div><div className="text-[0.7rem] text-fg-3">{it.dma_id}</div></td>
                  <td className="px-3 py-3"><Delta from={b?.[0]} to={it.rank} fmt={(v) => `#${v}`} rank /></td>
                  <td className="px-3 py-3"><Delta from={b && Math.round(b[1])} to={Math.round(it.priority)} /></td>
                  <td className="px-3 py-3"><Delta from={b && Math.round(b[2] * 100)} to={Math.round(it.confidence * 100)} fmt={(v) => `${v}%`} neutral /></td>
                  <td className="px-3 py-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <SeverityBadge priority={it.priority} />
                      <ModeBadge mode={it.mode} />
                      {it.review_required && <span className="chip border-violet-400/30 bg-violet-400/10 text-violet-200">Human check</span>}
                      {(() => { const c = it.case || caseOf(it.dma_id); return c ? <CaseBadge status={c.status} /> : null; })()}
                    </div>
                  </td>
                  <td className="px-3 py-3 text-right">
                    <a href={`#/area/${it.dma_id}`} className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-300 hover:text-cyan-200">Open <ArrowRight size={13} /></a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function Delta({ from, to, fmt = (v) => v, rank = false, neutral = false }) {
  if (from == null || from === to) return <span className="num font-semibold">{fmt(to)}</span>;
  // arrows follow urgency: a rank going from #5 to #3 moved UP the queue
  const up = rank ? to < from : to > from;
  const Arrow = up ? ArrowUp : ArrowDown;
  const tone = neutral ? "text-fg-2" : up ? "text-orange-300" : "text-emerald-300";
  return (
    <span className="num inline-flex items-center gap-1.5">
      <span className="text-fg-3">{fmt(from)}</span>
      <Arrow size={13} className={tone} />
      <span className="font-semibold">{fmt(to)}</span>
    </span>
  );
}
