// NRW Command operator UI - vanilla JS with Leaflet map + automatic offline SVG fallback.
const S = { queue: null, sel: null, detail: null, map: null, lmap: null, llayer: null, fitted: false };
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pct = (x) => (x == null ? "-" : (x * 100).toFixed(0) + "%");
const prioColor = (p) => (p >= 50 ? "#e5484d" : p >= 25 ? "#f5a524" : "#30a46c");
const shortDma = (id) => (id && id.startsWith("DMA-") ? id.slice(4) : String(id || ""));
const MODE = { normal: "normal", verification_first: "verification-first", degraded: "DEGRADED", artifact_review: "artifact review", fallback: "FALLBACK" };

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw Object.assign(new Error((data && data.error) || r.statusText), { status: r.status, data });
  return data;
}
const actor = () => ({ actor: $("actorName").value.trim(), actor_role: $("actorRole").value });

// ---------------------------------------------------------------- tabs
document.querySelectorAll("nav button").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll("nav button").forEach((x) => x.classList.remove("active"));
    document.querySelectorAll(".tab").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    $("tab-" + b.dataset.tab).classList.add("active");
    ({ cases: loadCases, ingest: loadIngest, system: loadSystem })[b.dataset.tab]?.();
  })
);

// ---------------------------------------------------------------- queue
async function loadQueue() {
  try {
    S.queue = await api("/api/queue");
  } catch (e) {
    $("banners").innerHTML = `<div class="banner red">API unreachable: ${esc(e.message)} - showing last data</div>`;
    return;
  }
  const q = S.queue;
  $("asof").textContent = q.as_of;
  $("asofLocal").textContent = "(" + q.as_of_local + ")";
  $("policy").textContent = `${q.policy_version} · app ${q.app_version}`;
  const ip = $("ingestPill");
  ip.textContent = "ingest " + q.global_ingest_status;
  ip.className = "pill " + q.global_ingest_status;
  $("queueMeta").textContent = `${q.items.length} DMAs · ${q.review_required_count} need human review · computed in ${q.compute_ms} ms`;
  renderBanners(q);
  renderQueue(q);
  renderCrews(q);
  loadMap();
  if (!S.sel && q.items.length) selectDma(q.items[0].dma_id);
  else if (S.sel) selectDma(S.sel, true);
}

function renderBanners(q) {
  const b = [];
  if (q.served_from_cache) b.push(`<div class="banner red">Database unavailable - showing cached snapshot from ${esc(q.generated_at)}. Read-only: case actions are disabled.</div>`);
  if (q.fallback) b.push(`<div class="banner red">Fusion/model service unavailable - FALLBACK rule ranker in use. Every item needs manual review.</div>`);
  const failed = Object.keys(q.failed_roles || {});
  if (failed.length && !q.fallback) b.push(`<div class="banner amber">Intelligence role down: ${failed.join(", ")} - ranking fused from the remaining roles; confidence capped.</div>`);
  if (q.degraded_dmas.length) b.push(`<div class="banner purple">Degraded mode for ${q.degraded_dmas.join(", ")}: pressure feed stale/offline - last known values used, confidence capped, no high certainty shown.</div>`);
  $("banners").innerHTML = b.join("");
}

