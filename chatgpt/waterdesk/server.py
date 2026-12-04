"""One-process local operator server, durable SQLite cases and isolated replay workspaces."""
import argparse
import json
import logging
import sqlite3
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import RLock
from urllib.parse import parse_qs, urlsplit

from ingest import Pack, SCENARIOS, START, stamp
from policy import queue, VERSION

ROOT = Path(__file__).resolve().parent
OWNERS = ["Duty coordinator", "crew_lead_night", "crew_lead_day", "zone_engineer_mirpur", "NRW analyst", "meter_audit_team"]
TRANSITIONS = {"open": ["assigned", "escalated"], "assigned": ["in_progress", "escalated"],
               "in_progress": ["closed", "escalated", "assigned"], "escalated": ["assigned", "in_progress", "closed"], "closed": []}
LOG = logging.getLogger("waterdesk")


def emit(kind, **fields):
    LOG.info(json.dumps(dict(event=kind, **fields), separators=(",", ":")))


class Desk:
    def __init__(self, pack, db):
        self.pack = Pack(pack)
        self.db = db
        self.lock = RLock()
        self.stats = Counter()
        self.inputs = {k: self.pack.replay(k) for k in SCENARIOS}
        self.cached = {}
        Path(db).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(db)) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS rooms (name TEXT PRIMARY KEY, body TEXT NOT NULL)")
        self.state("Base")
        emit("ingest", districts=len(self.pack.ids), generated=len(self.pack.generated),
             supplied_metrics=len(self.pack.base["dma_metrics"])-len(self.pack.generated))

    def entry(self, case, before, at, actor, kind, **extra):
        return dict(case_id=case["wo_id"], dma_id=case["dma_id"], before=before,
                    status=case["status"], owner=case["owner"], next_step=case["next_step"],
                    at=at, actor=actor, event=kind, **extra)

    def room(self, name, con):
        if name not in SCENARIOS:
            raise ValueError("Unknown replay")
        record = con.execute("SELECT body FROM rooms WHERE name=?", (name,)).fetchone()
        if record:
            return json.loads(record[0])
        if name == "Base":
            state = dict(cases=[], audit=[], revision=0, fallback=False)
            for item in self.inputs[name]["work_orders"]:
                case = dict(item, owner=item.get("assignee_role") or OWNERS[0],
                            next_step={"suspected_leak":"Review field verification plan.",
                                       "pressure_survey":"Verify the district pressure reading.",
                                       "meter_audit":"Reconcile district meter intervals."}.get(item["type"], "Review district records."))
                state["cases"].append(case)
                state["audit"].append(self.entry(case, None, START, "Pack import", "imported"))
        else:
            state = self.room("Base", con)
            state.update(revision=0, fallback=False)
        update = self.inputs[name]["closure"]
        if update:
            case = next(c for c in state["cases"] if c["wo_id"] == update["wo_id"])
            previous = case["status"]
            case.update(update, next_step="Review the next daily metric after repair.")
            state["audit"].append(self.entry(case, previous, update["closed_at"], "Work order feed", "closure imported",
                                              resolution_code=update["resolution_code"], notes=update["notes"], source=update["source"]))
        self.save(name, state, con)
        emit("replay_ingest", replay=name, case_count=len(state["cases"]))
        return state

    @staticmethod
    def save(name, state, con):
        con.execute("INSERT OR REPLACE INTO rooms VALUES (?,?)", (name, json.dumps(state)))

    def state(self, name):
        with self.lock, closing(sqlite3.connect(self.db)) as con, con:
            return self.room(name, con)

    def snapshot(self, name):
        with self.lock:
            if name not in self.cached:
                state = self.state(name)
                started = time.perf_counter()
                result = queue(self.inputs[name], state["cases"], state["fallback"])
                result.update(revision=state["revision"], audit=state["audit"], owners=OWNERS, transitions=TRANSITIONS,
                              scenarios=SCENARIOS, generated=len(self.pack.generated))
                self.cached[name] = result
                self.stats["fusion_runs"] += 1
                emit("fusion", replay=name, version=VERSION, fallback=state["fallback"],
                     elapsed_ms=round((time.perf_counter()-started)*1000, 2), lead=result["rows"][0]["dma_id"])
            return self.cached[name]

    def mutate(self, route, name, body):
        if route == "invalid":
            result = self.pack.invalid_fixture()
            with self.lock:
                self.stats["ingest_rejections"] += sum(r["rejected"] for r in result)
            for row in result:
                emit("ingest_validation", **row)
            return {"results":result}
        if route not in {"case", "fallback"}:
            raise ValueError("Unknown action")
        with self.lock, closing(sqlite3.connect(self.db)) as con, con:
            state = self.room(name, con)
            if body.get("revision") != state["revision"]:
                raise Conflict("Workspace changed. Refresh before saving.")
            if route == "fallback":
                if type(body.get("enabled")) is not bool:
                    raise ValueError("A boolean fallback setting is required")
                state["fallback"] = body["enabled"]
            else:
                self.update_case(name, state, body)
            state["revision"] += 1
            self.save(name, state, con)
            con.commit()
            self.cached.pop(name, None)
            emit("case_event" if route=="case" else "role_mode", replay=name, revision=state["revision"],
                 case_id=state["audit"][-1]["case_id"] if route=="case" else None)
            return self.snapshot(name)

    def update_case(self, name, state, body):
        owner, status, step = (body.get(k) for k in ("owner", "status", "next_step"))
        if owner not in OWNERS or not isinstance(step, str) or not 1 <= len(step.strip()) <= 200:
            raise ValueError("Choose an owner and provide a next step (1–200 characters).")
        dma = body.get("dma_id")
        if dma not in self.pack.ids:
            raise ValueError("Unknown district")
        case = next((c for c in state["cases"] if c["wo_id"] == body.get("case_id")), None)
        if body.get("case_id") and not case:
            raise ValueError("Unknown case")
        before = case["status"] if case else None
        if case:
            if case["dma_id"] != dma or before=="closed" or (before != status and status not in TRANSITIONS[before]):
                raise ValueError("Invalid case transition")
        else:
            if status not in {"open","assigned"} or any(c["dma_id"]==dma and c["status"]!="closed" for c in state["cases"]):
                raise ValueError("Choose an open case or create a new investigation in a district without one.")
            case = dict(wo_id="INV-" + str(1001+len(state["cases"])), dma_id=dma,
                        opened_at=self.inputs[name]["as_of"], type="investigation", source="Operator intake")
            state["cases"].append(case)
        case.update(status=status, owner=owner, assignee_role=owner, next_step=step.strip())
        if status=="closed":
            case.update(closed_at=self.inputs[name]["as_of"], resolution_code="operator_review", notes=step.strip())
        state["audit"].append(self.entry(case, before, self.inputs[name]["as_of"], "Duty coordinator",
                                         "operator update", saved_at=stamp(datetime.now(timezone.utc))))


