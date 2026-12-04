import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Building2,
  Check,
  ChevronDown,
  ChevronUp,
  ClipboardCopy,
  Download,
  FileText,
  PlusCircle,
  ShieldAlert,
  Wrench,
} from 'lucide-react';
import { api } from '../api';

export default function EvidenceDrawer({ dmaDetail, crews, cases, onCaseChanged }) {
  const [copied, setCopied] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newOwner, setNewOwner] = useState('shift_lead_dhaka');
  const [newCrewId, setNewCrewId] = useState('CREW-N1');
  const [newNotes, setNewNotes] = useState('');
  const [actionNotes, setActionNotes] = useState({});
  const [expandedAudit, setExpandedAudit] = useState({});
  const [auditData, setAuditData] = useState({});
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState('');

  const dmaId = dmaDetail?.dma?.dma_id;
  const intel = dmaDetail?.intelligence;
  const evidence = intel?.evidence;

  useEffect(() => {
    setCopied(false);
    setFormError('');
    if (dmaId && intel) {
      setNewTitle(`${intel.pattern_type.replaceAll('_', ' ')} — ${dmaId}`);
    }
  }, [dmaId, intel?.pattern_type]);

  if (!dmaDetail || !intel) {
    return (
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-6 text-sm text-slate-400">
        Select a DMA from the Priority Queue to inspect evidence, Bangla alert, and case workflow.
      </section>
    );
  }

  const dmaCases = (cases || []).filter((c) => c.dma_id === dmaId);
  const availableCrews = (crews || []).filter((c) => c.status === 'available');
  const mvb = evidence?.metrics_vs_baseline;
  const repSum = evidence?.reports_summary;
  const roleScores = intel.role_scores || {};

  async function handleCopyBangla() {
    try {
      await navigator.clipboard.writeText(intel.bangla_alert || '');
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  async function handleCreateCase(e) {
    e.preventDefault();
    setSubmitting(true);
    setFormError('');
    try {
      await api.createCase({
        dma_id: dmaId,
        title: newTitle || `Field check ${dmaId}`,
        owner: newOwner || 'shift_lead',
        assigned_crew_id: newCrewId || null,
        recommended_action: intel.recommended_action,
        notes: newNotes || 'Created from Operator Command Center',
        actor: 'operator_ui',
      });
      setNewNotes('');
      await onCaseChanged();
    } catch (err) {
      setFormError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleTransition(caseId, status, extra = {}) {
    setSubmitting(true);
    setFormError('');
    try {
      await api.updateCase(caseId, {
        status,
        notes: actionNotes[caseId] || `Transitioned to ${status} via Command Center`,
        actor: 'operator_ui',
        ...extra,
      });
      if (expandedAudit[caseId]) {
        const fresh = await api.getCaseAudit(caseId);
        setAuditData((prev) => ({ ...prev, [caseId]: fresh }));
      }
      await onCaseChanged();
    } catch (err) {
      setFormError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function toggleAudit(caseId) {
    const next = !expandedAudit[caseId];
    setExpandedAudit((prev) => ({ ...prev, [caseId]: next }));
    if (next) {
      try {
        const data = await api.getCaseAudit(caseId);
        setAuditData((prev) => ({ ...prev, [caseId]: data }));
      } catch (err) {
        setFormError(err.message);
      }
    }
  }

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-4">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-2 pb-3 border-b border-slate-800">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-base font-semibold text-slate-100">
              {dmaId} · {dmaDetail.dma.name}
            </h2>
            <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
              Rank #{intel.rank}
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1">{intel.recommended_action}</p>
        </div>
        <div className="text-right text-xs text-slate-400">
          <div>
            Score: <strong className="text-sky-300">{(intel.fusion_score * 100).toFixed(1)}</strong>
          </div>
          <div>
            Confidence:{' '}
            <strong className="text-slate-200 uppercase">
              {intel.confidence_label} ({Math.round(intel.confidence * 100)}%)
            </strong>
          </div>
        </div>
      </div>

      {/* Explicit Conflicts & Caveats Box */}
      {(evidence?.caveats_and_conflicts?.length > 0 || intel.degraded_mode) && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 space-y-1.5">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-300">
            <ShieldAlert className="w-4 h-4" />
            <span>Conflicts &amp; Telemetry Caveats</span>
          </div>
          <ul className="list-disc list-inside text-xs text-amber-100/90 space-y-1">
            {(evidence?.caveats_and_conflicts || []).map((c, idx) => (
              <li key={idx}>{c}</li>
            ))}
          </ul>
        </div>
      )}

      {/* 4 Intelligence Role Score Bars */}
      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
          Intelligence Role Breakdown
        </h3>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {[
            { key: 'temporal', label: 'Temporal' },
            { key: 'hydraulic', label: 'Hydraulic' },
            { key: 'reports_nlp', label: 'Reports NLP' },
            { key: 'impact', label: 'Impact Ranker' },
          ].map((r) => {
            const val = roleScores[r.key];
            const missing = val === undefined;
            return (
              <div
                key={r.key}
                className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5"
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-400">{r.label}</span>
                  <span className={missing ? 'text-rose-400 font-semibold' : 'text-slate-100 font-semibold'}>
                    {missing ? 'OFFLINE' : `${Math.round(val * 100)}%`}
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${missing ? 'bg-rose-500/50' : 'bg-sky-400'}`}
                    style={{ width: missing ? '100%' : `${Math.min(100, Math.round(val * 100))}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Metrics vs 28-Day Baseline & Operational Context */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-1.5 text-xs">
          <div className="font-semibold text-slate-200 flex items-center justify-between">
            <span>Metrics vs 28-Day Baseline</span>
            <span className="text-[11px] text-slate-400">{mvb?.latest_ts || 'N/A'}</span>
          </div>
          {mvb ? (
            <div className="space-y-1 text-slate-300">
              <div className="flex justify-between">
                <span>Night Flow:</span>
                <span>
                  <strong>{mvb.latest.night_flow_kl_h}</strong> kL/h (base {mvb.baseline_28d.night_flow_mean}, z={mvb.z_scores.night_flow_z})
                </span>
              </div>
              <div className="flex justify-between">
                <span>Apparent Loss:</span>
                <span>
                  <strong>{mvb.latest.apparent_loss_kl}</strong> kL (base {mvb.baseline_28d.apparent_loss_mean})
                </span>
              </div>
              <div className="flex justify-between">
                <span>Inflow / Metered:</span>
                <span>
                  {mvb.latest.inflow_kl} / {mvb.latest.metered_consumption_kl} kL
                </span>
              </div>
              <div className="flex justify-between">
                <span>NRW Loss Band:</span>
                <strong className="text-sky-300">{evidence.nrw_loss_band || 'N/A'}</strong>
              </div>
              <div className="flex justify-between">
                <span>Quality Flags:</span>
                <span className="text-amber-300">{mvb.data_quality_flags?.join(', ') || 'ok'}</span>
              </div>
            </div>
          ) : (
            <div className="text-slate-500">Temporal role disabled — baseline unavailable.</div>
          )}
        </div>

        <div className="rounded-lg bg-slate-950/70 border border-slate-800 p-3 space-y-2 text-xs">
          <div className="font-semibold text-slate-200">Reports, Work Orders &amp; Critical Sites</div>
          <div className="flex justify-between text-slate-300">
            <span>Citizen Reports:</span>
            <span>
              {repSum ? (
                <>
                  <strong>{repSum.deduped_cluster_count}</strong> deduped / {repSum.raw_report_count} raw ({repSum.cluster_classification})
                </>
              ) : (
                'Reports NLP disabled'
              )}
            </span>
          </div>
          <div className="flex items-start justify-between gap-2 text-slate-300">
            <span className="inline-flex items-center gap-1 shrink-0">
              <Wrench className="w-3.5 h-3.5 text-slate-400" /> Open WOs:
            </span>
            <span className="text-right">
              {evidence?.open_work_orders?.length > 0
                ? evidence.open_work_orders.map((w) => `${w.wo_id} (${w.type}, SLA ${w.sla_hours_remaining}h)`).join('; ')
                : 'None'}
            </span>
          </div>
          <div className="flex items-start justify-between gap-2 text-slate-300">
            <span className="inline-flex items-center gap-1 shrink-0">
              <Building2 className="w-3.5 h-3.5 text-slate-400" /> Critical Sites:
            </span>
            <span className="text-right">
              {evidence?.critical_sites?.length > 0
                ? evidence.critical_sites.map((s) => `${s.name} (${s.site_type})`).join(', ')
                : 'None listed'}
            </span>
          </div>
        </div>
      </div>

      {/* Bangla Alert Card */}
      <div className="rounded-lg border border-sky-500/30 bg-sky-950/30 p-3 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-sky-300">
            Bangla Operator Alert (Grounded · No Auto-Shutoff)
          </span>
          <button
            onClick={handleCopyBangla}
            className="inline-flex items-center gap-1 px-2 py-1 rounded text-xs font-medium bg-sky-500/20 hover:bg-sky-500/30 text-sky-200 border border-sky-500/40 transition"
          >
            {copied ? <Check className="w-3.5 h-3.5" /> : <ClipboardCopy className="w-3.5 h-3.5" />}
            {copied ? 'Copied' : 'Copy'}
          </button>
        </div>
        <p className="text-xs leading-relaxed text-slate-100">{intel.bangla_alert}</p>
      </div>

      {/* Case Workflow Panel */}
      <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
            <FileText className="w-3.5 h-3.5 text-sky-400" />
            Case Workflow &amp; Immutable Audit Trail ({dmaCases.length})
          </h3>
        </div>

        {formError && (
          <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded px-2.5 py-1.5 flex items-center gap-1.5">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span>{formError}</span>
          </div>
        )}

        {/* Existing Cases for this DMA */}
        {dmaCases.length > 0 && (
          <div className="space-y-2">
            {dmaCases.map((c) => {
              const isOpenAudit = Boolean(expandedAudit[c.case_id]);
              const audit = auditData[c.case_id];
              return (
                <div
                  key={c.case_id}
                  className="rounded-lg border border-slate-800 bg-slate-900/90 p-2.5 space-y-2 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-semibold text-slate-100">{c.case_id}</span>
                      <span className="text-slate-400 ml-2">{c.title}</span>
                    </div>
                    <span className="px-2 py-0.5 rounded-full uppercase text-[10px] font-semibold bg-slate-800 text-sky-300 border border-slate-700">
                      {c.status}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400 flex flex-wrap gap-3">
                    <span>Owner: {c.owner || c.assignee_role || 'Unassigned'}</span>
                    <span>Crew: {c.assigned_crew_id || 'None'}</span>
                    <span>Updated: {c.updated_at}</span>
                  </div>

                  {c.status !== 'closed' && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <input
                        type="text"
                        placeholder="Transition note..."
                        value={actionNotes[c.case_id] || ''}
                        onChange={(e) =>
                          setActionNotes((prev) => ({ ...prev, [c.case_id]: e.target.value }))
                        }
                        className="flex-1 min-w-[140px] rounded bg-slate-950 border border-slate-700 px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-sky-500"
                      />
                      <button
                        disabled={submitting}
                        onClick={() =>
                          handleTransition(c.case_id, 'assigned', {
                            assigned_crew_id: availableCrews[0]?.crew_id || 'CREW-N1',
                          })
                        }
                        className="px-2 py-1 rounded bg-sky-600/80 hover:bg-sky-500 text-white font-medium disabled:opacity-50"
                      >
                        Assign
                      </button>
                      <button
                        disabled={submitting}
                        onClick={() => handleTransition(c.case_id, 'acknowledged')}
                        className="px-2 py-1 rounded bg-indigo-600/80 hover:bg-indigo-500 text-white font-medium disabled:opacity-50"
                      >
                        Acknowledge
                      </button>
                      <button
                        disabled={submitting}
                        onClick={() => handleTransition(c.case_id, 'escalated')}
                        className="px-2 py-1 rounded bg-amber-600/80 hover:bg-amber-500 text-white font-medium disabled:opacity-50"
                      >
                        Escalate
                      </button>
                      <button
                        disabled={submitting}
                        onClick={() =>
                          handleTransition(c.case_id, 'closed', {
                            resolution_code: 'operator_verified_closed',
                          })
                        }
                        className="px-2 py-1 rounded bg-emerald-600/80 hover:bg-emerald-500 text-white font-medium disabled:opacity-50"
                      >
                        Close
                      </button>
                    </div>
                  )}

                  {/* Audit Trail Toggle & Download JSON */}
                  <div className="flex items-center justify-between pt-1 border-t border-slate-800/80">
                    <button
                      onClick={() => toggleAudit(c.case_id)}
                      className="inline-flex items-center gap-1 text-[11px] text-sky-400 hover:text-sky-300"
                    >
                      {isOpenAudit ? (
                        <ChevronUp className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5" />
                      )}
                      {isOpenAudit ? 'Hide Audit Trail' : 'View Audit Trail'}
                    </button>
                    <a
                      href={api.getCaseAuditDownloadUrl(c.case_id)}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] text-slate-300 hover:text-white"
                    >
                      <Download className="w-3 h-3" />
                      Download JSON
                    </a>
                  </div>

                  {isOpenAudit && (
                    <div className="mt-1 rounded bg-slate-950 p-2 space-y-1.5 border border-slate-800">
                      {audit?.audit_trail?.length ? (
                        audit.audit_trail.map((entry) => (
                          <div
                            key={entry.audit_id}
                            className="flex flex-wrap items-center justify-between gap-2 text-[11px] border-b border-slate-800/60 pb-1 last:border-b-0 last:pb-0"
                          >
                            <div>
                              <span className="font-semibold text-sky-300">{entry.action}</span>{' '}
                              <span className="text-slate-400">
                                ({entry.old_status || 'new'} → {entry.new_status}) by {entry.actor}
                              </span>
                              {entry.notes && (
                                <span className="text-slate-300 ml-1">— {entry.notes}</span>
                              )}
                            </div>
                            <span className="text-slate-500">{entry.ts}</span>
                          </div>
                        ))
                      ) : (
                        <div className="text-[11px] text-slate-500">
                          No audit entries recorded yet for this baseline case.
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Create New Case Form */}
        <form onSubmit={handleCreateCase} className="pt-2 border-t border-slate-800 space-y-2">
          <div className="text-xs font-medium text-slate-300 flex items-center gap-1">
            <PlusCircle className="w-3.5 h-3.5 text-sky-400" />
            Create New Case for {dmaId}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              type="text"
              required
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="Case title"
              className="rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
            />
            <input
              type="text"
              value={newOwner}
              onChange={(e) => setNewOwner(e.target.value)}
              placeholder="Owner"
              className="rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
            />
            <select
              value={newCrewId}
              onChange={(e) => setNewCrewId(e.target.value)}
              className="rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
            >
              <option value="">Unassigned (Open)</option>
              {(crews || []).map((cr) => (
                <option key={cr.crew_id} value={cr.crew_id}>
                  {cr.crew_id} · {cr.crew_name} ({cr.status})
                </option>
              ))}
            </select>
          </div>
          <div className="flex gap-2">
            <input
              type="text"
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              placeholder="Dispatch notes (optional)"
              className="flex-1 rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
            />
            <button
              type="submit"
              disabled={submitting}
              className="px-3 py-1.5 rounded bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold transition disabled:opacity-50"
            >
              Create Case
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
