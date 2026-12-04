"""HTTP API + operator UI (Starlette / ASGI).

Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
import csv
from contextlib import asynccontextmanager
import io
import json
import time
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import config, faults, metrics
from .cases import CaseError
from .db import DBUnavailable
from . import engine as engine_mod
from .engine import Engine
from .logging_setup import log, setup_logging

setup_logging()
ENGINE = Engine()
STATIC = config.BASE_DIR / "app" / "static"
INGEST_ENTITIES = {"dma_metrics", "citizen_reports", "work_orders", "pressure_events", "critical_sites", "crews",
                   "landmark_gazetteer", "pressure_feed_status", "work_order_update"}


def J(data, status=200):
    return JSONResponse(data, status_code=status)


def err(msg, status=400, **extra):
    return J({"error": msg, **extra}, status)


_QUEUE_CACHE = {}


def _light(it):
    out = {k: v for k, v in it.items() if k not in ("role_outputs", "diagnosis")}
    d = it.get("diagnosis")
    if d:   # queue stays light: diagnosis summary only; the detail endpoint carries the ledger
        out["diagnosis"] = {k: d[k] for k in ("top", "top_label", "top_p", "certainty", "p_problem", "decision_best",
                                              "agrees_with_policy", "ambiguous")}
    return out


def _require_admin(request):
    if config.ADMIN_TOKEN and request.headers.get("x-admin-token") != config.ADMIN_TOKEN:
        return err("admin token required (X-Admin-Token)", 401)
    return None


async def _json(request):
    body = await request.body()
    if len(body) > config.MAX_BODY_BYTES:
        raise ValueError("body too large")
    return json.loads(body or b"{}")


# ------------------------------------------------------------------ health / metrics
async def health(request):
    return J({"status": "ok", "version": config.APP_VERSION})


async def ready(request):
    checks = {}
    try:
        ENGINE.db.one("SELECT 1 x")
        checks["db"] = "ok"
    except DBUnavailable as e:
        checks["db"] = f"unavailable: {e}"
    snap = ENGINE.snapshot or {}
    rs = ENGINE.role_status
    checks["roles"] = {k: ("up" if v["up"] else "down" if v["up"] is False else "unknown") for k, v in rs.items()}
    checks["ingest"] = snap.get("global_ingest_status", "unknown")
    checks["degraded_dmas"] = snap.get("degraded_dmas", [])
    healthy = checks["db"] == "ok" and all(v != "down" for v in checks["roles"].values())
    status = "ok" if healthy and checks["ingest"] == "ok" else "degraded"
    return J({"status": status, "checks": checks, "faults": faults.snapshot(),
              "policy_version": config.POLICY_VERSION}, 200)


async def prom(request):
    return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")


# ------------------------------------------------------------------ queue / dma / map
def queue(request):
    fresh = request.query_params.get("fresh") == "1"
    try:
        snap, cached = ENGINE.queue(fresh=fresh)
    except DBUnavailable as e:
        return err(f"database unavailable and no cached snapshot: {e}", 503)
    fs = faults.snapshot()
    key = (id(snap), snap.get("generated_at"), cached, tuple(sorted(fs.items())))
    body = _QUEUE_CACHE.get(key)
    if body is None:      # serialise once per snapshot, not once per request (the hot read path)
        out = {k: v for k, v in snap.items() if k != "items"}
        out["items"] = [_light(i) for i in snap["items"]]
        out["served_from_cache"] = cached
        out["read_only"] = cached
        out["faults"] = fs
        body = json.dumps(out, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        _QUEUE_CACHE.clear()
        _QUEUE_CACHE[key] = body
    return Response(body, media_type="application/json")


def dma(request):
    d = ENGINE.dma_detail(request.path_params["dma_id"])
    return J(d) if d else err("unknown DMA", 404)


def map_data(request):
    return J(ENGINE.map_data())


def status(request):
    snap = ENGINE.snapshot or {}
    try:
        boot = ENGINE.db.kv_get("bootstrap")
        counts = {t: ENGINE.db.one(f"SELECT COUNT(*) n FROM {t}")["n"] for t in
                  ("dma", "metrics", "reports", "work_orders", "pressure_events", "cases", "audit", "rejections")}
        gen = ENGINE.db.one("SELECT COUNT(*) n FROM metrics WHERE is_generated=1")["n"]
    except DBUnavailable:
        boot, counts, gen = None, {}, None
    return J({"app_version": config.APP_VERSION, "policy_version": config.POLICY_VERSION,
              "model_versions": config.MODEL_VERSIONS, "role_status": ENGINE.role_status, "faults": faults.snapshot(),
              "as_of": snap.get("as_of"), "global_ingest_status": snap.get("global_ingest_status"),
              "applied_scenarios": ENGINE.applied, "bootstrap": boot, "counts": counts,
              "generated_metric_rows": gen, "last_compute_ms": snap.get("compute_ms"),
              "metrics_summary": {"http_requests": metrics.HTTP_REQUESTS.total(),
                                  "ingest_rejections": metrics.INGEST_REJECTS.total(),
                                  "case_transitions": metrics.CASE_TRANSITIONS.total(),
                                  "db_errors": metrics.DB_ERRORS.total(),
                                  "cache_served": metrics.CACHE_SERVED.total()}})


# ------------------------------------------------------------------ cases / audit
def cases_list(request):
    try:
        return J(ENGINE.cases.list(request.query_params.get("status")))
    except DBUnavailable:
        return err("database unavailable - case list is read-only from snapshot", 503,
                   snapshot_cases=[i.get("case") for i in (ENGINE.snapshot or {}).get("items", []) if i.get("case")])


def case_get(request):
    try:
        return J(ENGINE.cases.get(request.path_params["case_id"]))
    except CaseError as e:
        return err(str(e), e.status)


async def case_action(request):
    try:
        body = await _json(request)
        if not isinstance(body, dict):
            return err("JSON object expected")
        return J(ENGINE.case_action(request.path_params["case_id"], body))
    except CaseError as e:
        return err(str(e), e.status)
    except DBUnavailable:
        return err("database unavailable - UI is read-only, retry shortly", 503)
    except ValueError as e:
        return err(f"invalid JSON: {e}")


async def case_create(request):
    try:
        body = await _json(request)
        return J(ENGINE.create_case(body.get("dma_id", ""), (body.get("actor") or "coordinator")[:60]))
    except (ValueError, KeyError) as e:
        return err(str(e))
    except DBUnavailable:
        return err("database unavailable", 503)


def audit(request):
    ent = request.query_params.get("entity_id")
    try:
        rows = ENGINE.db.query("SELECT * FROM audit" + (" WHERE entity_id=?" if ent else "") + " ORDER BY id",
                               (ent,) if ent else ())
    except DBUnavailable:
        return err("database unavailable", 503)
    return J(rows)


def audit_export(request):
    rows = ENGINE.db.query("SELECT * FROM audit ORDER BY id")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else ["id"])
    w.writeheader()
    w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=case_audit.csv"})


def audit_export_json(request):
    try:
        rows = ENGINE.db.query("SELECT * FROM audit ORDER BY id")
    except DBUnavailable:
        return err("database unavailable", 503)
    for r in rows:
        try:
            r["details"] = json.loads(r["details"] or "{}")
        except (TypeError, ValueError):
            pass
    return Response(json.dumps(rows, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": "attachment; filename=case_audit.json"})


def work_orders(request):
    return J(ENGINE.db.query("SELECT * FROM work_orders ORDER BY opened_at"))


# ------------------------------------------------------------------ ingest / scenarios / admin
async def ingest(request):
    entity = request.path_params["entity"]
    if entity not in INGEST_ENTITIES:
        return err(f"unknown entity; one of {sorted(INGEST_ENTITIES)}", 404)
    raw = await request.body()
    if len(raw) > config.MAX_BODY_BYTES:
        return err("body too large", 413)
    source = (request.query_params.get("source") or "api_upload")[:60]
    try:
        if entity in ("pressure_feed_status", "work_order_update"):
            payload = json.loads(raw)
        else:
            payload = raw.decode("utf-8")
        return J(ENGINE.ingest(entity, payload, source))
    except (ValueError, UnicodeDecodeError) as e:
        log("api", "ingest rejected", level=30, entity=entity, error=str(e))
        return err(f"invalid payload: {e}")
    except DBUnavailable:
        return err("database unavailable - ingest not accepted, retry", 503)


def rejections(request):
    rows = ENGINE.db.query("SELECT * FROM rejections ORDER BY id DESC LIMIT 200")
    for r in rows:
        r["reasons"] = json.loads(r["reasons"])
        r["row_redacted"] = json.loads(r["row_redacted"])
    return J(rows)


def events(request):
    kind = request.query_params.get("kind")
    rows = ENGINE.db.query("SELECT * FROM events" + (" WHERE kind=?" if kind else "") + " ORDER BY id DESC LIMIT 100",
                           (kind,) if kind else ())
    for r in rows:
        r["payload"] = json.loads(r["payload"])
    return J(rows)


def scenarios(request):
    engine_mod.SCENARIOS = engine_mod.discover_scenarios()
    return J([{"id": k, "title": v[0], "folder": v[1], "applied": k in ENGINE.applied}
              for k, v in engine_mod.SCENARIOS.items()])


def scenario_apply(request):
    if (r := _require_admin(request)):
        return r
    sids = request.path_params["sid"].upper()
    try:
        results = [ENGINE.apply_scenario(s) for s in sids]  # "BC" replays B then C on the same baseline
        return J(results if len(results) > 1 else results[0])
    except KeyError:
        return err("unknown scenario", 404)
    except DBUnavailable:
        return err("database unavailable", 503)


def reset(request):
    if (r := _require_admin(request)):
        return r
    faults.clear()
    snap = ENGINE.bootstrap(reset=True)
    return J({"status": "reset", "as_of": snap["as_of"]})


async def fault(request):
    if (r := _require_admin(request)):
        return r
    if request.method == "GET":
        return J(faults.snapshot())
    body = await _json(request)
    try:
        faults.set_fault(body.get("name"), body.get("on"))
    except KeyError:
        return err(f"unknown fault; one of {list(faults.KNOWN)}")
    log("admin", "fault toggled", name=body.get("name"), on=bool(body.get("on")))
    ENGINE.mark_dirty()
    return J(faults.snapshot())


def index(request):
    return FileResponse(STATIC / "index.html")


# ------------------------------------------------------------------ middleware
class Observe(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        t = time.perf_counter()
        route = request.url.path
        for r in app.routes:
            m, _ = r.matches(request.scope)
            if m.name == "FULL" and getattr(r, "path", None):
                route = r.path
                break
        origin = request.headers.get("origin")
        if (request.method in ("POST", "PUT", "PATCH", "DELETE") and origin and origin != "null"
                and urlsplit(origin).netloc != request.headers.get("host")):
            # a page on another site must not be able to reset data, flip faults or act on cases
            log("api", "cross-origin write rejected", level=30, path=route, origin=origin)
            resp = err("cross-origin write rejected", 403)
            resp.headers["X-Policy-Version"] = config.POLICY_VERSION
            return resp
        try:
            resp = await call_next(request)
        except Exception as e:
            log("api", "unhandled error", level=40, path=route, error=str(e))
            resp = err("internal error", 500)
        dt = time.perf_counter() - t
        if not route.startswith("/static"):
            metrics.HTTP_REQUESTS.inc(method=request.method, route=route, status=resp.status_code)
            metrics.HTTP_LATENCY.observe(dt, route=route)
        resp.headers["X-Policy-Version"] = config.POLICY_VERSION
        resp.headers["X-Response-Ms"] = f"{dt * 1000:.1f}"
        return resp


def startup():
    ENGINE.bootstrap(reset=config.RESET_ON_START)
    log("api", "platform started", version=config.APP_VERSION, policy=config.POLICY_VERSION,
        data_pack=str(config.DATA_PACK_DIR))


routes = [
    Route("/", index), Route("/health", health), Route("/ready", ready), Route("/metrics", prom),
    Route("/api/status", status), Route("/api/queue", queue), Route("/api/map", map_data),
    Route("/api/dma/{dma_id}", dma),
    Route("/api/cases", cases_list), Route("/api/cases", case_create, methods=["POST"]),
    Route("/api/cases/{case_id}", case_get), Route("/api/cases/{case_id}/actions", case_action, methods=["POST"]),
    Route("/api/audit", audit), Route("/api/audit/export.csv", audit_export),
    Route("/api/audit/export.json", audit_export_json),
    Route("/api/work_orders", work_orders),
    Route("/api/ingest/{entity}", ingest, methods=["POST"]), Route("/api/ingest/rejections", rejections),
    Route("/api/events", events), Route("/api/scenarios", scenarios),
    Route("/api/scenarios/{sid}/apply", scenario_apply, methods=["POST"]),
    Route("/api/admin/reset", reset, methods=["POST"]),
    Route("/api/admin/faults", fault, methods=["GET", "POST"]),
    Mount("/static", StaticFiles(directory=str(STATIC)), name="static"),
]


@asynccontextmanager
async def lifespan(_app):
    startup()
    yield


app = Starlette(routes=routes, lifespan=lifespan)
app.add_middleware(Observe)