function facBars(f) {
  if (!f.temporal) return `<span class="muted">fallback</span>`;
  const col = { temporal: "#3e9bf5", hydraulic: "#a78bfa", reports: "#f5a524", impact: "#30a46c" };
  return `<div class="fac">${["temporal", "hydraulic", "reports", "impact"].map((k) => {
    const x = f[k];
    const t = `${k}: score ${x.score} · conf ${x.confidence} · +${x.contribution} pts${x.available ? "" : " (ROLE DOWN)"}`;
    return `<div title="${t}"><i style="height:${Math.max(2, x.score * 26)}px;background:${x.available ? col[k] : "#555"};opacity:${0.35 + 0.65 * x.confidence}"></i></div>`;
  }).join("")}</div>`;
}

function renderQueue(q) {
  $("queueBody").innerHTML = q.items.map((it) => {
    const d = it.dispatch || {};
    const crew = d.suggested_crew ? `→ ${esc(d.suggested_crew.crew_id)}` : `<span class="muted">${esc(d.status || "")}</span>`;
    const c = it.case;
    return `<tr data-dma="${it.dma_id}" class="${S.sel === it.dma_id ? "sel" : ""}">
      <td>${it.rank}</td>
      <td><b>${it.dma_id}</b><br><small class="muted">${esc(it.name)}</small></td>
      <td><span class="prio" style="color:${prioColor(it.priority)}">${it.priority.toFixed(0)}</span>
          <div class="bar"><i style="width:${it.priority}%;background:${prioColor(it.priority)}"></i></div></td>
      <td><span class="conf-${it.confidence_label}">${it.confidence.toFixed(2)} ${it.confidence_label}</span>
          ${it.review_required ? '<br><span class="flag" title="' + esc(it.review_reasons.join("; ")) + '">⚑ review</span>' : ""}
          <br><span class="badge b-${it.mode}">${MODE[it.mode]}</span></td>
      <td>${facBars(it.factors)}</td>
      <td>${esc(it.headline)}</td>
      <td><small>${esc(it.next_step.action)}</small><br>${crew}</td>
      <td>${c ? `<b>${c.case_id}</b><br><small>${c.status}${c.assigned_to ? " · " + esc(c.assigned_to) : ""}</small>` : '<small class="muted">-</small>'}</td>
    </tr>`;
  }).join("");
  document.querySelectorAll("#queueBody tr").forEach((tr) => tr.addEventListener("click", () => selectDma(tr.dataset.dma)));
}

function renderCrews(q) {
  $("crewTable").innerHTML = `<tr><th>Crew</th><th>Type</th><th>Status</th><th>On shift</th><th>Capacity left</th><th>Shift (UTC)</th></tr>` +
    q.crews.map((c) => `<tr><td>${c.crew_id} <small class="muted">${esc(c.crew_name)}</small></td><td>${c.crew_type}</td><td>${c.status}</td>
      <td>${c.on_shift ? "yes" : "no"}</td><td>${c.capacity_left}</td><td><small>${c.shift}</small></td></tr>`).join("");
}

// ---------------------------------------------------------------- map
async function loadMap() {
  const m = await api("/api/map").catch(() => null);
  if (!m) return;
  S.map = m;
  const polyCount = m.dmas.filter((d) => d.polygon).length;
  const meta = $("mapMeta");
  if (meta) {
    meta.textContent = m.dmas.length
      ? `(${polyCount} of ${m.dmas.length} DMAs have polygons · ${m.sites.length} critical sites · ${m.reports.length} geo reports)`
      : "(cached read-only mode - map geometry unavailable while DB is down)";
  }
  const lbox = $("leafletMap"), sbox = $("map");
  if (!m.dmas.length) {
    if (lbox) lbox.style.display = "none";
    if (sbox) {
      sbox.style.display = "block";
      sbox.innerHTML = `<text x="300" y="190" fill="#8a9bab" font-size="13" text-anchor="middle">Map unavailable while database is offline (cached queue active)</text>`;
    }
    return;
  }
  if (window.L && lbox) {
    lbox.style.display = "block";
    if (sbox) sbox.style.display = "none";
    if (!S.lmap) {
      S.lmap = L.map(lbox, { zoomControl: true, attributionControl: true });
      L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
        maxZoom: 18,
        attribution: "&copy; OpenStreetMap &copy; CARTO",
      }).addTo(S.lmap);
      S.llayer = L.layerGroup().addTo(S.lmap);
    }
    S.llayer.clearLayers();
    const bounds = [];
    for (const d of m.dmas) {
      const col = prioColor(d.priority || 0);
      const deg = d.mode === "degraded";
      if (d.polygon) {
        const latlngs = d.polygon.map((p) => [p[1], p[0]]);
        latlngs.forEach((pt) => bounds.push(pt));
        const poly = L.polygon(latlngs, {
          color: deg ? "#a78bfa" : col,
          weight: deg ? 2.5 : 1.5,
          dashArray: deg ? "6 4" : null,
          fillColor: col,
          fillOpacity: 0.2,
        }).addTo(S.llayer);
        poly.on("click", () => selectDma(d.dma_id));
      }
      if (d.centroid_lat != null && d.centroid_lon != null) {
        bounds.push([d.centroid_lat, d.centroid_lon]);
        const r = 8 + Math.sqrt((d.population_est || 1) / 1000) * 1.4;
        const cm = L.circleMarker([d.centroid_lat, d.centroid_lon], {
          radius: r,
          fillColor: col,
          fillOpacity: 0.6,
          color: deg ? "#a78bfa" : S.sel === d.dma_id ? "#ffffff" : "#0c141c",
          weight: deg || S.sel === d.dma_id ? 3 : 1.5,
          dashArray: deg ? "4 3" : null,
        }).addTo(S.llayer);
        cm.bindTooltip(`#${d.rank ?? "-"} ${shortDma(d.dma_id)} (${(d.priority ?? 0).toFixed(0)})`, { direction: "top" });
        cm.on("click", () => selectDma(d.dma_id));
      }
    }
    for (const s of m.sites) {
      if (s.lat != null && s.lon != null) {
        bounds.push([s.lat, s.lon]);
        L.circleMarker([s.lat, s.lon], { radius: 4.5, fillColor: "#ffffff", fillOpacity: 0.95, color: "#0b121a", weight: 1 })
          .bindTooltip(`${s.name} (${s.site_type})`)
          .addTo(S.llayer);
      }
    }
    for (const r of m.reports) {
      if (r.lat != null && r.lon != null) {
        L.circleMarker([r.lat, r.lon], { radius: 3, fillColor: "#f5a524", fillOpacity: 0.9, color: "#0b121a", weight: 0.8 })
          .bindTooltip(`${r.report_id} (${r.channel})`)
          .addTo(S.llayer);
      }
    }
    if (!S.fitted && bounds.length) {
      S.lmap.fitBounds(bounds, { padding: [24, 24] });
      S.fitted = true;
    }
    setTimeout(() => S.lmap?.invalidateSize(), 50);
    return;
  }
  // Offline fallback SVG map
  if (lbox) lbox.style.display = "none";
  if (sbox) sbox.style.display = "block";
  const pts = m.dmas.map((d) => [d.centroid_lon, d.centroid_lat]);
  const lons = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...lons) - 0.012, Math.max(...lons) + 0.012, Math.min(...lats) - 0.01, Math.max(...lats) + 0.01];
  const W = 600, H = 380;
  const sc = Math.min(W / (x1 - x0), H / (y1 - y0));
  const X = (lon) => (lon - x0) * sc + (W - (x1 - x0) * sc) / 2;
  const Y = (lat) => H - ((lat - y0) * sc + (H - (y1 - y0) * sc) / 2);
  let svg = "";
  for (const d of m.dmas) if (d.polygon) svg += `<polygon points="${d.polygon.map((p) => X(p[0]) + "," + Y(p[1])).join(" ")}" fill="${prioColor(d.priority || 0)}" fill-opacity=".18" stroke="${d.mode === "degraded" ? "#a78bfa" : prioColor(d.priority || 0)}" stroke-width="1.2" ${d.mode === "degraded" ? 'stroke-dasharray="5 3"' : ""}/>`;
  for (const d of m.dmas) {
    const r = 9 + Math.sqrt((d.population_est || 1) / 1000) * 1.6;
    const deg = d.mode === "degraded";
    svg += `<g class="dmapt" data-dma="${d.dma_id}" style="cursor:pointer">
      <circle cx="${X(d.centroid_lon)}" cy="${Y(d.centroid_lat)}" r="${r}" fill="${prioColor(d.priority || 0)}" fill-opacity=".55"
        stroke="${deg ? "#a78bfa" : S.sel === d.dma_id ? "#fff" : "#0c141c"}" stroke-width="${deg || S.sel === d.dma_id ? 3 : 1}" ${deg ? 'stroke-dasharray="4 3"' : ""}/>
      <text x="${X(d.centroid_lon)}" y="${Y(d.centroid_lat) - r - 4}" fill="#dbe5ee" font-size="10" text-anchor="middle">#${d.rank} ${esc(shortDma(d.dma_id))}</text></g>`;
  }
  for (const s of m.sites) svg += `<rect x="${X(s.lon) - 3}" y="${Y(s.lat) - 3}" width="6" height="6" fill="#fff"><title>${esc(s.name)} (${s.site_type})</title></rect>`;
  for (const r of m.reports) svg += `<circle cx="${X(r.lon)}" cy="${Y(r.lat)}" r="2.2" fill="#f5a524"><title>${r.report_id} ${r.channel}</title></circle>`;
  $("map").innerHTML = svg;
  document.querySelectorAll("#map .dmapt").forEach((g) => g.addEventListener("click", () => selectDma(g.dataset.dma)));
}

