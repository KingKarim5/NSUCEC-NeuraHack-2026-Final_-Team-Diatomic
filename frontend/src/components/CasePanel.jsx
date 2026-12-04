import { useState } from "react";
import { Briefcase, Check, ChevronRight, CircleDot, Hand, History, Loader2 } from "lucide-react";
import { api } from "../lib/api";
import { useData } from "../lib/store";
import { CREW_TYPE, dateTime, humanize } from "../lib/format";
import { Card, CaseBadge } from "./ui";

// mirrors the server's permission table (the server enforces it; the UI only hides what would fail)
const ROLE_ACTIONS = {
  coordinator: ["assign", "acknowledge", "start", "escalate", "resolve", "mark_false_positive", "close", "reopen"],
  crew_lead: ["acknowledge", "start", "resolve", "escalate"],
  nrw_analyst: ["mark_false_positive", "escalate"],
};
const BY_STATUS = {
  new: ["assign", "escalate", "mark_false_positive"],
  assigned: ["acknowledge", "start", "resolve", "escalate", "assign"],
  acknowledged: ["start", "resolve", "escalate"],
  in_progress: ["resolve", "escalate"],
  escalated: ["assign", "resolve", "mark_false_positive"],
  resolved: ["close", "reopen"],
  false_positive: ["close", "reopen"],
  closed: ["reopen"],
};
const ACTION = {
  assign: "Assign crew", acknowledge: "Acknowledge", start: "Start work", escalate: "Escalate",
  resolve: "Resolve", mark_false_positive: "Mark false alarm", close: "Close case", reopen: "Reopen",
};
const RESOLUTIONS = [
  ["leak_repaired", "Leak found and repaired"], ["no_leak_found", "No leak found on site"],
  ["billing_corrected", "Billing / meter error corrected"], ["sensor_restored", "Sensor feed restored"],
  ["supply_restored", "Supply restored"], ["duplicate_reports", "Reports were reposts / rumour"], ["other", "Other (explain in notes)"],
];
const STEPS = ["new", "assigned", "acknowledged", "in_progress", "resolved", "closed"];
const STEP_LABEL = { new: "New", assigned: "Assigned", acknowledged: "Ack'd", in_progress: "Working", resolved: "Resolved", closed: "Closed" };
const PAST = {
  case_opened: "Case opened", assign: "Assigned", acknowledge: "Acknowledged", start: "Work started", escalate: "Escalated",
  resolve: "Resolved", mark_false_positive: "Marked as false alarm", close: "Closed", reopen: "Reopened", note: "Note added",
  close_via_work_order: "Closed from the field system", system_refresh: "Re-assessed with new data",
};

