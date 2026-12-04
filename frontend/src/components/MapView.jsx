import { useEffect, useMemo, useRef, useState } from "react";
import { LngLatBounds, Map as MlMap, Marker, NavigationControl, Popup, setWorkerUrl } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import { Box, Layers, LocateFixed, MessageSquare, Hospital, Map as MapIcon } from "lucide-react";
import { useData } from "../lib/store";
import { cause, severity } from "../lib/format";

// MapLibre 6 loads its tile worker as a separate module; let the bundler ship it as an asset.
setWorkerUrl(workerUrl);

// Offline / blocked basemap fallback: the data layers still render on a plain canvas.
const fallbackStyle = (light) => ({
  version: 8,
  glyphs: "https://tiles.stadiamaps.com/fonts/{fontstack}/{range}.pbf",
  sources: {},
  layers: [{ id: "bg", type: "background", paint: { "background-color": light ? "#e9eef5" : "#060b18" } }],
});
// colours drawn inside the WebGL canvas can't read CSS variables, so they are picked per theme
const INK = {
  dark: { selected: "#e6edf7", reportRing: "#050a17", site: "#f8fafc" },
  light: { selected: "#0f172a", reportRing: "#ffffff", site: "#ffffff" },
};

function hexagon(lat, lon, meters) {
  const dLat = meters / 111320;
  const dLon = meters / (111320 * Math.cos((lat * Math.PI) / 180));
  const ring = [];
  for (let i = 0; i <= 6; i++) {
    const a = (Math.PI / 3) * i + Math.PI / 6;
    ring.push([lon + dLon * Math.cos(a), lat + dLat * Math.sin(a)]);
  }
  return ring;
}

function buildGeo(mapData, queue) {
  const items = Object.fromEntries((queue?.items || []).map((i) => [i.dma_id, i]));
  const zones = [];
  for (const d of mapData?.dmas || []) {
    const it = items[d.dma_id];
    const pr = it?.priority ?? d.priority ?? 0;
    const sev = severity(pr);
    let ring = d.polygon && d.polygon.length >= 3 ? [...d.polygon] : null;
    if (ring && (ring[0][0] !== ring[ring.length - 1][0] || ring[0][1] !== ring[ring.length - 1][1])) ring.push(ring[0]);
    if (!ring) ring = hexagon(d.centroid_lat, d.centroid_lon, 420 + 360 * Math.sqrt((d.population_est || 30000) / 61000));
    zones.push({
      type: "Feature",
      id: zones.length + 1,
      properties: {
        dma_id: d.dma_id, name: d.name, priority: pr, rank: it?.rank ?? d.rank, color: sev.hex,
        height: 40 + Math.pow(pr / 100, 1.5) * 5600, review: !!it?.review_required, mode: it?.mode || d.mode,
        cause: it?.diagnosis ? cause(it.diagnosis.top).short : "",
      },
      geometry: { type: "Polygon", coordinates: [ring] },
    });
  }
  const point = (lon, lat, props) => ({ type: "Feature", properties: props, geometry: { type: "Point", coordinates: [lon, lat] } });
  const reports = (mapData?.reports || []).filter((r) => r.lat != null).map((r) => point(r.lon, r.lat, { id: r.report_id, channel: r.channel }));
  const sites = (mapData?.sites || []).filter((s) => s.lat != null).map((s) => point(s.lon, s.lat, { name: s.name, type: s.site_type }));
  return {
    zones: { type: "FeatureCollection", features: zones },
    reports: { type: "FeatureCollection", features: reports },
    sites: { type: "FeatureCollection", features: sites },
  };
}

