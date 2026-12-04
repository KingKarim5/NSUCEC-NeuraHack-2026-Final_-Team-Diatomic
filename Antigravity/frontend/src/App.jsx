import { useCallback, useEffect, useState } from 'react';
import { Activity, AlertCircle, LayoutList, Map as MapIcon } from 'lucide-react';
import { api } from './api';
import TopCommandBar from './components/TopCommandBar';
import PriorityQueue from './components/PriorityQueue';
import EvidenceDrawer from './components/EvidenceDrawer';
import OperationsMap from './components/OperationsMap';
import ObservabilityPanel from './components/ObservabilityPanel';

const TABS = [
  { id: 'queue', label: 'Priority Queue & Explainability', icon: LayoutList },
  { id: 'map', label: 'Operations Map', icon: MapIcon },
  { id: 'observability', label: 'Observability & Ingest Logs', icon: Activity },
];

export default function App() {
  const [activeTab, setActiveTab] = useState('queue');
  const [health, setHealth] = useState(null);
  const [metrics, setMetrics] = useState(null);
  const [queueData, setQueueData] = useState({ metadata: {}, queue: [] });
  const [selectedDmaId, setSelectedDmaId] = useState(null);
  const [dmaDetail, setDmaDetail] = useState(null);
  const [mapData, setMapData] = useState(null);
  const [crews, setCrews] = useState([]);
  const [cases, setCases] = useState([]);
  const [ingestErrors, setIngestErrors] = useState({ total: 0, errors: [] });
  const [busyAction, setBusyAction] = useState('');
  const [errorBanner, setErrorBanner] = useState('');
  const [toast, setToast] = useState('');

  const loadAll = useCallback(async (preferredDmaId = null) => {
    setErrorBanner('');
    try {
      const [h, m, q, mp, cr, cs, errs] = await Promise.all([
        api.getHealth(),
        api.getMetrics(),
        api.getQueue(),
        api.getMap(),
        api.getCrews(),
        api.getCases(),
        api.getIngestErrors(),
      ]);
      setHealth(h);
      setMetrics(m);
      setQueueData(q);
      setMapData(mp);
      setCrews(cr.crews || []);
      setCases(cs.cases || []);
      setIngestErrors(errs);

      const nextDma =
        preferredDmaId || selectedDmaId || (q.queue && q.queue[0]?.dma_id) || null;
      if (nextDma) {
        setSelectedDmaId(nextDma);
        const detail = await api.getDmaDetail(nextDma);
        setDmaDetail(detail);
      }
    } catch (err) {
      setErrorBanner(`Backend API unreachable (${api.baseUrl}): ${err.message}`);
    }
  }, [selectedDmaId]);

  useEffect(() => {
    loadAll();
  }, []);

  async function handleSelectDma(dmaId) {
    setSelectedDmaId(dmaId);
    try {
      const detail = await api.getDmaDetail(dmaId);
      setDmaDetail(detail);
    } catch (err) {
      setErrorBanner(err.message);
    }
  }

  async function handleReplay(scenarioId, resetFirst = false) {
    setBusyAction(scenarioId);
    setToast('');
    try {
      await api.replayScenario(scenarioId, resetFirst);
      const focusDma =
        scenarioId === 'b'
          ? 'DMA-DHN-003'
          : scenarioId === 'c'
          ? 'DMA-GUL-014'
          : scenarioId === 'a'
          ? 'DMA-JTR-002'
          : scenarioId === 'd'
          ? 'DMA-MDP-007'
          : scenarioId === 'e'
          ? 'DMA-GUL-014'
          : null;
      await loadAll(focusDma);
      if (scenarioId === 'invalid_ingest') {
        setActiveTab('observability');
        setToast('Invalid ingest test executed — 6 rejected rows logged below.');
      } else {
        setToast(`Replayed "${scenarioId.toUpperCase()}" successfully.`);
      }
    } catch (err) {
      setErrorBanner(err.message);
    } finally {
      setBusyAction('');
    }
  }

  async function handleToggleRole(role, enabled) {
    setBusyAction(`role-${role}`);
    try {
      await api.toggleRole(role, enabled);
      await loadAll(selectedDmaId);
      setToast(`Role "${role}" ${enabled ? 'enabled' : 'disabled (fallback active)'}.`);
    } catch (err) {
      setErrorBanner(err.message);
    } finally {
      setBusyAction('');
    }
  }

  async function handleRefresh() {
    setBusyAction('refresh');
    try {
      await loadAll(selectedDmaId);
    } finally {
      setBusyAction('');
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <TopCommandBar
        health={health}
        metrics={metrics}
        activeScenario={queueData?.metadata?.active_scenario || health?.active_scenario}
        disabledRoles={queueData?.metadata?.disabled_roles || health?.disabled_roles || []}
        busyAction={busyAction}
        onReplay={handleReplay}
        onToggleRole={handleToggleRole}
        onRefresh={handleRefresh}
      />

      <main className="max-w-[1600px] w-full mx-auto px-4 py-4 space-y-4 flex-1">
        {errorBanner && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200 flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
            <span>{errorBanner}</span>
          </div>
        )}

        {toast && (
          <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 px-4 py-2 text-xs text-sky-200 flex items-center justify-between">
            <span>{toast}</span>
            <button onClick={() => setToast('')} className="text-sky-300 hover:text-white">
              Dismiss
            </button>
          </div>
        )}

        {/* Navigation Tabs */}
        <nav className="flex flex-wrap items-center gap-2 border-b border-slate-800 pb-2">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold transition ${
                  active
                    ? 'bg-sky-600 text-white shadow-sm'
                    : 'bg-slate-900 text-slate-300 hover:bg-slate-800 border border-slate-800'
                }`}
              >
                <Icon className="w-4 h-4" />
                {tab.label}
              </button>
            );
          })}
        </nav>

        {/* Tab 1: Priority Queue & Explainability */}
        {activeTab === 'queue' && (
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
            <div className="xl:col-span-5">
              <PriorityQueue
                queue={queueData.queue || []}
                metadata={queueData.metadata}
                selectedDmaId={selectedDmaId}
                onSelectDma={handleSelectDma}
              />
            </div>
            <div className="xl:col-span-7">
              <EvidenceDrawer
                dmaDetail={dmaDetail}
                crews={crews}
                cases={cases}
                onCaseChanged={() => loadAll(selectedDmaId)}
              />
            </div>
          </div>
        )}

        {/* Tab 2: Operations Map */}
        {activeTab === 'map' && (
          <OperationsMap
            mapData={mapData}
            selectedDmaId={selectedDmaId}
            onSelectDma={handleSelectDma}
          />
        )}

        {/* Tab 3: Observability & Ingest Logs */}
        {activeTab === 'observability' && (
          <ObservabilityPanel
            health={health}
            metrics={metrics}
            ingestErrors={ingestErrors}
          />
        )}
      </main>
    </div>
  );
}
