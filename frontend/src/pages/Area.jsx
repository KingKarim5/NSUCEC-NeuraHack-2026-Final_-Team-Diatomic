import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft, Building2, CheckCircle2, ClipboardCheck, Copy, Gauge, GitMerge, Hand, Hospital, Lightbulb, MapPin,
  MessageSquare, Microscope, Scale, School, ShieldCheck, Stethoscope, ThumbsDown, ThumbsUp, TriangleAlert, Users, Wrench,
} from "lucide-react";
import { api } from "../lib/api";
import { useData } from "../lib/store";
import {
  ACTIONS, CHANNEL, INTENT, LANG, ROLE_COLOR, ROLE_LABEL, SERIES, cause, confidenceLabel, dateTime, num, signedPct, time,
} from "../lib/format";
import { BarList, LineChart } from "../components/charts";
import { Card, Chip, Empty, Meter, ModeBadge, RingGauge, SeverityBadge, Skeleton } from "../components/ui";
import CasePanel from "../components/CasePanel";

const SOURCE = { meter: "Meter", pressure: "Pressure", reports: "Reports", work: "Field work", freshness: "Data age", sensor: "Sensor" };

export default function Area({ id, askOperator }) {
  const { queue, t } = useData();
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const gen = queue?.generated_at;

  const load = useCallback(() => {
    api(`/api/dma/${encodeURIComponent(id)}`).then((x) => { setD(x); setErr(null); }).catch((e) => setErr(e.message));
  }, [id]);
  useEffect(() => { setD(null); load(); }, [id, load]);
  useEffect(() => { if (gen) load(); }, [gen, load]);

  if (err) return <Empty icon={TriangleAlert} title="Area not found" body={err} />;
  if (!d) return (
    <div className="space-y-4">
      <Skeleton className="h-40" />
      <div className="grid gap-4 lg:grid-cols-3"><Skeleton className="h-80 lg:col-span-2" /><Skeleton className="h-80" /></div>
    </div>
  );

  const it = d.item;
  const ro = it.role_outputs || {};
  const tf = ro.temporal?.features || {};
  const hf = ro.hydraulic?.features || {};
  const rf = ro.reports?.features || {};
  const imf = ro.impact?.features || {};
  const dg = it.diagnosis;

  return (
    <div className="space-y-6">
      <a href="#/triage" className="inline-flex items-center gap-1.5 text-sm text-fg-3 hover:text-fg"><ArrowLeft size={15} /> Triage queue</a>

      {/* ------------------------------------------------ header */}
      <div className="glass relative overflow-hidden p-6 animate-float-in">
        <div className="absolute -right-20 -top-24 h-72 w-72 rounded-full bg-cyan-400/10 blur-3xl" />
        <div className="relative flex flex-wrap items-center gap-6">
          <RingGauge value={it.priority} />
          <div className="min-w-[260px] flex-1">
            <div className="text-xs font-semibold uppercase tracking-[0.2em] text-fg-3">Rank #{it.rank} · {it.dma_id} · zone {it.zone_code}</div>
            <h1 className="mt-1 text-[2rem] font-bold leading-tight tracking-tight">{it.name}</h1>
            <div className="mt-2 flex flex-wrap gap-2">
              <SeverityBadge priority={it.priority} size="lg" />
              <ModeBadge mode={it.mode} />
              {it.review_required && <Chip tone="violet"><Hand size={11} /> Human check required</Chip>}
              {it.feed_status && it.feed_status !== "live" && it.mode !== "degraded" && <Chip tone="rose">Pressure sensor {it.feed_status}</Chip>}
              {it.late_hours && <Chip tone="amber">Last meter reading {Math.round(it.late_hours)} h old</Chip>}
            </div>
            <p className="mt-3 max-w-3xl text-[0.95rem] leading-relaxed text-fg-2">{it.narrative}</p>
          </div>
          <div className="w-full space-y-3 sm:w-60">
            <Meter value={it.confidence} label={`Confidence · ${confidenceLabel(it.confidence)}`} hint="How much the ranking can be trusted, given data age and agreement between sources" />
            {dg && <Meter value={dg.certainty} label="Cause certainty" color="#a78bfa" hint="How clearly one explanation stands out from the others" />}
            <div className="text-[0.72rem] text-fg-3">Meter data from {dateTime(it.metrics_observed_at)}{it.frozen_at ? ` · pressure frozen at ${dateTime(it.frozen_at)}` : ""}</div>
          </div>
        </div>
      </div>

      {/* ------------------------------------------------ next step */}
      <div className="relative overflow-hidden rounded-[1.1rem] border border-cyan-400/25 bg-gradient-to-r from-cyan-400/[0.09] via-sky-500/[0.05] to-violet-500/[0.09] p-5 animate-float-in">
        <div className="flex flex-wrap items-center gap-4">
          <div className="grid h-11 w-11 place-items-center rounded-xl bg-cyan-400/15 text-cyan-200"><Lightbulb size={20} /></div>
          <div className="min-w-[240px] flex-1">
            <div className="text-[0.68rem] font-semibold uppercase tracking-[0.18em] text-cyan-300/90">{t("Recommended next step")}</div>
            <div className="mt-0.5 text-lg font-semibold">{ACTIONS[it.next_step.key] || it.next_step.action}</div>
            <div className="mt-0.5 text-sm text-fg-2">
              {it.dispatch?.suggested_crew
                ? <>Suggested crew: <b className="text-fg">{it.dispatch.suggested_crew.crew_name}</b> - waiting for your approval.</>
                : it.dispatch?.status?.startsWith("waiting") ? "No matching crew is free on this shift." : "No crew needed for this step."}
            </div>
          </div>
          {dg && !dg.agrees_with_policy && (
            <div className="max-w-sm rounded-xl border border-violet-400/30 bg-violet-500/10 p-3 text-sm text-violet-100">
              <b>Two reasonable options.</b> The cause analysis would rather <i>{ACTIONS[dg.decision_best] || dg.decision_best}</i>. You decide.
            </div>
          )}
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-12">
        {/* ============================================ left column */}
        <div className="space-y-6 xl:col-span-8">
          {dg && <Diagnosis dg={dg} t={t} />}

          <Card title={t("Night flow")} icon={Gauge} action={<span className="text-xs text-fg-3">overnight minimum flow · kL/h</span>}>
            <NightFlow d={d} tf={tf} />
          </Card>

          {tf.has_inflow !== false && (
            <Card title={t("Water balance")} icon={Scale} action={<span className="text-xs text-fg-3">water sent in vs water billed · kL/day</span>}>
              <Balance d={d} />
              <p className="mt-3 text-xs text-fg-3">The gap between the two lines is water that entered the area but was not billed. A widening gap points to physical loss; billed water rising above inflow points to a billing error.</p>
            </Card>
          )}

          <Reports rf={rf} t={t} />

          <Card title={t("Pressure & field work")} icon={Wrench}>
            <Field d={d} hf={hf} />
          </Card>
        </div>

        {/* ============================================ right column */}
        <div className="space-y-6 xl:col-span-4">
          <CasePanel detail={d} reload={load} askOperator={askOperator} />

          <Card title={t("Who is affected")} icon={Users}>
            <div className="grid grid-cols-2 gap-3">
              <MiniStat label="People served" value={imf.population ? num(imf.population) : "-"} />
              <MiniStat label="Suspected loss" value={it.nrw_band_kl_day ? `${num(it.nrw_band_kl_day[0])}–${num(it.nrw_band_kl_day[1])}` : "-"} unit="kL/day" />
            </div>
            <div className="mt-3 space-y-2">
              {(d.sites || []).map((s) => (
                <div key={s.site_id} className="flex items-center gap-3 rounded-xl border border-white/[0.06] bg-white/[0.02] p-2.5 text-sm">
                  {s.site_type === "school" ? <School size={16} className="text-violet-300" /> : s.site_type === "hospital" ? <Hospital size={16} className="text-rose-300" /> : <Stethoscope size={16} className="text-orange-300" />}
                  <div className="min-w-0 flex-1"><div className="truncate font-medium">{s.name}</div><div className="text-[0.72rem] capitalize text-fg-3">{s.site_type}</div></div>
                </div>
              ))}
              {(imf.near_sites || []).length > 0 && <div className="text-[0.75rem] text-fg-3">{imf.near_sites.join(" · ")}</div>}
              {!d.sites?.length && <div className="text-sm text-fg-3">No hospital, clinic or school recorded in this area.</div>}
            </div>
          </Card>

          <Card title={t("What drives the rank")} icon={Building2}>
            <BarList
              max={Math.max(...Object.values(it.factors).map((f) => f.contribution || 0), 1)}
              format={(v) => `${v.toFixed(0)} pts`}
              rows={Object.entries(it.factors).map(([k, f]) => ({
                key: k, label: `${ROLE_LABEL[k] || k}${f.available === false ? " (unavailable)" : ""}`, value: f.contribution || 0, color: ROLE_COLOR[k] || "#5b6b85",
                sub: f.available === false ? "This source is down - ranked on the others." : `signal ${Math.round((f.score || 0) * 100)}% · trust ${Math.round((f.confidence || 0) * 100)}%`,
              }))}
            />
            <p className="mt-3 text-xs text-fg-3">Priority combines how strong the evidence is (72%) with who would be affected (28%). Hover a bar for detail.</p>
          </Card>

          {it.alert_bn && (
            <Card title={t("Operator alert (Bangla)")} icon={MessageSquare} action={<CopyBtn text={it.alert_bn} />}>
              <p lang="bn" className="bn text-[0.95rem] leading-[1.9] text-fg">{it.alert_bn}</p>
            </Card>
          )}

          <Card title={t("Your call")} icon={Hand}>
            <ul className="space-y-2 text-sm">
              {it.humans_decide.map((h, i) => <li key={i} className="flex gap-2"><CheckCircle2 size={15} className="mt-0.5 shrink-0 text-cyan-300" />{h}</li>)}
            </ul>
            {(it.review_reasons?.length > 0 || it.caveats?.length > 0) && (
              <>
                <div className="mb-2 mt-4 text-[0.68rem] font-semibold uppercase tracking-wider text-fg-3">{t("Keep in mind")}</div>
                <ul className="space-y-1.5 text-[0.8rem] text-fg-2">
                  {[...(it.review_reasons || []), ...(it.caveats || [])].map((c, i) => <li key={i} className="flex gap-2"><TriangleAlert size={13} className="mt-0.5 shrink-0 text-amber-300" />{c}</li>)}
                </ul>
              </>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ differential diagnosis
function Diagnosis({ dg, t }) {
  const top = dg.top;
  // evidence for "nothing unusual" is evidence against the problems (nats are relative to normal)
  const push = (e) => {
    if (top !== "normal") return e.nats[top] || 0;
    const v = Object.values(e.nats);
    return v.length ? -v.reduce((a, b) => a + b, 0) / v.length : 0;
  };
  const ledger = [...dg.ledger].map((e) => ({ ...e, p: push(e) })).filter((e) => Math.abs(e.p) > 0.02).sort((a, b) => b.p - a.p);
  const maxP = Math.max(...ledger.map((e) => Math.abs(e.p)), 0.1);
  const plan = (dg.verification_plan || []).slice(0, 4);
  const maxU = Math.max(...plan.map((p) => Math.abs(p.expected_utility)), 1);
  const c = cause(top);
  return (
    <Card title={t("Most likely cause")} icon={Microscope} action={<span className="text-xs text-fg-3">a differential, not a verdict</span>}>
      <div className="grid gap-6 lg:grid-cols-5">
        <div className="lg:col-span-2">
          <div className="rounded-2xl border border-white/[0.07] p-4" style={{ background: `linear-gradient(135deg, ${c.color}22, transparent)` }}>
            <div className="text-[0.68rem] font-semibold uppercase tracking-wider text-fg-3">Leading explanation</div>
            <div className="mt-1 text-xl font-bold">{c.label}</div>
            <div className="num mt-1 text-4xl font-bold">{Math.round(dg.top_p * 100)}<span className="text-xl text-fg-3">%</span></div>
            {!dg.ambiguous && dg.hypotheses[1] && dg.top_p - dg.hypotheses[1].p < 0.1 && (
              <div className="mt-2 text-sm text-violet-200">Close second: {cause(dg.hypotheses[1].hypothesis).label} at {Math.round(dg.hypotheses[1].p * 100)}%. Verify before acting.</div>
            )}
            {dg.ambiguous && <div className="mt-2 text-sm text-violet-200">Too close to call between {cause(dg.ambiguous_between[0]).short} and {cause(dg.ambiguous_between[1]).short} - a human should look.</div>}
            <div className="mt-2 text-xs text-fg-3">Never shown above 95%: every explanation stays open until it is checked on site.</div>
          </div>
        </div>
        <div className="lg:col-span-3">
          <BarList
            rows={dg.hypotheses.filter((h) => h.p >= 0.01).map((h) => ({
              key: h.hypothesis, label: cause(h.hypothesis).label, value: h.p, color: cause(h.hypothesis).color,
              sub: h.for?.length ? `For: ${h.for.slice(0, 2).join("; ")}` : undefined,
            }))}
          />
        </div>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <div>
          <div className="mb-3 text-[0.68rem] font-semibold uppercase tracking-wider text-fg-3">{t("Why we think so")}</div>
          <div className="space-y-2">
            {ledger.slice(0, 8).map((e, i) => (
              <div key={i} className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-2.5">
                <div className="flex items-start gap-2.5">
                  {e.p > 0 ? <ThumbsUp size={14} className="mt-0.5 shrink-0 text-emerald-300" /> : <ThumbsDown size={14} className="mt-0.5 shrink-0 text-rose-300" />}
                  <div className="min-w-0 flex-1 text-[0.82rem] leading-snug">{e.detail}</div>
                  <Chip className="!text-[0.62rem]">{SOURCE[e.source] || e.source}</Chip>
                </div>
                <div className="mt-2 flex items-center gap-2 pl-6">
                  <div className="h-1 flex-1 rounded-full bg-white/[0.05]">
                    <div className="h-1 rounded-full" style={{ width: `${(Math.abs(e.p) / maxP) * 100}%`, background: e.p > 0 ? "#0aac23" : "#dc3c3d" }} />
                  </div>
                  {e.reliability < 0.95 && <span className="text-[0.65rem] text-amber-300" title="Evidence from a delayed or less certain source counts for less">counted at {Math.round(e.reliability * 100)}%{e.source === "reports" ? " (unverified source)" : " (delayed / less certain data)"}</span>}
                </div>
              </div>
            ))}
          </div>
        </div>
        <div>
          <div className="mb-3 text-[0.68rem] font-semibold uppercase tracking-wider text-fg-3">Checks compared</div>
          <div className="space-y-2">
            {plan.map((p) => {
              const best = p.action === dg.decision_best;
              const chosen = p.action === dg.policy_action;
              return (
                <div key={p.action} className={`rounded-xl border p-3 ${chosen ? "border-cyan-400/40 bg-cyan-400/[0.06]" : "border-white/[0.06] bg-white/[0.02]"}`}>
                  <div className="flex items-center justify-between gap-2 text-[0.84rem]">
                    <span className="font-medium">{ACTIONS[p.action] || p.label}</span>
                    <span className="flex gap-1">
                      {chosen && <Chip tone="aqua" className="!text-[0.6rem]"><ShieldCheck size={10} />Recommended</Chip>}
                      {best && !chosen && <Chip tone="violet" className="!text-[0.6rem]">Best value</Chip>}
                    </span>
                  </div>
                  <div className="mt-2 h-1 rounded-full bg-white/[0.05]">
                    <div className="h-1 rounded-full" style={{ width: `${Math.max(3, (Math.max(0, p.expected_utility) / maxU) * 100)}%`, background: "linear-gradient(90deg,#22d3ee,#a78bfa)" }} />
                  </div>
                  <div className="mt-1.5 text-[0.7rem] text-fg-3">Expected value of doing this now, given every explanation above</div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------ charts
function NightFlow({ d, tf }) {
  const pts = d.series.filter((r) => r.nf != null).map((r) => ({ x: new Date(r.ts), y: r.nf }));
  const firstReal = d.series.find((r) => !r.g);
  if (pts.length < 2) return <Empty title="Not enough readings yet" />;
  return (
    <div>
      <div className="mb-3 flex flex-wrap gap-6 text-sm">
        <Big label="Latest" value={num(tf.night_flow, 1)} unit="kL/h" />
        <Big label="vs 28-day normal" value={signedPct(tf.night_flow_pct)} tone={tf.night_flow_pct > 0.08 ? "#f18a59" : undefined} />
        {tf.nf_unexplained_pct != null && <Big label="Not explained by demand" value={signedPct(tf.nf_unexplained_pct)} tone={tf.nf_unexplained_pct > 0.08 ? "#dc3c3d" : undefined} />}
      </div>
      <LineChart
        unit="kL/h"
        series={[{ key: "nf", label: "Night flow", color: SERIES[0], points: pts }]}
        refLine={tf.night_flow_baseline ? { y: tf.night_flow_baseline, label: `28-day normal ${num(tf.night_flow_baseline, 1)}` } : null}
        shadeUntil={firstReal ? new Date(firstReal.ts) : null}
      />
    </div>
  );
}

function Balance({ d }) {
  const inflow = d.series.filter((r) => r.i != null).map((r) => ({ x: new Date(r.ts), y: r.i }));
  const billed = d.series.filter((r) => r.c != null).map((r) => ({ x: new Date(r.ts), y: r.c }));
  const firstReal = d.series.find((r) => !r.g);
  return (
    <LineChart
      unit="kL"
      fillFirst={false}
      series={[
        { key: "i", label: "Water sent in (inflow)", color: SERIES[0], points: inflow },
        { key: "c", label: "Water billed (metered)", color: SERIES[1], points: billed },
      ]}
      shadeUntil={firstReal ? new Date(firstReal.ts) : null}
    />
  );
}

function Big({ label, value, unit, tone }) {
  return (
    <div>
      <div className="text-[0.66rem] uppercase tracking-wider text-fg-3">{label}</div>
      <div className="num text-xl font-bold" style={tone ? { color: tone } : undefined}>{value} {unit && <span className="text-sm font-normal text-fg-3">{unit}</span>}</div>
    </div>
  );
}

// ------------------------------------------------------------------ reports
function Reports({ rf, t }) {
  const [open, setOpen] = useState(null);
  const clusters = rf.clusters || [];
  return (
    <Card title={t("Citizen reports")} icon={MessageSquare} action={rf.raw_count ? <span className="text-xs text-fg-3">{rf.raw_count} reports · {rf.unique_clusters} independent · last 48 h</span> : null}>
      {!clusters.length ? <Empty title="No citizen reports for this area" body="Reports in Bangla, English or Banglish appear here, with reposts merged." /> : (
        <div className="space-y-3">
          {rf.viral_ratio > 1.5 && (
            <div className="flex items-center gap-2 rounded-xl border border-violet-400/25 bg-violet-500/10 px-3 py-2 text-sm text-violet-100">
              <GitMerge size={15} /> Many reports are copies of the same post - counted as {rf.unique_clusters} independent witness{rf.unique_clusters === 1 ? "" : "es"}, not {rf.raw_count}.
            </div>
          )}
          {clusters.map((c) => {
            const lead = c.members[0];
            const isOpen = open === c.cluster_id;
            return (
              <div key={c.cluster_id} className="rounded-2xl border border-white/[0.07] bg-white/[0.02] p-3.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Chip tone="aqua">{INTENT[c.intent] || c.intent}</Chip>
                  {c.channels.map((ch) => <Chip key={ch}>{CHANNEL[ch] || ch}</Chip>)}
                  {c.size > 1 && <Chip tone="violet"><GitMerge size={10} />{c.size} reports merged</Chip>}
                  <span className="ml-auto text-[0.7rem] text-fg-3">{time(c.last_ts)}</span>
                </div>
                <p lang={lead.detected_language === "bn" ? "bn" : undefined} className={`mt-2.5 text-[0.95rem] leading-relaxed ${lead.detected_language === "bn" ? "bn" : ""}`}>“{c.representative}”</p>
                <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.72rem] text-fg-3">
                  <span>{LANG[lead.detected_language] || lead.detected_language}</span>
                  {lead.label_note && <span className="text-amber-300/90">language label corrected</span>}
                  {lead.negated_intents?.length > 0 && <span className="text-cyan-300/90">negation understood: not {lead.negated_intents.map((n) => INTENT[n] || n).join(", ")}</span>}
                  {lead.loc_method && <span className="flex items-center gap-1"><MapPin size={11} />{lead.loc_method.startsWith("fuzzy") ? "place name matched despite spelling" : lead.loc_method === "dma_id_hint" ? "area given by reporter" : "located from landmark"}</span>}
                  {c.size > 1 && <button onClick={() => setOpen(isOpen ? null : c.cluster_id)} className="font-semibold text-cyan-300 hover:text-cyan-200">{isOpen ? "Hide" : "Show"} all {c.size}</button>}
                </div>
                {isOpen && (
                  <div className="mt-3 space-y-2 border-t border-white/[0.06] pt-3">
                    {c.members.map((m) => (
                      <div key={m.report_id} className="text-[0.82rem]">
                        <div className={m.detected_language === "bn" ? "bn" : ""}>{m.text}</div>
                        <div className="text-[0.7rem] text-fg-3">{CHANNEL[m.channel] || m.channel} · {time(m.ts)}{m.dedup_reason?.length ? ` · ${m.dedup_reason[0]}` : ""}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ field
function Field({ d, hf }) {
  const pe = d.pressure_events || [];
  const wos = d.work_orders || [];
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div>
        <div className="mb-2 text-[0.68rem] font-semibold uppercase tracking-wider text-fg-3">Pressure sensor</div>
        {(d.sensors || []).map((s) => (
          <div key={s.sensor_id} className="mb-2 flex items-center gap-3 rounded-xl border border-white/[0.06] bg-white/[0.02] p-2.5 text-sm">
            <span className={`h-2.5 w-2.5 rounded-full ${s.feed_status === "live" ? "bg-emerald-400" : s.feed_status === "stale" ? "bg-amber-400" : "bg-rose-500"}`} />
            <div className="flex-1"><div className="font-medium">{s.sensor_id}</div><div className="text-[0.72rem] capitalize text-fg-3">{s.feed_status}{s.last_live_at ? ` · last live ${dateTime(s.last_live_at)}` : ""}</div></div>
          </div>
        ))}
        {pe.map((p) => (
          <div key={p.event_id} className="mb-2 rounded-xl border border-white/[0.06] bg-white/[0.02] p-2.5 text-sm">
            <div className="flex justify-between"><span className="font-medium">Pressure drop · {p.pressure_kpa} kPa</span><span className="text-[0.72rem] capitalize text-fg-3">{p.severity}</span></div>
            <div className="text-[0.72rem] text-fg-3">from {dateTime(p.ts_start)}{p.ts_end ? ` to ${dateTime(p.ts_end)}` : " · ongoing"} · target 200 kPa</div>
          </div>
        ))}
        {!pe.length && !(d.sensors || []).length && <div className="text-sm text-fg-3">No pressure data for this area.</div>}
      </div>
      <div>
        <div className="mb-2 text-[0.68rem] font-semibold uppercase tracking-wider text-fg-3">Work orders</div>
        {wos.map((w) => (
          <div key={w.wo_id} className="mb-2 rounded-xl border border-white/[0.06] bg-white/[0.02] p-2.5 text-sm">
            <div className="flex items-center justify-between gap-2"><span className="font-medium">{w.wo_id} · {w.type.replaceAll("_", " ")}</span><Chip tone={w.status === "open" ? "amber" : "green"}>{w.status}</Chip></div>
            <div className="text-[0.72rem] text-fg-3">opened {dateTime(w.opened_at)}{w.closed_at ? ` · closed ${dateTime(w.closed_at)}` : w.sla_hours_remaining != null ? ` · ${w.sla_hours_remaining} h left on SLA` : ""}{w.resolution_code ? ` · ${w.resolution_code.replaceAll("_", " ")}` : ""}</div>
          </div>
        ))}
        {(hf.recent_repairs || []).length > 0 && <div className="flex items-center gap-2 text-xs text-emerald-300"><ClipboardCheck size={13} />Repaired {Math.round(hf.recent_repairs[0].hours_ago)} h ago - lingering signals may still be settling.</div>}
        {!wos.length && <div className="text-sm text-fg-3">No work orders for this area.</div>}
      </div>
    </div>
  );
}

function MiniStat({ label, value, unit }) {
  return (
    <div className="rounded-xl border border-white/[0.07] bg-white/[0.03] p-3">
      <div className="text-[0.62rem] uppercase tracking-wider text-fg-3">{label}</div>
      <div className="num mt-0.5 text-lg font-bold">{value} {unit && <span className="text-xs font-normal text-fg-3">{unit}</span>}</div>
    </div>
  );
}

function CopyBtn({ text }) {
  const [ok, setOk] = useState(false);
  return (
    <button onClick={() => { navigator.clipboard?.writeText(text); setOk(true); setTimeout(() => setOk(false), 1500); }} className="flex items-center gap-1 text-xs font-semibold text-cyan-300 hover:text-cyan-200">
      <Copy size={12} /> {ok ? "Copied" : "Copy"}
    </button>
  );
}
