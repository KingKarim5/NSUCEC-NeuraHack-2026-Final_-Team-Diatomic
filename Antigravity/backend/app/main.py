"""FastAPI application entrypoint, observability, middleware, CORS, and baseline startup."""

from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .db import get_connection
from .routers import cases, intelligence, ops
from .services.ingest import reset_to_baseline
from .services.runtime import redact_pii, runtime_state

logger = logging.getLogger("water_loss.api")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def ensure_baseline_db() -> None:
    """Auto-initialize SQLite baseline if DB does not exist or dma_master is empty."""
    db_path = runtime_state.db_path
    needs_init = not db_path.exists()
    if not needs_init:
        conn = get_connection(db_path)
        try:
            tbl = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='dma_master'"
            ).fetchone()
            if tbl is None:
                needs_init = True
            else:
                count = conn.execute("SELECT COUNT(*) FROM dma_master").fetchone()[0]
                needs_init = count == 0
        finally:
            conn.close()

    if needs_init:
        reset_to_baseline(db_path=db_path)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    ensure_baseline_db()
    yield


app = FastAPI(
    title="Water Loss & Leak Prioritization Command Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def structured_logging_middleware(request: Request, call_next: Any) -> Any:
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 3)
        runtime_state.record_request(status_code, latency_ms)
        log_record = {
            "event": "http_request",
            "method": request.method,
            "path": redact_pii(str(request.url.path)),
            "query": redact_pii(str(request.url.query)),
            "status_code": status_code,
            "latency_ms": latency_ms,
        }
        logger.info(json.dumps(log_record, ensure_ascii=False))


app.include_router(intelligence.router)
app.include_router(cases.router)
app.include_router(ops.router)


@app.get("/health", tags=["observability"])
def health_check() -> dict[str, Any]:
    """Return service health (ok or degraded), DB connectivity, row counts, disabled roles, and feed summary."""
    ensure_baseline_db()
    conn = get_connection(runtime_state.db_path)
    try:
        db_ok = conn.execute("SELECT 1").fetchone()[0] == 1
        row_counts = {
            "dma_master": conn.execute("SELECT COUNT(*) FROM dma_master").fetchone()[0],
            "dma_metrics": conn.execute("SELECT COUNT(*) FROM dma_metrics").fetchone()[0],
            "citizen_reports": conn.execute("SELECT COUNT(*) FROM citizen_reports").fetchone()[0],
            "work_orders": conn.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0],
            "cases": conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0],
            "ingest_errors": conn.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0],
        }
        feed_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT sensor_id, dma_id, feed_status, last_live_at, global_ingest_status "
                "FROM pressure_feed_status ORDER BY dma_id ASC"
            ).fetchall()
        ]
        global_ingest = feed_rows[0]["global_ingest_status"] if feed_rows else "ok"
        degraded_sensors = sum(1 for f in feed_rows if f["feed_status"] in ("stale", "offline"))
        disabled_roles = runtime_state.get_disabled_api_roles()

        is_degraded = (
            not db_ok
            or global_ingest != "ok"
            or degraded_sensors > 0
            or len(disabled_roles) > 0
        )

        return {
            "status": "degraded" if is_degraded else "ok",
            "db_connected": db_ok,
            "active_scenario": runtime_state.active_scenario,
            "disabled_roles": disabled_roles,
            "row_counts": row_counts,
            "pressure_feed_status": {
                "global_ingest_status": global_ingest,
                "degraded_sensor_count": degraded_sensors,
                "sensors": feed_rows,
            },
        }
    finally:
        conn.close()


@app.get("/metrics", tags=["observability"])
def observability_metrics() -> dict[str, Any]:
    """Return JSON observability metrics for requests, latency, fusion runs, ingest, degradation, and cases."""
    ensure_baseline_db()
    conn = get_connection(runtime_state.db_path)
    try:
        ingest_rejections = conn.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0]
        degraded_dmas = conn.execute(
            "SELECT COUNT(DISTINCT dma_id) FROM pressure_feed_status WHERE feed_status IN ('stale', 'offline')"
        ).fetchone()[0]
        open_cases = conn.execute(
            "SELECT COUNT(*) FROM cases WHERE status != 'closed'"
        ).fetchone()[0]
    finally:
        conn.close()

    snap = runtime_state.metrics_snapshot()
    return {
        "total_requests": snap["total_requests"],
        "error_count": snap["error_count"],
        "p50_latency_ms": snap["p50_latency_ms"],
        "p95_latency_ms": snap["p95_latency_ms"],
        "fusion_runs": snap["fusion_runs"],
        "ingest_rejections": ingest_rejections,
        "degraded_dmas": degraded_dmas,
        "open_cases": open_cases,
        "active_scenario": snap["active_scenario"],
        "disabled_roles": snap["disabled_roles"],
    }
