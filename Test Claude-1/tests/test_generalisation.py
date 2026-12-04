"""The final may be judged on a *different* data pack with the same schemas.

These tests build such a pack (new DMA ids, dates, scales; CRLF/BOM/shuffled columns; an unknown
column; a DMA with no inflow; a CSV row already flagged stale; a landmark missing from the gazetteer;
an extra scenario folder; missing optional files) and check the platform still behaves safely.
"""
import csv
import io
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import config, engine as engine_mod, faults
from app.engine import Engine, classify_file
from app.ingest import _schemas
from app.roles.reports import detect_intents_detail, normalise

PACK = Path(__file__).resolve().parent.parent / "Data_Pack"
MH = ["dma_id", "ts", "metered_consumption_kl", "night_flow_kl_h", "inflow_kl", "data_quality_flags",
      "ground_truth_tag"]
RH = ["report_id", "ts", "channel", "text", "language", "landmark", "dma_id_hint", "lat", "lon", "duplicate_of"]
T0 = datetime(2026, 3, 10, tzinfo=timezone.utc)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def write(path, header, rows, crlf=False, bom=False, reverse=False, extra_col=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = header[::-1] if reverse else list(header)
    if extra_col:
        cols.append("operator_comment")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\r\n" if crlf else "\n", extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols} |
                   ({"operator_comment": "x"} if extra_col else {}))
    path.write_text(("﻿" if bom else "") + buf.getvalue(), encoding="utf-8", newline="")


