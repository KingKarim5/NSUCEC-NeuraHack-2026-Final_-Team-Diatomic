"""Scenario Replay Service (reset, Scenarios A-E, and invalid_ingest trigger)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import DATA_PACK_DIR, DB_PATH
from ..db import get_connection
from .ingest import (
    apply_pressure_feed_status,
    apply_work_order_update,
    ingest_citizen_reports,
    ingest_dma_metrics,
    reset_to_baseline,
)

SCENARIOS_DIR = DATA_PACK_DIR / "scenarios"
SAMPLES_DIR = DATA_PACK_DIR / "samples"

SUPPORTED_ACTIONS = ("reset", "a", "b", "c", "d", "e", "invalid_ingest")


def replay_scenario(
    action: str,
    *,
    db_path: Path | None = None,
    reset_first: bool = False,
) -> dict[str, Any]:
    """Execute a baseline reset, scenario replay (A-E), or invalid_ingest test."""
    key = action.strip().lower()
    if key not in SUPPORTED_ACTIONS:
        raise ValueError(f"Unsupported scenario action '{action}'. Expected one of {SUPPORTED_ACTIONS}.")

    target_db = db_path or DB_PATH

    if key == "reset":
        summary = reset_to_baseline(db_path=target_db)
        return {"action": "reset", "db_path": str(target_db), "baseline": summary}

    baseline_summary = None
    if reset_first or not target_db.exists():
        baseline_summary = reset_to_baseline(db_path=target_db)

    conn = get_connection(target_db)
    try:
        details: dict[str, Any]
        if key == "a":
            folder = SCENARIOS_DIR / "scenario_a_billing_spike"
            res = ingest_dma_metrics(conn, folder / "dma_metrics_overlay.csv")
            details = {
                "scenario": "scenario_a_billing_spike",
                "dma_metrics": {"accepted": res.accepted, "rejected": res.rejected},
            }

        elif key == "b":
            folder = SCENARIOS_DIR / "scenario_b_report_flood"
            r_rep = ingest_citizen_reports(conn, folder / "citizen_reports_burst.csv")
            r_met = ingest_dma_metrics(conn, folder / "dma_metrics_overlay.csv")
            details = {
                "scenario": "scenario_b_report_flood",
                "citizen_reports": {"accepted": r_rep.accepted, "rejected": r_rep.rejected},
                "dma_metrics": {"accepted": r_met.accepted, "rejected": r_met.rejected},
            }

        elif key == "c":
            folder = SCENARIOS_DIR / "scenario_c_stale_pressure"
            out = apply_pressure_feed_status(conn, folder / "pressure_feed_status.json")
            details = {
                "scenario": "scenario_c_stale_pressure",
                **out,
            }

        elif key == "d":
            folder = SCENARIOS_DIR / "scenario_d_combined_stress"
            res = ingest_dma_metrics(conn, folder / "dma_metrics_overlay.csv")
            details = {
                "scenario": "scenario_d_combined_stress",
                "dma_metrics": {"accepted": res.accepted, "rejected": res.rejected},
            }

        elif key == "e":
            folder = SCENARIOS_DIR / "scenario_e_case_closure"
            wo_out = apply_work_order_update(conn, folder / "work_order_update.json")
            r_met = ingest_dma_metrics(conn, folder / "dma_metrics_normalize.csv")
            details = {
                "scenario": "scenario_e_case_closure",
                "case_id": wo_out["case_id"],
                "work_order": wo_out["work_order"],
                "dma_metrics": {"accepted": r_met.accepted, "rejected": r_met.rejected},
            }

        elif key == "invalid_ingest":
            res = ingest_dma_metrics(conn, SAMPLES_DIR / "invalid_ingest.csv")
            details = {
                "scenario": "invalid_ingest",
                "accepted": res.accepted,
                "rejected": res.rejected,
                "errors": res.errors,
            }
        else:
            raise ValueError(f"Unhandled action: {key}")

        result: dict[str, Any] = {
            "action": key,
            "db_path": str(target_db),
            **details,
        }
        if baseline_summary is not None:
            result["baseline_reset"] = baseline_summary
        return result
    finally:
        conn.close()
