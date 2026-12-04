"""Fusion policy layer (fusion-policy-1.5.0).

Combines the four role outputs into ONE ranked queue with confidence and review_required.

  evidence   = sum(w_i * c_i * s_i) / sum(w_i * c_i)   over available evidence roles
               (temporal 0.40, hydraulic 0.25, reports 0.35) + corroboration bonus
  priority   = 100 * (0.72 * evidence + 0.28 * impact) * mode multiplier
  confidence = coverage (sum w_i c_i / sum w_i over ALL evidence roles) * agreement, then capped
               by policy rules below.

Conflict / safety rules (each one is visible in the item's `policy_trace`):
  P1 reports_vs_scada   reports high (score >= 0.35, or >= 5 raw reports in 6 h even if they dedup to
                        one viral cluster), metrics + pressure flat -> verification_first, hydraulic
                        confidence x0.5, confidence cap 0.55
  P2 billing_artifact   consumption up, inflow flat (negative apparent loss) -> artifact_review,
                        loss evidence discounted, cap 0.60, next step = meter audit / DMA review
  P3 degraded_feed      pressure feed stale/offline or metrics flagged stale -> degraded mode, cap 0.50
                        (offline 0.40), inputs frozen at last live time, timestamps shown
  P4 multi_cause        demand surge + leak signature -> both causes in narrative, confidence x0.9
  P5 corroboration      temporal + (reports or pressure) agree -> bonus to evidence and confidence
  P6 role_missing       a role failed -> fuse the rest, cap 0.65, gap surfaced
  P7 review gate        confidence < 0.60 or any non-normal mode -> review_required; the platform
                        NEVER auto-dispatches - a human must assign every crew.
  P8 late_data          latest daily metrics > 36 h older than the platform clock -> cap 0.60,
                        review_required, original observation time shown
  P9 cause_ambiguous    the differential diagnosis (diagnosis.py) cannot separate two non-normal
                        causes (both >= 0.25, gap < 0.15) -> review_required
  D  decision check     the decision model's expected-utility step is compared with the policy step;
                        the policy keeps the last word (it carries the safety rules), a disagreement
                        is shown to the coordinator as an explicit choice.

The differential diagnosis also replaces hand-set "alternative" supports with posterior
probabilities and an evidence ledger, so "alternatives considered" sum to 1 and each one cites
the facts for and against it.
"""
from . import config, diagnosis
from .util import clip

W_EV = {"temporal": 0.40, "hydraulic": 0.25, "reports": 0.35}
W_PRIORITY_EVIDENCE, W_PRIORITY_IMPACT = 0.72, 0.28
FLOOD_RAW_6H = 5          # raw reports in 6 h that count as a report flood (before dedup)

NEXT_STEPS = {
    "artifact_review": ("DMA review: audit the billing batch / meter reads before any field dispatch",
                        "meter_audit"),
    "verify_reports": ("Verify first: call back independent reporters and take a spot pressure reading "
                       "before dispatching a leak crew", "pressure_survey"),
    "acoustic": ("Acoustic crew - verify the leak location before any excavation", "acoustic_survey"),
    "degraded_leak": ("Verify on site (field pressure + acoustic check): sensor feed is not current, do not "
                      "rely on the rank alone", "acoustic_survey"),
    "degraded_hold": ("Restore / verify the pressure sensor feed; hold rank decisions until data is fresh", None),
    "monitor_demand": ("Monitor - demand-surge pattern; no field action recommended", None),
    "monitor": ("No action - keep monitoring", None),
}


def _role(roles, name, dma):
    r = roles.get(name)
    return None if r is None else r.get(dma)


def conf_label(c):
    return "high" if c >= config.HIGH_CONF else "medium" if c >= 0.5 else "low"


def fuse(ctx, roles, failed):
    items = [_fuse_one(ctx, roles, failed, dma) for dma in ctx.dmas]
    items.sort(key=lambda x: (-x["priority"], -x["confidence"]))
    for i, it in enumerate(items, 1):
        it["rank"] = i
    return items


