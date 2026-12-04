"""Schema-validated ingest for every Data_Pack source type.

* CSV rows are coerced using the JSON schema property types (number/integer/null),
  `data_quality_flags` is split on `|`, the literal string `null` becomes None.
* Every row is validated with jsonschema (Draft 2020-12) plus explicit timestamp
  parsing and referential checks against dma_master.
* Invalid rows are rejected, written to the `rejections` table and logged (redacted).
"""
import csv
import io
import json

from jsonschema import Draft202012Validator

from . import config, metrics
from .logging_setup import log
from .util import iso, now_iso, parse_ts

ENTITY_SCHEMA = {
    "dma_master": "dma_master", "dma_metrics": "dma_metrics", "citizen_reports": "citizen_reports",
    "work_orders": "work_orders", "pressure_events": "pressure_events",
    "critical_sites": "critical_sites", "crews": "crews", "landmark_gazetteer": "landmark_gazetteer",
    "pressure_feed_status": "pressure_feed_status", "work_order_update": "work_order_update",
}
TS_FIELDS = {
    "dma_metrics": ["ts"], "citizen_reports": ["ts"], "work_orders": ["opened_at", "closed_at"],
    "pressure_events": ["ts_start", "ts_end"], "crews": ["shift_start", "shift_end"],
    "work_order_update": ["closed_at"],
}
DMA_REF = {"dma_metrics": "dma_id", "work_orders": "dma_id", "pressure_events": "dma_id",
           "critical_sites": "dma_id", "landmark_gazetteer": "dma_id"}

_schemas, _validators = {}, {}


def load_schemas():
    sdir = config.DATA_PACK_DIR / "schemas"
    for ent, fname in ENTITY_SCHEMA.items():
        p = sdir / f"{fname}.schema.json"
        if p.exists():
            _schemas[ent] = json.loads(p.read_text(encoding="utf-8"))
            _validators[ent] = Draft202012Validator(_schemas[ent])
    return _schemas


def _types(prop):
    t = prop.get("type")
    if t is None and "enum" in prop:
        return ["string"]
    return t if isinstance(t, list) else [t]


def coerce_row(entity, row):
    """Coerce a CSV dict to schema types. Raises ValueError with a readable reason."""
    schema = _schemas[entity]
    props = schema.get("properties", {})
    out = {}
    for k, v in row.items():
        if k is None:
            raise ValueError("row has more columns than header")
        v = v.strip() if isinstance(v, str) else v
        if k not in props:
            out[k] = v if v != "" else None
            continue
        prop = props[k]
        types = _types(prop)
        if v in ("", "null", "NULL", None):
            out[k] = None
            continue
        if k == "data_quality_flags" and "array" in types:
            out[k] = [t.strip() for t in v.split("|") if t.strip()]
        elif "integer" in types:
            try:
                out[k] = int(float(v))
            except ValueError:
                raise ValueError(f"{k}: '{v}' is not an integer")
        elif "number" in types:
            try:
                out[k] = float(v)
            except ValueError:
                raise ValueError(f"{k}: '{v}' is not a number")
        else:
            out[k] = v
    # drop None for non-nullable optional fields so jsonschema reports 'required' correctly
    for k in list(out):
        if out[k] is None and k in props and "null" not in _types(props[k]):
            del out[k]
    return out


def validate(entity, rec, known_dmas=None):
    reasons = []
    for err in sorted(_validators[entity].iter_errors(rec), key=lambda e: list(e.path)):
        path = ".".join(str(p) for p in err.path) or "(row)"
        reasons.append(f"{path}: {err.message}")
    for f in TS_FIELDS.get(entity, []):
        if rec.get(f) is not None:
            try:
                rec[f] = iso(parse_ts(rec[f]))
            except (ValueError, TypeError):
                reasons.append(f"{f}: invalid timestamp '{rec.get(f)}'")
    ref = DMA_REF.get(entity)
    if ref and known_dmas is not None and rec.get(ref) and rec[ref] not in known_dmas:
        reasons.append(f"{ref}: '{rec[ref]}' not in dma_master")
    return reasons


