"""Pytest verification suite for Phase 2: SQLite schema, strict ingest, and Scenarios A-E."""

from __future__ import annotations

import json
from pathlib import Path

from backend.app.db import get_connection
from backend.app.services.ingest import fetch_production_metrics, reset_to_baseline
from backend.app.services.scenarios import replay_scenario


def test_baseline_load_and_quirks(tmp_path: Path) -> None:
    db_path = tmp_path / "baseline.db"
    custom_ext = tmp_path / "dma_metrics_extended.csv"

    # Also verifies auto-generation when extended CSV is missing
    summary = reset_to_baseline(db_path=db_path, extended_metrics_path=custom_ext)
    assert custom_ext.exists()
    assert summary["dma_master"]["accepted"] == 8
    assert summary["dma_boundaries"]["polygons_loaded"] == 2
    assert summary["dma_metrics"]["accepted"] == 256
    assert summary["dma_metrics"]["rejected"] == 0
    assert summary["citizen_reports"]["accepted"] == 5
    assert summary["work_orders"]["accepted"] == 4
    assert summary["pressure_events"]["accepted"] == 3
    assert summary["critical_sites"]["accepted"] == 5
    assert summary["crews"]["accepted"] == 5
    assert summary["landmark_gazetteer"]["accepted"] == 8

    conn = get_connection(db_path)
    try:
        # Verify synthetic vs original split
        counts = dict(
            conn.execute(
                "SELECT is_synthetic_extension, COUNT(*) FROM dma_metrics GROUP BY is_synthetic_extension"
            ).fetchall()
        )
        assert counts[0] == 17
        assert counts[1] == 239

        # Verify literal "null" in work_orders.csv normalized to SQL NULL
        wo_nulls = conn.execute(
            "SELECT wo_id, assignee_role FROM work_orders WHERE wo_id IN ('WO-9100', 'WO-9155')"
        ).fetchall()
        assert len(wo_nulls) == 2
        for row in wo_nulls:
            assert row["assignee_role"] is None

        # Verify data_quality_flags and aliases stored as JSON arrays
        flag_row = conn.execute(
            "SELECT data_quality_flags FROM dma_metrics WHERE dma_id='DMA-DHN-003' AND ts='2025-11-30T00:00:00Z'"
        ).fetchone()
        assert json.loads(flag_row["data_quality_flags"]) == ["billing_batch"]

        alias_row = conn.execute(
            "SELECT aliases FROM landmark_gazetteer WHERE landmark_id='LM-001'"
        ).fetchone()
        aliases = json.loads(alias_row["aliases"])
        assert isinstance(aliases, list) and "Beribadh" in aliases

        # Verify production metrics helper never exposes ground_truth_tag
        prod_rows = fetch_production_metrics(conn, dma_id="DMA-GUL-014")
        assert len(prod_rows) == 32
        for r in prod_rows:
            assert "ground_truth_tag" not in r
    finally:
        conn.close()


def test_invalid_ingest_rejects_and_logs_all_six_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "invalid.db"
    reset_to_baseline(db_path=db_path)

    res = replay_scenario("invalid_ingest", db_path=db_path)
    assert res["accepted"] == 0
    assert res["rejected"] == 6
    assert len(res["errors"]) == 6

    conn = get_connection(db_path)
    try:
        # Baseline metric count must be unaffected
        metric_count = conn.execute("SELECT COUNT(*) FROM dma_metrics").fetchone()[0]
        assert metric_count == 256

        # All 6 errors logged in ingest_errors
        err_rows = conn.execute(
            "SELECT row_number, source_file, entity_type, reason FROM ingest_errors ORDER BY row_number ASC"
        ).fetchall()
        assert len(err_rows) == 6
        assert [r["row_number"] for r in err_rows] == [2, 3, 4, 5, 6, 7]
        assert all(r["source_file"] == "invalid_ingest.csv" for r in err_rows)
    finally:
        conn.close()


def test_scenario_a_billing_spike(tmp_path: Path) -> None:
    db_path = tmp_path / "scenario_a.db"
    reset_to_baseline(db_path=db_path)

    res = replay_scenario("a", db_path=db_path)
    assert res["dma_metrics"]["accepted"] == 1
    assert res["dma_metrics"]["rejected"] == 0

    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT metered_consumption_kl, inflow_kl, data_quality_flags FROM dma_metrics "
            "WHERE dma_id='DMA-JTR-002' AND ts='2025-12-02T00:00:00Z'"
        ).fetchone()
        assert row is not None
        assert row["metered_consumption_kl"] == 612.0
        assert row["inflow_kl"] == 462.0
        assert json.loads(row["data_quality_flags"]) == ["billing_batch"]
    finally:
        conn.close()


def test_scenario_b_report_flood_and_intraday_preservation(tmp_path: Path) -> None:
    db_path = tmp_path / "scenario_b.db"
    reset_to_baseline(db_path=db_path)

    res = replay_scenario("b", db_path=db_path)
    assert res["citizen_reports"]["accepted"] == 10
    assert res["citizen_reports"]["rejected"] == 0
    assert res["dma_metrics"]["accepted"] == 1
    assert res["dma_metrics"]["rejected"] == 0

    conn = get_connection(db_path)
    try:
        total_reports = conn.execute("SELECT COUNT(*) FROM citizen_reports").fetchone()[0]
        assert total_reports == 15

        # Both 00:00:00Z daily row and 18:00:00Z intraday row must coexist for DMA-DHN-003
        dec1_rows = conn.execute(
            "SELECT ts, metered_consumption_kl, night_flow_kl_h, inflow_kl "
            "FROM dma_metrics WHERE dma_id='DMA-DHN-003' AND ts LIKE '2025-12-01%' ORDER BY ts ASC"
        ).fetchall()
        assert [r["ts"] for r in dec1_rows] == [
            "2025-12-01T00:00:00Z",
            "2025-12-01T18:00:00Z",
        ]
        assert dec1_rows[0]["metered_consumption_kl"] == 382.5
        assert dec1_rows[1]["metered_consumption_kl"] == 382.0
        assert dec1_rows[1]["night_flow_kl_h"] == 12.4
    finally:
        conn.close()


