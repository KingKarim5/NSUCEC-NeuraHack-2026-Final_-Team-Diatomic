"""Pytest verification suite for Phase 3: Intelligence Pipeline, Fusion, Fallback, and Explainer."""

from __future__ import annotations

from pathlib import Path

from backend.app.db import get_connection
from backend.app.services.ingest import reset_to_baseline
from backend.app.services.intelligence import run_intelligence_pipeline
from backend.app.services.intelligence.reports_nlp import classify_intent, resolve_report_dma
from backend.app.services.scenarios import replay_scenario


def _by_dma(result: dict) -> dict[str, dict]:
    return {item["dma_id"]: item for item in result["ranked_dmas"]}


def test_baseline_ranking_and_bangla_alert_safety(tmp_path: Path) -> None:
    db_path = tmp_path / "base.db"
    reset_to_baseline(db_path=db_path)

    conn = get_connection(db_path)
    try:
        res = run_intelligence_pipeline(conn)
    finally:
        conn.close()

    assert res["fallback_active"] is False
    assert res["missing_roles"] == []
    assert res["crew_capacity"]["total_available_slots"] == 2
    assert len(res["ranked_dmas"]) == 8

    top2 = [d["dma_id"] for d in res["ranked_dmas"][:2]]
    assert set(top2) == {"DMA-MDP-007", "DMA-GUL-014"}

    by_id = _by_dma(res)
    for dma_id in ("DMA-MDP-007", "DMA-GUL-014"):
        item = by_id[dma_id]
        assert item["pattern_type"] == "physical_leak"
        assert item["fusion_score"] >= 0.65
        assert item["within_crew_capacity"] is True
        alert = item["bangla_alert"]
        assert dma_id in alert
        # Guard against unsafe language (no theft accusations, no auto-shutoff)
        for forbidden in ("চুরি", "অবৈধ", "theft", "illegal", "shutoff", "বন্ধ করে দিন"):
            assert forbidden not in alert.lower()


def test_scenario_a_billing_artifact_suppressed(tmp_path: Path) -> None:
    db_path = tmp_path / "scen_a.db"
    replay_scenario("a", db_path=db_path, reset_first=True)

    conn = get_connection(db_path)
    try:
        res = run_intelligence_pipeline(conn)
    finally:
        conn.close()

    jtr = _by_dma(res)["DMA-JTR-002"]
    assert jtr["pattern_type"] == "billing_batch_artifact"
    assert jtr["fusion_score"] <= 0.15
    assert jtr["review_required"] is False
    assert jtr["rank"] > 3


def test_scenario_b_report_flood_dedup_negation_and_verification_first(tmp_path: Path) -> None:
    # Verify Bangla negation helper directly on RPT-B-0006 text
    intent_b6 = classify_intent("ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই")
    assert intent_b6["intent"] == "no_water_low_pressure"
    assert intent_b6["negated_waterlogging"] is True

    # Verify ambiguous "Mirpur" alone is flagged for review rather than guessed
    amb = resolve_report_dma(
        {"dma_id_hint": None, "landmark": "Mirpur", "text": "Mirpur pani kom"},
        gazetteer=[],
    )
    assert amb["dma_id"] is None
    assert amb["ambiguous"] is True
    assert amb["needs_review"] is True

    db_path = tmp_path / "scen_b.db"
    replay_scenario("b", db_path=db_path, reset_first=True)

    conn = get_connection(db_path)
    try:
        res = run_intelligence_pipeline(conn)
    finally:
        conn.close()

    dhn = _by_dma(res)["DMA-DHN-003"]
    assert dhn["pattern_type"] == "report_driven_verification_first"
    assert dhn["review_required"] is True
    assert dhn["confidence_label"] in ("low", "medium")
    assert dhn["confidence"] <= 0.55

    rep_summary = dhn["evidence"]["reports_summary"]
    # 1 baseline + 10 burst reports (including 3 without dma_id_hint resolved via gazetteer)
    assert rep_summary["raw_report_count"] == 11
    assert rep_summary["deduped_cluster_count"] < rep_summary["raw_report_count"]
    assert rep_summary["duplicate_ratio"] > 0.4
    assert rep_summary["intents"].get("waterlogging", 0) == 0
    assert any("conflicts with flat DMA night flow" in c for c in dhn["conflicts"])


