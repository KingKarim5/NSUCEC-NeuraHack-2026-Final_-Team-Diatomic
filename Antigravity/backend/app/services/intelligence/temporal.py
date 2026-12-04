"""Role 1: Temporal / NRW Anomaly Detection (CPU-only, deterministic, no ground_truth_tag)."""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from typing import Any

from ..ingest import fetch_production_metrics


def _mean_std(values: list[float], min_rel_std: float = 0.025, min_abs_std: float = 0.25) -> tuple[float, float]:
    if not values:
        return 0.0, 1.0
    mean = sum(values) / len(values)
    if len(values) < 2:
        return mean, max(abs(mean) * min_rel_std, min_abs_std)
    var = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    std = math.sqrt(var)
    floor = max(abs(mean) * min_rel_std, min_abs_std)
    return mean, max(std, floor)


def _upper_cusum(z_scores: list[float], slack: float = 0.5) -> float:
    s = 0.0
    for z in z_scores:
        s = max(0.0, s + z - slack)
    return s


def _dedupe_daily(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the latest observation per UTC calendar day for rolling daily CUSUM."""
    by_day: dict[str, dict[str, Any]] = {}
    for row in rows:
        day = row["ts"][:10]
        by_day[day] = row
    return [by_day[d] for d in sorted(by_day.keys())]


def run_temporal_role(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Analyze 28-day baseline, rolling z-scores, CUSUM drift, billing artifacts, and combined stress."""
    all_rows = fetch_production_metrics(conn)
    by_dma: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in all_rows:
        by_dma[row["dma_id"]].append(row)

    results: dict[str, dict[str, Any]] = {}

    for dma_id, rows in sorted(by_dma.items()):
        rows.sort(key=lambda r: r["ts"])
        latest = rows[-1]

        # Build clean 28-day baseline from synthetic extension history (never reading ground_truth_tag)
        baseline_rows = [r for r in rows if r["is_synthetic_extension"]]
        if len(baseline_rows) < 7:
            baseline_rows = rows[:-1] if len(rows) > 1 else rows
        baseline_window = baseline_rows[-28:]

        base_nf_vals = [float(r["night_flow_kl_h"]) for r in baseline_window]
        base_met_vals = [float(r["metered_consumption_kl"]) for r in baseline_window]
        base_loss_vals = [
            float(r["inflow_kl"] - r["metered_consumption_kl"])
            for r in baseline_window
            if r["inflow_kl"] is not None
        ]

        base_nf_mean, base_nf_std = _mean_std(base_nf_vals, min_rel_std=0.025, min_abs_std=0.35)
        base_met_mean, base_met_std = _mean_std(base_met_vals, min_rel_std=0.02, min_abs_std=5.0)
        base_loss_mean, base_loss_std = _mean_std(base_loss_vals, min_rel_std=0.08, min_abs_std=2.0)

        latest_nf = float(latest["night_flow_kl_h"])
        latest_met = float(latest["metered_consumption_kl"])
        latest_inf = float(latest["inflow_kl"]) if latest["inflow_kl"] is not None else latest_met
        latest_loss = latest_inf - latest_met
        latest_flags = list(latest["data_quality_flags"])

        nf_z = (latest_nf - base_nf_mean) / base_nf_std
        met_z = (latest_met - base_met_mean) / base_met_std
        loss_z = (latest_loss - base_loss_mean) / base_loss_std

        # Compute CUSUM over the last 7 daily points
        daily_rows = _dedupe_daily(rows)[-7:]
        daily_nf_z = [(float(r["night_flow_kl_h"]) - base_nf_mean) / base_nf_std for r in daily_rows]
        daily_loss_z = [
            (((float(r["inflow_kl"]) if r["inflow_kl"] is not None else float(r["metered_consumption_kl"]))
              - float(r["metered_consumption_kl"])) - base_loss_mean) / base_loss_std
            for r in daily_rows
        ]
        nf_cusum = _upper_cusum(daily_nf_z, slack=0.75)
        loss_cusum = _upper_cusum(daily_loss_z, slack=0.75)

        nf_pct_change = ((latest_nf - base_nf_mean) / max(base_nf_mean, 0.1)) * 100.0
        met_pct_change = ((latest_met - base_met_mean) / max(base_met_mean, 0.1)) * 100.0
        excess_loss = max(0.0, latest_loss - base_loss_mean)

        # Day-over-day metered jump to distinguish a fresh heat demand surge (Scenario D)
        prev_daily_met = (
            float(daily_rows[-2]["metered_consumption_kl"])
            if len(daily_rows) >= 2
            else base_met_mean
        )
        dod_met_pct = ((latest_met - prev_daily_met) / max(prev_daily_met, 0.1)) * 100.0

        # Classification logic (strictly from production features)
        is_billing_artifact = (
            "billing_batch" in latest_flags
            or (latest_loss < 0.0 and nf_z < 1.5)
        )
        is_metered_surge = (
            (met_z >= 3.0 and met_pct_change >= 12.0)
            or (met_z >= 2.5 and dod_met_pct >= 5.0 and met_pct_change >= 6.0)
        )
        is_leak_signal = (
            nf_z >= 2.5
            or (nf_z >= 1.8 and loss_z >= 2.5)
            or (loss_z >= 4.0 and nf_z >= 1.2)
        )

        if is_billing_artifact:
            pattern = "billing_artifact"
            leak_score = 0.0
            excess_loss = 0.0
        elif is_metered_surge and is_leak_signal:
            pattern = "multi_cause_heat_and_leak"
            leak_score = min(
                1.0,
                0.50
                + 0.22 * min(nf_z / 12.0, 1.0)
                + 0.20 * min(max(loss_z, 0.0) / 25.0, 1.0)
                + 0.08 * min(nf_cusum / 12.0, 1.0),
            )
        elif is_leak_signal:
            pattern = "physical_leak"
            leak_score = min(
                1.0,
                0.38
                + 0.26 * min(nf_z / 12.0, 1.0)
                + 0.26 * min(max(loss_z, 0.0) / 25.0, 1.0)
                + 0.10 * min(nf_cusum / 12.0, 1.0),
            )
        elif is_metered_surge:
            pattern = "demand_surge"
            leak_score = 0.08
            excess_loss = 0.0
        else:
            pattern = "normal"
            # Mild residual score for slight drift (e.g. post-repair normalization)
            mild = max(0.0, (nf_z * 0.04) + (max(0.0, loss_z) * 0.03))
            leak_score = round(min(0.18, mild), 4)

        results[dma_id] = {
            "dma_id": dma_id,
            "role": "temporal",
            "pattern": pattern,
            "temporal_score": round(leak_score, 4),
            "latest_ts": latest["ts"],
            "overlay_applied_at": latest["overlay_applied_at"],
            "data_quality_flags": latest_flags,
            "baseline_days": len(baseline_window),
            "latest_metrics": {
                "metered_consumption_kl": round(latest_met, 2),
                "night_flow_kl_h": round(latest_nf, 2),
                "inflow_kl": round(latest_inf, 2),
                "apparent_loss_kl": round(latest_loss, 2),
            },
            "baseline_stats": {
                "night_flow_mean": round(base_nf_mean, 2),
                "night_flow_std": round(base_nf_std, 2),
                "apparent_loss_mean": round(base_loss_mean, 2),
                "apparent_loss_std": round(base_loss_std, 2),
                "metered_mean": round(base_met_mean, 2),
                "metered_std": round(base_met_std, 2),
            },
            "z_scores": {
                "night_flow_z": round(nf_z, 2),
                "apparent_loss_z": round(loss_z, 2),
                "metered_z": round(met_z, 2),
            },
            "cusum": {
                "night_flow_cusum": round(nf_cusum, 2),
                "apparent_loss_cusum": round(loss_cusum, 2),
            },
            "deltas": {
                "night_flow_pct": round(nf_pct_change, 1),
                "metered_pct": round(met_pct_change, 1),
                "excess_loss_kl_day": round(excess_loss, 1),
            },
        }

    return results
