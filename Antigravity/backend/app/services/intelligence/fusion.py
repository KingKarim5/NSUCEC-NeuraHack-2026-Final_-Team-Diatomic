"""Mandatory Fusion Policy: combines Roles 1-4, resolves conflicts, and ranks DMAs."""

from __future__ import annotations

import sqlite3
from typing import Any

from .explainer import build_bangla_alert, build_evidence
from .ranker import get_crew_capacity

ROLE_WEIGHTS = {
    "temporal": 0.48,
    "hydraulic": 0.24,
    "impact": 0.18,
    "reports_nlp": 0.10,
}


def _confidence_label(score: float) -> str:
    if score >= 0.72:
        return "high"
    if score >= 0.45:
        return "medium"
    return "low"


def fuse_dma_signals(
    conn: sqlite3.Connection,
    *,
    temporal_by_dma: dict[str, dict[str, Any]] | None,
    hydraulic_by_dma: dict[str, dict[str, Any]] | None,
    reports_by_dma: dict[str, dict[str, Any]] | None,
    impact_by_dma: dict[str, dict[str, Any]] | None,
    missing_roles: list[str],
    role_errors: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Fuse surviving role outputs into a single ranked DMA command queue."""
    dma_rows = [dict(r) for r in conn.execute("SELECT * FROM dma_master ORDER BY dma_id").fetchall()]
    crew_cap = get_crew_capacity(conn)
    available_slots = int(crew_cap["total_available_slots"])

    # Determine global ingest status from pressure_feed_status table
    g_row = conn.execute(
        "SELECT global_ingest_status FROM pressure_feed_status LIMIT 1"
    ).fetchone()
    global_ingest_status = g_row["global_ingest_status"] if g_row else "ok"

    present_roles = [r for r in ROLE_WEIGHTS if r not in set(missing_roles)]
    weight_sum = sum(ROLE_WEIGHTS[r] for r in present_roles) or 1.0

    items: list[dict[str, Any]] = []

    for dma in dma_rows:
        dma_id = dma["dma_id"]
        t = temporal_by_dma.get(dma_id) if temporal_by_dma else None
        h = hydraulic_by_dma.get(dma_id) if hydraulic_by_dma else None
        r = reports_by_dma.get(dma_id) if reports_by_dma else None
        im = impact_by_dma.get(dma_id) if impact_by_dma else None

        scores: dict[str, float] = {}
        if t is not None:
            scores["temporal"] = float(t["temporal_score"])
        if h is not None:
            scores["hydraulic"] = float(h["hydraulic_score"])
        if im is not None:
            scores["impact"] = float(im["impact_score"])
        if r is not None:
            scores["reports_nlp"] = float(r["report_score"])

        raw_fusion = sum(
            scores[role] * (ROLE_WEIGHTS[role] / weight_sum)
            for role in present_roles
            if role in scores
        )

        conflicts: list[str] = []
        review_required = False
        degraded_mode = False
        pattern_type = "normal"
        recommended_action = "Continue routine monitoring."

        # Check telemetry degradation (Scenario C)
        t_flags = t["data_quality_flags"] if t else []
        h_degraded = bool(h["is_degraded"]) if h else ("stale" in t_flags)
        feed_status = h["feed_status"] if h else ("stale" if "stale" in t_flags else "unknown")
        last_live_at = h.get("last_live_at") if h else None
        overlay_applied_at = (
            (h.get("overlay_applied_at") if h else None)
            or (t.get("overlay_applied_at") if t else None)
        )
        if h_degraded or "stale" in t_flags:
            degraded_mode = True
            review_required = True
            conflicts.append(
                f"Pressure/telemetry feed is {feed_status} (last_live_at={last_live_at}, "
                f"overlay_applied_at={overlay_applied_at}); confidence capped."
            )

        t_pattern = t["pattern"] if t else "unknown"
        is_report_flood = bool(r["is_report_flood"]) if r else False
        raw_reports = int(r["raw_report_count"]) if r else 0
        deduped_reports = int(r["deduped_cluster_count"]) if r else 0

        # Base confidence from multi-role agreement
        confidence = 0.80 if len(present_roles) == 4 else 0.55

        # Explicit conflict resolution policies
        if t_pattern == "billing_artifact":
            pattern_type = "billing_batch_artifact"
            fusion_score = min(0.12, raw_fusion * 0.25)
            review_required = False if not missing_roles else True
            confidence = 0.82
            conflicts.append(
                "Metered consumption spike with negative apparent loss and flat night flow matches a billing batch artifact, not a physical leak."
            )
            recommended_action = (
                "Suppress leak crew dispatch; reconcile billing_batch entries with metering team."
            )

        elif (is_report_flood or raw_reports >= 5) and t_pattern in ("normal", "unknown"):
            pattern_type = "report_driven_verification_first"
            fusion_score = round(min(0.52, max(0.38, raw_fusion + 0.28)), 4)
            review_required = True
            confidence = min(confidence, 0.48)
            conflicts.append(
                f"Citizen report burst ({raw_reports} raw / {deduped_reports} deduped clusters) conflicts with flat DMA night flow and normal inflow."
            )
            recommended_action = (
                "Verification first: run rapid pressure/valve check before committing excavation crew; "
                "do not treat burst social reports as confirmed hydraulic leak."
            )

        elif t_pattern == "multi_cause_heat_and_leak":
            pattern_type = "multi_cause_heat_and_leak"
            fusion_score = round(min(1.0, max(raw_fusion, 0.72)), 4)
            confidence = 0.84
            conflicts.append(
                "Concurrent heat demand surge (+metered consumption) layered on top of an active physical leak (elevated night flow and apparent loss); leak priority preserved."
            )
            recommended_action = (
                "Maintain high-priority leak dispatch (acoustic survey & isolation) while accounting for concurrent heat demand surge."
            )

        elif t_pattern == "physical_leak":
            pattern_type = "physical_leak"
            fusion_score = round(min(1.0, max(raw_fusion, 0.58)), 4)
            confidence = 0.86 if (h and h["hydraulic_score"] >= 0.30) else 0.76
            recommended_action = (
                "Dispatch available night acoustic survey crew (CREW-N1) for leak pinpointing and repair staging."
            )

        elif t_pattern == "demand_surge":
            pattern_type = "demand_surge"
            fusion_score = round(min(0.28, raw_fusion), 4)
            confidence = 0.74
            recommended_action = (
                "Monitor peak demand; inflow and metered consumption rose together with flat night flow."
            )

        else:
            # Normal or post-repair normalization (Scenario E)
            closed_wos = h["closed_work_orders"] if h else []
            open_wos = h["open_work_orders"] if h else []
            if closed_wos and not open_wos:
                pattern_type = "post_repair_monitoring"
                fusion_score = round(min(0.12, raw_fusion * 0.45), 4)
                confidence = 0.78
                recommended_action = (
                    "Repair closed and metrics normalizing; keep under 48-hour post-repair monitoring."
                )
            else:
                pattern_type = "normal"
                fusion_score = round(min(0.35, raw_fusion), 4)
                confidence = 0.75

        # Apply degraded-mode confidence cap (Scenario C: forbid high certainty)
        if degraded_mode:
            confidence = min(confidence, 0.44)
            if pattern_type in ("physical_leak", "multi_cause_heat_and_leak"):
                recommended_action = (
                    f"Telemetry degraded ({feed_status}, last live {last_live_at}); "
                    "verify sensor feed and perform cautious field confirmation before major excavation."
                )

        # Apply fallback-mode penalty & review requirement
        if missing_roles:
            review_required = True
            confidence = min(confidence, max(0.30, 0.58 - 0.08 * len(missing_roles)))
            conflicts.append(
                f"Fallback fusion active with missing role(s): {', '.join(missing_roles)}."
            )

        confidence = round(max(0.05, min(0.99, confidence)), 2)
        confidence_label = _confidence_label(confidence)

        items.append(
            {
                "dma_id": dma_id,
                "dma_name": dma["name"],
                "zone_code": dma["zone_code"],
                "pattern_type": pattern_type,
                "fusion_score": round(fusion_score, 4),
                "confidence": confidence,
                "confidence_label": confidence_label,
                "review_required": review_required,
                "degraded_mode": degraded_mode,
                "feed_status": feed_status,
                "last_live_at": last_live_at,
                "overlay_applied_at": overlay_applied_at,
                "conflicts": conflicts,
                "missing_roles": list(missing_roles),
                "recommended_action": recommended_action,
                "role_scores": scores,
                "_meta": dma,
                "_t": t,
                "_h": h,
                "_r": r,
                "_im": im,
            }
        )

    # Sort deterministically: highest fusion_score first, then dma_id
    items.sort(key=lambda x: (-x["fusion_score"], x["dma_id"]))

    ranked_queue: list[dict[str, Any]] = []
    actionable_slots_used = 0

    for rank_idx, item in enumerate(items, start=1):
        is_actionable = item["pattern_type"] in (
            "physical_leak",
            "multi_cause_heat_and_leak",
            "report_driven_verification_first",
        )
        if is_actionable and actionable_slots_used < available_slots:
            actionable_slots_used += 1
            slot_note = (
                f"Assigned to available shift slot {actionable_slots_used}/{available_slots} "
                f"(CREW-N1, max_jobs_per_shift={available_slots})."
            )
            within_crew_cap = True
        elif is_actionable:
            slot_note = (
                f"Queued beyond current night-shift crew capacity ({available_slots} slot(s) on CREW-N1); "
                "stage for next shift or supervisor reallocation."
            )
            within_crew_cap = False
        else:
            slot_note = f"No field dispatch needed ({available_slots} crew slot(s) available on CREW-N1)."
            within_crew_cap = False

        evidence = build_evidence(
            dma_meta=item["_meta"],
            pattern_type=item["pattern_type"],
            temporal=item["_t"],
            hydraulic=item["_h"],
            reports=item["_r"],
            impact=item["_im"],
            conflicts=item["conflicts"],
            missing_roles=item["missing_roles"],
            recommended_action=item["recommended_action"],
            degraded_mode=item["degraded_mode"],
            crew_slot_note=slot_note,
        )

        bangla_alert = build_bangla_alert(
            dma_meta=item["_meta"],
            pattern_type=item["pattern_type"],
            temporal=item["_t"],
            hydraulic=item["_h"],
            reports=item["_r"],
            impact=item["_im"],
            degraded_mode=item["degraded_mode"],
            missing_roles=item["missing_roles"],
        )

        ranked_queue.append(
            {
                "rank": rank_idx,
                "dma_id": item["dma_id"],
                "dma_name": item["dma_name"],
                "zone_code": item["zone_code"],
                "pattern_type": item["pattern_type"],
                "fusion_score": item["fusion_score"],
                "confidence": item["confidence"],
                "confidence_label": item["confidence_label"],
                "review_required": item["review_required"],
                "degraded_mode": item["degraded_mode"],
                "feed_status": item["feed_status"],
                "last_live_at": item["last_live_at"],
                "overlay_applied_at": item["overlay_applied_at"],
                "within_crew_capacity": within_crew_cap,
                "conflicts": item["conflicts"],
                "missing_roles": item["missing_roles"],
                "recommended_action": item["recommended_action"],
                "role_scores": item["role_scores"],
                "evidence": evidence,
                "bangla_alert": bangla_alert,
            }
        )

    return {
        "global_ingest_status": global_ingest_status,
        "fallback_active": len(missing_roles) > 0,
        "missing_roles": list(missing_roles),
        "role_errors": role_errors or {},
        "crew_capacity": crew_cap,
        "ranked_dmas": ranked_queue,
    }
