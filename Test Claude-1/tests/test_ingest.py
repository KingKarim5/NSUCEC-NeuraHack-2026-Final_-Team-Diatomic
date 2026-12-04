import json


def test_baseline_loaded(engine):
    boot = engine.db.kv_get("bootstrap")
    files = {f["entity"]: f for f in boot["files"]}
    assert files["dma_master"]["accepted"] == 8
    assert files["dma_metrics"]["accepted"] == 17
    assert files["citizen_reports"]["accepted"] == 5
    assert files["work_orders"]["accepted"] == 4


def test_invalid_ingest_all_rejected_and_logged(engine):
    rows = engine.db.query("SELECT row_num, reasons FROM rejections WHERE source='samples/invalid_ingest.csv'")
    assert len(rows) == 6
    reasons = " ".join(r["reasons"] for r in rows)
    for needle in ("minimum of 0", "invalid timestamp", "not in dma_master", "unknown_flag", "not a number",
                   "'dma_id' is a required property"):
        assert needle in reasons


def test_null_string_and_pipe_flags(engine):
    wo = engine.db.one("SELECT assignee_role FROM work_orders WHERE wo_id='WO-9100'")
    assert wo["assignee_role"] is None
    res = engine.ingest("dma_metrics", "dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
                        "DMA-UTT-011,2025-12-02T00:00:00Z,398,11.2,405,stale|estimated\n", "test")
    assert res["accepted"] == 1
    assert engine.db.one("SELECT flags FROM metrics WHERE dma_id='DMA-UTT-011' AND ts='2025-12-02T00:00:00Z'")["flags"] == "stale|estimated"


def test_generated_history_labelled_and_originals_untouched(engine):
    gen = engine.db.one("SELECT COUNT(*) n FROM metrics WHERE is_generated=1 AND source='synthetic_history_v1'")["n"]
    assert gen == 8 * 42
    orig = engine.db.one("SELECT * FROM metrics WHERE dma_id='DMA-DHN-003' AND ts='2025-11-30T00:00:00Z'")
    assert orig["is_generated"] == 0 and orig["metered_consumption_kl"] == 520.8 and orig["flags"] == "billing_batch"


def test_original_rows_immutable(engine):
    res = engine.ingest("dma_metrics", "dma_id,ts,metered_consumption_kl,night_flow_kl_h,inflow_kl,data_quality_flags\n"
                        "DMA-GUL-014,2025-12-01T00:00:00Z,1.0,1.0,2.0,ok\n", "other_feed")
    assert res["rejected"] == 1


def test_pressure_feed_status_rejects_bad_doc(engine):
    res = engine.ingest("pressure_feed_status", {"global_ingest_status": "weird", "sensors": [], "dma_metric_overlay": []}, "t")
    assert res["rejected"] == 1


def test_work_order_update_unknown_rejected(engine):
    res = engine.ingest("work_order_update", {"wo_id": "WO-0000", "status": "closed"}, "t")
    assert res["rejected"] == 1


def test_report_with_unknown_hint_kept_and_resolved(engine):
    csv = ("report_id,ts,channel,text,language,landmark,dma_id_hint,lat,lon,duplicate_of\n"
           "RPT-T1,2025-12-01T16:30:00Z,app,Jatrabari te pani nai,en,,DMA-ZZZ-000,,,\n")
    res = engine.ingest("citizen_reports", csv, "t")
    assert res["accepted"] == 1 and res["warnings"]
    it = engine.item("DMA-JTR-002")
    members = [m for c in it["role_outputs"]["reports"]["features"]["clusters"] for m in c["members"]]
    assert any(m["report_id"] == "RPT-T1" and m["detected_language"] == "banglish" for m in members)
