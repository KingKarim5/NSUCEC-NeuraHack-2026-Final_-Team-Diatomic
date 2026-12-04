"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "—").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
const number = (x, places=1) => x == null ? "—" : Number(x).toFixed(places);
const time = s => s ? s.replace("T"," ").replace(":00Z","Z") : "No timestamp";
const human = s => String(s ?? "Unknown").replaceAll("_"," ");
const staff = {"Duty coordinator":"Rina S.","crew_lead_night":"Imran K.","crew_lead_day":"Lina H.","zone_engineer_mirpur":"Sami R.","NRW analyst":"Nadia A.","meter_audit_team":"Rafi I."};
const ownerLabel = role => (staff[role] ? staff[role]+" · " : "")+human(role);
const tag = (s,warn=false) => '<span class="badge '+(warn?'warn':'')+'">'+esc(s)+'</span>';
const ref = s => '<div class="source">'+esc(s)+'</div>';
const rowItem = (title,body,source="") => '<div class="item"><b>'+esc(title)+'</b><p>'+esc(body)+'</p>'+ref(source)+'</div>';
const fold = (title,body) => '<details><summary>'+esc(title)+'</summary><div>'+body+'</div></details>';
let data, chosen, tab="queue", mode = "Base", diagnostics, checks, pending=false;
function message(text="") { $("notice").innerHTML = text ? '<p class="banner">'+esc(text)+'</p>' : ""; }
async function api(path, body) {
  const options = body ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)} : {};
  const response=await fetch(path+"?scenario="+encodeURIComponent(mode),options);
  const json=await response.json();
  if (!response.ok) throw new Error(json.error || "Request failed");
  return json;
}
const selected = () => data.rows.find(r=>r.dma_id===chosen) || data.rows[0];
function selectOptions(items,current) {
  return items.map(([value,label])=>'<option value="'+esc(value)+'" '+(value===current?'selected':'')+'>'+esc(label)+'</option>').join("");
}
async function load(name) {
  if(pending) return;
  pending=true;
  const old=mode; mode=name;
  $("scenario").disabled=true;
  try {
    const result=await api("/api/queue");
    data=result; checks=null; diagnostics=null;
    chosen=({A:"DMA-JTR-002",B:"DMA-DHN-003",C:"DMA-GUL-014","B+C":"DMA-DHN-003",D:"DMA-MDP-007",E:"DMA-GUL-014"})[mode] || data.rows[0].dma_id;
    message(); render();
    if(tab==="systems") await health();
  } catch(e) { mode=old; $("scenario").value=old; message(e.message); }
  finally {pending=false; $("scenario").disabled=false; $("content").setAttribute("aria-busy","false");}
}
function stats() {
  const now=Date.parse(data.as_of);
  const count=data.crews.filter(c=>c.status==="available" && Date.parse(c.shift_start)<=now && now<Date.parse(c.shift_end)).length;
  const values=[[data.rows.length,"Districts monitored"],[data.rows.flatMap(r=>r.cases).filter(c=>c.status!=="closed").length,"Open cases"],
    [count,"Available crews"],[data.rows.filter(r=>["aged","stale","offline","missing"].includes(r.feed)).length,"Pressure feeds needing review"]];
  return '<div class="stats">'+values.map(([v,k])=>'<div class="stat"><strong>'+v+'</strong><span>'+k+'</span></div>').join("")+'</div>';
}
function chart(r) {
  if(!r.history.length) return "<p>No history available.</p>";
  const h=r.history, vals=h.map(p=>p.value), lo=Math.min(...vals)*.97, hi=Math.max(...vals)*1.03;
  const first=Date.parse(h[0].ts), last=Date.parse(h.at(-1).ts);
  const x=p=>40+438*(Date.parse(p.ts)-first)/Math.max(1,last-first), y=p=>85-72*(p.value-lo)/Math.max(.01,hi-lo);
  const points=arr=>arr.map(p=>x(p).toFixed(1)+","+y(p).toFixed(1)).join(" ");
  const gen=h.filter(p=>p.generated), obs=h.filter(p=>!p.generated);
  return '<svg class="chart" viewBox="0 0 500 118" role="img" aria-label="Night flow trend in kilolitres per hour, generated reference and observed readings">'+
    [0,1,2].map(i=>'<path d="M40 '+(13+i*36)+' H478" stroke="#dde7e3"/><text x="2" y="'+(17+i*36)+'" font-size="12" fill="#4f6763">'+number(hi-(hi-lo)*i/2)+'</text>').join("")+
    '<polyline fill="none" stroke="#88a69d" stroke-width="2" stroke-dasharray="4 3" points="'+points(gen)+'"/><polyline fill="none" stroke="#096f65" stroke-width="3" points="'+points(obs)+'"/>'+
    obs.map(p=>'<circle cx="'+x(p)+'" cy="'+y(p)+'" r="3.7" fill="#096f65"><title>'+esc(time(p.ts)+" · "+number(p.value)+" kL/h")+'</title></circle>').join("")+
    '<g fill="#506862" font-size="12"><text x="40" y="107">'+esc(h[0].ts.slice(0,10))+'</text><text x="478" y="107" text-anchor="end">'+esc(h.at(-1).ts.slice(0,10))+'</text></g></svg>'+
    '<div class="legend"><span><i class="gen"></i>Generated reference</span><span><i></i>Supplied observations</span></div>';
}
function details(r) {
  const m=r.current, e=r.event, s=r.sensor;
  const factorRows=Object.entries(r.factors).map(([k,v])=>'<div class="factor"><span>'+esc(k)+'</span><div class="track"><i style="width:'+v/30*100+'%"></i></div><b>'+v+'</b></div>').join("");
  const sources=rowItem("District balance",number(m.inflow_kl)+" kL inflow − "+number(m.metered_consumption_kl)+" kL metered = "+number(r.gap)+" kL/day apparent loss. Generated reference "+number(r.baseline_gap)+" kL/day. Metered use "+number(r.demand)+"% versus reference.",m.source)+
    rowItem("Night-flow comparison",number(m.night_flow_kl_h)+" kL/h at "+time(m.ts)+" versus "+number(r.baseline)+" kL/h median of "+r.history.filter(p=>p.generated).length+" generated daily observations. Flags: "+r.flags.join(", ")+".",m.source)+
    rowItem("Pressure · "+r.feed,e.event_id ? e.event_id+" · "+number(e.pressure_kpa,0)+" kPa · "+e.severity+" event · "+time(e.ts_start)+(e.ts_end?" to "+time(e.ts_end):" · no end supplied") : "No pressure event supplied for this district.",e.source || "samples/pressure_events.csv")+
    (s.sensor_id?rowItem(s.sensor_id,"Feed "+s.feed_status+" · last live "+time(s.last_live_at),s.source):"")+
    (r.overlay.ts?rowItem("Flag-only overlay","Applied "+time(r.overlay.ts)+" · original metric observed "+time(m.ts),r.overlay.source):"")+
    r.sites.map(site=>rowItem(site.name,"Critical "+site.site_type+" in this district · "+site.site_id,site.source)).join("")+
    r.cases.map(c=>rowItem(c.wo_id,human(c.status)+" · "+ownerLabel(c.owner)+" · opened "+time(c.opened_at),c.source)).join("")+
    rowItem("Crew fit",r.crews.length?r.crews.join(", "):"No matching on-shift crew is available.","samples/crews.csv · shift and capability at replay time");
  const reports=r.reports.map(p=>rowItem(p.report_id+" · "+p.channel,p.text,"Cluster "+p.cluster+" · "+p.located_by+" · "+time(p.ts)+" · "+p.source)).join("") || "<p>No matched reports in the six-hour window.</p>";
  const caveats=r.caveats.length?r.caveats.map(x=>'<p>'+esc(x)+'.</p>').join(""):"<p>Current sources agree. The reference history is generated and field verification is still required.</p>";
  const alternative={
    "Billing-cycle anomaly":"The billing flag or a negative balance makes meter-interval reconciliation the first check. Repeat the physical-loss assessment after reconciliation.",
    "Report-led verification":"Multiple callers can describe the same interruption. Flat night flow and the lack of a current pressure event favor a callback or field reading.",
    "Suspected physical loss":"A meter or district-boundary error could also widen the balance. Rising night flow supports investigating a physical loss.",
    "Demand rise + suspected loss":"Increased use can raise inflow. The wider balance and higher night flow also warrant a leak check. The pack contains no temperature series.",
    "Night-flow anomaly":"Demand shifts can also lift the overnight minimum. A repeat observation will help distinguish the causes."
  }[r.pattern];
  return '<article id="detail" class="panel"><div class="detail-head"><div class="summary-line"><span class="meta">'+esc(r.dma_id)+'</span>'+tag(r.confidence+" confidence",r.confidence==="Low")+'</div><h2>'+esc(r.name)+'</h2><p class="pattern">'+esc(r.pattern)+'</p></div>'+
    '<div class="block"><h3>Investigation brief</h3>'+caveats+'<div class="next"><strong>Recommended next step</strong>'+esc(r.action)+'</div></div>'+
    '<div class="block"><div class="numbers"><div><b>'+number(r.uplift)+'%</b><span>Night-flow change</span></div><div><b>'+number(r.gap)+' kL/d</b><span>Apparent loss</span></div><div><b>'+r.clusters+' / '+r.reports.length+'</b><span>Clusters / reports · 6h</span></div></div></div>'+
    '<div class="block"><h3>Night flow <span class="meta">· kL/h</span></h3>'+chart(r)+'</div>'+
    fold("Priority score · "+r.score+" points",factorRows+'<p class="caption">Points add to the queue score. Crew fit adds points only for a supported acoustic survey. Review remains available at every rank.</p><p class="caption">Shortest active SLA: '+(r.sla===null?'none supplied':number(r.sla)+' hours remaining')+'. Ties use district ID.</p>')+
    fold("Source readings and operational evidence",(alternative?'<p class="next">'+esc(alternative)+'</p>':"")+sources)+fold("Report clusters · "+r.clusters,reports)+
    '<div class="block"><h3>Case ownership</h3>'+caseSummary(r)+'</div></article>';
}
function caseSummary(r){
  return r.cases.map(c=>'<div class="casebox"><div class="summary-line"><b>'+esc(c.wo_id)+'</b>'+tag(human(c.status))+'</div><p>Owner · '+esc(ownerLabel(c.owner))+'</p><p class="muted">'+esc(c.next_step)+'</p></div>').join("")+
    '<button data-case="'+esc(r.dma_id)+'">'+(r.cases.length?"View case record":"Open an investigation")+'</button>';
}
function queueView(){
  return stats()+'<div class="layout"><section class="panel"><div class="section-head"><h2>District priorities</h2><span class="meta">Ranked by points</span></div><div class="list">'+
    data.rows.map((r,i)=>'<button class="district" data-dma="'+esc(r.dma_id)+'" aria-pressed="'+(r.dma_id===chosen)+'"><span class="rank">'+String(i+1).padStart(2,"0")+'</span><span><b>'+esc(r.name)+'</b><small>'+esc(r.pattern)+'</small></span><span class="score">'+r.score+'<small>pts</small></span></button>').join("")+
    '</div><div class="block caption">Snapshot · '+esc(time(data.as_of))+'</div></section>'+details(selected())+'</div>';
}
function caseForm(r,c) {
  if(c && c.status==="closed") return '<p class="next"><strong>Closure record</strong>'+esc(c.resolution_code || "Closed")+' · '+esc(time(c.closed_at))+'<br>'+esc(c.notes || c.next_step)+'</p>';
  const statuses=c?[c.status,...data.transitions[c.status]]:["open","assigned"];
  return '<form data-id="'+esc(c?.wo_id || "")+'"><div class="fieldline"><label>Owner<select name="owner">'+selectOptions(data.owners.map(v=>[v,ownerLabel(v)]),c?.owner || data.owners[0])+'</select></label><label>Status<select name="status">'+selectOptions(statuses.map(v=>[v,human(v)]),c?.status || "open")+'</select></label></div>'+
    '<label>Next step or closure note<textarea required maxlength="200" name="next_step">'+esc(c?.next_step || r.action)+'</textarea></label><div><button class="primary" type="submit">'+(c?"Save case update":"Create case")+'</button></div></form>';
}
function caseRegister(){
  const r=selected(), cases=r.cases, audit=data.audit.filter(a=>a.dma_id===chosen).slice().reverse();
  return '<div class="layout"><section class="panel"><div class="section-head"><h2>District case files</h2></div><div class="list">'+data.rows.map(d=>'<button class="district" data-dma="'+esc(d.dma_id)+'" aria-pressed="'+(chosen===d.dma_id)+'"><span class="rank">'+d.cases.length+'</span><span><b>'+esc(d.name)+'</b><small>'+esc(d.cases.map(c=>c.wo_id+" · "+human(c.status)).join(", ") || "No case opened")+'</small></span></button>').join("")+'</div></section>'+
    '<article id="detail" class="panel"><div class="detail-head"><div class="meta">'+esc(r.dma_id)+'</div><h2>'+esc(r.name)+'</h2></div>'+cases.map(c=>'<div class="block"><div class="summary-line"><h3>'+esc(c.wo_id)+'</h3>'+tag(human(c.status))+'</div><p>Owner · '+esc(ownerLabel(c.owner))+'</p>'+caseForm(r,c)+'</div>').join("")+
    (!cases.some(c=>c.status!=="closed")?'<div class="block"><h3>New investigation</h3>'+caseForm(r,null)+'</div>':"")+
    '<div class="block"><h3>Audit history</h3>'+ (audit.map(a=>rowItem(a.case_id+" · "+human(a.before || "intake")+" → "+human(a.status),ownerLabel(a.owner)+" · "+a.next_step+(a.notes?" · "+a.notes:""),time(a.at)+" · "+a.actor+(a.saved_at?" · saved "+time(a.saved_at):""))).join("") || '<p class="muted">The first entry appears when a case is opened.</p>')+
    '<p><a href="/api/audit?scenario='+encodeURIComponent(mode)+'" download="audit.json">Export workspace audit</a></p></div></article></div>';
}
function systems(){
  const counters=diagnostics?.counters||{};
  return '<div class="board"><section class="panel pad"><h2>Service health</h2><p>'+tag(diagnostics?.mode || "Checking",diagnostics?.mode==="degraded")+'</p><p>Policy '+esc(data.policy)+' · '+esc(time(data.as_of))+'</p>'+
    Object.entries(counters).map(([k,v])=>'<div class="summary-line item"><span>'+esc(human(k))+'</span><b>'+v+'</b></div>').join("")+'<div class="actions"><button id="refresh">Refresh metrics</button></div></section>'+
    '<section class="panel pad"><h2>Resilience checks</h2><p>Pause the temporal role to rank from pressure events, reports and operational impact. All districts enter manual review.</p><button id="fallback">'+(data.fallback?"Restore temporal role":"Pause temporal role")+'</button><p>Run the supplied invalid rows through the metric validator. Rejections appear in the service log.</p><button id="invalid">Check invalid ingest</button>'+
    (checks?checks.results.map(e=>rowItem("Row "+e.row,e.reason||"Accepted")).join(""):"")+'</section>'+
    '<section class="panel pad"><h2>Crew availability</h2>'+data.crews.map(c=>rowItem(c.crew_name,human(c.crew_type)+" · "+(Date.parse(c.shift_start)<=Date.parse(data.as_of)&&Date.parse(data.as_of)<Date.parse(c.shift_end)?human(c.status):"outside supplied shift"),c.crew_id+" · "+time(c.shift_start)+" to "+time(c.shift_end))).join("")+'</section>'+
    '<section class="panel pad wide"><h2>Pressure coverage</h2>'+data.rows.map(r=>rowItem(r.name+" · "+r.feed,r.last_live?"Latest sensor or event time: "+time(r.last_live):"No sensor timestamp available",r.dma_id)).join("")+'<p>Unmapped recent report IDs · '+esc(data.unmapped.join(", ") || "None")+'</p></section></div>';
}
function render() {
  $("scenario").innerHTML=selectOptions(Object.entries(data.scenarios).map(([k,v])=>[k,k==="Base"?v:k+" · "+v]),mode);
  const title={queue:"Investigation queue",cases:"Case register",systems:"System health"};
  const sub={queue:"Prioritize district investigations and inspect the evidence behind each recommendation.",cases:"Assign an owner, record the next step and follow the history of each case.",systems:"Inspect feed coverage, crew availability and decision-policy health."};
  $("title").textContent=title[tab]; $("subtitle").textContent=sub[tab];
  document.querySelectorAll("[data-tab]").forEach(b=>b.setAttribute("aria-current",b.dataset.tab===tab?"page":"false"));
  $("content").innerHTML=(data.fallback?'<div class="banner">Temporal role paused · manual review across all districts.</div>':"")+(tab==="queue"?queueView():tab==="cases"?caseRegister():systems());
}
async function health(){diagnostics=await api("/api/metrics");render();}
async function changeTab(t){tab=t;message();render();if(t==="systems") await health();}
$("scenario").addEventListener("change",e=>load(e.target.value));
document.addEventListener("click",async e=>{
  const b=e.target.closest("button"); if(!b || !data || pending) return;
  try{
    if(b.dataset.tab) await changeTab(b.dataset.tab);
    else if(b.dataset.case){chosen=b.dataset.case;await changeTab("cases");}
    else if(b.dataset.dma){chosen=b.dataset.dma;message();render();if(innerWidth<=730)$("detail").scrollIntoView({block:"start"});}
    else if(b.id==="refresh") await health();
    else if(b.id==="invalid" || b.id==="fallback"){
      pending=true;b.disabled=true;
      if(b.id==="invalid") checks=await api("/api/invalid",{});
      else data=await api("/api/fallback",{revision:data.revision,enabled:!data.fallback});
      await health();
    }
  }catch(err){message(err.message);}finally{pending=false;b.disabled=false;}
});
document.addEventListener("submit",async e=>{
  e.preventDefault();if(pending) return;pending=true;
  const f=e.target,b=f.querySelector("button");b.disabled=true;
  try{data=await api("/api/case",{...Object.fromEntries(new FormData(f)),dma_id:chosen,case_id:f.dataset.id,revision:data.revision});render();message("Case saved to the audit history.");}
  catch(err){message(err.message);}finally{pending=false;b.disabled=false;}
});
load("Base");