def _fuse_one(ctx, roles, failed, dma):
    info = ctx.dma_info[dma]
    T, H, R, I = (_role(roles, n, dma) for n in ("temporal", "hydraulic", "reports", "impact"))
    tf = (T or {}).get("features", {})
    hf = (H or {}).get("features", {})
    rf = (R or {}).get("features", {})
    trace, caveats, conflicts, review_reasons = [], [], [], []
    mode = "normal"
    cap = 1.0

    conf = {n: (o["confidence"] if o else 0.0) for n, o in (("temporal", T), ("hydraulic", H), ("reports", R))}
    score = {n: (o["score"] if o else 0.0) for n, o in (("temporal", T), ("hydraulic", H), ("reports", R))}
    missing = [n for n in ("temporal", "hydraulic", "reports", "impact") if n in failed]

    # P3 degraded feed / stale metrics
    feed = hf.get("feed_status")
    stale_metrics = tf.get("stale")
    if feed in ("stale", "offline") or stale_metrics:
        mode = "degraded"
        cap = min(cap, 0.40 if feed == "offline" else 0.50)
        trace.append(f"P3 degraded_feed: pressure feed={feed}, metrics stale={bool(stale_metrics)} -> cap {cap:.2f}")
        review_reasons.append("Data stale/offline - confidence capped")

    # P8 late data: no daily reading for > LATE_HOURS relative to the platform clock
    late = tf.get("late_hours")
    if late:
        cap = min(cap, 0.60)
        trace.append(f"P8 late_data: latest metrics {late:.0f}h old (no newer reading) -> cap 0.60, human review")
        review_reasons.append(f"Metrics late ({late:.0f}h since last reading)")

    # P2 billing artifact
    if tf.get("billing_artifact"):
        mode = "artifact_review" if mode == "normal" else mode
        cap = min(cap, 0.60)
        score["temporal"] *= 0.3
        trace.append("P2 billing_artifact: consumption rose without inflow (negative apparent loss) -> loss "
                     "evidence discounted, artifact review")
        conflicts.append({"type": "artifact_vs_loss",
                          "detail": "Metered consumption jumped but inflow did not: data artifact signature, "
                                    "not physical loss"})
        review_reasons.append("Suspected data artifact - analyst must confirm")

    # P1 reports vs SCADA. Triggered by corroborated report evidence OR by raw flood volume: a viral
    # burst that dedups to one cluster must not raise the rank, but it must still be verified.
    flood = rf.get("raw_6h", 0) >= FLOOD_RAW_6H
    if R and (score["reports"] >= 0.35 or flood) and score["temporal"] < 0.3 and hf.get("pressure_score", 0) < 0.35:
        if mode == "normal":
            mode = "verification_first"
        conf["hydraulic"] *= 0.5
        cap = min(cap, 0.55)
        trace.append(f"P1 reports_vs_scada: reports score {score['reports']:.2f} but temporal "
                     f"{score['temporal']:.2f} and pressure {hf.get('pressure_score', 0):.2f} flat -> "
                     "verification-first, hydraulic confidence x0.5, cap 0.55")
        conflicts.append({"type": "reports_vs_scada",
                          "detail": f"{rf.get('raw_count', 0)} citizen reports ({rf.get('unique_clusters', 0)} "
                                    "independent) but night flow, apparent loss and pressure are flat"})
        review_reasons.append("Signals conflict (reports vs meters)")

    # evidence fusion
    avail = [n for n in W_EV if n not in failed and _role(roles, n, dma) is not None]
    num = sum(W_EV[n] * conf[n] * score[n] for n in avail)
    den = sum(W_EV[n] * conf[n] for n in avail) or 1e-9
    evidence = num / den
    # P5 corroboration
    corroborated = score["temporal"] >= 0.45 and (score["reports"] >= 0.3 or hf.get("pressure_score", 0) >= 0.35)
    if corroborated and mode in ("normal", "degraded"):
        evidence = clip(evidence + 0.12)
        trace.append("P5 corroboration: temporal anomaly confirmed by reports and/or pressure -> +0.12 evidence")
    # verification items keep a floor so they surface for a human check (but with low confidence)
    if mode == "verification_first":
        evidence = max(evidence, 0.55 * score["reports"])
    impact = I["score"] if I else 0.3
    priority = 100 * (W_PRIORITY_EVIDENCE * evidence + W_PRIORITY_IMPACT * impact)
    if mode == "artifact_review":
        priority *= 0.6

    coverage = sum(W_EV[n] * conf[n] for n in avail) / sum(W_EV.values())
    strong = [score[n] for n in avail if conf[n] >= 0.4]
    agreement = 0.8 if strong and (max(strong) - min(strong)) > 0.45 and not corroborated else 1.0
    confidence = coverage * agreement
    if corroborated:
        confidence += 0.08
    # P4 multi-cause
    multi = tf.get("demand_surge") and (tf.get("nf_uplift") or tf.get("al_widening"))
    if multi:
        confidence *= 0.9
        trace.append("P4 multi_cause: demand surge and leak signature in the same DMA -> both reported, conf x0.9")
        conflicts.append({"type": "multi_cause", "detail": "Consumption rise (demand) overlaps with night-flow / "
                                                           "apparent-loss rise (loss)"})
    # P6 missing roles
    if missing:
        cap = min(cap, 0.65)
        trace.append(f"P6 role_missing: {', '.join(missing)} unavailable -> fused remaining roles, cap 0.65")
        review_reasons.append(f"Role(s) down: {', '.join(missing)}")
    if agreement < 1:
        trace.append("Agreement penalty x0.8: confident roles disagree")
    confidence = round(clip(min(confidence, cap)), 3)
    if confidence < config.REVIEW_THRESHOLD and not review_reasons:
        review_reasons.append(f"Confidence {confidence:.2f} below {config.REVIEW_THRESHOLD}")
    review_required = bool(review_reasons)
    trace.append(f"P7 review gate: review_required={review_required}; dispatch always needs a human")

    # patterns (from all roles)
    patterns = []
    for o in (T, H, R):
        for p in (o or {}).get("patterns", []):
            patterns.append(dict(p, role=o["role"]))

    # next step
    leaky = score["temporal"] >= 0.45 or tf.get("nf_uplift") or tf.get("al_widening")
    if mode == "artifact_review":
        key = "artifact_review"
    elif mode == "degraded":
        key = "degraded_leak" if leaky or score["reports"] >= 0.35 else "degraded_hold"
    elif mode == "verification_first":
        key = "verify_reports"
    elif leaky:
        key = "acoustic"
    elif tf.get("demand_surge"):
        key = "monitor_demand"
    elif score["reports"] >= 0.25:
        key = "verify_reports"
    else:
        key = "monitor"
    action, crew_type = NEXT_STEPS[key]

    # differential diagnosis + decision check (explains WHY; the policy above keeps the safety caps)
    diag = diagnosis.diagnose(T, H, R, key)
    trace.append(f"Differential: {diag['top_label']} p={diag['top_p']:.2f} (certainty {diag['certainty']:.2f}); "
                 f"decision model best step = {diag['decision_best']}"
                 + (" - agrees with policy" if diag["agrees_with_policy"] else
                    f" - policy chose {key}; coordinator decides"))
    if diag["ambiguous"]:
        a, b = diag["ambiguous_between"]
        trace.append(f"P9 cause_ambiguous: {diagnosis.LABEL[a]} ({diag['posterior'][a]:.2f}) vs "
                     f"{diagnosis.LABEL[b]} ({diag['posterior'][b]:.2f}) -> human review")
        review_reasons.append(f"Cause ambiguous: {diagnosis.LABEL[a]} vs {diagnosis.LABEL[b]}")

    # caveats from roles + data freshness
    for o in (T, H, R):
        caveats += (o or {}).get("caveats", [])
    for m in missing:
        caveats.append(f"{m} role unavailable - ranked on remaining roles")

    alternatives = _alternatives(diag)
    humans = ["Approve or change the crew assignment (no auto-dispatch)"]
    if not diag["agrees_with_policy"]:
        best = next(p for p in diag["verification_plan"] if p["action"] == diag["decision_best"])
        humans.append(f"Decision model suggests '{best['label']}' (expected utility {best['expected_utility']:+.1f}) "
                      f"rather than the policy step - choose one")
    if mode == "verification_first":
        humans.append("Decide whether the report cluster is a real outage or repeated social posts")
    if mode == "artifact_review":
        humans.append("Confirm billing-batch artifact with the billing team; do not change any bill automatically")
    if mode == "degraded" or late:
        humans.append("Decide whether to act on last-known data or wait for the feed to recover")
    if multi:
        humans.append("Separate demand effect from loss before sizing the repair")
    if leaky and mode == "normal":
        humans.append("Approve excavation only after acoustic confirmation")

    band = tf.get("nrw_band_kl_day")
    headline = " + ".join(dict.fromkeys(p["label"] for p in patterns if p["type"] != "feed_degraded")) or "No unusual pattern"
    narrative = _narrative(mode, multi, tf, rf, hf, score)

    factors = {}
    for n in ("temporal", "hydraulic", "reports"):
        factors[n] = {"score": round(score[n], 3), "confidence": round(conf[n], 3), "weight": W_EV[n],
                      "contribution": round(100 * W_PRIORITY_EVIDENCE * W_EV[n] * conf[n] * score[n] / den, 1)
                      if n in avail else 0.0, "available": n in avail}
    factors["impact"] = {"score": round(impact, 3), "confidence": I["confidence"] if I else 0.0,
                         "weight": W_PRIORITY_IMPACT, "contribution": round(100 * W_PRIORITY_IMPACT * impact, 1),
                         "available": I is not None}

    return {
        "dma_id": dma, "name": info["name"], "zone_code": info["zone_code"],
        "priority": round(priority, 1), "confidence": confidence, "confidence_label": conf_label(confidence),
        "review_required": review_required, "review_reasons": review_reasons, "mode": mode,
        "headline": headline, "narrative": narrative, "patterns": patterns, "factors": factors,
        "conflicts": conflicts, "alternatives": alternatives, "next_step": {"action": action, "crew_type": crew_type,
                                                                            "key": key},
        "humans_decide": humans, "caveats": caveats, "nrw_band_kl_day": band,
        "frozen_at": hf.get("frozen_at"), "feed_status": feed, "last_live_at": hf.get("last_live_at"),
        "metrics_observed_at": tf.get("latest_ts"), "late_hours": late, "missing_roles": missing,
        "policy_trace": trace, "policy_version": config.POLICY_VERSION, "fallback": False, "diagnosis": diag,
        "role_outputs": {k: v for k, v in (("temporal", T), ("hydraulic", H), ("reports", R), ("impact", I)) if v},
    }


