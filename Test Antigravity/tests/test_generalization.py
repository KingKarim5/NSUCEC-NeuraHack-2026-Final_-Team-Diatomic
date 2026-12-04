"""Generalization, Bangla negation, optimistic concurrency, and resilience tests.

Proves the platform generalizes cleanly to unseen datasets (different DMA IDs, dates,
landmarks with missing aliases, crews, and pressure_events stale feeds) without hardcoding.
"""
import asyncio
import json

import pytest
from starlette.requests import Request

from app import faults, history, main
from app.cases import CaseError
from app.engine import Engine
from app.roles.reports import detect_intents, normalise


def _req(path, method="GET", path_params=None, body=None, query=""):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": query.encode("utf-8"),
        "headers": [(b"content-type", b"application/json")],
        "path_params": path_params or {},
    }

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    return Request(scope, receive)


def test_bangla_and_english_negation():
    # RPT-B-0006: explicitly says "not waterlogging, no water"
    intents_bn = detect_intents(normalise("ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই"))
    assert "no_water" in intents_bn
    assert "waterlogging" not in intents_bn

    intents_en = detect_intents(normalise("not waterlogging, very low pressure in lane 4"))
    assert "low_pressure" in intents_en
    assert "waterlogging" not in intents_en

    intents_pos = detect_intents(normalise("জলাবদ্ধতা হয়েছে রাস্তায়"))
    assert "waterlogging" in intents_pos


def test_optimistic_concurrency_and_json_audit_export(engine):
    old_engine = main.ENGINE
    main.ENGINE = engine
    try:
        cases = engine.cases.list()
        assert cases
        cid = cases[0]["case_id"]
        initial = engine.cases.get(cid)
        stale_ver = initial["version"]

        # First transition succeeds and increments monotonic version
        updated = engine.case_action(
            cid,
            {
                "action": "note",
                "actor": "Coordinator A",
                "actor_role": "coordinator",
                "notes": "Initial check",
                "expected_version": stale_ver,
            },
        )
        assert updated["version"] == stale_ver + 1
        audit_before = len(updated["audit"])

        # Second concurrent write carrying stale_ver must fail with 409 without mutating audit
        with pytest.raises(CaseError) as exc:
            engine.case_action(
                cid,
                {
                    "action": "note",
                    "actor": "Coordinator B",
                    "actor_role": "coordinator",
                    "notes": "Stale overwrite attempt",
                    "expected_version": stale_ver,
                },
            )
        assert exc.value.status == 409
        assert "stale version" in str(exc.value).lower()
        assert len(engine.cases.get(cid)["audit"]) == audit_before

        # Audit JSON export works and returns parsed details
        exp = main.audit_export_json(_req("/api/audit/export.json"))
        assert exp.status_code == 200
        assert "case_audit.json" in exp.headers.get("content-disposition", "")
        rows = json.loads(exp.body)
        assert isinstance(rows, list) and len(rows) >= 1
        assert isinstance(rows[0]["details"], dict)
    finally:
        main.ENGINE = old_engine


def test_db_down_secondary_endpoints_return_503_not_500(engine):
    old_engine = main.ENGINE
    main.ENGINE = engine
    cases = engine.cases.list()
    cid = cases[0]["case_id"]

    faults.set_fault("db", True)
    try:
        # Primary queue stays up via cache (fresh=1 forces DB hit -> cache fallback)
        q = main.queue(_req("/api/queue", query="fresh=1"))
        assert q.status_code == 200
        assert json.loads(q.body)["served_from_cache"] is True

        # Map degrades cleanly without crashing
        m = main.map_data(_req("/api/map"))
        assert m.status_code == 200
        assert json.loads(m.body)["dmas"] == []

        # All secondary DB endpoints return structured 503 (never 500)
        checks = [
            ("case_get", main.case_get(_req(f"/api/cases/{cid}", path_params={"case_id": cid}))),
            ("audit_export", main.audit_export(_req("/api/audit/export.csv"))),
            ("audit_export_json", main.audit_export_json(_req("/api/audit/export.json"))),
            ("work_orders", main.work_orders(_req("/api/work_orders"))),
            ("rejections", main.rejections(_req("/api/ingest/rejections"))),
            ("events", main.events(_req("/api/events"))),
        ]
        for name, resp in checks:
            assert resp.status_code == 503, f"{name} returned {resp.status_code}"
    finally:
        faults.set_fault("db", False)
        main.ENGINE = old_engine


