"""Explainability builder and grounded Bangla alert generator (zero invented numbers, safe language)."""

from __future__ import annotations

from typing import Any


def build_evidence(
    *,
    dma_meta: dict[str, Any],
    pattern_type: str,
    temporal: dict[str, Any] | None,
    hydraulic: dict[str, Any] | None,
    reports: dict[str, Any] | None,
    impact: dict[str, Any] | None,
    conflicts: list[str],
    missing_roles: list[str],
    recommended_action: str,
    degraded_mode: bool,
    crew_slot_note: str,
) -> dict[str, Any]:
    metrics_vs_baseline = None
    if temporal is not None:
        metrics_vs_baseline = {
            "latest_ts": temporal["latest_ts"],
            "overlay_applied_at": temporal.get("overlay_applied_at"),
            "data_quality_flags": temporal.get("data_quality_flags", []),
            "latest": temporal["latest_metrics"],
            "baseline_28d": temporal["baseline_stats"],
            "z_scores": temporal["z_scores"],
            "deltas": temporal["deltas"],
        }

    reports_summary = None
    if reports is not None:
        reports_summary = {
            "raw_report_count": reports["raw_report_count"],
            "deduped_cluster_count": reports["deduped_cluster_count"],
            "duplicate_ratio": reports["duplicate_ratio"],
            "cluster_classification": reports["cluster_classification"],
            "channels": reports["channels"],
            "intents": reports["intents"],
        }

    caveats = list(conflicts)
    if missing_roles:
        caveats.append(f"Fallback mode active; unavailable roles: {', '.join(missing_roles)}.")
    if degraded_mode and hydraulic is not None:
        caveats.append(
            f"Telemetry degraded ({hydraulic['feed_status']}); last live sensor reading at "
            f"{hydraulic.get('last_live_at') or 'unknown'}; overlay applied at "
            f"{hydraulic.get('overlay_applied_at') or 'N/A'}. Do not treat as high certainty."
        )

    return {
        "dma_id": dma_meta["dma_id"],
        "dma_name": dma_meta["name"],
        "pattern_type": pattern_type,
        "metrics_vs_baseline": metrics_vs_baseline,
        "reports_summary": reports_summary,
        "open_work_orders": hydraulic["open_work_orders"] if hydraulic else [],
        "critical_sites": impact["critical_sites"] if impact else [],
        "nrw_loss_band": impact["nrw_loss_band"] if impact else None,
        "caveats_and_conflicts": caveats,
        "safe_next_step": recommended_action,
        "crew_capacity_note": crew_slot_note,
    }