def build_pack(root, drop_optional=False):
    shutil.copytree(PACK / "schemas", root / "schemas")
    s = root / "samples"
    dmas = [("DMA-KHL-101", "Khalishpur Ghat", "KHL", 22.840, 89.540, 61000),
            ("DMA-SON-201", "Sonadanga Bus Stand", "SON", 22.818, 89.548, 150000),
            ("DMA-SON-202", "Sonadanga Residential", "SON", 22.812, 89.541, 45000),
            ("DMA-GAL-701", "Gollamari Bridge", "GAL", 22.795, 89.535, 41000),
            ("DMA-NIR-801", "Nirala Block C", "NIR", 22.808, 89.552, 15000)]
    write(s / "dma_master.csv", ["dma_id", "name", "zone_code", "centroid_lat", "centroid_lon", "population_est"],
          [dict(zip(["dma_id", "name", "zone_code", "centroid_lat", "centroid_lon", "population_est"], d)) for d in dmas],
          crlf=True, bom=True)
    rows = []
    for i, d in enumerate(dmas):
        cons0 = 400 + 300 * i
        for k in range(6, 0, -1):
            day = T0 - timedelta(days=k - 1)
            nf, loss = cons0 * 0.012, cons0 * 0.06
            if d[0] == "DMA-KHL-101" and k <= 2:
                nf, loss = nf * 1.35, loss * 2.5          # leak onset on the last two days
            rows.append({"dma_id": d[0], "ts": iso(day), "metered_consumption_kl": cons0,
                         "night_flow_kl_h": round(nf, 2),
                         "inflow_kl": None if d[0] == "DMA-SON-202" else round(cons0 + loss, 1),
                         "data_quality_flags": "stale|estimated" if d[0] == "DMA-GAL-701" and k == 1 else "ok"})
    write(s / "dma_metrics.csv", MH, rows, crlf=True, reverse=True, extra_col=True)
    write(s / "invalid_ingest.csv", MH, [
        {"dma_id": "DMA-KHL-101", "ts": "2026-03-11T00:00:00", "metered_consumption_kl": 1, "night_flow_kl_h": 1,
         "inflow_kl": 2, "data_quality_flags": "ok"},                                   # no timezone
        {"dma_id": "DMA-QQQ-000", "ts": "2026-03-11T00:00:00Z", "metered_consumption_kl": 1, "night_flow_kl_h": 1,
         "inflow_kl": 2, "data_quality_flags": "ok"},                                   # unknown DMA
        {"dma_id": "DMA-KHL-101", "ts": "2026-03-11T00:00:00Z", "metered_consumption_kl": 1, "night_flow_kl_h": 1,
         "inflow_kl": 2, "data_quality_flags": "ok|nope"}])                             # bad flag
    write(s / "citizen_reports.csv", RH, [
        {"report_id": "R-1", "ts": "2026-03-10T15:00:00Z", "channel": "app", "text": "Khalishpur ghat e pani nai",
         "language": "en", "dma_id_hint": "DMA-KHL-101"}])
    write(s / "work_orders.csv", ["wo_id", "dma_id", "opened_at", "type", "status", "sla_hours_remaining",
                                  "assignee_role"], [
        {"wo_id": "W-1", "dma_id": "DMA-KHL-101", "opened_at": "2026-03-01T06:00:00Z", "type": "suspected_leak",
         "status": "open", "sla_hours_remaining": 10, "assignee_role": "null"}])
    write(s / "pressure_events.csv", ["event_id", "dma_id", "ts_start", "ts_end", "severity", "pressure_kpa",
                                      "sensor_id", "feed_status"], [
        {"event_id": "P-1", "dma_id": "DMA-KHL-101", "ts_start": "2026-03-10T12:00:00Z", "severity": "high",
         "pressure_kpa": 30.5}])                                                         # no sensor_id / feed
    write(s / "landmark_gazetteer.csv", ["landmark_id", "landmark", "aliases", "dma_id", "lat", "lon"], [
        {"landmark_id": "L1", "landmark": "Khalishpur Ghat", "aliases": "খালিশপুর ঘাট|Khalishpur Ghat",
         "dma_id": "DMA-KHL-101", "lat": 22.84, "lon": 89.54}])
    if not drop_optional:
        write(s / "crews.csv", ["crew_id", "crew_name", "crew_type", "shift", "shift_start", "shift_end", "status",
                                "max_jobs_per_shift"], [
            {"crew_id": "K-A", "crew_name": "Acoustic", "crew_type": "acoustic_survey", "shift": "night",
             "shift_start": "2026-03-10T14:00:00Z", "shift_end": "2026-03-11T02:00:00Z", "status": "available",
             "max_jobs_per_shift": 1}])
        write(s / "critical_sites.csv", ["site_id", "name", "site_type", "dma_id", "lat", "lon"], [
            {"site_id": "H-1", "name": "General Hospital", "site_type": "hospital", "dma_id": "DMA-KHL-101",
             "lat": 22.8402, "lon": 89.5405}])
    sc = root / "scenarios"
    burst = [{"report_id": f"B-{i}", "ts": iso(T0 + timedelta(hours=17, minutes=3 * i)),
              "channel": "app" if i == 0 else "social",
              "text": ["Sonadanga no water", "সোনাডাঙ্গায় পানি নেই", "sonadanga te pani nai"][i % 3],
              "language": "en", "landmark": "Sonadanga Bus Stand",
              "dma_id_hint": "DMA-SON-201" if i % 2 else None} for i in range(9)]
    write(sc / "scenario_b_report_flood" / "reports_burst.csv", RH, burst)          # renamed file
    write(sc / "scenario_b_report_flood" / "metrics.csv", MH,
          [dict(r, ts=iso(T0 + timedelta(hours=18))) for r in rows if r["dma_id"] == "DMA-SON-201"][-1:])
    (sc / "scenario_c_stale_pressure").mkdir(parents=True)
    (sc / "scenario_c_stale_pressure" / "feed.json").write_text(json.dumps({
        "global_ingest_status": "degraded",
        "sensors": [{"sensor_id": "S-1", "dma_id": "DMA-KHL-101", "feed_status": "offline",
                     "last_live_at": "2026-03-10T13:00:00Z"}],
        "dma_metric_overlay": [{"dma_id": "DMA-KHL-101", "ts": "2026-03-10T18:00:00Z",
                                "data_quality_flags": ["stale"]}]}), encoding="utf-8")
    write(sc / "scenario_f_extra" / "citizen_reports.csv", RH, [
        {"report_id": "F-1", "ts": "2026-03-10T19:00:00Z", "channel": "ward_booth", "text": "Nirala pipe leak",
         "language": "en", "dma_id_hint": "DMA-NIR-801"}])
    (sc / "scenario_f_extra" / "README.txt").write_text("not data", encoding="utf-8")
    return root


@pytest.fixture
def alt_engine(tmp_path, monkeypatch):
    def make(drop_optional=False):
        root = build_pack(tmp_path / "pack", drop_optional)
        monkeypatch.setattr(config, "DATA_PACK_DIR", root)
        monkeypatch.setattr(engine_mod, "SCENARIOS", engine_mod.discover_scenarios())
        faults.clear()
        e = Engine(":memory:")
        e.bootstrap()
        return e
    yield make
    faults.clear()


def _json_safe(obj):
    json.dumps(obj, allow_nan=False, default=str)   # raises on NaN / Infinity


# ---------------------------------------------------------------- NLP negation (Bangla / English)
def test_bangla_negation_not_waterlogging():
    intents, negated = detect_intents_detail(normalise("ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই"))
    assert intents == ["no_water"] and negated == ["waterlogging"]
    intents, negated = detect_intents_detail(normalise("no leak here, just low pressure"))
    assert "leak" not in intents and "low_pressure" in intents and negated == ["leak"]
    assert detect_intents_detail(normalise("pipe leak near the gate"))[0] == ["leak"]