def test_scenario_c_stale_pressure_degraded_mode(tmp_path: Path) -> None:
    db_path = tmp_path / "scen_c.db"
    replay_scenario("c", db_path=db_path, reset_first=True)

    conn = get_connection(db_path)
    try:
        res = run_intelligence_pipeline(conn)
    finally:
        conn.close()

    assert res["global_ingest_status"] == "degraded"
    by_id = _by_dma(res)

    gul = by_id["DMA-GUL-014"]
    assert gul["degraded_mode"] is True
    assert gul["feed_status"] == "stale"
    assert gul["last_live_at"] == "2025-12-01T14:32:00Z"
    assert gul["overlay_applied_at"] == "2025-12-01T18:00:00Z"
    assert gul["confidence_label"] == "low"
    assert gul["review_required"] is True

    mdp = by_id["DMA-MDP-007"]
    assert mdp["degraded_mode"] is True
    assert mdp["feed_status"] == "offline"
    assert mdp["last_live_at"] == "2025-12-01T10:05:00Z"
    assert mdp["overlay_applied_at"] == "2025-12-01T18:00:00Z"
    assert mdp["confidence_label"] == "low"
    assert mdp["review_required"] is True

    dhn = by_id["DMA-DHN-003"]
    assert dhn["degraded_mode"] is False
    assert dhn["feed_status"] == "live"


def test_scenario_d_combined_stress_preserves_leak(tmp_path: Path) -> None:
    db_path = tmp_path / "scen_d.db"
    replay_scenario("d", db_path=db_path, reset_first=True)

    conn = get_connection(db_path)
    try:
        res = run_intelligence_pipeline(conn)
    finally:
        conn.close()

    mdp = _by_dma(res)["DMA-MDP-007"]
    assert mdp["pattern_type"] == "multi_cause_heat_and_leak"
    assert mdp["rank"] == 1
    assert mdp["fusion_score"] >= 0.75


def test_scenario_e_case_closure_drops_gul_rank_and_score(tmp_path: Path) -> None:
    db_path = tmp_path / "scen_e.db"
    reset_to_baseline(db_path=db_path)

    conn = get_connection(db_path)
    try:
        base_gul = _by_dma(run_intelligence_pipeline(conn))["DMA-GUL-014"]
    finally:
        conn.close()

    replay_scenario("e", db_path=db_path)
    conn = get_connection(db_path)
    try:
        post_gul = _by_dma(run_intelligence_pipeline(conn))["DMA-GUL-014"]
    finally:
        conn.close()

    assert post_gul["pattern_type"] == "post_repair_monitoring"
    assert post_gul["fusion_score"] < base_gul["fusion_score"] - 0.40
    assert post_gul["rank"] > base_gul["rank"]


def test_fallback_mode_on_disabled_and_crashing_roles(tmp_path: Path) -> None:
    db_path = tmp_path / "fallback.db"
    reset_to_baseline(db_path=db_path)

    conn = get_connection(db_path)
    try:
        # 1) Explicitly disabled role
        res_disabled = run_intelligence_pipeline(conn, disabled_roles={"hydraulic"})
        assert res_disabled["fallback_active"] is True
        assert res_disabled["missing_roles"] == ["hydraulic"]
        assert len(res_disabled["ranked_dmas"]) == 8
        assert all(d["review_required"] is True for d in res_disabled["ranked_dmas"])
        assert all(d["confidence"] <= 0.55 for d in res_disabled["ranked_dmas"])
        assert set(d["dma_id"] for d in res_disabled["ranked_dmas"][:2]) == {"DMA-MDP-007", "DMA-GUL-014"}

        # 2) Role throwing an unexpected runtime exception
        def _boom(_conn):
            raise RuntimeError("simulated NLP service timeout")

        res_crash = run_intelligence_pipeline(conn, role_overrides={"reports_nlp": _boom})
        assert res_crash["fallback_active"] is True
        assert res_crash["missing_roles"] == ["reports_nlp"]
        assert "simulated NLP service timeout" in res_crash["role_errors"]["reports_nlp"]
        assert len(res_crash["ranked_dmas"]) == 8
        assert all(d["review_required"] is True for d in res_crash["ranked_dmas"])
    finally:
        conn.close()


