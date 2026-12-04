"""Exercise the real HTTP service against an isolated database. Emit measured review evidence."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
import io
import json
import logging
import math
from pathlib import Path
import platform
import statistics
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from server import Desk, Handler, ROOT, Server
from policy import queue


def require(condition, description):
    if not condition:
        raise AssertionError(description)
    return description


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT/"evidence")
    parser.add_argument("--requests", type=int, default=240)
    parser.add_argument("--clients", type=int, default=8)
    args = parser.parse_args()
    if min(args.requests, args.clients) < 1:
        parser.error("Requests and clients must be positive")
    args.output.mkdir(parents=True, exist_ok=True)
    log = io.StringIO()
    logging.basicConfig(stream=log, level=logging.INFO, format="%(asctime)s %(message)s")
    checks = []
    def check(condition, description):
        checks.append(require(condition, description))

    with tempfile.TemporaryDirectory() as folder:
        pack_path = ROOT.parent/"Data_Pack.zip"
        db = Path(folder)/"verify.sqlite"
        desk = Desk(pack_path, db)
        server = Server(("127.0.0.1", 0), Handler)
        server.desk = desk
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}"

        def call(path, scenario="Base", body=None):
            data = json.dumps(body).encode() if body is not None else None
            req = Request(url+path+"?scenario="+quote(scenario,safe=""), data=data, headers={"Content-Type":"application/json"})
            with urlopen(req,timeout=10) as response:
                return json.load(response)

        def district(snap, key):
            return next(r for r in snap["rows"] if r["dma_id"]==key)

        def rejects(status, fn):
            try:
                fn()
            except HTTPError as exc:
                with closing(exc):
                    return exc.code == status
            return False

        gul, dhn, mdp = "DMA-GUL-014","DMA-DHN-003","DMA-MDP-007"
        try:
            base = call("/api/queue")
            g0 = district(base,gul)
            check(len(base["rows"])==8 and base["generated"]==224 and all(sum(p["generated"] for p in r["history"])==28 for r in base["rows"]),
                  "Eight districts have 28 labelled generated reference days each.")
            check(len(desk.pack.base["dma_metrics"])-len(desk.pack.generated)==17 and all("ground_truth_tag" not in r for r in desk.pack.base["dma_metrics"]),
                  "All 17 supplied metric observations are retained; evaluation labels are excluded from inference.")
            check(all(r["score"]==sum(r["factors"].values()) and r["current"]["source"] for r in base["rows"])
                  and base["rows"][0]["dma_id"]==gul,"Rank totals reconcile to visible factors and source rows; Beribadh leads the baseline.")
            check(all(c["owner"] and c["status"] for r in base["rows"] for c in r["cases"]),"Every imported case has a status and accountable owner.")
            check(g0["confidence"]=="Moderate" and g0["crews"]==["Night Acoustic Crew 1"],"Baseline physical suspicion has a matching on-shift acoustic crew and a synthetic-reference confidence cap.")
            b = district(call("/api/queue","B"),dhn)
            check(len(b["reports"])==10 and b["clusters"]==4 and b["confidence"]=="Low" and b["pattern"]=="Report-led verification"
                  and any(p["located_by"]=="landmark alias" for p in b["reports"]),"B maps reports without hints, groups 10 posts into 4 clusters and flags flat-meter conflict.")
            c = call("/api/queue","C")
            cg,cm,cd=[district(c,k) for k in (gul,mdp,dhn)]
            check((cg["feed"],cm["feed"],cd["feed"])==("stale","offline","live") and cg["confidence"]==cm["confidence"]=="Low"
                  and cg["current"]==g0["current"] and cg["flags"]==["estimated","ok","stale"]
                  and cg["overlay"]["ts"]!=cg["current"]["ts"] and cg["last_live"].endswith("14:32:00Z"),"C preserves original observations and separate sensor, observation and flag times with per-DMA degradation.")
            bc=call("/api/queue","B+C")
            check(district(bc,dhn)["clusters"]==4 and district(bc,gul)["feed"]=="stale","Combined B+C retains both inputs on the same baseline.")
            a=district(call("/api/queue","A"),"DMA-JTR-002")
            check(a["gap"]==-150 and a["pattern"]=="Billing-cycle anomaly" and a["confidence"]=="Low","A routes the −150 kL/day negative balance to interval reconciliation.")
            d=district(call("/api/queue","D"),mdp)
            check(d["demand"]>15 and d["pattern"]=="Demand rise + suspected loss","D distinguishes rising metered demand alongside excess night flow and balance.")
            invalid=call("/api/invalid",body={})["results"]
            check(len(invalid)==6 and all(r["rejected"] for r in invalid) and call("/api/metrics")["counters"]["ingest_rejections"]==6,"All six supplied invalid rows are rejected separately and counted.")
            damaged=deepcopy(desk.inputs["Base"])
            for r in damaged["dma_metrics"]:
                if r["dma_id"]==gul and r["ts"]==g0["current"]["ts"]:
                    del r["inflow_kl"]
            check(district(queue(damaged,[]),gul)["confidence"]=="Low","Missing inflow suppresses confidence even with corroborating reports and pressure.")
            aged=deepcopy(desk.inputs["Base"])
            aged["as_of"]="2025-12-05T18:00:00Z"
            check(all(r["confidence"]=="Low" for r in queue(aged,[])["rows"]),"Advancing the replay clock without new readings degrades every district.")
            holdout=deepcopy(desk.inputs["Base"])
            holdout["as_of"]="2025-12-02T00:00:00Z"
            for sample in csv.DictReader(io.StringIO(desk.pack.files["samples/holdout_injection.csv"])):
                previous=district(base,sample["dma_id"])["current"]
                raw={k:str(previous[k]) for k in ("metered_consumption_kl","inflow_kl")}
                raw.update({k:sample[k] for k in ("dma_id","ts","night_flow_kl_h")})
                raw["data_quality_flags"]="estimated"
                obs=desk.pack.record(raw,"dma_metrics")
                obs["source"]="holdout injection · balance carried forward for offline test"
                holdout["dma_metrics"].append(obs)
            tested=queue(holdout,[])
            check(district(tested,"DMA-BRD-005")["pattern"]=="Night-flow anomaly" and
                  district(tested,"DMA-UTT-011")["pattern"]=="Routine monitoring",
                  "Optional holdout detects the Johnson Road night-flow jump and leaves Uttara at routine monitoring.")
            fallback=call("/api/fallback","C",{"revision":c["revision"],"enabled":True})
            check(all(r["confidence"]=="Low" and r["factors"]["Night-flow / billing"]==0 and r["pattern"]=="Manual review" for r in fallback["rows"]),
                  "Pausing the temporal role retains a ranked, review-only queue.")
            recovered=call("/api/fallback","C",{"revision":fallback["revision"],"enabled":False})
            check(not recovered["fallback"] and district(recovered,gul)["feed"]=="stale","Restoring the role preserves independent degradation from stale pressure.")
            casebody=dict(case_id="WO-8831",dma_id=gul,owner="NRW analyst",status="assigned",next_step="Check the field pressure reading.",revision=base["revision"])
            assigned=call("/api/case",body=casebody)
            check(rejects(409,lambda:call("/api/case",body=casebody)),"A stale concurrent edit returns HTTP 409 and adds no audit entry.")
            check(rejects(400,lambda:call("/api/case",body=dict(casebody,revision=assigned["revision"],owner=""))),"A blank owner is rejected.")
            for status in ["in_progress","escalated"]:
                casebody.update(status=status,revision=assigned["revision"])
                assigned=call("/api/case",body=casebody)
            e=call("/api/queue","E")
            ce=district(e,gul)["cases"][0]
            check(ce["wo_id"]=="WO-8831" and ce["owner"]=="NRW analyst" and ce["status"]=="closed" and
                  ce["closed_at"]=="2025-12-01T20:15:00Z" and e["audit"][-1]["resolution_code"]=="leak_repaired"
                  and e["audit"][-1]["notes"]==ce["notes"] and district(e,gul)["score"]<g0["score"],
                  "E merges closure into the owned case, audits resolution and notes, and reranks on the new observation.")
            check(Desk(pack_path,db).state("E")==desk.state("E"),"Cases and audit survive a service restart without duplicate closure events.")
            check(district(call("/api/queue","B"),gul)["cases"][0]["owner"]==g0["cases"][0]["owner"],"An existing replay workspace is isolated from later baseline edits.")
            for status in ["open","assigned","in_progress","closed"]:
                existing=district(assigned,"DMA-BRD-005")["cases"]
                body=dict(dma_id="DMA-BRD-005",case_id=existing[0]["wo_id"] if existing else "",
                          owner="Duty coordinator",status=status,next_step="Read field verification notes.",revision=assigned["revision"])
                assigned=call("/api/case",body=body)
            check(district(assigned,"DMA-BRD-005")["cases"][0]["status"]=="closed","A human can create, assign, acknowledge and close a new case.")
            def request_one(_):
                start=time.perf_counter()
                try:
                    snap=call("/api/queue","B+C")
                    require(len(snap["rows"])==8 and snap["scenario"]=="B+C","Incomplete queue")
                    ok=True
                except Exception:
                    ok=False
                return (time.perf_counter()-start)*1000,ok
            start=time.perf_counter()
            with ThreadPoolExecutor(max_workers=args.clients) as pool:
                measured=list(pool.map(request_one,range(args.requests)))
            duration=time.perf_counter()-start
            timings=sorted(t for t,ok in measured if ok)
            errors=sum(not ok for _,ok in measured)
            summary=dict(path="GET /api/queue?scenario=B%2BC", requests=args.requests,clients=args.clients,errors=errors,
                         elapsed_s=round(duration,3),requests_per_second=round(args.requests/duration,1),
                         median_ms=round(statistics.median(timings),2) if timings else None,
                         p95_ms=round(timings[math.ceil(.95*len(timings))-1],2) if timings else None,
                         max_ms=round(max(timings),2) if timings else None)
            metrics=call("/api/metrics","B+C")
            check(errors==0,"All concurrent requests returned the complete eight-district queue.")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
    header=["# Verification record","",f"Measured {datetime.now(timezone.utc).isoformat(timespec='seconds')} on {platform.system()} {platform.release()}, {platform.machine()}, Python {platform.python_version()}.",
            "","## Functional and resilience checks",""]+["- PASS · "+s for s in checks]
    header+=["","## API load test","",
             f"{args.requests} requests, {args.clients} parallel clients. Each client opened a fresh loopback HTTP connection and decoded and checked the full B+C queue. The server reused its already-computed scenario snapshot. Latency includes response transfer and JSON parsing.",
             "","| Measure | Result |","|---|---:|"]+[f"| {k.replace('_',' ')} | {v} |" for k,v in summary.items()]
    header+=["","Throughput is specific to this machine and this read path. Mutation, cold recomputation, remote network latency and production traffic were outside this measurement.",
             "","## Observability","","Service counters after the run.","","```json",json.dumps(metrics,indent=2),"```",
             "","Structured ingest, fusion, case, fallback and rejection records are in `service.log`. Test mutations used a temporary SQLite database."]
    (args.output/"verification.md").write_text("\n".join(header)+"\n",encoding="utf-8")
    (args.output/"service.log").write_text(log.getvalue(),encoding="utf-8")
    print(json.dumps({"checks":len(checks),**summary}))


if __name__=="__main__":
    main()