// ---------------------------------------------------------------- detail
async function selectDma(dma, quiet) {
  S.sel = dma;
  document.querySelectorAll("#queueBody tr").forEach((tr) => tr.classList.toggle("sel", tr.dataset.dma === dma));
  try {
    S.detail = await api("/api/dma/" + dma);
  } catch (e) {
    if (!quiet) $("detail").innerHTML = `<p class="down">${esc(e.message)}</p>`;
    return;
  }
  renderDetail(S.detail);
}

function chart(series, tf) {
  if (!series || !series.length) return "";
  const W = 520, H = 150, P = 28;
  const ys = series.map((r) => r.nf);
  const lo = Math.min(...ys) * 0.95, hi = Math.max(...ys) * 1.05;
  const X = (i) => P + (i * (W - P - 6)) / Math.max(1, series.length - 1);
  const Y = (v) => H - 18 - ((v - lo) / (hi - lo || 1)) * (H - 30);
  let s = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;background:#0b121a;border-radius:6px">`;
  if (tf && tf.night_flow_baseline) {
    const b = tf.night_flow_baseline;
    s += `<rect x="${P}" y="${Y(b * 1.08)}" width="${W - P - 6}" height="${Math.max(1, Y(b * 0.92) - Y(b * 1.08))}" fill="#30a46c" opacity=".12"/>`;
    s += `<line x1="${P}" x2="${W - 6}" y1="${Y(b)}" y2="${Y(b)}" stroke="#30a46c" stroke-dasharray="4 3"/><text x="${W - 8}" y="${Y(b) - 3}" fill="#30a46c" font-size="9" text-anchor="end">28d baseline ${b}</text>`;
  }
  s += `<polyline fill="none" stroke="#3e9bf5" stroke-width="1.5" points="${series.map((r, i) => X(i) + "," + Y(r.nf)).join(" ")}"/>`;
  series.forEach((r, i) => {
    const flagged = r.flags !== "ok";
    s += `<circle cx="${X(i)}" cy="${Y(r.nf)}" r="${r.g ? 1.8 : 3.2}" fill="${flagged ? "#e5484d" : r.g ? "#0b121a" : "#3e9bf5"}" stroke="${r.g ? "#5d7286" : "#3e9bf5"}"><title>${r.ts} nf=${r.nf} cons=${r.c} inflow=${r.i} ${r.flags}${r.g ? " (generated)" : " (" + r.source + ")"}</title></circle>`;
  });
  s += `<text x="4" y="${Y(hi / 1.05)}" fill="#8a9bab" font-size="9">${(hi / 1.05).toFixed(1)}</text><text x="4" y="${Y(lo / 0.95)}" fill="#8a9bab" font-size="9">${(lo / 0.95).toFixed(1)}</text>`;
  s += `<text x="${P}" y="${H - 4}" fill="#8a9bab" font-size="9">${series[0].ts.slice(0, 10)}</text><text x="${W - 6}" y="${H - 4}" fill="#8a9bab" font-size="9" text-anchor="end">${series[series.length - 1].ts.slice(0, 16)}</text>`;
  return s + `</svg><div class="legend">Night flow kL/h · hollow = generated history (labelled) · solid = Data_Pack / scenario rows · red = flagged row</div>`;
}

