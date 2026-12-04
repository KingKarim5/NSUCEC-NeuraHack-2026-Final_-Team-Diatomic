import { AlertTriangle, Eye, Users } from 'lucide-react';

const PATTERN_STYLES = {
  physical_leak: 'bg-rose-500/15 text-rose-300 border-rose-500/40',
  multi_cause_heat_and_leak: 'bg-orange-500/15 text-orange-300 border-orange-500/40',
  report_driven_verification_first: 'bg-sky-500/15 text-sky-300 border-sky-500/40',
  billing_batch_artifact: 'bg-purple-500/15 text-purple-300 border-purple-500/40',
  post_repair_monitoring: 'bg-teal-500/15 text-teal-300 border-teal-500/40',
  demand_surge: 'bg-yellow-500/15 text-yellow-300 border-yellow-500/40',
  normal: 'bg-slate-800 text-slate-300 border-slate-700',
};

const CONFIDENCE_STYLES = {
  high: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  medium: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  low: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
};

export default function PriorityQueue({ queue, metadata, selectedDmaId, onSelectDma }) {
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden flex flex-col">
      <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">Ranked DMA Priority Queue</h2>
          <p className="text-xs text-slate-400">
            Policy v{metadata?.policy_version || '1.0.0'} · Click any DMA to inspect evidence &amp; manage cases
          </p>
        </div>
        <div className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-md bg-slate-950 border border-slate-800 text-slate-300">
          <Users className="w-3.5 h-3.5 text-sky-400" />
          <span>
            Night Slots: <strong className="text-sky-300">{metadata?.total_available_slots ?? 0}</strong> (CREW-N1)
          </span>
        </div>
      </div>

      {metadata?.fallback_active && (
        <div className="px-4 py-2 bg-rose-500/10 border-b border-rose-500/30 text-xs text-rose-200 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>
            <strong>Fallback Fusion Active:</strong> Missing role(s):{' '}
            {(metadata.disabled_roles?.length ? metadata.disabled_roles : metadata.missing_roles)?.join(', ')}. All items flagged for operator review.
          </span>
        </div>
      )}

      <div className="divide-y divide-slate-800/80">
        {queue.map((item) => {
          const isSelected = item.dma_id === selectedDmaId;
          const patternCls = PATTERN_STYLES[item.pattern_type] || PATTERN_STYLES.normal;
          const confCls = CONFIDENCE_STYLES[item.confidence_label] || CONFIDENCE_STYLES.medium;

          return (
            <button
              key={item.dma_id}
              onClick={() => onSelectDma(item.dma_id)}
              className={`w-full text-left px-4 py-3 transition flex flex-col gap-2 ${
                isSelected
                  ? 'bg-sky-500/10 border-l-2 border-l-sky-400'
                  : 'hover:bg-slate-800/50 border-l-2 border-l-transparent'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className="h-6 w-6 rounded-md bg-slate-950 border border-slate-700 text-xs font-bold text-slate-200 flex items-center justify-center shrink-0">
                    #{item.rank}
                  </span>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-semibold text-slate-100">{item.dma_id}</span>
                      <span className="text-xs text-slate-400 truncate">{item.dma_name}</span>
                    </div>
                    <div className="flex items-center gap-1.5 mt-1 flex-wrap">
                      <span className={`text-[11px] px-2 py-0.5 rounded-full border font-medium ${patternCls}`}>
                        {item.pattern_type}
                      </span>
                      {item.degraded_mode && (
                        <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full border bg-amber-500/20 text-amber-300 border-amber-500/50 font-semibold">
                          <AlertTriangle className="w-3 h-3" />
                          DEGRADED ({item.feed_status})
                        </span>
                      )}
                      {item.review_required && (
                        <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full border bg-rose-500/15 text-rose-300 border-rose-500/40 font-semibold">
                          <Eye className="w-3 h-3" />
                          REVIEW REQUIRED
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="text-right shrink-0 space-y-1">
                  <div className="text-sm font-bold text-slate-100">
                    {(item.fusion_score * 100).toFixed(1)}
                    <span className="text-[11px] font-normal text-slate-400"> / 100</span>
                  </div>
                  <div>
                    <span className={`text-[11px] px-2 py-0.5 rounded-full border font-medium ${confCls}`}>
                      {item.confidence_label} ({Math.round(item.confidence * 100)}%)
                    </span>
                  </div>
                </div>
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
