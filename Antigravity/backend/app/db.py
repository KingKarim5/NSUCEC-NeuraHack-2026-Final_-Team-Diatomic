"""SQLite connection management and schema initialization."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from .config import DB_PATH

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS dma_master (
    dma_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    zone_code TEXT NOT NULL,
    centroid_lat REAL NOT NULL,
    centroid_lon REAL NOT NULL,
    population_est INTEGER CHECK (population_est IS NULL OR population_est >= 0),
    pipe_km_est REAL CHECK (pipe_km_est IS NULL OR pipe_km_est >= 0),
    parent_dma_id TEXT,
    boundary_geojson TEXT
);

CREATE TABLE IF NOT EXISTS dma_metrics (
    dma_id TEXT NOT NULL REFERENCES dma_master(dma_id),
    ts TEXT NOT NULL,
    metered_consumption_kl REAL NOT NULL CHECK (metered_consumption_kl >= 0),
    night_flow_kl_h REAL NOT NULL CHECK (night_flow_kl_h >= 0),
    inflow_kl REAL CHECK (inflow_kl IS NULL OR inflow_kl >= 0),
    data_quality_flags TEXT NOT NULL,
    ground_truth_tag TEXT,
    is_synthetic_extension INTEGER NOT NULL DEFAULT 0 CHECK (is_synthetic_extension IN (0, 1)),
    overlay_applied_at TEXT,
    PRIMARY KEY (dma_id, ts)
);

CREATE INDEX IF NOT EXISTS idx_dma_metrics_dma_ts ON dma_metrics (dma_id, ts DESC);

CREATE TABLE IF NOT EXISTS citizen_reports (
    report_id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    channel TEXT NOT NULL,
    text TEXT NOT NULL,
    language TEXT NOT NULL,
    landmark TEXT,
    dma_id_hint TEXT REFERENCES dma_master(dma_id),
    lat REAL,
    lon REAL,
    duplicate_of TEXT
);

CREATE INDEX IF NOT EXISTS idx_citizen_reports_dma_ts ON citizen_reports (dma_id_hint, ts DESC);

CREATE TABLE IF NOT EXISTS work_orders (
    wo_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL REFERENCES dma_master(dma_id),
    opened_at TEXT NOT NULL,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    priority_hint TEXT,
    sla_hours_remaining REAL,
    assignee_role TEXT,
    closed_at TEXT,
    resolution_code TEXT,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_work_orders_dma_status ON work_orders (dma_id, status);

CREATE TABLE IF NOT EXISTS pressure_events (
    event_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL REFERENCES dma_master(dma_id),
    ts_start TEXT NOT NULL,
    ts_end TEXT,
    severity TEXT NOT NULL,
    pressure_kpa REAL NOT NULL,
    sensor_id TEXT,
    feed_status TEXT
);

CREATE INDEX IF NOT EXISTS idx_pressure_events_dma_ts ON pressure_events (dma_id, ts_start DESC);

CREATE TABLE IF NOT EXISTS critical_sites (
    site_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    site_type TEXT NOT NULL,
    dma_id TEXT NOT NULL REFERENCES dma_master(dma_id),
    lat REAL NOT NULL,
    lon REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS crews (
    crew_id TEXT PRIMARY KEY,
    crew_name TEXT NOT NULL,
    crew_type TEXT NOT NULL,
    assignee_role TEXT,
    shift TEXT NOT NULL,
    shift_start TEXT NOT NULL,
    shift_end TEXT NOT NULL,
    status TEXT NOT NULL,
    base_zone_code TEXT,
    max_jobs_per_shift INTEGER CHECK (max_jobs_per_shift IS NULL OR max_jobs_per_shift >= 1)
);

CREATE TABLE IF NOT EXISTS landmark_gazetteer (
    landmark_id TEXT PRIMARY KEY,
    landmark TEXT NOT NULL,
    aliases TEXT NOT NULL,
    dma_id TEXT NOT NULL REFERENCES dma_master(dma_id),
    lat REAL NOT NULL,
    lon REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS pressure_feed_status (
    sensor_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL REFERENCES dma_master(dma_id),
    feed_status TEXT NOT NULL CHECK (feed_status IN ('live', 'stale', 'offline')),
    last_live_at TEXT NOT NULL,
    global_ingest_status TEXT NOT NULL DEFAULT 'ok' CHECK (global_ingest_status IN ('ok', 'degraded', 'down')),
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pressure_feed_dma ON pressure_feed_status (dma_id);

CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    dma_id TEXT NOT NULL REFERENCES dma_master(dma_id),
    wo_id TEXT REFERENCES work_orders(wo_id),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'assigned', 'acknowledged', 'in_progress', 'closed', 'escalated')),
    title TEXT,
    owner TEXT,
    assigned_crew_id TEXT REFERENCES crews(crew_id),
    assignee_role TEXT,
    recommended_action TEXT,
    opened_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    closed_at TEXT,
    resolution_code TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS case_audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT,
    wo_id TEXT,
    dma_id TEXT,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'system',
    old_status TEXT,
    new_status TEXT,
    before_json TEXT,
    after_json TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingest_errors (
    error_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file TEXT NOT NULL,
    row_number INTEGER,
    entity_type TEXT NOT NULL,
    reason TEXT NOT NULL,
    raw_payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

ALL_TABLES = [
    "case_audit_log",
    "cases",
    "ingest_errors",
    "pressure_feed_status",
    "landmark_gazetteer",
    "crews",
    "critical_sites",
    "pressure_events",
    "work_orders",
    "citizen_reports",
    "dma_metrics",
    "dma_master",
]


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create all schema tables and indexes if they do not exist."""
    conn.executescript(SCHEMA_SQL)
    conn.commit()


def drop_all_tables(conn: sqlite3.Connection) -> None:
    """Drop all application tables cleanly for baseline resets."""
    conn.execute("PRAGMA foreign_keys = OFF;")
    for table in ALL_TABLES:
        conn.execute(f"DROP TABLE IF EXISTS {table};")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.commit()