function roleBlock(name, o) {
  if (!o) return `<h3>${name} <small class="down">role unavailable</small></h3>`;
  return `<h3>${name} <small>score ${o.score} · confidence ${o.confidence}</small></h3>
    ${o.patterns.map((p) => `<span class="badge">${esc(p.label)}</span>`).join("")}
    <ul>${o.evidence.map((e) => `<li>${esc(e)}</li>`).join("")}</ul>
    ${o.caveats.length ? `<ul>${o.caveats.map((c) => `<li class="flag">${esc(c)}</li>`).join("")}</ul>` : ""}`;
}

function renderDetail(d) {
  const it = d.item, ro = it.role_outputs || {};
  const tf = ro.temporal?.features;
  const clusters = ro.reports?.features?.clusters || [];
  let h = `<div class="row" style="justify-content:space-between"><div><span class="muted">Rank #${it.rank}</span>
      <div class="headline">${it.dma_id} · ${esc(it.name)}</div></div>
      <div style="text-align:right"><span class="prio" style="font-size:24px;color:${prioColor(it.priority)}">${it.priority.toFixed(0)}</span><br>
      <span class="conf-${it.confidence_label}">confidence ${it.confidence.toFixed(2)} (${it.confidence_label})</span></div></div>
    <div><span class="badge b-${it.mode}">${MODE[it.mode]}</span> ${it.review_required ? `<span class="flag">⚑ REVIEW REQUIRED - no auto-dispatch</span>` : ""}</div>
    ${it.review_required ? `<ul>${it.review_reasons.map((r) => `<li class="flag">${esc(r)}</li>`).join("")}</ul>` : ""}
    <p><b>${esc(it.headline)}</b><br>${esc(it.narrative)}</p>
    <p><b>Next step:</b> ${esc(it.next_step.action)}${it.dispatch?.suggested_crew ? ` · suggested crew <b>${it.dispatch.suggested_crew.crew_id}</b> (${esc(it.dispatch.status)})` : ` · <span class="muted">${esc(it.dispatch?.status || "")}</span>`}</p>`;
  if (it.frozen_at) h += `<p class="flag">Pressure inputs frozen at ${it.frozen_at} (feed ${it.feed_status}).</p>`;
  if (d.served_from_cache) h += `<p class="down">Served from cached snapshot - read-only.</p>`;
  h += caseBlock(d);
  h += `<h3>Ranking factors <small>priority = 72% fused evidence + 28% impact</small></h3><table class="small"><tr><th>Role</th><th>Score</th><th>Confidence</th><th>Weight</th><th>Points</th></tr>` +
    Object.entries(it.factors).map(([k, f]) => `<tr><td>${k}${f.available === false ? ' <span class="down">DOWN</span>' : ""}</td><td>${f.score ?? "-"}</td><td>${f.confidence ?? "-"}</td><td>${f.weight ?? "-"}</td><td>${f.contribution ?? JSON.stringify(f)}</td></tr>`).join("") + `</table>`;
  h += `<h3>Night flow vs baseline</h3>${chart(d.series, tf)}`;
  if (it.conflicts.length) h += `<h3>Where signals disagree</h3><ul>${it.conflicts.map((c) => `<li><b>${c.type}</b>: ${esc(c.detail)}</li>`).join("")}</ul>`;
  h += `<h3>Alternatives considered</h3><table class="small"><tr><th>Hypothesis</th><th>Support</th><th>For</th><th>Against</th></tr>${it.alternatives.map((a) => `<tr><td>${esc(a.hypothesis)}</td><td>${a.support}</td><td>${esc(a.for)}</td><td>${esc(a.against)}</td></tr>`).join("")}</table>`;
  h += `<h3>Humans still decide</h3><ul>${it.humans_decide.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  if (it.caveats.length) h += `<h3>Caveats</h3><ul>${it.caveats.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  h += `<h3 class="bn-hdr"><span>Operator alert (বাংলা) <small>template bound to evidence fields</small></span><button class="btn ghost sm" id="copyBnBtn" type="button">Copy Bangla</button></h3><div class="bn" id="bnAlertText">${esc(it.alert_bn)}</div>`;
  h += `<h3>Priority card</h3><div class="card">${esc(it.card)}</div>`;
  h += roleBlock("Role 1 · Temporal / NRW anomaly", ro.temporal) + roleBlock("Role 2 · Hydraulic / stress", ro.hydraulic) +
    roleBlock("Role 3 · Citizen reports (NLP)", ro.reports) + roleBlock("Role 4 · Impact ranker", ro.impact);
  if (clusters.length) {
    h += `<h3>Report clusters after dedup</h3>` + clusters.map((c) => `<div class="cluster"><b>${c.size} report(s)</b> · ${c.channels.join(", ")} · claim: ${c.intent} · weight ${c.weight}
      <small><br>${c.members.map((m) => `${m.report_id} [${m.channel}, ${m.detected_language}${m.label_note ? " - " + esc(m.label_note) : ""}] "${esc(m.text)}" <i>${esc(m.loc_method)}</i>${m.dedup_reason.length ? " ← " + esc(m.dedup_reason[0]) : ""}`).join("<br>")}</small></div>`).join("");
  }
  h += `<h3>Fusion policy trace <small>${it.policy_version}</small></h3><ul class="trace">${it.policy_trace.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`;
  if (d.wo_audit?.length) h += `<h3>Work-order audit</h3><table class="small">${d.wo_audit.map((a) => `<tr><td>${a.entity_id}</td><td>${a.from_status} → ${a.to_status}</td><td>${esc(a.actor)}</td><td><small>${esc(a.details)}</small></td></tr>`).join("")}</table>`;
  $("detail").innerHTML = h;
  $("copyBnBtn")?.addEventListener("click", async () => {
    const txt = it.alert_bn || "";
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(txt);
      } else {
        const ta = document.createElement("textarea");
        ta.value = txt;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      const btn = $("copyBnBtn");
      if (btn) { btn.textContent = "Copied!"; setTimeout(() => { btn.textContent = "Copy Bangla"; }, 1800); }
    } catch {
      const btn = $("copyBnBtn");
      if (btn) btn.textContent = "Copy failed";
    }
  });
  bindCase(d);
}

