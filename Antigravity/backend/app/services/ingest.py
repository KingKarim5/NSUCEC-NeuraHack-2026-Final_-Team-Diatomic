"""Strict schema-validated ingest engine and baseline reset service."""

from __future__ import annotations

import csv
import json
import logging
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar

from pydantic import BaseModel, ValidationError

from ..config import BACKEND_DATA_DIR, DATA_PACK_DIR, DB_PATH, ROOT_DIR
from ..db import drop_all_tables, get_connection, init_db
from ..models.schemas import (
    CitizenReportRecord,
    CrewRecord,
    CriticalSiteRecord,
    DmaMasterRecord,
    DmaMetricRecord,
    LandmarkGazetteerRecord,
    PressureEventRecord,
    PressureFeedStatusPayload,
    WorkOrderRecord,
    WorkOrderUpdateRecord,
)

logger = logging.getLogger("water_loss.ingest")

T = TypeVar("T", bound=BaseModel)

EXTENDED_METRICS_PATH = BACKEND_DATA_DIR / "dma_metrics_extended.csv"
EXTEND_SCRIPT_PATH = ROOT_DIR / "scripts" / "extend_history.py"


@dataclass
class IngestResult:
    entity_type: str
    source_file: str
    accepted: int = 0
    rejected: int = 0
    errors: list[dict[str, Any]] = field(default_factory=list)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _format_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", ()))
        msg = err.get("msg", "validation error")
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


