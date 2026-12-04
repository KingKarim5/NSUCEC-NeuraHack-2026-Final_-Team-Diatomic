import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Droplets,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Sliders,
} from 'lucide-react';

const ROLES = [
  { id: 'temporal', label: 'Temporal' },
  { id: 'hydraulic', label: 'Hydraulic' },
  { id: 'reports_nlp', label: 'Reports NLP' },
  { id: 'ranker', label: 'Ranker' },
];

export default function TopCommandBar({
  health,
  metrics,
  activeScenario,
  disabledRoles,
  busyAction,
  onReplay,
  onToggleRole,
  onRefresh,
}) {
  const isDegraded = health?.status === 'degraded';

  return (
    <header className="border-b border-slate-800 bg-slate-900/95 backdrop-blur sticky top-0 z-30">
      <div className="max-w-[1600px] mx-auto px-4 py-3 space-y-3">
        {/* Row 1: Title, Health Badge, Scenario Pill, Live Metrics */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-lg bg-sky-500/15 border border-sky-500/30 flex items-center justify-center text-sky-400">
              <Droplets className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-slate-100 leading-tight">
                Water Loss &amp; Leak Prioritization Command Platform
              </h1>
              <p className="text-xs text-slate-400">
                NeuraHack 2026 · Team Diatomic · Operator Command Center
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* System Health Badge */}
            <div
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border ${
                isDegraded
                  ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                  : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
              }`}
            >
              {isDegraded ? (
                <AlertTriangle className="w-3.5 h-3.5" />
              ) : (
                <CheckCircle2 className="w-3.5 h-3.5" />
              )}
              <span>SYSTEM {isDegraded ? 'DEGRADED' : 'OK'}</span>
            </div>

            {/* Active Scenario Pill */}
            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-sky-500/10 text-sky-300 border border-sky-500/30">
              <span>Scenario:</span>
              <span className="uppercase font-semibold">{activeScenario || 'baseline'}</span>
            </div>

            {/* Live /metrics Mini-Stats */}
            <div className="hidden md:flex items-center gap-3 px-3 py-1 rounded-lg bg-slate-950/80 border border-slate-800 text-xs text-slate-300">
              <span className="inline-flex items-center gap-1">
                <Activity className="w-3.5 h-3.5 text-sky-400" />
                p95: <strong className="text-slate-100">{metrics?.p95_latency_ms ?? 0} ms</strong>
              </span>
              <span className="text-slate-700">|</span>
              <span>
                Degraded DMAs:{' '}
                <strong
                  className={
                    (metrics?.degraded_dmas ?? 0) > 0 ? 'text-amber-300' : 'text-emerald-300'
                  }
                >
                  {metrics?.degraded_dmas ?? 0}
                </strong>
              </span>
              <span className="text-slate-700">|</span>
              <span>
                Ingest Rejects:{' '}
                <strong
                  className={
                    (metrics?.ingest_rejections ?? 0) > 0 ? 'text-rose-300' : 'text-slate-100'
                  }
                >
                  {metrics?.ingest_rejections ?? 0}
                </strong>
              </span>
            </div>

            <button
              onClick={onRefresh}
              disabled={Boolean(busyAction)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition disabled:opacity-50"
              title="Refresh data"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busyAction === 'refresh' ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        </div>

        {/* Row 2: Scenario Replay Controls + Resilience Simulator */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800/80">
          {/* Scenario Replay Buttons */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold mr-1">
              Replay:
            </span>
            <button
              onClick={() => onReplay('reset')}
              disabled={Boolean(busyAction)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition disabled:opacity-50"
            >
              <RotateCcw className="w-3 h-3" />
              Reset Baseline
            </button>

            {/* Primary Demo Buttons: B & C */}
            <button
              onClick={() => onReplay('b', true)}
              disabled={Boolean(busyAction)}
              className="px-2.5 py-1 rounded-md text-xs font-semibold bg-sky-600 hover:bg-sky-500 text-white shadow-sm transition disabled:opacity-50"
            >
              Scenario B · Report Flood
            </button>
            <button
              onClick={() => onReplay('c', true)}
              disabled={Boolean(busyAction)}
              className="px-2.5 py-1 rounded-md text-xs font-semibold bg-amber-600 hover:bg-amber-500 text-white shadow-sm transition disabled:opacity-50"
            >
              Scenario C · Stale Pressure
            </button>

            {/* Compact Secondary Scenarios: A, D, E, Invalid Ingest */}
            <button
              onClick={() => onReplay('a', true)}
              disabled={Boolean(busyAction)}
              className="px-2 py-1 rounded-md text-xs font-medium bg-slate-800/90 hover:bg-slate-700 text-slate-300 border border-slate-700/80 transition disabled:opacity-50"
            >
              A · Billing
            </button>
            <button
              onClick={() => onReplay('d', true)}
              disabled={Boolean(busyAction)}
              className="px-2 py-1 rounded-md text-xs font-medium bg-slate-800/90 hover:bg-slate-700 text-slate-300 border border-slate-700/80 transition disabled:opacity-50"
            >
              D · Combined
            </button>
            <button
              onClick={() => onReplay('e', true)}
              disabled={Boolean(busyAction)}
              className="px-2 py-1 rounded-md text-xs font-medium bg-slate-800/90 hover:bg-slate-700 text-slate-300 border border-slate-700/80 transition disabled:opacity-50"
            >
              E · Closure
            </button>
            <button
              onClick={() => onReplay('invalid_ingest', false)}
              disabled={Boolean(busyAction)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/40 transition disabled:opacity-50"
            >
              <ShieldAlert className="w-3 h-3" />
              Test Invalid Ingest
            </button>
          </div>

          {/* Resilience Role Toggles */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
              <Sliders className="w-3 h-3" />
              Roles:
            </span>
            {ROLES.map((r) => {
              const isOff = disabledRoles.includes(r.id);
              return (
                <button
                  key={r.id}
                  onClick={() => onToggleRole(r.id, isOff)}
                  disabled={Boolean(busyAction)}
                  className={`inline-flex items-center gap-1.5 px-2 py-1 rounded-md text-xs font-medium border transition disabled:opacity-50 ${
                    isOff
                      ? 'bg-rose-500/15 text-rose-300 border-rose-500/40'
                      : 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30 hover:bg-emerald-500/20'
                  }`}
                  title={`Click to ${isOff ? 'enable' : 'disable'} ${r.label} role`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${isOff ? 'bg-rose-400' : 'bg-emerald-400'}`}
                  />
                  {r.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </header>
  );
}