function caseBlock(d) {
  const c = d.case, it = d.item;
  if (!c) return `<div class="casebox"><b>No case</b> <button class="btn ghost" id="openCase">Open case manually</button></div>`;
  const crews = (S.queue?.crews || []).map((x) => `<option value="${x.crew_id}">${x.crew_id} - ${esc(x.crew_name)} (${x.status}${x.on_shift ? "" : ", off shift"})</option>`).join("");
  const sug = it.dispatch?.suggested_crew?.crew_id;
  const st = c.status;
  const can = (a) => ({ assign: ["new", "escalated", "assigned", "acknowledged"], acknowledge: ["assigned"], start: ["assigned", "acknowledged"],
    escalate: ["new", "assigned", "acknowledged", "in_progress"], resolve: ["assigned", "acknowledged", "in_progress", "escalated"],
    mark_false_positive: ["new", "assigned", "acknowledged", "in_progress", "escalated"], close: ["resolved", "false_positive"], reopen: ["resolved", "closed", "false_positive"] }[a] || []).includes(st);
  const ro = S.queue?.served_from_cache ? "disabled" : "";
  return `<div class="casebox"><div class="kv">
      <div>Case</div><div><b>${c.case_id}</b> · status <b>${st}</b></div>
      <div>Owner</div><div>${esc(c.owner || "- (unowned)")}</div>
      <div>Sent to</div><div>${esc(c.assigned_to || "-")}</div>
      <div>Linked WO</div><div>${esc(c.linked_wo || "-")}</div>
      <div>Next step</div><div>${esc(c.next_step || "")}</div></div>
    <div class="row">
      <select id="caseCrew">${crews}<option value="NRW analyst desk">NRW analyst desk</option></select>
      <label><input type="checkbox" id="caseReviewed"> I reviewed the evidence</label>
      <button class="btn" data-act="assign" ${can("assign") ? "" : "disabled"} ${ro}>Assign</button>
      <button class="btn ghost" data-act="acknowledge" ${can("acknowledge") ? "" : "disabled"} ${ro}>Acknowledge</button>
      <button class="btn ghost" data-act="start" ${can("start") ? "" : "disabled"} ${ro}>Start work</button>
    </div>
    <div class="row">
      <input type="text" id="caseText" placeholder="reason / resolution code / note" style="flex:1">
      <button class="btn warn" data-act="escalate" ${can("escalate") ? "" : "disabled"} ${ro}>Escalate</button>
      <button class="btn" data-act="resolve" ${can("resolve") ? "" : "disabled"} ${ro}>Resolve</button>
      <button class="btn ghost" data-act="mark_false_positive" ${can("mark_false_positive") ? "" : "disabled"} ${ro}>False positive</button>
      <button class="btn ghost" data-act="close" ${can("close") ? "" : "disabled"} ${ro}>Close</button>
      <button class="btn ghost" data-act="note" ${ro}>Add note</button>
    </div>
    <div id="caseMsg"></div>
    <table class="small">${(c.audit || []).slice().reverse().map((a) => `<tr><td><small>${a.ts}<br>sim ${a.sim_ts || ""}</small></td><td><b>${a.action}</b><br>${a.from_status || "-"} → ${a.to_status}</td><td>${esc(a.actor)}<br><small>${a.actor_role}</small></td><td><small>${esc(JSON.stringify(a.details))}</small></td></tr>`).join("")}</table>
  </div>`.replace(`value="${sug}"`, `value="${sug}" selected`);
}