def test_scenario_b_negated_report_is_explained(engine):
    engine.apply_scenario("B")
    d = engine.item("DMA-DHN-003")
    members = [m for c in d["role_outputs"]["reports"]["features"]["clusters"] for m in c["members"]]
    m6 = next(m for m in members if m["report_id"] == "RPT-B-0006")
    assert m6["negated_intents"] == ["waterlogging"] and "no_water" in m6["intents"]
    assert any("Negation handled" in e for e in d["role_outputs"]["reports"]["evidence"])


# ---------------------------------------------------------------- freshness (late data) on the official pack
def test_late_metrics_lower_confidence(engine):
    engine.apply_scenario("D")                       # clock moves to 2025-12-03; GUL last reading 12-01
    g = engine.item("DMA-GUL-014")
    assert g["late_hours"] >= 36 and g["confidence"] <= 0.60 and g["review_required"]
    assert any(t.startswith("P8") for t in g["policy_trace"])
    m = engine.item("DMA-MDP-007")                    # fresh reading -> not late
    assert m["late_hours"] is None


def test_snapshot_is_json_safe_for_every_scenario(engine):
    for sid in "ABCDE":
        engine.apply_scenario(sid)
        _json_safe(engine.snapshot)


def test_official_scenario_files_are_classified():
    folder = PACK / "scenarios"
    got = {p.name: classify_file(p, _schemas)[0] for p in folder.rglob("*") if p.is_file()}
    assert got["dma_metrics_overlay.csv"] == "dma_metrics"
    assert got["citizen_reports_burst.csv"] == "citizen_reports"
    assert got["pressure_feed_status.json"] == "pressure_feed_status"
    assert got["work_order_update.json"] == "work_order_update"
    assert got["dma_metrics_normalize.csv"] == "dma_metrics"


# ---------------------------------------------------------------- a different data pack
def test_alt_pack_bootstrap_and_rejections(alt_engine):
    e = alt_engine()
    boot = e.db.kv_get("bootstrap")
    assert boot["invalid_ingest"] == {"accepted": 0, "rejected": 3}
    metrics_file = next(f for f in boot["files"] if f["entity"] == "dma_metrics")
    assert metrics_file["rejected"] == 0 and metrics_file["accepted"] == 30   # CRLF/BOM/reordered/extra col
    top = e.snapshot["items"][0]
    assert top["dma_id"] == "DMA-KHL-101" and top["next_step"]["crew_type"] == "acoustic_survey"
    assert not any(it["dma_id"].startswith("DMA-GUL") for it in e.snapshot["items"])
    _json_safe(e.snapshot)


def test_alt_pack_missing_inflow_and_stale_csv_flag(alt_engine):
    e = alt_engine()
    son = e.item("DMA-SON-202")
    tf = son["role_outputs"]["temporal"]["features"]
    assert tf["has_inflow"] is False and tf["apparent_loss"] is None and tf["baseline_days"] >= 5
    assert any("No inflow reading" in c for c in son["caveats"])
    gal = e.item("DMA-GAL-701")
    assert gal["mode"] == "degraded" and gal["confidence"] <= 0.5 and gal["review_required"]


def test_alt_pack_report_flood_uses_dma_name_and_learned_landmarks(alt_engine):
    e = alt_engine()
    r = e.apply_scenario("B")                        # files renamed: classified by header
    assert {i["entity"] for i in r["ingest"]} == {"citizen_reports", "dma_metrics"}
    d = e.item("DMA-SON-201")
    rf = d["role_outputs"]["reports"]["features"]
    assert rf["raw_count"] == 9 and rf["unique_clusters"] < 9
    assert d["mode"] == "verification_first" and d["confidence"] <= 0.55 and d["rank"] > 1


def test_alt_pack_stale_feed_and_extra_scenario(alt_engine):
    e = alt_engine()
    e.apply_scenario("C")
    k = e.item("DMA-KHL-101")
    assert k["mode"] == "degraded" and k["confidence"] <= 0.40 and k["last_live_at"] == "2026-03-10T13:00:00Z"
    r = e.apply_scenario("F")                        # discovered from the folder, README skipped
    assert r["skipped_files"] == ["README.txt"] and r["ingest"][0]["accepted"] == 1


def test_alt_pack_without_optional_files(alt_engine):
    e = alt_engine(drop_optional=True)
    boot = e.db.kv_get("bootstrap")
    assert set(boot["missing_optional_files"]) == {"crews.csv", "critical_sites.csv"}
    assert e.snapshot["items"][0]["dma_id"] == "DMA-KHL-101"
    assert all(s["status"] != "suggested - awaiting coordinator approval" for s in e.snapshot["dispatch_plan"])