def test_unseen_city_dataset_generalization(tmp_path):
    """Run full pipeline on a brand-new synthetic city with unseen IDs, 2027 dates, and null aliases."""
    eng = Engine(db_path=tmp_path / "unseen.db")
    eng.db.wipe()

    # 1. Unseen DMAs (Chattogram-style IDs, 2027 dates)
    eng.ingestor.ingest_csv(
        "dma_master",
        "dma_id,name,zone_code,population_est,centroid_lat,centroid_lon\n"
        "DMA-CTG-101,Agrabad Commercial,CTG,48000,22.3230,91.8120\n"
        "DMA-CTG-102,Nasirabad Housing,CTG,32000,22.3650,91.8210\n",
        "unseen/dma_master.csv",
    )
    # 2. Landmark with empty/null aliases (tests explain.py guard & gazetteer resolution)
    eng.ingestor.ingest_csv(
        "landmark_gazetteer",
        "landmark_id,landmark,aliases,dma_id,lat,lon\n"
        "LM-CTG-1,Agrabad Circle,null,DMA-CTG-101,22.3235,91.8125\n",
        "unseen/landmark_gazetteer.csv",
    )
    # 3. Critical site right next to Agrabad Circle (within 400m of hintless report!)
    eng.ingestor.ingest_csv(
        "critical_sites",
        "site_id,name,site_type,dma_id,lat,lon\n"
        "CS-CTG-1,Agrabad General Hospital,hospital,DMA-CTG-101,22.3238,91.8128\n",
        "unseen/critical_sites.csv",
    )
    # 4. Unseen crew ID on shift (ISO-8601 timestamps, valid crew_type)
    eng.ingestor.ingest_csv(
        "crews",
        "crew_id,crew_name,crew_type,assignee_role,shift,shift_start,shift_end,status,base_zone_code,max_jobs_per_shift\n"
        "CREW-CTG-1,Chattogram Acoustic 1,acoustic_survey,crew_lead_night,night,2027-06-12T14:00:00Z,2027-06-12T22:00:00Z,available,CTG,2\n",
        "unseen/crews.csv",
    )
    # 5. Metrics in 2027: DMA-CTG-101 has a real leak ramp; DMA-CTG-102 has a billing_batch artifact
    eng.ingestor.ingest_csv(
        "dma_metrics",
        "dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
        "DMA-CTG-101,2027-06-10T00:00:00Z,500,12.0,530,ok\n"
        "DMA-CTG-101,2027-06-11T00:00:00Z,502,12.2,532,ok\n"
        "DMA-CTG-101,2027-06-12T00:00:00Z,505,18.5,640,ok\n"
        "DMA-CTG-102,2027-06-10T00:00:00Z,400,9.5,420,ok\n"
        "DMA-CTG-102,2027-06-11T00:00:00Z,402,9.4,422,ok\n"
        "DMA-CTG-102,2027-06-12T00:00:00Z,610,9.5,420,billing_batch\n",
        "unseen/dma_metrics.csv",
    )
    # 6. Hintless report with lat/lon near hospital (tests NLP -> Impact proximity bridge)
    eng.ingestor.ingest_csv(
        "citizen_reports",
        "report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
        "RPT-CTG-1,2027-06-12T16:00:00Z,app,Major pipe leak near Agrabad Circle,en,Agrabad Circle,null,22.3236,91.8126,null\n",
        "unseen/citizen_reports.csv",
    )
    # 7. Pressure event carrying stale status directly (tests last_live_at fix)
    eng.ingestor.ingest_csv(
        "pressure_events",
        "event_id,dma_id,ts_start,ts_end,severity,pressure_kpa,sensor_id,feed_status\n"
        "PE-CTG-1,DMA-CTG-102,2027-06-12T12:00:00Z,null,medium,145,SENS-CTG-2,stale\n",
        "unseen/pressure_events.csv",
    )

    history.generate(eng.db)
    eng.mark_dirty(metrics_changed=True)
    snap, _ = eng.queue(fresh=True)

    items = {it["dma_id"]: it for it in snap["items"]}
    assert snap["items"][0]["dma_id"] == "DMA-CTG-101"
    assert items["DMA-CTG-101"]["alert_bn"]  # no AttributeError on null aliases
    assert items["DMA-CTG-101"]["dispatch"]["suggested_crew"]["crew_id"] == "CREW-CTG-1"
    # Verify hintless report was resolved and boosted proximity to hospital
    assert any("Agrabad General Hospital" in s for s in items["DMA-CTG-101"]["role_outputs"]["impact"]["features"]["near_sites"])
    # Verify DMA-CTG-102 billing artifact + stale pressure feed from pressure_events.csv
    assert items["DMA-CTG-102"]["role_outputs"]["temporal"]["features"]["billing_artifact"] is True
    assert items["DMA-CTG-102"]["frozen_at"] == "2027-06-12T12:00:00Z"