function bindCase(d) {
  $("openCase")?.addEventListener("click", async () => {
    try { await api("/api/cases", { method: "POST", body: JSON.stringify({ dma_id: d.item.dma_id, actor: actor().actor }) }); await loadQueue(); }
    catch (e) { alertMsg(e.message); }
  });
  document.querySelectorAll(".casebox button[data-act]").forEach((b) => b.addEventListener("click", async () => {
    const act = b.dataset.act, txt = $("caseText").value.trim();
    const body = { action: act, ...actor(), expected_version: d.case.version };
    if (act === "assign") { body.assigned_to = $("caseCrew").value; body.owner = actor().actor; body.evidence_reviewed = $("caseReviewed").checked; }
    if (act === "escalate") body.reason = txt;
    if (act === "resolve" || act === "mark_false_positive") { body.resolution_code = txt.split(/\s+/)[0] || ""; body.notes = txt; }
    if (act === "note") body.notes = txt;
    try { await api(`/api/cases/${d.case.case_id}/actions`, { method: "POST", body: JSON.stringify(body) }); await loadQueue(); }
    catch (e) { alertMsg(e.message); }
  }));
}
function alertMsg(m) { const el = $("caseMsg"); if (el) el.innerHTML = `<p class="flag">${esc(m)}</p>`; }