export default function CasePanel({ detail, reload, askOperator }) {
  const { operator, queue, toast, refresh } = useData();
  const c = detail.case;
  const it = detail.item;
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [crew, setCrew] = useState(it.dispatch?.suggested_crew?.crew_id || "");
  const [reviewed, setReviewed] = useState(false);
  const [code, setCode] = useState("leak_repaired");
  const [text, setText] = useState("");
  const readOnly = queue?.read_only;

  const run = async (action) => {
    if (!operator) return askOperator();
    const body = { action, actor: operator.name, actor_role: operator.role, expected_version: c.version };
    if (action === "assign") { body.assigned_to = crew; body.owner = operator.name; body.evidence_reviewed = reviewed; }
    if (action === "escalate") body.reason = text;
    if (action === "resolve" || action === "mark_false_positive") { body.resolution_code = code; if (text) body.notes = text; }
    setBusy(true);
    try {
      await api(`/api/cases/${c.case_id}/actions`, { method: "POST", body });
      toast({ kind: "info", title: `${ACTION[action]} - done`, body: `${c.case_id} · ${it.name}` });
      setForm(null); setText(""); setReviewed(false);
      reload(); refresh();
    } catch (e) {
      toast({ kind: "error", title: "Could not update the case", body: e.status === 409 && /modified/.test(e.message) ? "Someone else just updated this case - it has been reloaded." : e.message, ttl: 8000 });
      if (e.status === 409) reload();
    } finally { setBusy(false); }
  };

  const open = async () => {
    if (!operator) return askOperator();
    setBusy(true);
    try { await api("/api/cases", { method: "POST", body: { dma_id: it.dma_id, actor: operator.name } }); reload(); refresh(); }
    catch (e) { toast({ kind: "error", title: "Could not open a case", body: e.message }); }
    finally { setBusy(false); }
  };

  if (!c) {
    return (
      <Card title="Case" icon={Briefcase}>
        <p className="text-sm text-fg-2">No case is open for this area. Open one to assign an owner and track the work.</p>
        <button disabled={busy || readOnly} onClick={open} className="btn btn-primary mt-4 w-full">Open a case</button>
      </Card>
    );
  }

  const allowed = (BY_STATUS[c.status] || []).filter((a) => !operator || ROLE_ACTIONS[operator.role]?.includes(a));
  const stepIdx = STEPS.indexOf(c.status === "false_positive" ? "resolved" : c.status === "escalated" ? "assigned" : c.status);
  const crews = queue?.crews || [];
  const needsReview = it.review_required || c.review_required;
  const audit = [...(c.audit || [])].reverse();

  return (
    <Card title="Case" icon={Briefcase} action={<span className="font-mono text-xs text-fg-3">{c.case_id}</span>}>
      <div className="flex items-center justify-between gap-2">
        <CaseBadge status={c.status} />
        {c.linked_wo && <span className="text-xs text-fg-3">linked {c.linked_wo}</span>}
      </div>

      {/* progress */}
      <div className="mt-4 flex items-center gap-1">
        {STEPS.map((s, i) => (
          <div key={s} className="flex flex-1 flex-col items-center gap-1.5">
            <div className={`h-1.5 w-full rounded-full ${i <= stepIdx ? "bg-gradient-to-r from-cyan-400 to-violet-400" : "bg-white/[0.07]"}`} />
            <span className={`text-[0.58rem] uppercase tracking-wide ${i === stepIdx ? "text-fg" : "text-fg-3"}`}>{STEP_LABEL[s]}</span>
          </div>
        ))}
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
        <div><dt className="text-[0.65rem] uppercase tracking-wider text-fg-3">Owner</dt><dd className="font-medium">{c.owner || "Unassigned"}</dd></div>
        <div><dt className="text-[0.65rem] uppercase tracking-wider text-fg-3">Sent to</dt><dd className="font-medium">{crews.find((x) => x.crew_id === c.assigned_to)?.crew_name || c.assigned_to || "-"}</dd></div>
      </dl>

      {readOnly ? (
        <div className="mt-4 rounded-xl border border-rose-400/25 bg-rose-500/10 p-3 text-sm text-rose-100">Case updates are paused while records are read-only.</div>
      ) : (
        <>
          {!form && (
            <div className="mt-4 flex flex-wrap gap-2">
              {allowed.map((a, i) => (
                <button key={a} disabled={busy} onClick={() => (["assign", "escalate", "resolve", "mark_false_positive"].includes(a) ? setForm(a) : run(a))}
                  className={`btn ${i === 0 ? "btn-primary" : a === "mark_false_positive" || a === "escalate" ? "btn-ghost" : "btn-ghost"} !text-[0.8rem]`}>
                  {ACTION[a]}
                </button>
              ))}
              {!allowed.length && <div className="text-sm text-fg-3">{operator ? "No action for your role at this stage." : "Sign in to act on this case."}</div>}
            </div>
          )}

          {form && (
            <div className="mt-4 space-y-3 rounded-2xl border border-white/10 bg-white/[0.03] p-3.5 animate-float-in">
              <div className="text-sm font-semibold">{ACTION[form]}</div>
              {form === "assign" && (
                <>
                  <select className="input" value={crew} onChange={(e) => setCrew(e.target.value)}>
                    <option value="">Choose a crew…</option>
                    {crews.map((x) => (
                      <option key={x.crew_id} value={x.crew_id}>
                        {x.crew_name} · {CREW_TYPE[x.crew_type] || x.crew_type}{x.on_shift ? "" : " (off shift)"}{x.crew_id === it.dispatch?.suggested_crew?.crew_id ? " · suggested" : ""}
                      </option>
                    ))}
                  </select>
                  {needsReview && (
                    <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-violet-400/30 bg-violet-500/10 p-2.5 text-[0.8rem] text-violet-100">
                      <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} className="mt-0.5 accent-violet-400" />
                      <span><Hand size={12} className="mr-1 inline" />I reviewed the evidence for this area. The signals are uncertain, so this decision is mine, not the system's.</span>
                    </label>
                  )}
                </>
              )}
              {(form === "resolve" || form === "mark_false_positive") && (
                <select className="input" value={code} onChange={(e) => setCode(e.target.value)}>
                  {RESOLUTIONS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              )}
              {form !== "assign" && (
                <textarea className="input min-h-[70px]" placeholder={form === "escalate" ? "Why are you escalating? (required)" : "Notes (optional)"} value={text} onChange={(e) => setText(e.target.value)} maxLength={480} />
              )}
              <div className="flex gap-2">
                <button className="btn btn-primary flex-1" disabled={busy || (form === "assign" && (!crew || (needsReview && !reviewed))) || (form === "escalate" && text.trim().length < 3)} onClick={() => run(form)}>
                  {busy ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Confirm
                </button>
                <button className="btn btn-ghost" onClick={() => setForm(null)}>Cancel</button>
              </div>
            </div>
          )}
        </>
      )}

      {/* activity */}
      <div className="mt-5">
        <div className="mb-2 flex items-center gap-1.5 text-[0.68rem] font-semibold uppercase tracking-wider text-fg-3"><History size={12} /> Activity</div>
        <ol className="relative space-y-3 border-l border-white/10 pl-4">
          {audit.slice(0, 8).map((a) => (
            <li key={a.id} className="relative text-[0.8rem]">
              <CircleDot size={11} className="absolute -left-[22px] top-1 bg-ink-800 text-cyan-300" />
              <div><b>{PAST[a.action] || humanize(a.action)}</b>{a.details?.assigned_to ? <> <ChevronRight size={11} className="inline" /> {crews.find((x) => x.crew_id === a.details.assigned_to)?.crew_name || a.details.assigned_to}</> : null}</div>
              <div className="text-[0.72rem] text-fg-3">
                {a.actor?.startsWith("system") ? "Platform" : a.actor?.startsWith("feed") ? "Field system" : a.actor} · {dateTime(a.sim_ts || a.ts)}
              </div>
              {(a.details?.reason || a.details?.notes || a.details?.resolution_code) && (
                <div className="mt-0.5 text-[0.72rem] text-fg-2">{a.details.reason || a.details.notes || String(a.details.resolution_code).replaceAll("_", " ")}</div>
              )}
            </li>
          ))}
        </ol>
      </div>
    </Card>
  );
}
