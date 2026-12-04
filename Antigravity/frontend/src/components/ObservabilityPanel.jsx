import { Activity, Radio, ShieldAlert } from 'lucide-react';

export default function ObservabilityPanel({ health, metrics, ingestErrors }) {
  const sensors = health?.pressure_feed_status?.sensors || [];
  const errors = ingestErrors?.errors || [];

  return (
    <div className="space-y-4">
      {/* Live Metrics Cards */}
      <section className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { label: 'Total Requests', value: metrics?.total_requests ?? 0 },
          { label: 'p50 / p95 Latency', value: `${metrics?.p50_latency_ms ?? 0} / ${metrics?.p95_latency_ms ?? 0} ms` },
          { label: 'Fusion Runs', value: metrics?.fusion_runs ?? 0 },
          { label: 'Open Cases', value: metrics?.open_cases ?? 0 },
          { label: 'API Error Count', value: metrics?.error_count ?? 0 },
          { label: 'Degraded DMAs', value: metrics?.degraded_dmas ?? 0 },
          { label: 'Ingest Rejections', value: metrics?.ingest_rejections ?? 0 },
          { label: 'Global Ingest', value: (health?.pressure_feed_status?.global_ingest_status || 'ok').toUpperCase() },
        ].map((card) => (
          <div
            key={card.label}
            className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5"
          >
            <div className="text-xs text-slate-400 flex items-center gap-1.5">
              <Activity className="w-3.5 h-3.5 text-sky-400" />
              {card.label}
            </div>
            <div className="mt-1.5 text-lg font-semibold text-slate-100">{card.value}</div>
          </div>
        ))}
      </section>

      {/* Per-Sensor Pressure Feed Status */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-1.5">
            <Radio className="w-4 h-4 text-sky-400" />
            Pressure Sensor Feed Health <code className="text-xs text-slate-400 font-mono">pressure_feed_status</code>
          </h2>
          <span className="text-xs text-slate-400">{sensors.length} tracked sensors</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-950/70 text-slate-400 uppercase text-[11px]">
              <tr>
                <th className="px-4 py-2.5">Sensor ID</th>
                <th className="px-4 py-2.5">DMA ID</th>
                <th className="px-4 py-2.5">Feed Status</th>
                <th className="px-4 py-2.5">Last Live At (UTC)</th>
                <th className="px-4 py-2.5">Global Ingest</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80 text-slate-200">
              {sensors.map((s) => (
                <tr key={s.sensor_id}>
                  <td className="px-4 py-2.5 font-mono">{s.sensor_id}</td>
                  <td className="px-4 py-2.5 font-semibold">{s.dma_id}</td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`px-2 py-0.5 rounded-full text-[11px] font-semibold uppercase border ${
                        s.feed_status === 'live'
                          ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                          : s.feed_status === 'stale'
                          ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                          : 'bg-rose-500/15 text-rose-300 border-rose-500/40'
                      }`}
                    >
                      {s.feed_status}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-slate-300">{s.last_live_at}</td>
                  <td className="px-4 py-2.5 uppercase text-slate-300">{s.global_ingest_status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Rejected Ingest Errors Table */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-1.5">
            <ShieldAlert className="w-4 h-4 text-rose-400" />
            Rejected Ingest Logs <code className="text-xs text-slate-400 font-mono">GET /api/ingest/errors</code>
          </h2>
          <span className="text-xs text-slate-400">Total logged: {ingestErrors?.total ?? 0}</span>
        </div>
        {errors.length === 0 ? (
          <div className="p-4 text-xs text-slate-400">
            No ingest rejections logged. Click <strong>Test Invalid Ingest</strong> in the top command bar to verify all 6 schema/FK rejection rules.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-950/70 text-slate-400 uppercase text-[11px]">
                <tr>
                  <th className="px-4 py-2.5">ID</th>
                  <th className="px-4 py-2.5">Source File</th>
                  <th className="px-4 py-2.5">Row</th>
                  <th className="px-4 py-2.5">Entity</th>
                  <th className="px-4 py-2.5">Rejection Reason</th>
                  <th className="px-4 py-2.5">Logged At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80 text-slate-200">
                {errors.map((err) => (
                  <tr key={err.error_id}>
                    <td className="px-4 py-2.5 font-mono text-slate-400">#{err.error_id}</td>
                    <td className="px-4 py-2.5 font-mono">{err.source_file}</td>
                    <td className="px-4 py-2.5 font-mono">{err.row_number ?? '-'}</td>
                    <td className="px-4 py-2.5">{err.entity_type}</td>
                    <td className="px-4 py-2.5 text-rose-300">{err.reason}</td>
                    <td className="px-4 py-2.5 font-mono text-slate-400">{err.created_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