def test_scenario_c_stale_pressure_preserves_metrics_and_timestamps(tmp_path: Path) -> None:
    db_path = tmp_path / "scenario_c.db"
    reset_to_baseline(db_path=db_path)

    res = replay_scenario("c", db_path=db_path)
    assert res["global_ingest_status"] == "degraded"
    assert res["sensors_updated"] == 3
    assert len(res["overlays_applied"]) == 2

    conn = get_connection(db_path)
    try:
        sensors = {
            r["dma_id"]: dict(r)
            for r in conn.execute("SELECT * FROM pressure_feed_status").fetchall()
        }
        assert sensors["DMA-GUL-014"]["feed_status"] == "stale"
        assert sensors["DMA-GUL-014"]["last_live_at"] == "2025-12-01T14:32:00Z"
        assert sensors["DMA-MDP-007"]["feed_status"] == "offline"
        assert sensors["DMA-MDP-007"]["last_live_at"] == "2025-12-01T10:05:00Z"
        assert sensors["DMA-DHN-003"]["feed_status"] == "live"
        assert all(s["global_ingest_status"] == "degraded" for s in sensors.values())

        # Latest known metric values & original ts must be preserved, overlay_applied_at set
        gul = conn.execute(
            "SELECT ts, metered_consumption_kl, night_flow_kl_h, inflow_kl, data_quality_flags, overlay_applied_at "
            "FROM dma_metrics WHERE dma_id='DMA-GUL-014' ORDER BY ts DESC LIMIT 1"
        ).fetchone()
        assert gul["ts"] == "2025-12-01T00:00:00Z"
        assert gul["metered_consumption_kl"] == 706.0
        assert gul["night_flow_kl_h"] == 21.5
        assert gul["inflow_kl"] == 778.0
        assert json.loads(gul["data_quality_flags"]) == ["stale", "estimated"]
        assert gul["overlay_applied_at"] == "2025-12-01T18:00:00Z"

        mdp = conn.execute(
            "SELECT ts, metered_consumption_kl, night_flow_kl_h, inflow_kl, data_quality_flags, overlay_applied_at "
            "FROM dma_metrics WHERE dma_id='DMA-MDP-007' ORDER BY ts DESC LIMIT 1"
        ).fetchone()
        assert mdp["ts"] == "2025-12-01T00:00:00Z"
        assert mdp["metered_consumption_kl"] == 555.0
        assert mdp["night_flow_kl_h"] == 23.4
        assert mdp["inflow_kl"] == 715.0
        assert json.loads(mdp["data_quality_flags"]) == ["stale"]
        assert mdp["overlay_applied_at"] == "2025-12-01T18:00:00Z"
    finally:
        conn.close()


def test_scenario_d_combined_stress(tmp_path: Path) -> None:
    db_path = tmp_path / "scenario_d.db"
    reset_to_baseline(db_path=db_path)

    res = replay_scenario("d", db_path=db_path)
    assert res["dma_metrics"]["accepted"] == 2
    assert res["dma_metrics"]["rejected"] == 0


def test_scenario_e_case_closure_merges_and_audits(tmp_path: Path) -> None:
    db_path = tmp_path / "scenario_e.db"
    reset_to_baseline(db_path=db_path)

    res = replay_scenario("e", db_path=db_path)
    assert res["dma_metrics"]["accepted"] == 1
    assert res["work_order"]["status"] == "closed"
    assert res["work_order"]["assignee_role"] == "crew_lead_night"

    conn = get_connection(db_path)
    try:
        wo = conn.execute("SELECT * FROM work_orders WHERE wo_id='WO-8831'").fetchone()
        assert wo["status"] == "closed"
        assert wo["assignee_role"] == "crew_lead_night"
        assert wo["closed_at"] == "2025-12-01T20:15:00Z"
        assert wo["resolution_code"] == "leak_repaired"
        assert "clamped" in wo["notes"]

        case = conn.execute("SELECT * FROM cases WHERE wo_id='WO-8831'").fetchone()
        assert case["status"] == "closed"
        assert case["assignee_role"] == "crew_lead_night"

        audits = conn.execute(
            "SELECT * FROM case_audit_log WHERE wo_id='WO-8831'"
        ).fetchall()
        assert len(audits) == 1
        before = json.loads(audits[0]["before_json"])
        after = json.loads(audits[0]["after_json"])
        assert before["status"] == "open"
        assert after["status"] == "closed"
        assert after["assignee_role"] == "crew_lead_night"

        norm = conn.execute(
            "SELECT metered_consumption_kl, night_flow_kl_h, inflow_kl FROM dma_metrics "
            "WHERE dma_id='DMA-GUL-014' AND ts='2025-12-02T00:00:00Z'"
        ).fetchone()
        assert norm is not None
        assert norm["night_flow_kl_h"] == 18.9
    finally:
        conn.close()
