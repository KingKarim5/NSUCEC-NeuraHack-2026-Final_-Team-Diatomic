from app import faults


def it(engine, dma):
    return engine.item(dma)


def test_baseline_top_is_gul_with_evidence(engine):
    top = engine.snapshot["items"][0]
    assert top["dma_id"] == "DMA-GUL-014"
    types = {p["type"] for p in top["patterns"]}
    assert {"night_flow_uplift", "report_cluster"} <= types        # >=2 risk pattern types with evidence
    assert top["role_outputs"]["temporal"]["features"]["night_flow_pct"] > 0.15
    assert top["next_step"]["crew_type"] == "acoustic_survey"


def test_scenario_a_billing_is_artifact_not_leak(engine):
    engine.apply_scenario("A")
    j = it(engine, "DMA-JTR-002")
    assert j["mode"] == "artifact_review" and j["review_required"]
    assert j["role_outputs"]["temporal"]["features"]["billing_artifact"]
    assert not j["role_outputs"]["temporal"]["features"]["nf_uplift"]
    assert j["next_step"]["crew_type"] == "meter_audit"
    assert j["priority"] < 20


def test_scenario_b_report_flood_verification_first(engine):
    engine.apply_scenario("B")
    d = it(engine, "DMA-DHN-003")
    rf = d["role_outputs"]["reports"]["features"]
    assert rf["raw_count"] == 10 and rf["unique_clusters"] <= 4           # dedup
    assert d["mode"] == "verification_first"
    assert d["review_required"] and d["confidence"] <= 0.55                # no over-certainty
    assert any(c["type"] == "reports_vs_scada" for c in d["conflicts"])
    assert d["factors"]["hydraulic"]["confidence"] < 0.5                   # hydraulic confidence lowered
    assert d["next_step"]["key"] == "verify_reports"
    assert d["rank"] > 1                                                    # does not outrank the real leak


def test_scenario_c_stale_pressure_degraded(engine):
    engine.apply_scenario("C")
    g, m, d = it(engine, "DMA-GUL-014"), it(engine, "DMA-MDP-007"), it(engine, "DMA-DHN-003")
    assert g["mode"] == "degraded" and g["confidence"] <= 0.5 and g["frozen_at"] == "2025-12-01T14:32:00Z"
    assert m["mode"] == "degraded" and m["confidence"] <= 0.4 and m["feed_status"] == "offline"
    assert d["mode"] != "degraded"
    assert engine.snapshot["global_ingest_status"] == "degraded"
    # last known readings retained with original observation timestamps
    assert g["role_outputs"]["temporal"]["features"]["stale"]["values_observed_at"] == "2025-12-01T00:00:00Z"
    assert all(i["confidence_label"] != "high" for i in (g, m))


def test_b_and_c_together(engine):
    engine.apply_scenario("B")
    engine.apply_scenario("C")
    assert it(engine, "DMA-DHN-003")["mode"] == "verification_first"
    assert it(engine, "DMA-GUL-014")["mode"] == "degraded"


def test_scenario_d_multi_cause(engine):
    engine.apply_scenario("D")
    m = it(engine, "DMA-MDP-007")
    assert any(c["type"] == "multi_cause" for c in m["conflicts"])
    assert "Two causes" in m["narrative"]
    types = {p["type"] for p in m["patterns"]}
    assert {"demand_surge", "night_flow_uplift"} <= types


def test_scenario_e_case_closed_and_rank_refresh(engine):
    before = it(engine, "DMA-GUL-014")
    case = engine.cases.open_for("DMA-GUL-014")
    engine.case_action(case["case_id"], {"action": "assign", "actor": "Coordinator Rahim", "actor_role": "coordinator",
                                         "assigned_to": "CREW-N1", "evidence_reviewed": True})
    r = engine.apply_scenario("E")
    wo = engine.db.one("SELECT * FROM work_orders WHERE wo_id='WO-8831'")
    assert wo["status"] == "closed" and wo["assignee_role"] == "crew_lead_night" and wo["resolution_code"] == "leak_repaired"
    c = engine.cases.get(case["case_id"])
    assert c["status"] == "closed" and c["owner"] == "Coordinator Rahim"
    last = c["audit"][-1]
    assert last["action"] == "close_via_work_order" and last["details"]["resolution_code"] == "leak_repaired"
    after = it(engine, "DMA-GUL-014")
    assert after["priority"] < before["priority"] - 20 and after["rank"] > 1
    assert engine.cases.open_for("DMA-GUL-014") is None                     # not auto-reopened on residual signals


def test_role_down_fuses_remaining(engine):
    faults.set_fault("reports", True)
    engine.mark_dirty()
    snap, _ = engine.queue()
    g = next(i for i in snap["items"] if i["dma_id"] == "DMA-GUL-014")
    assert "reports" in snap["failed_roles"] and g["missing_roles"] == ["reports"]
    assert g["review_required"] and g["confidence"] <= 0.65 and g["rank"] == 1


def test_fusion_down_uses_fallback(engine):
    faults.set_fault("fusion", True)
    engine.mark_dirty()
    snap, _ = engine.queue()
    assert snap["fallback"] and all(i["review_required"] and i["mode"] == "fallback" for i in snap["items"])


def test_db_down_serves_cached_snapshot(engine):
    faults.set_fault("db", True)
    snap, cached = engine.queue(fresh=True)
    assert cached and snap["items"]