def build_bangla_alert(
    *,
    dma_meta: dict[str, Any],
    pattern_type: str,
    temporal: dict[str, Any] | None,
    hydraulic: dict[str, Any] | None,
    reports: dict[str, Any] | None,
    impact: dict[str, Any] | None,
    degraded_mode: bool,
    missing_roles: list[str],
) -> str:
    """Generate a concise Bangla alert strictly bound to stored numbers (no theft claims, no auto-shutoff)."""
    dma_id = dma_meta["dma_id"]
    dma_name = dma_meta["name"]
    parts: list[str] = []

    if pattern_type == "billing_batch_artifact":
        parts.append(
            f"[{dma_id} - {dma_name}] বিলিং ব্যাচ সমন্বয়জনিত পার্থক্য চিহ্নিত হয়েছে (ফিজিক্যাল লিক নয়)।"
        )
    elif pattern_type == "report_driven_verification_first":
        parts.append(
            f"[{dma_id} - {dma_name}] নাগরিক অভিযোগ বৃদ্ধি পেয়েছে, তবে ডিএমএ মিটারের প্রবাহ স্বাভাবিক রয়েছে — আগে মাঠপর্যায়ে যাচাই প্রয়োজন।"
        )
    elif pattern_type == "multi_cause_heat_and_leak":
        parts.append(
            f"[{dma_id} - {dma_name}] উচ্চ তাপমাত্রাজনিত চাহিদা বৃদ্ধির পাশাপাশি সম্ভাব্য পাইপ লিকের লক্ষণ দেখা যাচ্ছে।"
        )
    elif pattern_type == "physical_leak":
        if degraded_mode:
            parts.append(
                f"[{dma_id} - {dma_name}] সম্ভাব্য পানি লিকের ইঙ্গিত রয়েছে, তবে সেন্সর ফিড পুরনো হওয়ায় নিশ্চিতভাবে বলা যাচ্ছে না।"
            )
        else:
            parts.append(
                f"[{dma_id} - {dma_name}] সম্ভাব্য ফিজিক্যাল লিকের উচ্চ অগ্রাধিকার সংকেত পাওয়া গেছে।"
            )
    elif pattern_type == "post_repair_monitoring":
        parts.append(
            f"[{dma_id} - {dma_name}] মেরামত-পরবর্তী প্রবাহ স্বাভাবিকের দিকে ফিরে এসেছে; পর্যবেক্ষণ চালু রাখুন।"
        )
    else:
        parts.append(f"[{dma_id} - {dma_name}] বর্তমান পর্যবেক্ষণে বড় কোনো লিক সংকেত নেই।")

    if temporal is not None:
        m = temporal["latest_metrics"]
        b = temporal["baseline_stats"]
        parts.append(
            f"সর্বশেষ ({temporal['latest_ts']}): রাতের প্রবাহ {m['night_flow_kl_h']} kL/h "
            f"(২৮-দিনের গড় {b['night_flow_mean']} kL/h), ইনফ্লো {m['inflow_kl']} kL, "
            f"মিটারড কনজাম্পশন {m['metered_consumption_kl']} kL।"
        )

    if reports is not None and reports["raw_report_count"] > 0:
        parts.append(
            f"নাগরিক অভিযোগ: মোট {reports['raw_report_count']}টি "
            f"(ডিডুপ্লিকেটেড ক্লাস্টার {reports['deduped_cluster_count']}টি)।"
        )

    if impact is not None and impact["critical_site_count"] > 0:
        site_names = ", ".join(s["name"] for s in impact["critical_sites"])
        parts.append(f"গুরুত্বপূর্ণ স্থাপনা: {site_names}।")

    if degraded_mode and hydraulic is not None:
        last_live = hydraulic.get("last_live_at") or "অজানা"
        parts.append(
            f"সতর্কতা: সেন্সর ফিড {hydraulic['feed_status']} (সর্বশেষ লাইভ: {last_live}); "
            "মাঠপর্যায়ে যাচাই ছাড়া চূড়ান্ত সিদ্ধান্ত নেবেন না।"
        )

    if missing_roles:
        parts.append(
            f"নোট: ফলব্যাক মোড সক্রিয় ({', '.join(missing_roles)} অনুপলব্ধ); রিভিউ প্রয়োজন।"
        )

    if pattern_type == "billing_batch_artifact":
        parts.append("পরবর্তী পদক্ষেপ: বিলিং ও মিটারিং টিমের সাথে ব্যাচ ডেটা যাচাই করুন।")
    elif pattern_type == "report_driven_verification_first":
        parts.append("পরবর্তী পদক্ষেপ: খনন দল পাঠানোর আগে দ্রুত ভালভ ও প্রেশার যাচাই টিম পাঠান।")
    elif pattern_type in ("physical_leak", "multi_cause_heat_and_leak"):
        parts.append("পরবর্তী পদক্ষেপ: উপলব্ধ অ্যাকুস্টিক সার্ভে টিম (CREW-N1) পাঠিয়ে লিক শনাক্ত করুন।")
    else:
        parts.append("পরবর্তী পদক্ষেপ: নিয়মিত পর্যবেক্ষণ অব্যাহত রাখুন।")

    return " ".join(parts)
