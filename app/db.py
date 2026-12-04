"""SQLite persistence with retry and fault injection."""
import json
import sqlite3
import threading
import time
from pathlib import Path

from . import faults, metrics
from .logging_setup import log

SCHEMA = """
CREATE TABLE IF NOT EXISTS dma (
  dma_id TEXT PRIMARY KEY, name TEXT, zone_code TEXT, centroid_lat REAL, centroid_lon REAL,
  population_est INTEGER, pipe_km_est REAL, parent_dma_id TEXT);
CREATE TABLE IF NOT EXISTS metrics (
  dma_id TEXT, ts TEXT, metered_consumption_kl REAL, night_flow_kl_h REAL, inflow_kl REAL,
  flags TEXT, ground_truth_tag TEXT, source TEXT, is_generated INTEGER DEFAULT 0, ingested_at TEXT,
  PRIMARY KEY (dma_id, ts));
CREATE TABLE IF NOT EXISTS metric_flags (
  dma_id TEXT, ts TEXT, flags TEXT, source TEXT, ingested_at TEXT, PRIMARY KEY (dma_id, ts));
CREATE TABLE IF NOT EXISTS reports (
  report_id TEXT PRIMARY KEY, ts TEXT, channel TEXT, text TEXT, language TEXT, landmark TEXT,
  dma_id_hint TEXT, lat REAL, lon REAL, duplicate_of TEXT, source TEXT, ingested_at TEXT);
CREATE TABLE IF NOT EXISTS work_orders (
  wo_id TEXT PRIMARY KEY, dma_id TEXT, opened_at TEXT, type TEXT, status TEXT, priority_hint TEXT,
  sla_hours_remaining REAL, assignee_role TEXT, closed_at TEXT, resolution_code TEXT, notes TEXT,
  updated_at TEXT);
CREATE TABLE IF NOT EXISTS pressure_events (
  event_id TEXT PRIMARY KEY, dma_id TEXT, ts_start TEXT, ts_end TEXT, severity TEXT,
  pressure_kpa REAL, sensor_id TEXT, feed_status TEXT);
CREATE TABLE IF NOT EXISTS sensor_status (
  sensor_id TEXT PRIMARY KEY, dma_id TEXT, feed_status TEXT, last_live_at TEXT, updated_at TEXT,
  source TEXT);
CREATE TABLE IF NOT EXISTS critical_sites (
  site_id TEXT PRIMARY KEY, name TEXT, site_type TEXT, dma_id TEXT, lat REAL, lon REAL);
CREATE TABLE IF NOT EXISTS crews (
  crew_id TEXT PRIMARY KEY, crew_name TEXT, crew_type TEXT, assignee_role TEXT, shift TEXT,
  shift_start TEXT, shift_end TEXT, status TEXT, base_zone_code TEXT, max_jobs_per_shift INTEGER);
CREATE TABLE IF NOT EXISTS landmarks (
  landmark_id TEXT PRIMARY KEY, landmark TEXT, aliases TEXT, dma_id TEXT, lat REAL, lon REAL);
CREATE TABLE IF NOT EXISTS cases (
  case_id TEXT PRIMARY KEY, dma_id TEXT, status TEXT, owner TEXT, assigned_to TEXT,
  next_step TEXT, priority_at_open REAL, review_required INTEGER, linked_wo TEXT,
  resolution_code TEXT, notes TEXT, created_at TEXT, updated_at TEXT, sim_created_at TEXT);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, sim_ts TEXT, entity_type TEXT, entity_id TEXT,
  action TEXT, actor TEXT, actor_role TEXT, from_status TEXT, to_status TEXT, details TEXT);
CREATE TABLE IF NOT EXISTS rejections (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, entity TEXT, source TEXT, row_num INTEGER,
  reasons TEXT, row_redacted TEXT);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""


class DBUnavailable(RuntimeError):
    pass


class DB:
    def __init__(self, path, retries=3, backoff=0.05):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL" if path != ":memory:" else "PRAGMA journal_mode=MEMORY")
        self.conn.executescript(SCHEMA)
        self.lock = threading.RLock()
        self.retries, self.backoff = retries, backoff

    def wipe(self):
        with self.lock:
            for (name,) in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                             "AND name NOT LIKE 'sqlite_%'").fetchall():
                self.conn.execute(f"DELETE FROM {name}")

    def _run(self, fn):
        last = None
        for attempt in range(self.retries):
            try:
                faults.check("db")
                with self.lock:
                    return fn()
            except (sqlite3.OperationalError, faults.InjectedFault) as e:
                last = e
                time.sleep(self.backoff * (2 ** attempt))
        metrics.DB_ERRORS.inc()
        log("db", "database unavailable after retries", level=40, error=str(last))
        raise DBUnavailable(str(last))

    def query(self, sql, params=()):
        return self._run(lambda: [dict(r) for r in self.conn.execute(sql, params).fetchall()])

    def one(self, sql, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql, params=()):
        return self._run(lambda: self.conn.execute(sql, params).lastrowid)

    def executemany(self, sql, seq):
        def go():
            self.conn.execute("BEGIN")
            try:
                self.conn.executemany(sql, seq)
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise
        return self._run(go)

    def upsert(self, table, row, key_cols):
        cols = list(row.keys())
        placeholders = ",".join("?" for _ in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c not in key_cols)
        sql = (f"INSERT INTO {table} ({','.join(cols)}) VALUES ({placeholders}) "
               f"ON CONFLICT({','.join(key_cols)}) DO " + (f"UPDATE SET {updates}" if updates else "NOTHING"))
        return self.execute(sql, [row[c] for c in cols])

    def kv_get(self, k, default=None):
        r = self.one("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r["v"]) if r else default

    def kv_set(self, k, v):
        self.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                     (k, json.dumps(v, default=str)))
