import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { AlertTriangle, MapPin } from 'lucide-react';

function dmaColor(props) {
  if (props.degraded_mode) return '#f59e0b';
  if (props.pattern_type === 'physical_leak' || props.pattern_type === 'multi_cause_heat_and_leak') {
    return '#f43f5e';
  }
  if (props.pattern_type === 'report_driven_verification_first') return '#38bdf8';
  if (props.pattern_type === 'billing_batch_artifact') return '#a855f7';
  return '#10b981';
}

export default function OperationsMap({ mapData, selectedDmaId, onSelectDma }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layerGroupRef = useRef(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [23.775, 90.39],
      zoom: 12,
      zoomControl: true,
    });

    L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
      attribution: '&copy; OpenStreetMap &copy; CARTO',
      maxZoom: 19,
    }).addTo(map);

    layerGroupRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    const timer = setTimeout(() => map.invalidateSize(), 100);

    return () => {
      clearTimeout(timer);
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  useEffect(() => {
    const group = layerGroupRef.current;
    const map = mapRef.current;
    if (!group || !map || !mapData?.features) return;

    group.clearLayers();

    mapData.features.forEach((feature) => {
      const props = feature.properties || {};

      if (props.feature_kind === 'dma_polygon' && feature.geometry?.type === 'Polygon') {
        const ring = feature.geometry.coordinates[0].map(([lon, lat]) => [lat, lon]);
        const color = dmaColor(props);
        const isSelected = props.dma_id === selectedDmaId;
        const poly = L.polygon(ring, {
          color,
          weight: isSelected ? 3 : 2,
          fillColor: color,
          fillOpacity: isSelected ? 0.42 : 0.25,
          dashArray: props.degraded_mode ? '6 4' : undefined,
        });
        poly.bindTooltip(
          `<strong>#${props.rank} ${props.dma_id}</strong><br/>${props.name}<br/>${props.pattern_type} · ${props.confidence_label}${
            props.degraded_mode ? ' · DEGRADED' : ''
          }`,
          { sticky: true }
        );
        poly.on('click', () => onSelectDma(props.dma_id));
        poly.addTo(group);
      } else if (props.feature_kind === 'dma_centroid' && feature.geometry?.type === 'Point') {
        const [lon, lat] = feature.geometry.coordinates;
        const color = dmaColor(props);
        const isSelected = props.dma_id === selectedDmaId;
        const marker = L.circleMarker([lat, lon], {
          radius: isSelected ? 12 : 9,
          color: '#0f172a',
          weight: 2,
          fillColor: color,
          fillOpacity: 0.9,
        });
        marker.bindTooltip(
          `<strong>#${props.rank} ${props.dma_id}</strong> (Centroid)<br/>${props.name}<br/>${props.pattern_type} · ${props.confidence_label}`,
          { direction: 'top' }
        );
        marker.on('click', () => onSelectDma(props.dma_id));
        marker.addTo(group);
      } else if (props.feature_kind === 'critical_site' && feature.geometry?.type === 'Point') {
        const [lon, lat] = feature.geometry.coordinates;
        const pinColor =
          props.site_type === 'hospital'
            ? '#ef4444'
            : props.site_type === 'clinic'
            ? '#ec4899'
            : '#eab308';
        const siteMarker = L.circleMarker([lat, lon], {
          radius: 5,
          color: '#ffffff',
          weight: 1.5,
          fillColor: pinColor,
          fillOpacity: 1,
        });
        siteMarker.bindTooltip(
          `<strong>${props.name}</strong><br/>Type: ${props.site_type} · DMA: ${props.dma_id}`,
          { direction: 'top' }
        );
        siteMarker.addTo(group);
      }
    });
  }, [mapData, selectedDmaId, onSelectDma]);

  const selectedFeature = mapData?.features?.find(
    (f) => f.properties?.dma_id === selectedDmaId && f.properties?.feature_kind !== 'critical_site'
  );

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-1.5">
            <MapPin className="w-4 h-4 text-sky-400" />
            Operations Map (Polygons, Centroids &amp; Critical Sites)
          </h2>
          <p className="text-xs text-slate-400">
            Polygons: {mapData?.metadata?.polygon_dma_count ?? 0} · Centroids:{' '}
            {mapData?.metadata?.centroid_only_dma_count ?? 0} · Critical Sites:{' '}
            {mapData?.metadata?.critical_site_count ?? 0}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-300">
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-rose-500" /> Physical Leak
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500" /> Degraded
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-sky-400" /> Verification First
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" /> Normal
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-pink-500 border border-white" /> Critical Site
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-4">
        <div className="lg:col-span-3 h-[540px] relative">
          <div ref={containerRef} className="w-full h-full z-10" />
        </div>

        <aside className="border-t lg:border-t-0 lg:border-l border-slate-800 p-4 space-y-3 bg-slate-950/60">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Selected DMA
          </h3>
          {selectedFeature ? (
            <div className="space-y-2 text-xs">
              <div className="text-sm font-semibold text-slate-100">
                #{selectedFeature.properties.rank} · {selectedFeature.properties.dma_id}
              </div>
              <div className="text-slate-400">{selectedFeature.properties.name}</div>
              <div className="pt-2 space-y-1.5 border-t border-slate-800">
                <div className="flex justify-between">
                  <span className="text-slate-400">Geometry:</span>
                  <span className="text-slate-200">{selectedFeature.properties.feature_kind}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Pattern:</span>
                  <span className="text-sky-300 font-medium">
                    {selectedFeature.properties.pattern_type}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Fusion Score:</span>
                  <span className="text-slate-100 font-semibold">
                    {((selectedFeature.properties.fusion_score || 0) * 100).toFixed(1)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Confidence:</span>
                  <span className="text-slate-100 uppercase">
                    {selectedFeature.properties.confidence_label} (
                    {Math.round((selectedFeature.properties.confidence || 0) * 100)}%)
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Feed Status:</span>
                  <span className="text-slate-100">{selectedFeature.properties.feed_status}</span>
                </div>
              </div>
              {selectedFeature.properties.degraded_mode && (
                <div className="rounded bg-amber-500/15 border border-amber-500/40 p-2 text-amber-200 flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                  <span>Degraded telemetry — verify before dispatch.</span>
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-slate-500">
              Click any DMA polygon or centroid marker on the map to inspect its live status.
            </p>
          )}
        </aside>
      </div>
    </section>
  );
}