export default function MapView({ selected, onSelect, className = "", compact = false }) {
  const { mapData, queue, uiConfig, theme } = useData();
  const light = theme === "light";
  const ink = INK[light ? "light" : "dark"];
  const box = useRef(null);
  const map = useRef(null);
  const markers = useRef({});
  const ready = useRef(false);
  const geoRef = useRef(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const [is3d, setIs3d] = useState(true);
  const [layers, setLayers] = useState({ reports: true, sites: true });
  const [basemapOk, setBasemapOk] = useState(true);

  const geo = useMemo(() => buildGeo(mapData, queue), [mapData, queue]);
  geoRef.current = geo;

  const fit = (animate = true) => {
    const m = map.current;
    const f = geoRef.current?.zones.features || [];
    if (!m || !f.length) return;
    const b = new LngLatBounds();
    f.forEach((z) => z.geometry.coordinates[0].forEach((c) => b.extend(c)));
    m.fitBounds(b, { padding: compact ? 50 : 90, pitch: is3d ? 52 : 0, bearing: is3d ? -18 : 0, duration: animate ? 1400 : 0, maxZoom: 13.2 });
  };

  // ---- create the map once the runtime config (basemap URL + key) is known
  useEffect(() => {
    if (!uiConfig || map.current) return;
    const { style_url, style_url_light, api_key } = uiConfig.map || {};
    const url = light ? style_url_light || style_url : style_url;
    const FALLBACK_STYLE = fallbackStyle(light);
    const style = url ? `${url}${api_key ? `?api_key=${encodeURIComponent(api_key)}` : ""}` : FALLBACK_STYLE;
    setBasemapOk(true);
    let m;
    try {
      m = new MlMap({
        container: box.current, style, center: [90.39, 23.77], zoom: 11.2, pitch: 52, bearing: -18,
        attributionControl: { compact: true }, maxPitch: 70,
      });
    } catch {
      setBasemapOk(false);
      return;
    }
    map.current = m;
    m.addControl(new NavigationControl({ visualizePitch: true }), "bottom-right");
    let loaded = false;
    const failTimer = setTimeout(() => {
      if (!loaded) { setBasemapOk(false); m.setStyle(FALLBACK_STYLE); }
    }, 9000);
    m.on("error", (e) => {
      if (!loaded && /style|Failed to fetch|401|403/i.test(String(e?.error?.message || ""))) {
        loaded = true; clearTimeout(failTimer); setBasemapOk(false); m.setStyle(FALLBACK_STYLE);
      }
    });
    m.on("style.load", () => {
      loaded = true;
      clearTimeout(failTimer);
      addLayers(m);
      ready.current = true;
      syncData();
      if (geoRef.current.zones.features.length) { framed.current = true; m.resize(); fit(false); }
      growColumns(m);
    });
    return () => {
      clearTimeout(failTimer); m.remove(); map.current = null; ready.current = false;
      markers.current = {}; framed.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [uiConfig, light]);

  function addLayers(m) {
    const g = geoRef.current;
    for (const [id, data] of Object.entries(g)) if (!m.getSource(id)) m.addSource(id, { type: "geojson", data });
    m.addLayer({ id: "zones-glow", type: "line", source: "zones", paint: { "line-color": ["get", "color"], "line-width": 10, "line-blur": 8, "line-opacity": 0.35 } });
    m.addLayer({
      id: "zones-3d", type: "fill-extrusion", source: "zones",
      paint: {
        "fill-extrusion-color": ["get", "color"],
        "fill-extrusion-height": 0,
        "fill-extrusion-base": 0,
        "fill-extrusion-opacity": 0.82,
        "fill-extrusion-vertical-gradient": true,
      },
    });
    m.addLayer({
      id: "zones-line", type: "line", source: "zones",
      paint: { "line-color": ["case", ["boolean", ["feature-state", "sel"], false], ink.selected, ["get", "color"]], "line-width": ["case", ["boolean", ["feature-state", "sel"], false], 3, 1.5] },
    });
    m.addLayer({ id: "reports-halo", type: "circle", source: "reports", paint: { "circle-radius": 11, "circle-color": "#22d3ee", "circle-opacity": 0.16, "circle-blur": 0.6 } });
    m.addLayer({ id: "reports", type: "circle", source: "reports", paint: { "circle-radius": 4, "circle-color": "#22d3ee", "circle-stroke-color": ink.reportRing, "circle-stroke-width": 2 } });
    m.addLayer({ id: "sites", type: "circle", source: "sites", paint: { "circle-radius": 5.5, "circle-color": ink.site, "circle-stroke-color": ["match", ["get", "type"], "hospital", "#dc3c3d", "clinic", "#f18a59", "#a78bfa"], "circle-stroke-width": 3 } });

    const pop = new Popup({ closeButton: false, closeOnClick: false, offset: 12 });
    m.on("mousemove", "zones-3d", (e) => {
      const p = e.features?.[0]?.properties;
      if (!p) return;
      m.getCanvas().style.cursor = "pointer";
      pop.setLngLat(e.lngLat).setHTML(
        `<div style="font-weight:700;margin-bottom:2px">${p.name}</div><div style="color:var(--color-fg-2)">#${p.rank} · priority ${Math.round(p.priority)}${p.cause ? ` · likely ${p.cause}` : ""}</div>`,
      ).addTo(m);
    });
    m.on("mouseleave", "zones-3d", () => { m.getCanvas().style.cursor = ""; pop.remove(); });
    m.on("click", "zones-3d", (e) => { const id = e.features?.[0]?.properties?.dma_id; if (id) onSelectRef.current?.(id); });
    for (const lyr of ["sites", "reports"]) {
      m.on("mouseenter", lyr, (e) => {
        const p = e.features?.[0]?.properties;
        m.getCanvas().style.cursor = "pointer";
        pop.setLngLat(e.lngLat).setHTML(lyr === "sites" ? `<b>${p.name}</b><div style="color:var(--color-fg-2);text-transform:capitalize">${p.type}</div>` : `<b>Citizen report</b><div style="color:var(--color-fg-2)">${p.channel}</div>`).addTo(m);
      });
      m.on("mouseleave", lyr, () => { m.getCanvas().style.cursor = ""; pop.remove(); });
    }
  }

  function growColumns(m) {
    const start = performance.now();
    const step = (t) => {
      if (!m.getLayer("zones-3d")) return;
      const k = Math.min(1, (t - start) / 1500);
      const e = 1 - Math.pow(1 - k, 3);
      m.setPaintProperty("zones-3d", "fill-extrusion-height", ["*", ["get", "height"], e]);
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function syncData() {
    const m = map.current;
    if (!m || !ready.current) return;
    const g = geoRef.current;
    for (const [id, data] of Object.entries(g)) m.getSource(id)?.setData(data);
    // HTML pins: rank number, pulse ring when a human check is needed
    const seen = new Set();
    for (const f of g.zones.features) {
      const p = f.properties;
      seen.add(p.dma_id);
      const ring = f.geometry.coordinates[0];
      const c = ring.slice(0, -1).reduce((a, x) => [a[0] + x[0] / (ring.length - 1), a[1] + x[1] / (ring.length - 1)], [0, 0]);
      let mk = markers.current[p.dma_id];
      if (!mk) {
        const el = document.createElement("div");
        el.className = "area-pin";
        el.innerHTML = `<div class="ring"></div><div class="core"></div>`;
        el.addEventListener("click", (ev) => { ev.stopPropagation(); onSelectRef.current?.(p.dma_id); });
        mk = new Marker({ element: el, anchor: "center" }).setLngLat(c).addTo(m);
        markers.current[p.dma_id] = mk;
      }
      const el = mk.getElement();
      mk.setLngLat(c);
      el.title = `${p.name} - #${p.rank}`;
      el.querySelector(".core").textContent = p.rank;
      el.querySelector(".core").style.background = p.color;
      const r = el.querySelector(".ring");
      r.style.background = p.color;
      r.style.display = p.review || p.priority >= 60 ? "block" : "none";
      el.classList.toggle("selected", p.dma_id === selected);
    }
    for (const id of Object.keys(markers.current)) if (!seen.has(id)) { markers.current[id].remove(); delete markers.current[id]; }
    g.zones.features.forEach((f) => m.setFeatureState({ source: "zones", id: f.id }, { sel: f.properties.dma_id === selected }));
  }

  useEffect(syncData, [geo, selected]);

  // frame all areas the first time data is available (style may load before or after the data)
  const framed = useRef(false);
  useEffect(() => {
    if (framed.current || !ready.current || !geo.zones.features.length) return;
    framed.current = true;
    map.current?.resize();
    fit(true);
  });

  useEffect(() => {
    const m = map.current;
    if (!m || !ready.current) return;
    m.setLayoutProperty("reports", "visibility", layers.reports ? "visible" : "none");
    m.setLayoutProperty("reports-halo", "visibility", layers.reports ? "visible" : "none");
    m.setLayoutProperty("sites", "visibility", layers.sites ? "visible" : "none");
  }, [layers]);

  useEffect(() => {
    const m = map.current;
    if (!m) return;
    m.easeTo({ pitch: is3d ? 52 : 0, bearing: is3d ? -18 : 0, duration: 900 });
  }, [is3d]);

  // fly to the selected area
  useEffect(() => {
    const m = map.current;
    const f = geo.zones.features.find((z) => z.properties.dma_id === selected);
    if (!m || !f || compact) return;
    const ring = f.geometry.coordinates[0];
    const c = ring.slice(0, -1).reduce((a, x) => [a[0] + x[0] / (ring.length - 1), a[1] + x[1] / (ring.length - 1)], [0, 0]);
    m.flyTo({ center: c, zoom: 13.6, pitch: is3d ? 58 : 0, duration: 1400, essential: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  const toggle = (k) => setLayers((l) => ({ ...l, [k]: !l[k] }));
  return (
    <div className={`relative overflow-hidden rounded-[1.1rem] border border-white/10 ${className}`}>
      <div ref={box} style={{ position: "absolute", inset: 0 }} />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-20 bg-gradient-to-b from-ink-900/70 to-transparent" />

      <div className="absolute left-3 top-3 flex flex-wrap gap-2">
        <MapBtn active={is3d} onClick={() => setIs3d((v) => !v)} icon={is3d ? Box : MapIcon} label={is3d ? "3D" : "2D"} />
        <MapBtn active={layers.reports} onClick={() => toggle("reports")} icon={MessageSquare} label="Reports" />
        <MapBtn active={layers.sites} onClick={() => toggle("sites")} icon={Hospital} label="Hospitals & schools" />
        <MapBtn onClick={() => fit(true)} icon={LocateFixed} label="All areas" />
      </div>

      <div className="absolute bottom-3 left-3 rounded-xl border border-white/10 bg-ink-850/85 px-3 py-2.5 text-[0.7rem] text-fg-2 backdrop-blur">
        <div className="mb-1.5 flex items-center gap-1.5 font-semibold uppercase tracking-wider text-fg-3"><Layers size={11} /> Column height = priority</div>
        <div className="flex flex-wrap gap-x-3 gap-y-1">
          {[["Critical", "#dc3c3d"], ["High", "#f18a59"], ["Medium", "#fbb315"], ["Low", "#0aac23"]].map(([l, c]) => (
            <span key={l} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-[3px]" style={{ background: c }} />{l}</span>
          ))}
          <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full border-2 border-ink-900 bg-cyan-400" />Report</span>
        </div>
        {!basemapOk && <div className="mt-1.5 text-amber-300">Street map unavailable - showing areas only</div>}
      </div>
    </div>
  );
}

function MapBtn({ active, onClick, icon: Icon, label }) {
  return (
    <button
      onClick={onClick}
      className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold backdrop-blur transition ${
        active ? "border-cyan-400/40 bg-cyan-400/15 text-cyan-100" : "border-white/10 bg-ink-850/80 text-fg-2 hover:text-fg"
      }`}
    >
      <Icon size={13} />
      {label}
    </button>
  );
}