def _alternatives(diag):
    """Hypotheses considered, as posterior probabilities with the evidence for and against each."""
    alts = [{"hypothesis": h["label"], "key": h["hypothesis"], "support": h["p"],
             "for": "; ".join(h["for"]) or "-", "against": "; ".join(h["against"]) or "-"}
            for h in diag["hypotheses"]]
    return [a for a in alts if a["support"] >= 0.03][:4] or alts[:1]


def _narrative(mode, multi, tf, rf, hf, score):
    parts = []
    if multi:
        parts.append(f"Two causes likely overlap: consumption {tf['consumption_pct']:+.0%} (demand, e.g. heat) AND "
                     f"night flow {tf['night_flow_pct']:+.0%} / apparent loss {tf['apparent_loss_excess']:+.0f} kL/day "
                     "above baseline, which demand alone does not explain. Suspected loss on top of a demand surge.")
        if tf.get("nf_unexplained_pct") is not None:
            parts.append(f"Night-flow regression: demand accounts for about {tf['nf_demand_explained_pct']:+.0%} of night "
                         f"flow; {tf['nf_unexplained_pct']:+.0%} remains unexplained (the suspected loss share).")
    elif tf.get("billing_artifact"):
        parts.append("Unusual pattern is most likely a billing/metering artifact, not physical loss.")
    elif tf.get("nf_uplift") or tf.get("al_widening"):
        parts.append(f"Suspected physical loss: night flow {tf['night_flow_pct']:+.0%} vs 28-day baseline.")
    if mode == "verification_first":
        parts.append(f"Report-driven suspicion: {rf.get('raw_count')} reports ({rf.get('unique_clusters')} independent) "
                     "while meters and pressure stay flat - needs verification before any dispatch.")
    elif score["reports"] >= 0.3:
        parts.append(f"{rf.get('raw_count')} citizen reports ({rf.get('unique_clusters')} independent) support it.")
    if mode == "degraded":
        parts.append("Data is not current: ranking uses last known values and confidence is capped.")
    return " ".join(parts) or "No unusual pattern - monitoring."