// ---------------------------------------------------------------- cases tab
async function loadCases() {
  const [cs, au] = await Promise.all([api("/api/cases"), api("/api/audit")]).catch(() => [[], []]);
  $("casesTable").innerHTML = `<tr><th>Case</th><th>DMA</th><th>Status</th><th>Owner</th><th>Sent to</th><th>Linked WO</th><th>Review</th><th>Next step</th><th>Resolution</th></tr>` +
    cs.map((c) => `<tr><td><b>${c.case_id}</b></td><td><a href="#" onclick="goDma('${c.dma_id}')">${c.dma_id}</a></td><td>${c.status}</td><td>${esc(c.owner || "-")}</td><td>${esc(c.assigned_to || "-")}</td><td>${c.linked_wo || "-"}</td><td>${c.review_required ? "⚑" : ""}</td><td><small>${esc(c.next_step)}</small></td><td>${esc(c.resolution_code || "")}</td></tr>`).join("");
  $("auditTable").innerHTML = `<tr><th>Time (UTC)</th><th>Sim time</th><th>Entity</th><th>Action</th><th>Status</th><th>Actor</th><th>Details</th></tr>` +
    au.slice().reverse().map((a) => `<tr><td><small>${a.ts}</small></td><td><small>${a.sim_ts || ""}</small></td><td>${a.entity_type} ${a.entity_id}</td><td>${a.action}</td><td>${a.from_status || "-"} → ${a.to_status}</td><td>${esc(a.actor)} <small>(${a.actor_role})</small></td><td><small>${esc(a.details)}</small></td></tr>`).join("");
}
function goDma(dma) { document.querySelector('nav button[data-tab="queue"]').click(); selectDma(dma); return false; }