def test_offline_holdout_injection_validation(tmp_path: Path) -> None:
    """Offline self-test using Data_Pack/samples/holdout_injection.csv.

    Supplies baseline metered/inflow columns strictly inside the test fixture
    (since holdout_injection.csv only ships dma_id, ts, night_flow_kl_h, ground_truth_tag)
    and NEVER passes ground_truth_tag into SQLite or production inference.
    """
    import csv
    from backend.app.config import DATA_PACK_DIR
    from backend.app.services.ingest import ingest_dma_metrics

    db_path = tmp_path / "holdout.db"
    reset_to_baseline(db_path=db_path)

    holdout_src = DATA_PACK_DIR / "samples" / "holdout_injection.csv"
    with holdout_src.open("r", encoding="utf-8", newline="") as f:
        holdout_rows = list(csv.DictReader(f))

    # Build schema-compliant test-only injection CSV without ground_truth_tag
    conn = get_connection(db_path)
    try:
        completed_rows = []
        expected_tags: dict[str, str] = {}
        for row in holdout_rows:
            dma_id = row["dma_id"]
            expected_tags[dma_id] = row["ground_truth_tag"]
            latest = conn.execute(
                "SELECT metered_consumption_kl, night_flow_kl_h, inflow_kl "
                "FROM dma_metrics WHERE dma_id = ? ORDER BY ts DESC LIMIT 1",
                (dma_id,),
            ).fetchone()
            base_met = float(latest["metered_consumption_kl"])
            base_nf = float(latest["night_flow_kl_h"])
            base_inf = float(latest["inflow_kl"])
            new_nf = float(row["night_flow_kl_h"])
            # Physical mass balance: sustained night-flow increase adds ~24h excess inflow
            excess_inflow = max(0.0, (new_nf - base_nf) * 24.0)
            completed_rows.append(
                {
                    "dma_id": dma_id,
                    "ts": row["ts"],
                    "metered_consumption_kl": f"{base_met:.1f}",
                    "night_flow_kl_h": f"{new_nf:.2f}",
                    "inflow_kl": f"{base_inf + excess_inflow:.1f}",
                    "data_quality_flags": "ok",
                    "ground_truth_tag": "",  # Strictly withheld from DB & inference
                }
            )

        fixture_csv = tmp_path / "holdout_completed.csv"
        with fixture_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(completed_rows[0].keys()))
            writer.writeheader()
            writer.writerows(completed_rows)

        ingest_res = ingest_dma_metrics(conn, fixture_csv)
        assert ingest_res.accepted == 2
        assert ingest_res.rejected == 0

        res = run_intelligence_pipeline(conn)
    finally:
        conn.close()

    by_id = _by_dma(res)
    # Positive holdout (DMA-BRD-005, night_flow 8.5 -> 14.2) detected as physical_leak
    assert expected_tags["DMA-BRD-005"] == "physical_leak_onset"
    assert by_id["DMA-BRD-005"]["pattern_type"] == "physical_leak"
    assert by_id["DMA-BRD-005"]["fusion_score"] >= 0.58

    # Negative control (DMA-UTT-011, night_flow 11.2 -> 11.1) remains normal
    assert expected_tags["DMA-UTT-011"] == "ok"
    assert by_id["DMA-UTT-011"]["pattern_type"] == "normal"
    assert by_id["DMA-UTT-011"]["fusion_score"] <= 0.15

