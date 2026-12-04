"""Core intelligence, DMA detail, GeoJSON map, and crews endpoints."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException

from ..db import get_connection
from ..services.ingest import fetch_production_metrics
from ..services.intelligence import run_intelligence_pipeline
from ..services.runtime import runtime_state

router = APIRouter(prefix="/api", tags=["intelligence"])


def _run_pipeline_with_state() -> dict[str, Any]:
    conn = get_connection(runtime_state.db_path)
    try:
        disabled = runtime_state.get_disabled_internal_roles()
        res = run_intelligence_pipeline(conn, disabled_roles=disabled)
        runtime_state.record_fusion_run()
        return res
    finally:
        conn.close()


@router.get("/queue")
def get_priority_queue() -> dict[str, Any]:
    """Return ranked DMA priority queue plus policy, scenario, degradation, and crew metadata."""
    res = _run_pipeline_with_state()
    ranked = res["ranked_dmas"]
    degraded_count = sum(1 for item in ranked if item["degraded_mode"])

    return {
        "metadata": {
            "policy_version": runtime_state.policy_version,
            "active_scenario": runtime_state.active_scenario,
            "disabled_roles": runtime_state.get_disabled_api_roles(),
            "fallback_active": res["fallback_active"],
            "missing_roles": res["missing_roles"],
            "global_ingest_status": res["global_ingest_status"],
            "degraded_dma_count": degraded_count,
            "available_crews": res["crew_capacity"]["available_crews"],
            "total_available_slots": res["crew_capacity"]["total_available_slots"],
        },
        "queue": ranked,
    }


@router.get("/dmas/{dma_id}")
def get_dma_detail(dma_id: str) -> dict[str, Any]:
    """Return full DMA metadata, 32-day production time-series, reports, WOs, pressure, sites, and fusion breakdown."""
    conn = get_connection(runtime_state.db_path)
    try:
        dma_row = conn.execute(
            "SELECT * FROM dma_master WHERE dma_id = ?", (dma_id,)
        ).fetchone()
        if dma_row is None:
            raise HTTPException(status_code=404, detail=f"DMA '{dma_id}' not found")

        dma_meta = dict(dma_row)
        if dma_meta.get("boundary_geojson"):
            dma_meta["boundary_geojson"] = json.loads(dma_meta["boundary_geojson"])

        # Production-safe metrics only (never exposes ground_truth_tag)
        history = fetch_production_metrics(conn, dma_id=dma_id)

        reports = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM citizen_reports WHERE dma_id_hint = ? ORDER BY ts DESC",
                (dma_id,),
            ).fetchall()
        ]
        work_orders = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM work_orders WHERE dma_id = ? ORDER BY opened_at DESC",
                (dma_id,),
            ).fetchall()
        ]
        pressure_events = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM pressure_events WHERE dma_id = ? ORDER BY ts_start DESC",
                (dma_id,),
            ).fetchall()
        ]
        critical_sites = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM critical_sites WHERE dma_id = ? ORDER BY site_id ASC",
                (dma_id,),
            ).fetchall()
        ]
        sensors = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM pressure_feed_status WHERE dma_id = ? ORDER BY sensor_id ASC",
                (dma_id,),
            ).fetchall()
        ]

        disabled = runtime_state.get_disabled_internal_roles()
        pipeline_res = run_intelligence_pipeline(conn, disabled_roles=disabled)
        runtime_state.record_fusion_run()
        intel = next(
            (item for item in pipeline_res["ranked_dmas"] if item["dma_id"] == dma_id),
            None,
        )

        return {
            "dma": dma_meta,
            "history": history,
            "citizen_reports": reports,
            "work_orders": work_orders,
            "pressure_events": pressure_events,
            "critical_sites": critical_sites,
            "sensors": sensors,
            "intelligence": intel,
        }
    finally:
        conn.close()


@router.get("/map")
def get_map_geojson() -> dict[str, Any]:
    """Return GeoJSON FeatureCollection with DMA polygons/centroids, critical sites, and live rank/scores."""
    conn = get_connection(runtime_state.db_path)
    try:
        disabled = runtime_state.get_disabled_internal_roles()
        pipeline_res = run_intelligence_pipeline(conn, disabled_roles=disabled)
        runtime_state.record_fusion_run()
        intel_by_dma = {item["dma_id"]: item for item in pipeline_res["ranked_dmas"]}

        dma_rows = conn.execute("SELECT * FROM dma_master ORDER BY dma_id").fetchall()
        site_rows = conn.execute("SELECT * FROM critical_sites ORDER BY site_id").fetchall()

        dma_features: list[dict[str, Any]] = []
        for row in dma_rows:
            dma_id = row["dma_id"]
            intel = intel_by_dma.get(dma_id, {})
            has_polygon = bool(row["boundary_geojson"])
            geometry = (
                json.loads(row["boundary_geojson"])
                if has_polygon
                else {
                    "type": "Point",
                    "coordinates": [row["centroid_lon"], row["centroid_lat"]],
                }
            )
            dma_features.append(
                {
                    "type": "Feature",
                    "geometry": geometry,
                    "properties": {
                        "feature_kind": "dma_polygon" if has_polygon else "dma_centroid",
                        "dma_id": dma_id,
                        "name": row["name"],
                        "zone_code": row["zone_code"],
                        "centroid_lat": row["centroid_lat"],
                        "centroid_lon": row["centroid_lon"],
                        "population_est": row["population_est"],
                        "rank": intel.get("rank"),
                        "pattern_type": intel.get("pattern_type"),
                        "fusion_score": intel.get("fusion_score"),
                        "confidence": intel.get("confidence"),
                        "confidence_label": intel.get("confidence_label"),
                        "degraded_mode": intel.get("degraded_mode", False),
                        "review_required": intel.get("review_required", False),
                        "feed_status": intel.get("feed_status"),
                    },
                }
            )

        site_features: list[dict[str, Any]] = [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [s["lon"], s["lat"]],
                },
                "properties": {
                    "feature_kind": "critical_site",
                    "site_id": s["site_id"],
                    "name": s["name"],
                    "site_type": s["site_type"],
                    "dma_id": s["dma_id"],
                },
            }
            for s in site_rows
        ]

        return {
            "type": "FeatureCollection",
            "metadata": {
                "active_scenario": runtime_state.active_scenario,
                "global_ingest_status": pipeline_res["global_ingest_status"],
                "polygon_dma_count": sum(1 for f in dma_features if f["properties"]["feature_kind"] == "dma_polygon"),
                "centroid_only_dma_count": sum(1 for f in dma_features if f["properties"]["feature_kind"] == "dma_centroid"),
                "critical_site_count": len(site_features),
            },
            "features": dma_features + site_features,
        }
    finally:
        conn.close()


@router.get("/crews")
def list_crews() -> dict[str, Any]:
    """Return all crews from SQLite so operators can assign cases to available crews."""
    conn = get_connection(runtime_state.db_path)
    try:
        rows = [
            dict(r)
            for r in conn.execute("SELECT * FROM crews ORDER BY status ASC, crew_id ASC").fetchall()
        ]
        available = [c for c in rows if c["status"] == "available"]
        return {
            "total": len(rows),
            "available_count": len(available),
            "total_available_slots": sum(int(c["max_jobs_per_shift"] or 1) for c in available),
            "crews": rows,
        }
    finally:
        conn.close()