// ---------------------------------------------------------------- ingest tab
async function loadIngest() {
  const sc = await api("/api/scenarios");
  $("scenarioCards").innerHTML = sc.map((s) => `<div class="scard ${s.applied ? "applied" : ""}"><b>${s.id}</b> ${esc(s.title)}<br><small class="muted">${s.folder}</small><br>
      <button class="btn" onclick="applyScenario('${s.id}')">${s.applied ? "Re-apply" : "Apply"}</button></div>`).join("");
  const rj = await api("/api/ingest/rejections");
  $("rejTable").innerHTML = `<tr><th>When</th><th>Entity</th><th>Source</th><th>Line</th><th>Reasons</th><th>Row (redacted)</th></tr>` +
    rj.map((r) => `<tr><td><small>${r.ts}</small></td><td>${r.entity}</td><td>${esc(r.source)}</td><td>${r.row_num}</td><td class="flag">${esc(r.reasons.join("; "))}</td><td><small>${esc(JSON.stringify(r.row_redacted))}</small></td></tr>`).join("");
}
async function applyScenario(id) {
  $("scenarioResult").innerHTML = `<p class="muted">Applying ${id}…</p>`;
  try {
    let r = await api(`/api/scenarios/${id}/apply`, { method: "POST" });
    r = Array.isArray(r) ? r : [r];
    $("scenarioResult").innerHTML = r.map((x) => `<h3>Scenario ${x.scenario}: ${esc(x.title)} <small>as of ${x.as_of}</small></h3>
      <p>${x.ingest.map((i) => `${i.entity}: ${i.accepted} accepted, ${i.rejected} rejected`).join(" · ")}</p>
      <table class="small"><tr><th>DMA</th><th>Before (rank, priority, conf)</th><th>After</th></tr>${x.rank_changes.map((c) => `<tr><td>${c.dma_id}</td><td>${c.before ? c.before.join(", ") : "-"}</td><td>${c.after.join(", ")}</td></tr>`).join("")}</table>`).join("");
    await loadQueue(); loadIngest();
  } catch (e) { $("scenarioResult").innerHTML = `<p class="down">${esc(e.message)}</p>`; }
}
async function resetAll() {
  if (!confirm("Reset all data, cases and faults to the Data_Pack baseline?")) return;
  await api("/api/admin/reset", { method: "POST" });
  S.sel = null; await loadQueue(); loadIngest();
}
async function upload() {
  const f = $("upFile").files[0];
  if (!f) return;
  const txt = await f.text();
  try {
    const r = await fetch(`/api/ingest/${$("upEntity").value}?source=upload:${encodeURIComponent(f.name)}`, { method: "POST", body: txt });
    $("upResult").textContent = JSON.stringify(await r.json(), null, 2);
    await loadQueue(); loadIngest();
  } catch (e) { $("upResult").textContent = e.message; }
}

// ---------------------------------------------------------------- system tab
async function loadSystem() {
  const [rd, st, ev] = await Promise.all([api("/ready"), api("/api/status"), api("/api/events")]).catch(() => [null, null, []]);
  if (rd) $("ready").textContent = JSON.stringify(rd, null, 2);
  if (st) {
    $("faultBox").innerHTML = Object.entries(st.faults).map(([k, v]) => `<div class="toggle"><span>${k} ${v ? '<b class="down">FAULT ON</b>' : '<span class="ok">ok</span>'}</span>
        <button class="btn ${v ? "" : "danger"}" onclick="setFault('${k}', ${!v})">${v ? "Recover" : "Break"}</button></div>`).join("");
    $("roleTable").innerHTML = `<tr><th>Role</th><th>Status</th><th>Last run</th><th>Version</th><th>Error</th></tr>` +
      Object.entries(st.role_status).map(([k, v]) => `<tr><td>${k}</td><td class="${v.up ? "ok" : "down"}">${v.up ? "up" : v.up === false ? "DOWN" : "-"}</td><td>${v.last_ms ?? "-"} ms</td><td><small>${esc(st.model_versions[k] || st.policy_version)}</small></td><td><small>${esc(v.last_error || "")}</small></td></tr>`).join("");
    $("metricsBox").textContent = JSON.stringify({ as_of: st.as_of, counts: st.counts, generated_metric_rows: st.generated_metric_rows, last_compute_ms: st.last_compute_ms, ...st.metrics_summary, applied_scenarios: st.applied_scenarios }, null, 2);
  }
  $("eventTable").innerHTML = `<tr><th>When</th><th>Kind</th><th>Payload</th></tr>` + (ev || []).slice(0, 60).map((e) => `<tr><td><small>${e.ts}</small></td><td>${e.kind}</td><td><small>${esc(JSON.stringify(e.payload))}</small></td></tr>`).join("");
}
async function setFault(name, on) {
  await api("/api/admin/faults", { method: "POST", body: JSON.stringify({ name, on }) });
  await loadQueue(); loadSystem();
}

loadQueue();
setInterval(() => { if (document.querySelector('nav button.active').dataset.tab === "queue") loadQueue(); }, 15000);