def _log_ingest_error(
    conn: sqlite3.Connection,
    *,
    source_file: str,
    row_number: int | None,
    entity_type: str,
    reason: str,
    raw_payload: Any,
) -> dict[str, Any]:
    created_at = _utc_now()
    payload_str = json.dumps(raw_payload, ensure_ascii=False)
    conn.execute(
        """
        INSERT INTO ingest_errors (source_file, row_number, entity_type, reason, raw_payload, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (source_file, row_number, entity_type, reason, payload_str, created_at),
    )
    logger.warning(
        "Ingest rejected row | entity=%s file=%s row=%s reason=%s",
        entity_type,
        source_file,
        row_number,
        reason,
    )
    return {
        "source_file": source_file,
        "row_number": row_number,
        "entity_type": entity_type,
        "reason": reason,
        "raw_payload": raw_payload,
    }


def _known_dma_ids(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT dma_id FROM dma_master").fetchall()
    return {r["dma_id"] for r in rows}


def _ingest_csv(
    conn: sqlite3.Connection,
    csv_path: Path,
    entity_type: str,
    model_cls: type[T],
    insert_fn: Callable[[sqlite3.Connection, T], None],
    fk_check: Callable[[T, set[str]], str | None] | None = None,
) -> IngestResult:
    result = IngestResult(entity_type=entity_type, source_file=str(csv_path.name))
    known_dmas = _known_dma_ids(conn) if fk_check is not None else set()

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row_num, raw_row in enumerate(reader, start=2):
            try:
                record = model_cls.model_validate(raw_row)
            except ValidationError as exc:
                reason = _format_validation_error(exc)
                err = _log_ingest_error(
                    conn,
                    source_file=csv_path.name,
                    row_number=row_num,
                    entity_type=entity_type,
                    reason=reason,
                    raw_payload=raw_row,
                )
                result.rejected += 1
                result.errors.append(err)
                continue

            if fk_check is not None:
                fk_error = fk_check(record, known_dmas)
                if fk_error is not None:
                    err = _log_ingest_error(
                        conn,
                        source_file=csv_path.name,
                        row_number=row_num,
                        entity_type=entity_type,
                        reason=fk_error,
                        raw_payload=raw_row,
                    )
                    result.rejected += 1
                    result.errors.append(err)
                    continue

            try:
                insert_fn(conn, record)
                result.accepted += 1
            except sqlite3.IntegrityError as exc:
                err = _log_ingest_error(
                    conn,
                    source_file=csv_path.name,
                    row_number=row_num,
                    entity_type=entity_type,
                    reason=f"database integrity error: {exc}",
                    raw_payload=raw_row,
                )
                result.rejected += 1
                result.errors.append(err)

    conn.commit()
    return result


def ingest_dma_master(conn: sqlite3.Connection, csv_path: Path) -> IngestResult:
    def _insert(c: sqlite3.Connection, rec: DmaMasterRecord) -> None:
        c.execute(
            """
            INSERT INTO dma_master (
                dma_id, name, zone_code, centroid_lat, centroid_lon,
                population_est, pipe_km_est, parent_dma_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(dma_id) DO UPDATE SET
                name = excluded.name,
                zone_code = excluded.zone_code,
                centroid_lat = excluded.centroid_lat,
                centroid_lon = excluded.centroid_lon,
                population_est = excluded.population_est,
                pipe_km_est = excluded.pipe_km_est,
                parent_dma_id = excluded.parent_dma_id
            """,
            (
                rec.dma_id,
                rec.name,
                rec.zone_code,
                rec.centroid_lat,
                rec.centroid_lon,
                rec.population_est,
                rec.pipe_km_est,
                rec.parent_dma_id,
            ),
        )

    return _ingest_csv(conn, csv_path, "dma_master", DmaMasterRecord, _insert)


def ingest_dma_boundaries(conn: sqlite3.Connection, geojson_path: Path) -> int:
    data = json.loads(geojson_path.read_text(encoding="utf-8"))
    updated = 0
    for feature in data.get("features", []):
        dma_id = feature.get("properties", {}).get("dma_id")
        geometry = feature.get("geometry")
        if dma_id and geometry:
            cur = conn.execute(
                "UPDATE dma_master SET boundary_geojson = ? WHERE dma_id = ?",
                (json.dumps(geometry), dma_id),
            )
            updated += cur.rowcount
    conn.commit()
    return updated


def ingest_dma_metrics(conn: sqlite3.Connection, csv_path: Path) -> IngestResult:
    def _fk(rec: DmaMetricRecord, known: set[str]) -> str | None:
        if rec.dma_id not in known:
            return f"unknown dma_id '{rec.dma_id}' (not in dma_master)"
        return None

    def _insert(c: sqlite3.Connection, rec: DmaMetricRecord) -> None:
        c.execute(
            """
            INSERT INTO dma_metrics (
                dma_id, ts, metered_consumption_kl, night_flow_kl_h, inflow_kl,
                data_quality_flags, ground_truth_tag, is_synthetic_extension
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(dma_id, ts) DO UPDATE SET
                metered_consumption_kl = excluded.metered_consumption_kl,
                night_flow_kl_h = excluded.night_flow_kl_h,
                inflow_kl = excluded.inflow_kl,
                data_quality_flags = excluded.data_quality_flags,
                ground_truth_tag = COALESCE(excluded.ground_truth_tag, dma_metrics.ground_truth_tag),
                is_synthetic_extension = excluded.is_synthetic_extension
            """,
            (
                rec.dma_id,
                rec.ts,
                rec.metered_consumption_kl,
                rec.night_flow_kl_h,
                rec.inflow_kl,
                json.dumps(rec.data_quality_flags),
                rec.ground_truth_tag,
                1 if rec.is_synthetic_extension else 0,
            ),
        )

    return _ingest_csv(conn, csv_path, "dma_metrics", DmaMetricRecord, _insert, fk_check=_fk)


def ingest_citizen_reports(conn: sqlite3.Connection, csv_path: Path) -> IngestResult:
    def _fk(rec: CitizenReportRecord, known: set[str]) -> str | None:
        if rec.dma_id_hint is not None and rec.dma_id_hint not in known:
            return f"unknown dma_id_hint '{rec.dma_id_hint}' (not in dma_master)"
        return None

    def _insert(c: sqlite3.Connection, rec: CitizenReportRecord) -> None:
        c.execute(
            """
            INSERT INTO citizen_reports (
                report_id, ts, channel, text, language,
                landmark, dma_id_hint, lat, lon, duplicate_of
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_id) DO UPDATE SET
                ts = excluded.ts,
                channel = excluded.channel,
                text = excluded.text,
                language = excluded.language,
                landmark = excluded.landmark,
                dma_id_hint = excluded.dma_id_hint,
                lat = excluded.lat,
                lon = excluded.lon,
                duplicate_of = excluded.duplicate_of
            """,
            (
                rec.report_id,
                rec.ts,
                rec.channel,
                rec.text,
                rec.language,
                rec.landmark,
                rec.dma_id_hint,
                rec.lat,
                rec.lon,
                rec.duplicate_of,
            ),
        )

    return _ingest_csv(conn, csv_path, "citizen_reports", CitizenReportRecord, _insert, fk_check=_fk)


def ingest_work_orders(conn: sqlite3.Connection, csv_path: Path) -> IngestResult:
    def _fk(rec: WorkOrderRecord, known: set[str]) -> str | None:
        if rec.dma_id not in known:
            return f"unknown dma_id '{rec.dma_id}' (not in dma_master)"
        return None

    def _insert(c: sqlite3.Connection, rec: WorkOrderRecord) -> None:
        c.execute(
            """
            INSERT INTO work_orders (
                wo_id, dma_id, opened_at, type, status, priority_hint,
                sla_hours_remaining, assignee_role, closed_at, resolution_code, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(wo_id) DO UPDATE SET
                dma_id = excluded.dma_id,
                opened_at = excluded.opened_at,
                type = excluded.type,
                status = excluded.status,
                priority_hint = excluded.priority_hint,
                sla_hours_remaining = excluded.sla_hours_remaining,
                assignee_role = excluded.assignee_role,
                closed_at = COALESCE(excluded.closed_at, work_orders.closed_at),
                resolution_code = COALESCE(excluded.resolution_code, work_orders.resolution_code),
                notes = COALESCE(excluded.notes, work_orders.notes)
            """,
            (
                rec.wo_id,
                rec.dma_id,
                rec.opened_at,
                rec.type,
                rec.status,
                rec.priority_hint,
                rec.sla_hours_remaining,
                rec.assignee_role,
                rec.closed_at,
                rec.resolution_code,
                rec.notes,
            ),
        )
        # Seed or sync a corresponding operational case record
        case_id = f"CASE-{rec.wo_id}"
        c.execute(
            """
            INSERT INTO cases (
                case_id, dma_id, wo_id, status, title, assignee_role,
                opened_at, updated_at, closed_at, resolution_code, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(case_id) DO UPDATE SET
                status = excluded.status,
                assignee_role = excluded.assignee_role,
                updated_at = excluded.updated_at,
                closed_at = COALESCE(excluded.closed_at, cases.closed_at),
                resolution_code = COALESCE(excluded.resolution_code, cases.resolution_code),
                notes = COALESCE(excluded.notes, cases.notes)
            """,
            (
                case_id,
                rec.dma_id,
                rec.wo_id,
                rec.status,
                f"{rec.type} ({rec.dma_id})",
                rec.assignee_role,
                rec.opened_at,
                rec.opened_at,
                rec.closed_at,
                rec.resolution_code,
                rec.notes,
            ),
        )

    return _ingest_csv(conn, csv_path, "work_orders", WorkOrderRecord, _insert, fk_check=_fk)


def ingest_pressure_events(conn: sqlite3.Connection, csv_path: Path) -> IngestResult:
    def _fk(rec: PressureEventRecord, known: set[str]) -> str | None:
        if rec.dma_id not in known:
            return f"unknown dma_id '{rec.dma_id}' (not in dma_master)"
        return None

    def _insert(c: sqlite3.Connection, rec: PressureEventRecord) -> None:
        c.execute(
            """
            INSERT INTO pressure_events (
                event_id, dma_id, ts_start, ts_end, severity,
                pressure_kpa, sensor_id, feed_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(event_id) DO UPDATE SET
                dma_id = excluded.dma_id,
                ts_start = excluded.ts_start,
                ts_end = excluded.ts_end,
                severity = excluded.severity,
                pressure_kpa = excluded.pressure_kpa,
                sensor_id = excluded.sensor_id,
                feed_status = excluded.feed_status
            """,
            (
                rec.event_id,
                rec.dma_id,
                rec.ts_start,
                rec.ts_end,
                rec.severity,
                rec.pressure_kpa,
                rec.sensor_id,
                rec.feed_status,
            ),
        )
        if rec.sensor_id:
            last_live = rec.ts_end or rec.ts_start
            c.execute(
                """
                INSERT INTO pressure_feed_status (
                    sensor_id, dma_id, feed_status, last_live_at, global_ingest_status, updated_at
                ) VALUES (?, ?, ?, ?, 'ok', ?)
                ON CONFLICT(sensor_id) DO UPDATE SET
                    dma_id = excluded.dma_id,
                    feed_status = excluded.feed_status,
                    last_live_at = excluded.last_live_at,
                    updated_at = excluded.updated_at
                """,
                (
                    rec.sensor_id,
                    rec.dma_id,
                    rec.feed_status or "live",
                    last_live,
                    _utc_now(),
                ),
            )

    return _ingest_csv(conn, csv_path, "pressure_events", PressureEventRecord, _insert, fk_check=_fk)


def ingest_critical_sites(conn: sqlite3.Connection, csv_path: Path) -> IngestResult:
    def _fk(rec: CriticalSiteRecord, known: set[str]) -> str | None:
        if rec.dma_id not in known:
            return f"unknown dma_id '{rec.dma_id}' (not in dma_master)"
        return None

    def _insert(c: sqlite3.Connection, rec: CriticalSiteRecord) -> None:
        c.execute(
            """
            INSERT INTO critical_sites (site_id, name, site_type, dma_id, lat, lon)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(site_id) DO UPDATE SET
                name = excluded.name,
                site_type = excluded.site_type,
                dma_id = excluded.dma_id,
                lat = excluded.lat,
                lon = excluded.lon
            """,
            (rec.site_id, rec.name, rec.site_type, rec.dma_id, rec.lat, rec.lon),
        )

    return _ingest_csv(conn, csv_path, "critical_sites", CriticalSiteRecord, _insert, fk_check=_fk)


def ingest_crews(conn: sqlite3.Connection, csv_path: Path) -> IngestResult:
    def _insert(c: sqlite3.Connection, rec: CrewRecord) -> None:
        c.execute(
            """
            INSERT INTO crews (
                crew_id, crew_name, crew_type, assignee_role, shift,
                shift_start, shift_end, status, base_zone_code, max_jobs_per_shift
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(crew_id) DO UPDATE SET
                crew_name = excluded.crew_name,
                crew_type = excluded.crew_type,
                assignee_role = excluded.assignee_role,
                shift = excluded.shift,
                shift_start = excluded.shift_start,
                shift_end = excluded.shift_end,
                status = excluded.status,
                base_zone_code = excluded.base_zone_code,
                max_jobs_per_shift = excluded.max_jobs_per_shift
            """,
            (
                rec.crew_id,
                rec.crew_name,
                rec.crew_type,
                rec.assignee_role,
                rec.shift,
                rec.shift_start,
                rec.shift_end,
                rec.status,
                rec.base_zone_code,
                rec.max_jobs_per_shift,
            ),
        )

    return _ingest_csv(conn, csv_path, "crews", CrewRecord, _insert)


def ingest_landmark_gazetteer(conn: sqlite3.Connection, csv_path: Path) -> IngestResult:
    def _fk(rec: LandmarkGazetteerRecord, known: set[str]) -> str | None:
        if rec.dma_id not in known:
            return f"unknown dma_id '{rec.dma_id}' (not in dma_master)"
        return None

    def _insert(c: sqlite3.Connection, rec: LandmarkGazetteerRecord) -> None:
        c.execute(
            """
            INSERT INTO landmark_gazetteer (landmark_id, landmark, aliases, dma_id, lat, lon)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(landmark_id) DO UPDATE SET
                landmark = excluded.landmark,
                aliases = excluded.aliases,
                dma_id = excluded.dma_id,
                lat = excluded.lat,
                lon = excluded.lon
            """,
            (
                rec.landmark_id,
                rec.landmark,
                json.dumps(rec.aliases, ensure_ascii=False),
                rec.dma_id,
                rec.lat,
                rec.lon,
            ),
        )

    return _ingest_csv(
        conn, csv_path, "landmark_gazetteer", LandmarkGazetteerRecord, _insert, fk_check=_fk
    )


def apply_pressure_feed_status(conn: sqlite3.Connection, json_path: Path) -> dict[str, Any]:
    """Ingest Scenario C pressure_feed_status.json without overwriting metric values or observation ts."""
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    payload = PressureFeedStatusPayload.model_validate(raw)
    known = _known_dma_ids(conn)
    now = _utc_now()

    sensors_updated = 0
    for sensor in payload.sensors:
        if sensor.dma_id not in known:
            _log_ingest_error(
                conn,
                source_file=json_path.name,
                row_number=None,
                entity_type="pressure_feed_status",
                reason=f"unknown dma_id '{sensor.dma_id}'",
                raw_payload=sensor.model_dump(),
            )
            continue
        conn.execute(
            """
            INSERT INTO pressure_feed_status (
                sensor_id, dma_id, feed_status, last_live_at, global_ingest_status, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(sensor_id) DO UPDATE SET
                dma_id = excluded.dma_id,
                feed_status = excluded.feed_status,
                last_live_at = excluded.last_live_at,
                global_ingest_status = excluded.global_ingest_status,
                updated_at = excluded.updated_at
            """,
            (
                sensor.sensor_id,
                sensor.dma_id,
                sensor.feed_status,
                sensor.last_live_at,
                payload.global_ingest_status,
                now,
            ),
        )
        sensors_updated += 1

    # Propagate global ingest status across all tracked sensors
    conn.execute(
        "UPDATE pressure_feed_status SET global_ingest_status = ?, updated_at = ?",
        (payload.global_ingest_status, now),
    )

    overlays_applied: list[dict[str, Any]] = []
    for overlay in payload.dma_metric_overlay:
        latest = conn.execute(
            """
            SELECT dma_id, ts, data_quality_flags
            FROM dma_metrics
            WHERE dma_id = ?
            ORDER BY ts DESC
            LIMIT 1
            """,
            (overlay.dma_id,),
        ).fetchone()
        if latest is None:
            _log_ingest_error(
                conn,
                source_file=json_path.name,
                row_number=None,
                entity_type="dma_metric_overlay",
                reason=f"no existing metric row for dma_id '{overlay.dma_id}'",
                raw_payload=overlay.model_dump(),
            )
            continue

        existing_flags = [f for f in json.loads(latest["data_quality_flags"]) if f != "ok"]
        merged_flags = list(dict.fromkeys(existing_flags + list(overlay.data_quality_flags)))
        conn.execute(
            """
            UPDATE dma_metrics
            SET data_quality_flags = ?, overlay_applied_at = ?
            WHERE dma_id = ? AND ts = ?
            """,
            (json.dumps(merged_flags), overlay.ts, latest["dma_id"], latest["ts"]),
        )
        overlays_applied.append(
            {
                "dma_id": latest["dma_id"],
                "preserved_ts": latest["ts"],
                "overlay_applied_at": overlay.ts,
                "data_quality_flags": merged_flags,
            }
        )

    conn.commit()
    return {
        "global_ingest_status": payload.global_ingest_status,
        "sensors_updated": sensors_updated,
        "overlays_applied": overlays_applied,
    }


def apply_work_order_update(
    conn: sqlite3.Connection, json_path: Path, actor: str = "scenario_replay"
) -> dict[str, Any]:
    """Merge Scenario E partial work_order_update.json into existing work order and record audit log."""
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    update = WorkOrderUpdateRecord.model_validate(raw)

    existing = conn.execute(
        "SELECT * FROM work_orders WHERE wo_id = ?", (update.wo_id,)
    ).fetchone()
    if existing is None:
        raise ValueError(f"Work order '{update.wo_id}' not found for partial update")

    before_dict = dict(existing)
    merged_status = update.status
    merged_closed_at = update.closed_at if update.closed_at is not None else before_dict["closed_at"]
    merged_resolution = (
        update.resolution_code
        if update.resolution_code is not None
        else before_dict["resolution_code"]
    )
    merged_notes = update.notes if update.notes is not None else before_dict["notes"]

    conn.execute(
        """
        UPDATE work_orders
        SET status = ?, closed_at = ?, resolution_code = ?, notes = ?
        WHERE wo_id = ?
        """,
        (merged_status, merged_closed_at, merged_resolution, merged_notes, update.wo_id),
    )

    now = _utc_now()
    case_id = f"CASE-{update.wo_id}"
    conn.execute(
        """
        INSERT INTO cases (
            case_id, dma_id, wo_id, status, title, assignee_role,
            opened_at, updated_at, closed_at, resolution_code, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(case_id) DO UPDATE SET
            status = excluded.status,
            updated_at = excluded.updated_at,
            closed_at = excluded.closed_at,
            resolution_code = excluded.resolution_code,
            notes = excluded.notes
        """,
        (
            case_id,
            before_dict["dma_id"],
            update.wo_id,
            merged_status,
            f"{before_dict['type']} ({before_dict['dma_id']})",
            before_dict["assignee_role"],
            before_dict["opened_at"],
            now,
            merged_closed_at,
            merged_resolution,
            merged_notes,
        ),
    )

    after_row = conn.execute(
        "SELECT * FROM work_orders WHERE wo_id = ?", (update.wo_id,)
    ).fetchone()
    after_dict = dict(after_row)

    conn.execute(
        """
        INSERT INTO case_audit_log (
            case_id, wo_id, dma_id, action, actor, old_status, new_status,
            before_json, after_json, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            case_id,
            update.wo_id,
            before_dict["dma_id"],
            "work_order_update",
            actor,
            before_dict["status"],
            merged_status,
            json.dumps(before_dict, ensure_ascii=False),
            json.dumps(after_dict, ensure_ascii=False),
            merged_notes,
            now,
        ),
    )
    conn.commit()
    return {"case_id": case_id, "work_order": after_dict}


def fetch_production_metrics(
    conn: sqlite3.Connection, dma_id: str | None = None
) -> list[dict[str, Any]]:
    """Production-safe metric query that strictly excludes ground_truth_tag."""
    base_sql = """
        SELECT
            dma_id, ts, metered_consumption_kl, night_flow_kl_h, inflow_kl,
            data_quality_flags, is_synthetic_extension, overlay_applied_at
        FROM dma_metrics
    """
    params: tuple[Any, ...] = ()
    if dma_id is not None:
        base_sql += " WHERE dma_id = ?"
        params = (dma_id,)
    base_sql += " ORDER BY dma_id ASC, ts ASC"

    rows = conn.execute(base_sql, params).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        d = dict(row)
        d["data_quality_flags"] = json.loads(d["data_quality_flags"])
        d["is_synthetic_extension"] = bool(d["is_synthetic_extension"])
        out.append(d)
    return out


def ensure_extended_metrics_csv(extended_path: Path = EXTENDED_METRICS_PATH) -> Path:
    """Auto-run scripts/extend_history.py if the extended baseline CSV is missing."""
    if not extended_path.exists():
        subprocess.run(
            [sys.executable, str(EXTEND_SCRIPT_PATH), "--output", str(extended_path)],
            check=True,
        )
    return extended_path


def reset_to_baseline(
    db_path: Path | None = None,
    extended_metrics_path: Path | None = None,
) -> dict[str, Any]:
    """Wipe and rebuild the SQLite DB from Data_Pack/samples/ + extended 28-day metrics."""
    samples_dir = DATA_PACK_DIR / "samples"
    metrics_csv = ensure_extended_metrics_csv(extended_metrics_path or EXTENDED_METRICS_PATH)

    conn = get_connection(db_path or DB_PATH)
    try:
        drop_all_tables(conn)
        init_db(conn)

        summary: dict[str, Any] = {}
        r_master = ingest_dma_master(conn, samples_dir / "dma_master.csv")
        summary["dma_master"] = {"accepted": r_master.accepted, "rejected": r_master.rejected}

        summary["dma_boundaries"] = {
            "polygons_loaded": ingest_dma_boundaries(conn, samples_dir / "dma_boundaries.geojson")
        }

        r_metrics = ingest_dma_metrics(conn, metrics_csv)
        summary["dma_metrics"] = {"accepted": r_metrics.accepted, "rejected": r_metrics.rejected}

        r_reports = ingest_citizen_reports(conn, samples_dir / "citizen_reports.csv")
        summary["citizen_reports"] = {"accepted": r_reports.accepted, "rejected": r_reports.rejected}

        r_wo = ingest_work_orders(conn, samples_dir / "work_orders.csv")
        summary["work_orders"] = {"accepted": r_wo.accepted, "rejected": r_wo.rejected}

        r_pe = ingest_pressure_events(conn, samples_dir / "pressure_events.csv")
        summary["pressure_events"] = {"accepted": r_pe.accepted, "rejected": r_pe.rejected}

        r_sites = ingest_critical_sites(conn, samples_dir / "critical_sites.csv")
        summary["critical_sites"] = {"accepted": r_sites.accepted, "rejected": r_sites.rejected}

        r_crews = ingest_crews(conn, samples_dir / "crews.csv")
        summary["crews"] = {"accepted": r_crews.accepted, "rejected": r_crews.rejected}

        r_lm = ingest_landmark_gazetteer(conn, samples_dir / "landmark_gazetteer.csv")
        summary["landmark_gazetteer"] = {"accepted": r_lm.accepted, "rejected": r_lm.rejected}

        return summary
    finally:
        conn.close()
