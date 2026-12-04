"""Pytest API suite using FastAPI TestClient for Phase 4."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services.runtime import redact_pii, runtime_state


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "api_test.db"
    runtime_state.reset_state(db_path=db_path)
    with TestClient(app) as c:
        yield c
    runtime_state.reset_state()


def test_health_and_metrics(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["db_connected"] is True
    assert body["row_counts"]["dma_master"] == 8
    assert body["row_counts"]["dma_metrics"] == 256
    assert body["disabled_roles"] == []

    m = client.get("/metrics")
    assert m.status_code == 200
    mbody = m.json()
    assert mbody["total_requests"] >= 1
    assert "p50_latency_ms" in mbody and "p95_latency_ms" in mbody
    assert mbody["ingest_rejections"] == 0
    assert mbody["degraded_dmas"] == 0
    assert mbody["open_cases"] == 4


def test_queue_dma_detail_map_and_crews(client: TestClient) -> None:
    q = client.get("/api/queue")
    assert q.status_code == 200
    qbody = q.json()
    assert qbody["metadata"]["policy_version"] == "1.0.0"
    assert qbody["metadata"]["active_scenario"] == "baseline"
    assert qbody["metadata"]["degraded_dma_count"] == 0
    assert len(qbody["metadata"]["available_crews"]) == 1
    assert qbody["metadata"]["available_crews"][0]["crew_id"] == "CREW-N1"
    assert len(qbody["queue"]) == 8
    assert {qbody["queue"][0]["dma_id"], qbody["queue"][1]["dma_id"]} == {
        "DMA-MDP-007",
        "DMA-GUL-014",
    }

    d = client.get("/api/dmas/DMA-GUL-014")
    assert d.status_code == 200
    dbody = d.json()
    assert dbody["dma"]["dma_id"] == "DMA-GUL-014"
    assert len(dbody["history"]) == 32
    assert all("ground_truth_tag" not in row for row in dbody["history"])
    assert len(dbody["critical_sites"]) == 2
    assert dbody["intelligence"]["pattern_type"] == "physical_leak"

    mp = client.get("/api/map")
    assert mp.status_code == 200
    mpbody = mp.json()
    assert mpbody["type"] == "FeatureCollection"
    assert mpbody["metadata"]["polygon_dma_count"] == 2
    assert mpbody["metadata"]["centroid_only_dma_count"] == 6
    assert mpbody["metadata"]["critical_site_count"] == 5
    assert len(mpbody["features"]) == 13

    cr = client.get("/api/crews")
    assert cr.status_code == 200
    assert cr.json()["available_count"] == 1
    assert cr.json()["total_available_slots"] == 2


def test_case_lifecycle_and_audit_trail(client: TestClient) -> None:
    create = client.post(
        "/api/cases",
        json={
            "dma_id": "DMA-GUL-014",
            "title": "Suspected joint leak near Beribadh",
            "owner": "shift_lead_dhaka",
            "recommended_action": "Dispatch CREW-N1 for acoustic survey",
            "notes": "Initial triage from command queue",
            "actor": "analyst_1",
        },
    )
    assert create.status_code == 201
    case_id = create.json()["case"]["case_id"]
    assert create.json()["case"]["status"] == "open"

    # Transition: open -> assigned
    p1 = client.patch(
        f"/api/cases/{case_id}",
        json={
            "status": "assigned",
            "assigned_crew_id": "CREW-N1",
            "notes": "Assigned to Night Acoustic Crew 1",
            "actor": "dispatcher_1",
        },
    )
    assert p1.status_code == 200
    assert p1.json()["case"]["status"] == "assigned"
    assert p1.json()["case"]["assigned_crew_id"] == "CREW-N1"

    # Transition: assigned -> acknowledged
    p2 = client.patch(
        f"/api/cases/{case_id}",
        json={
            "status": "acknowledged",
            "notes": "Crew en route",
            "actor": "crew_lead_night",
        },
    )
    assert p2.status_code == 200
    assert p2.json()["case"]["status"] == "acknowledged"

    # Transition: acknowledged -> closed
    p3 = client.patch(
        f"/api/cases/{case_id}",
        json={
            "status": "closed",
            "resolution_code": "leak_repaired",
            "notes": "Joint clamped and pressure restored",
            "actor": "crew_lead_night",
        },
    )
    assert p3.status_code == 200
    assert p3.json()["case"]["status"] == "closed"
    assert p3.json()["case"]["closed_at"] is not None

    # Verify list and chronological audit trail
    listed = client.get("/api/cases")
    assert listed.status_code == 200
    assert any(c["case_id"] == case_id for c in listed.json()["cases"])

    audit = client.get(f"/api/cases/{case_id}/audit")
    assert audit.status_code == 200
    abody = audit.json()
    assert abody["entry_count"] == 4
    assert [e["new_status"] for e in abody["audit_trail"]] == [
        "open",
        "assigned",
        "acknowledged",
        "closed",
    ]
    assert [e["actor"] for e in abody["audit_trail"]] == [
        "analyst_1",
        "dispatcher_1",
        "crew_lead_night",
        "crew_lead_night",
    ]

    # Verify JSON export header
    export = client.get(f"/api/cases/{case_id}/audit?download=true")
    assert export.status_code == 200
    assert "attachment" in export.headers.get("content-disposition", "")


def test_scenario_replays_and_ingest_errors(client: TestClient) -> None:
    # Scenario B
    rb = client.post("/api/scenarios/b/replay?reset_first=true")
    assert rb.status_code == 200
    assert rb.json()["active_scenario"] == "b"
    qb = client.get("/api/queue").json()
    dhn = next(d for d in qb["queue"] if d["dma_id"] == "DMA-DHN-003")
    assert dhn["pattern_type"] == "report_driven_verification_first"
    assert dhn["review_required"] is True

    # Scenario C
    rc = client.post("/api/scenarios/c/replay?reset_first=true")
    assert rc.status_code == 200
    assert rc.json()["active_scenario"] == "c"
    hc = client.get("/health").json()
    assert hc["status"] == "degraded"
    assert hc["pressure_feed_status"]["degraded_sensor_count"] == 2
    qc = client.get("/api/queue").json()
    assert qc["metadata"]["degraded_dma_count"] == 2

    # Invalid ingest + inspect errors
    ri = client.post("/api/scenarios/invalid_ingest/replay")
    assert ri.status_code == 200
    assert ri.json()["result"]["rejected"] == 6
    errs = client.get("/api/ingest/errors")
    assert errs.status_code == 200
    assert errs.json()["total"] == 6
    assert len(errs.json()["errors"]) == 6


def test_resilience_toggle_role_and_pii_redaction(client: TestClient) -> None:
    # Disable hydraulic role
    t1 = client.post("/api/resilience/toggle-role", json={"role": "hydraulic", "enabled": False})
    assert t1.status_code == 200
    assert t1.json()["disabled_roles"] == ["hydraulic"]
    assert t1.json()["fallback_active"] is True

    q = client.get("/api/queue").json()
    assert q["metadata"]["fallback_active"] is True
    assert q["metadata"]["disabled_roles"] == ["hydraulic"]
    assert all(d["review_required"] is True for d in q["queue"])

    # Disable ranker alias too
    t2 = client.post("/api/resilience/toggle-role", json={"role": "ranker", "enabled": False})
    assert t2.status_code == 200
    assert t2.json()["disabled_roles"] == ["hydraulic", "ranker"]

    # Re-enable both
    client.post("/api/resilience/toggle-role", json={"role": "hydraulic", "enabled": True})
    t3 = client.post("/api/resilience/toggle-role", json={"role": "ranker", "enabled": True})
    assert t3.json()["disabled_roles"] == []
    assert t3.json()["fallback_active"] is False

    # PII redaction helper
    cleaned = redact_pii("contact ops@wasa.gov.bd or +8801712345678 / 01812345678")
    assert "ops@wasa.gov.bd" not in cleaned
    assert "8801712345678" not in cleaned
    assert "01812345678" not in cleaned
    assert "[REDACTED_EMAIL]" in cleaned
    assert "[REDACTED_PHONE]" in cleaned


def test_stacked_scenario_b_plus_c_tie_breaker(client: TestClient) -> None:
    """Verify reset -> Scenario B -> Scenario C stacks cleanly without overwriting either state."""
    r0 = client.post("/api/scenarios/reset/replay")
    assert r0.status_code == 200
    assert r0.json()["active_scenario"] == "baseline"

    rb = client.post("/api/scenarios/b/replay")
    assert rb.status_code == 200
    assert rb.json()["active_scenario"] == "b"

    # Replay Scenario C WITHOUT reset_first so B and C stack on the same baseline
    rc = client.post("/api/scenarios/c/replay")
    assert rc.status_code == 200
    assert rc.json()["active_scenario"] == "b+c"
    assert rc.json()["applied_scenarios"] == ["b", "c"]

    health = client.get("/health").json()
    assert health["status"] == "degraded"
    assert health["active_scenario"] == "b+c"
    assert health["pressure_feed_status"]["global_ingest_status"] == "degraded"
    assert health["pressure_feed_status"]["degraded_sensor_count"] == 2

    qbody = client.get("/api/queue").json()
    assert qbody["metadata"]["active_scenario"] == "b+c"
    assert qbody["metadata"]["degraded_dma_count"] == 2
    by_id = {item["dma_id"]: item for item in qbody["queue"]}

    # DMA-DHN-003 retains Scenario B report-flood state AND stays live
    dhn = by_id["DMA-DHN-003"]
    assert dhn["pattern_type"] == "report_driven_verification_first"
    assert dhn["review_required"] is True
    assert dhn["degraded_mode"] is False
    assert dhn["feed_status"] == "live"
    assert dhn["evidence"]["reports_summary"]["raw_report_count"] == 11
    assert dhn["evidence"]["reports_summary"]["deduped_cluster_count"] < 11

    # DMA-GUL-014 (stale) and DMA-MDP-007 (offline) enter degraded_mode with preserved timestamps
    gul = by_id["DMA-GUL-014"]
    assert gul["degraded_mode"] is True
    assert gul["feed_status"] == "stale"
    assert gul["confidence_label"] == "low"
    assert gul["last_live_at"] == "2025-12-01T14:32:00Z"
    assert gul["overlay_applied_at"] == "2025-12-01T18:00:00Z"
    assert gul["evidence"]["metrics_vs_baseline"]["latest_ts"] == "2025-12-01T00:00:00Z"
    assert gul["evidence"]["metrics_vs_baseline"]["latest"]["night_flow_kl_h"] == 21.5

    mdp = by_id["DMA-MDP-007"]
    assert mdp["degraded_mode"] is True
    assert mdp["feed_status"] == "offline"
    assert mdp["confidence_label"] == "low"
    assert mdp["last_live_at"] == "2025-12-01T10:05:00Z"
    assert mdp["overlay_applied_at"] == "2025-12-01T18:00:00Z"
    assert mdp["evidence"]["metrics_vs_baseline"]["latest_ts"] == "2025-12-01T00:00:00Z"
    assert mdp["evidence"]["metrics_vs_baseline"]["latest"]["night_flow_kl_h"] == 23.4