class Conflict(ValueError):
    pass


class Handler(BaseHTTPRequestHandler):
    server_version = "Waterdesk/1"
    def log_message(self, *args):
        pass

    def send_data(self, status, content, kind="application/json; charset=utf-8"):
        raw = content if isinstance(content, bytes) else json.dumps(content, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def handle_request(self, write):
        desk = self.server.desk
        req = urlsplit(self.path)
        name = parse_qs(req.query).get("scenario", ["Base"])[0]
        with desk.lock:
            desk.stats["requests"] += 1
        try:
            if name not in SCENARIOS:
                raise ValueError("Unknown replay")
            if write:
                origin = self.headers.get("Origin")
                if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                    return self.send_data(403, {"error":"Cross-origin write rejected"})
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 4096 or self.headers.get_content_type() != "application/json":
                    raise ValueError("Expected a small JSON object")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict) or req.path not in {"/api/case","/api/fallback","/api/invalid"}:
                    raise ValueError("Unknown request")
                result = desk.mutate(req.path.split("/")[-1], name, body)
            elif req.path == "/api/queue":
                result = desk.snapshot(name)
            elif req.path == "/api/audit":
                result = desk.state(name)["audit"]
            elif req.path in {"/health","/api/metrics"}:
                state = desk.state(name)
                with desk.lock:
                    result = dict(service="ready", policy=VERSION, scenario=name, counters=dict(desk.stats),
                                  mode="degraded" if state["fallback"] or desk.inputs[name]["sensors"] and
                                  any(s["feed_status"]!="live" for s in desk.inputs[name]["sensors"]) else "normal",
                                  revision=state["revision"])
            elif req.path in {"/","/app.js","/style.css"}:
                filename, mime = {"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
                                  "/style.css":("style.css","text/css")}[req.path]
                return self.send_data(200,(ROOT/"web"/filename).read_bytes(),mime+"; charset=utf-8")
            else:
                return self.send_data(404, {"error":"Unknown route"})
            self.send_data(200, result)
        except Conflict as exc:
            self.send_data(409, {"error":str(exc)})
        except (ValueError, TypeError) as exc:
            with desk.lock:
                desk.stats["bad_requests"] += 1
            self.send_data(400, {"error":str(exc)})
        except sqlite3.Error:
            emit("database_unavailable")
            self.send_data(503, {"error":"Case storage unavailable. Retry before taking action."})

    def do_GET(self):
        self.handle_request(False)

    def do_POST(self):
        self.handle_request(True)


class Server(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pack", default=str(ROOT.parent/"Data_Pack.zip"))
    parser.add_argument("--db", default=str(ROOT/"state"/"waterdesk.sqlite"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    server = Server((args.host, args.port), Handler)
    server.desk = Desk(args.pack, args.db)
    print(f"Waterdesk is ready at http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

