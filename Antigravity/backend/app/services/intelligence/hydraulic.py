"""Role 2: Hydraulic / Operational Stress & Feed Health."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from ..ingest import fetch_production_metrics

SEVERITY_WEIGHTS = {"high": 0.45, "medium": 0.30, "low": 0.12}
OPEN_WO_STATUSES = {"open", "assigned", "in_progress", "escalated"}


def _parse_utc(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def run_hydraulic_role(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Score pressure events, open work order age/SLA, and per-DMA sensor feed health."""
    dma_ids = [r["dma_id"] for r in conn.execute("SELECT dma_id FROM dma_master ORDER BY dma_id").fetchall()]

    # Latest production metric per DMA (never reads ground_truth_tag)
    latest_metric_by_dma: dict[str, dict[str, Any]] = {}
    for row in fetch_production_metrics(conn):
        latest_metric_by_dma[row["dma_id"]] = row

    # Reference timestamp = latest metric timestamp in DB (deterministic)
    all_ts = [_parse_utc(m["ts"]) for m in latest_metric_by_dma.values()]
    ref_dt = max(all_ts) if all_ts else datetime(2025, 12, 1, 18, 0, tzinfo=timezone.utc)

    pe_by_dma: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM pressure_events ORDER BY ts_start DESC").fetchall():
        pe_by_dma[r["dma_id"]].append(dict(r))

    wo_by_dma: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM work_orders ORDER BY opened_at DESC").fetchall():
        wo_by_dma[r["dma_id"]].append(dict(r))

    feed_by_dma: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM pressure_feed_status ORDER BY sensor_id").fetchall():
        feed_by_dma[r["dma_id"]].append(dict(r))

    results: dict[str, dict[str, Any]] = {}

    for dma_id in dma_ids:
        events = pe_by_dma.get(dma_id, [])
        wos = wo_by_dma.get(dma_id, [])
        feeds = feed_by_dma.get(dma_id, [])
        latest_m = latest_metric_by_dma.get(dma_id, {})
        flags = list(latest_m.get("data_quality_flags", []))
        overlay_applied_at = latest_m.get("overlay_applied_at")

        # Score pressure events (ongoing events with ts_end=None get higher weight)
        pressure_score = 0.0
        active_events: list[dict[str, Any]] = []
        for ev in events:
            sev_w = SEVERITY_WEIGHTS.get(ev["severity"], 0.1)
            ongoing_bonus = 0.15 if ev["ts_end"] is None else 0.0
            low_kpa_bonus = 0.10 if ev["pressure_kpa"] < 140 else 0.0
            pressure_score = max(pressure_score, sev_w + ongoing_bonus + low_kpa_bonus)
            active_events.append(
                {
                    "event_id": ev["event_id"],
                    "severity": ev["severity"],
                    "pressure_kpa": ev["pressure_kpa"],
                    "ongoing": ev["ts_end"] is None,
                    "ts_start": ev["ts_start"],
                    "ts_end": ev["ts_end"],
                }
            )

        # Score open work orders (closed WOs contribute 0 stress)
        open_wos = [w for w in wos if w["status"] in OPEN_WO_STATUSES]
        closed_wos = [w for w in wos if w["status"] == "closed"]

        wo_score = 0.0
        open_wo_summaries: list[dict[str, Any]] = []
        for w in open_wos:
            age_days = max(0.0, (ref_dt - _parse_utc(w["opened_at"])).total_seconds() / 86400.0)
            sla_hrs = w["sla_hours_remaining"]
            age_factor = min(0.20, age_days * 0.015)
            sla_factor = 0.18 if (sla_hrs is not None and sla_hrs <= 48) else 0.08
            type_factor = 0.12 if w["type"] in ("suspected_leak", "pressure_survey") else 0.04
            wo_score = max(wo_score, age_factor + sla_factor + type_factor)
            open_wo_summaries.append(
                {
                    "wo_id": w["wo_id"],
                    "type": w["type"],
                    "status": w["status"],
                    "priority_hint": w["priority_hint"],
                    "sla_hours_remaining": sla_hrs,
                    "age_days": round(age_days, 1),
                    "assignee_role": w["assignee_role"],
                }
            )

        # Determine sensor feed health
        if feeds:
            statuses = [f["feed_status"] for f in feeds]
            if "offline" in statuses:
                feed_status = "offline"
            elif "stale" in statuses:
                feed_status = "stale"
            else:
                feed_status = "live"
            last_live_at = min(f["last_live_at"] for f in feeds)
            global_ingest_status = feeds[0]["global_ingest_status"]
        else:
            feed_status = "no_sensor"
            last_live_at = None
            global_ingest_status = "ok"

        is_degraded = feed_status in ("stale", "offline") or ("stale" in flags)

        # If all work orders are closed (Scenario E) and no new pressure event after closure, dampen pressure stress
        if not open_wos and closed_wos:
            latest_closed = max(
                (_parse_utc(w["closed_at"]) for w in closed_wos if w.get("closed_at")),
                default=None,
            )
            if latest_closed is not None and all(
                _parse_utc(ev["ts_start"]) <= latest_closed for ev in events
            ):
                pressure_score *= 0.25

        hydraulic_score = round(min(1.0, pressure_score + wo_score), 4)

        results[dma_id] = {
            "dma_id": dma_id,
            "role": "hydraulic",
            "hydraulic_score": hydraulic_score,
            "feed_status": feed_status,
            "last_live_at": last_live_at,
            "global_ingest_status": global_ingest_status,
            "overlay_applied_at": overlay_applied_at,
            "data_quality_flags": flags,
            "is_degraded": is_degraded,
            "active_pressure_events": active_events,
            "open_work_orders": open_wo_summaries,
            "closed_work_orders": [
                {
                    "wo_id": w["wo_id"],
                    "status": w["status"],
                    "closed_at": w["closed_at"],
                    "resolution_code": w["resolution_code"],
                }
                for w in closed_wos
            ],
        }

    return results