def fallback_rank(ctx, reason):
    """Transparent rule ranker used when fusion (the model service) is unavailable."""
    items = []
    for dma in ctx.dmas:
        info = ctx.dma_info[dma]
        rows = sorted([r for r in ctx.metrics.get(dma, []) if r["night_flow_kl_h"] is not None], key=lambda r: r["ts"])
        nf_pct = 0.0
        if len(rows) >= 8:
            base = sorted(r["night_flow_kl_h"] for r in rows[-31:-3])
            med = base[len(base) // 2]
            nf_pct = (rows[-1]["night_flow_kl_h"] - med) / med
        open_leak = any(w["dma_id"] == dma and w["type"] == "suspected_leak" and w["status"] != "closed"
                        for w in ctx.work_orders)
        n_rep = sum(1 for r in ctx.reports if r.get("dma_id_hint") == dma)
        pr = 50 * clip(nf_pct / 0.3) + 25 * open_leak + 25 * clip(n_rep / 5)
        items.append({
            "dma_id": dma, "name": info["name"], "zone_code": info["zone_code"], "priority": round(pr, 1),
            "confidence": 0.3, "confidence_label": "low", "review_required": True,
            "review_reasons": [f"Fallback ranker in use ({reason}) - manual review required"], "mode": "fallback",
            "headline": "Fallback rule rank", "narrative": f"Fallback: night flow {nf_pct:+.0%}, open leak WO="
                                                           f"{open_leak}, reports={n_rep}.",
            "patterns": [], "factors": {"fallback": {"night_flow_pct": round(nf_pct, 3), "open_leak_wo": open_leak,
                                                     "reports": n_rep}},
            "conflicts": [], "alternatives": [], "next_step": {"action": "Manual review by coordinator before any action",
                                                               "crew_type": None, "key": "manual"},
            "humans_decide": ["Everything - model fusion is offline"], "caveats": [f"Fallback ranker: {reason}"],
            "nrw_band_kl_day": None, "frozen_at": None, "feed_status": None, "missing_roles": [],
            "policy_trace": [f"FALLBACK: {reason} -> rule ranker 50*nf_pct + 25*open_leak_wo + 25*reports"],
            "policy_version": "fallback-rules-1.0", "fallback": True, "role_outputs": {}})
    items.sort(key=lambda x: -x["priority"])
    for i, it in enumerate(items, 1):
        it["rank"] = i
    return items