class Ingestor:
    def __init__(self, db):
        self.db = db
        if not _schemas:
            load_schemas()

    def known_dmas(self):
        return {r["dma_id"] for r in self.db.query("SELECT dma_id FROM dma")}

    def _reject(self, entity, source, row_num, reasons, row):
        safe = {k: ("[REDACTED]" if k == "text" else v) for k, v in (row or {}).items()}
        self.db.execute("INSERT INTO rejections(ts,entity,source,row_num,reasons,row_redacted) "
                        "VALUES(?,?,?,?,?,?)", (now_iso(), entity, source, row_num,
                                                json.dumps(reasons, ensure_ascii=False),
                                                json.dumps(safe, ensure_ascii=False, default=str)))
        metrics.INGEST_ROWS.inc(entity=entity, result="rejected")
        for r in reasons:
            metrics.INGEST_REJECTS.inc(entity=entity, reason=r.split(":")[0])
        log("ingest", "row rejected", level=30, entity=entity, source=source, row_num=row_num,
            reasons=reasons, row=safe)

    # ------------------------------------------------------------------ CSV
    def ingest_csv(self, entity, text, source):
        if entity not in _schemas:
            raise ValueError(f"unknown entity '{entity}'")
        reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
        accepted, rejected, warnings = 0, [], []
        known = self.known_dmas() if entity != "dma_master" else None
        for i, raw in enumerate(reader, start=2):  # line 1 is header
            if not any((v or "").strip() for v in raw.values() if isinstance(v, str)):
                continue
            try:
                rec = coerce_row(entity, raw)
                reasons = validate(entity, rec, known)
            except ValueError as e:
                rec, reasons = raw, [str(e)]
            if not reasons:
                try:
                    w = self._store(entity, rec, source)
                    warnings += [f"line {i}: {x}" for x in (w or [])]
                except ValueError as e:
                    reasons = [str(e)]
            if reasons:
                rejected.append({"line": i, "reasons": reasons})
                self._reject(entity, source, i, reasons, raw)
            else:
                accepted += 1
                metrics.INGEST_ROWS.inc(entity=entity, result="accepted")
        summary = {"entity": entity, "source": source, "accepted": accepted,
                   "rejected": len(rejected), "rejections": rejected, "warnings": warnings}
        self.event("ingest", {k: v for k, v in summary.items() if k != "rejections"})
        log("ingest", "batch ingested", entity=entity, source=source, accepted=accepted,
            rejected=len(rejected), warnings=len(warnings))
        return summary

    def _store(self, entity, r, source):
        ts_now = now_iso()
        if entity == "dma_master":
            self.db.upsert("dma", {k: r.get(k) for k in ("dma_id", "name", "zone_code", "centroid_lat",
                                                          "centroid_lon", "population_est", "pipe_km_est",
                                                          "parent_dma_id")}, ["dma_id"])
        elif entity == "dma_metrics":
            warnings = []
            if r.get("inflow_kl") is not None and r["night_flow_kl_h"] >= r["inflow_kl"] / 24:
                warnings.append(f"{r['dma_id']} night_flow >= inflow/24 (physically unusual)")
            existing = self.db.one("SELECT source,is_generated FROM metrics WHERE dma_id=? AND ts=?",
                                   (r["dma_id"], r["ts"]))
            if existing and not existing["is_generated"] and existing["source"] != source:
                raise ValueError(f"(dma_id, ts): conflicts with existing observation from "
                                 f"'{existing['source']}' (original rows are immutable)")
            self.db.upsert("metrics", {
                "dma_id": r["dma_id"], "ts": r["ts"], "metered_consumption_kl": r["metered_consumption_kl"],
                "night_flow_kl_h": r["night_flow_kl_h"], "inflow_kl": r.get("inflow_kl"),
                "flags": "|".join(r["data_quality_flags"]), "ground_truth_tag": r.get("ground_truth_tag"),
                "source": source, "is_generated": 0, "ingested_at": ts_now}, ["dma_id", "ts"])
            return warnings
        elif entity == "citizen_reports":
            warnings = []
            hint = r.get("dma_id_hint")
            if hint and hint not in self.known_dmas():
                warnings.append(f"{r['report_id']}: dma_id_hint '{hint}' unknown -> resolved by NLP")
                hint = None
            self.db.upsert("reports", {
                "report_id": r["report_id"], "ts": r["ts"], "channel": r["channel"], "text": r["text"],
                "language": r["language"], "landmark": r.get("landmark"), "dma_id_hint": hint,
                "lat": r.get("lat"), "lon": r.get("lon"), "duplicate_of": r.get("duplicate_of"),
                "source": source, "ingested_at": ts_now}, ["report_id"])
            return warnings
        elif entity == "work_orders":
            self.db.upsert("work_orders", {
                "wo_id": r["wo_id"], "dma_id": r["dma_id"], "opened_at": r["opened_at"], "type": r["type"],
                "status": r["status"], "priority_hint": r.get("priority_hint"),
                "sla_hours_remaining": r.get("sla_hours_remaining"), "assignee_role": r.get("assignee_role"),
                "closed_at": r.get("closed_at"), "resolution_code": r.get("resolution_code"),
                "notes": r.get("notes"), "updated_at": ts_now}, ["wo_id"])
        elif entity == "pressure_events":
            self.db.upsert("pressure_events", {k: r.get(k) for k in (
                "event_id", "dma_id", "ts_start", "ts_end", "severity", "pressure_kpa", "sensor_id",
                "feed_status")}, ["event_id"])
            if r.get("sensor_id"):
                cur = self.db.one("SELECT last_live_at FROM sensor_status WHERE sensor_id=?", (r["sensor_id"],))
                last = r.get("ts_end") or r["ts_start"]
                if cur is None or (cur["last_live_at"] or "") < last:
                    self.db.upsert("sensor_status", {
                        "sensor_id": r["sensor_id"], "dma_id": r["dma_id"],
                        "feed_status": r.get("feed_status") or "live", "last_live_at": None,
                        "updated_at": ts_now, "source": source}, ["sensor_id"])
        elif entity == "critical_sites":
            self.db.upsert("critical_sites", {k: r.get(k) for k in (
                "site_id", "name", "site_type", "dma_id", "lat", "lon")}, ["site_id"])
        elif entity == "crews":
            self.db.upsert("crews", {k: r.get(k) for k in (
                "crew_id", "crew_name", "crew_type", "assignee_role", "shift", "shift_start", "shift_end",
                "status", "base_zone_code", "max_jobs_per_shift")}, ["crew_id"])
        elif entity == "landmark_gazetteer":
            self.db.upsert("landmarks", {k: r.get(k) for k in (
                "landmark_id", "landmark", "aliases", "dma_id", "lat", "lon")}, ["landmark_id"])
        return []

    # ------------------------------------------------------------------ JSON
    def ingest_pressure_feed_status(self, doc, source, sim_now):
        reasons = [f"{'.'.join(map(str, e.path)) or '(doc)'}: {e.message}"
                   for e in _validators["pressure_feed_status"].iter_errors(doc)]
        known = self.known_dmas()
        for s in doc.get("sensors", []):
            if s.get("dma_id") not in known:
                reasons.append(f"sensors: dma_id '{s.get('dma_id')}' not in dma_master")
            try:
                parse_ts(s.get("last_live_at"))
            except (ValueError, TypeError):
                reasons.append(f"sensors: invalid last_live_at for {s.get('sensor_id')}")
        for o in doc.get("dma_metric_overlay", []):
            if o.get("dma_id") not in known:
                reasons.append(f"dma_metric_overlay: dma_id '{o.get('dma_id')}' not in dma_master")
            try:
                parse_ts(o.get("ts"))
            except (ValueError, TypeError):
                reasons.append(f"dma_metric_overlay: invalid ts for {o.get('dma_id')}")
        if reasons:
            self._reject("pressure_feed_status", source, 0, reasons, {"global": doc.get("global_ingest_status")})
            return {"entity": "pressure_feed_status", "accepted": 0, "rejected": 1, "rejections": reasons}
        ts_now = now_iso()
        for s in doc["sensors"]:
            self.db.upsert("sensor_status", {
                "sensor_id": s["sensor_id"], "dma_id": s["dma_id"], "feed_status": s["feed_status"],
                "last_live_at": iso(parse_ts(s["last_live_at"])), "updated_at": ts_now, "source": source},
                ["sensor_id"])
        for o in doc["dma_metric_overlay"]:
            # Flags only: last known readings keep their original observation timestamps.
            self.db.upsert("metric_flags", {"dma_id": o["dma_id"], "ts": iso(parse_ts(o["ts"])),
                                            "flags": "|".join(o["data_quality_flags"]), "source": source,
                                            "ingested_at": ts_now}, ["dma_id", "ts"])
        self.db.kv_set("global_ingest_status", doc["global_ingest_status"])
        n = len(doc["sensors"]) + len(doc["dma_metric_overlay"])
        metrics.INGEST_ROWS.inc(n, entity="pressure_feed_status", result="accepted")
        self.event("ingest", {"entity": "pressure_feed_status", "source": source, "accepted": n,
                              "global_ingest_status": doc["global_ingest_status"]})
        log("ingest", "pressure feed status applied", source=source, global_status=doc["global_ingest_status"])
        return {"entity": "pressure_feed_status", "accepted": n, "rejected": 0,
                "global_ingest_status": doc["global_ingest_status"]}

    def ingest_work_order_update(self, doc, source):
        """Merge a partial WO update by wo_id; keep untouched fields (e.g. assignee_role)."""
        reasons = [f"{'.'.join(map(str, e.path)) or '(doc)'}: {e.message}"
                   for e in _validators["work_order_update"].iter_errors(doc)]
        if doc.get("closed_at"):
            try:
                doc["closed_at"] = iso(parse_ts(doc["closed_at"]))
            except (ValueError, TypeError):
                reasons.append("closed_at: invalid timestamp")
        cur = self.db.one("SELECT * FROM work_orders WHERE wo_id=?", (doc.get("wo_id"),))
        if cur is None:
            reasons.append(f"wo_id: '{doc.get('wo_id')}' does not exist")
        if reasons:
            self._reject("work_order_update", source, 0, reasons, doc)
            return {"entity": "work_order_update", "accepted": 0, "rejected": 1, "rejections": reasons}
        merged = dict(cur)
        changes = {}
        for k in ("status", "closed_at", "resolution_code", "notes"):
            if k in doc and doc[k] != cur.get(k):
                changes[k] = {"from": cur.get(k), "to": doc[k]}
                merged[k] = doc[k]
        merged["updated_at"] = now_iso()
        self.db.upsert("work_orders", merged, ["wo_id"])
        self.db.execute(
            "INSERT INTO audit(ts,sim_ts,entity_type,entity_id,action,actor,actor_role,from_status,to_status,details)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (now_iso(), doc.get("closed_at"), "work_order", doc["wo_id"], "wo_update", f"feed:{source}",
             "field_system", cur["status"], merged["status"],
             json.dumps({"changes": changes, "owner_preserved": cur.get("assignee_role")}, ensure_ascii=False)))
        metrics.INGEST_ROWS.inc(entity="work_order_update", result="accepted")
        self.event("ingest", {"entity": "work_order_update", "wo_id": doc["wo_id"], "changes": list(changes)})
        log("ingest", "work order merged", wo_id=doc["wo_id"], changes=list(changes),
            owner_preserved=cur.get("assignee_role"))
        return {"entity": "work_order_update", "accepted": 1, "rejected": 0, "wo_id": doc["wo_id"],
                "changes": changes, "owner_preserved": cur.get("assignee_role"), "work_order": merged}

    def event(self, kind, payload):
        self.db.execute("INSERT INTO events(ts,kind,payload) VALUES(?,?,?)",
                        (now_iso(), kind, json.dumps(payload, ensure_ascii=False, default=str)))
