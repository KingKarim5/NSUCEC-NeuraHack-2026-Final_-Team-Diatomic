"""Differential diagnosis: what is most likely going on in this DMA, and what should we check next?

A control-room coordinator does not need "an anomaly score"; they need the answer to "is this a
leak, a billing artifact, a heat wave, a broken sensor, a valve problem or a viral post - and how
sure are we?". This module answers it like a clinician reading test results:

  hypotheses  leak | billing_artifact | demand_surge | sensor_fault | supply_interruption | rumor | normal
  evidence    every role output becomes a piece of evidence e with a strength s_e in [0, 1] and a
              log-likelihood ratio vector L_e[h] (nats, relative to 'normal'; table EVIDENCE below)
  tempering   each piece is multiplied by the RELIABILITY f_e of the role that produced it (its own
              confidence: stale, late, estimated or offline data have f_e << 1), so stale evidence
              moves the posterior less - the same mechanism handles stale, late and offline feeds
  posterior   log P(h | E) = log prior(h) + sum_e  w_e * f_e * s_e * L_e[h]   (naive-Bayes / weight of
              evidence). Naive Bayes is overconfident when evidence is correlated, so:
                - reposts were already collapsed by the reports role (evidence per independent witness);
                - facts from the SAME source (e.g. night flow, apparent loss, CUSUM and IsolationForest
                  all come from one flow meter) are discounted: inside a source group the k-th
                  strongest push towards a hypothesis counts w_e = 1/k;
                - the result is mixed with the prior (5 %), a floor for model misspecification, so
                  no hypothesis is ever shown above ~95 %.
  decision    the next step maximises EXPECTED UTILITY under the posterior (UTILITY table: e.g. an
              acoustic survey is worth a lot if there is a leak and wastes a night crew otherwise);
              the expected information gain of each check is shown next to it.

The output is an evidence LEDGER (which fact pushed which hypothesis by how much), the posterior,
the diagnostic certainty (1 - normalised entropy) and a ranked verification plan. The fusion
policy keeps the last word on safety (caps, degraded mode, review gate); this layer explains WHY
and flags when the decision model and the policy disagree. Weights are documented engineering
judgement (docs/ARCHITECTURE.md), not fitted - there are no labelled cases to fit them on yet.
"""
import math

from .util import clip

HYPOTHESES = ["leak", "billing_artifact", "demand_surge", "sensor_fault", "supply_interruption", "rumor", "normal"]
LABEL = {
    "leak": "Physical leak / burst",
    "billing_artifact": "Billing / metering artifact",
    "demand_surge": "Demand surge (heat / usage)",
    "sensor_fault": "Telemetry / sensor problem",
    "supply_interruption": "Local supply interruption (valve / pump)",
    "rumor": "Viral or repeated posts (no physical event)",
    "normal": "No physical problem (normal variation)",
}
# base rates per DMA-day (assumption, documented): most DMA-days are normal
PRIOR = {"normal": 0.80, "leak": 0.06, "demand_surge": 0.04, "billing_artifact": 0.03, "sensor_fault": 0.03,
         "supply_interruption": 0.02, "rumor": 0.02}

# log-likelihood ratios vs 'normal' at full strength (nats). Positive = this fact is more likely if h.
EVIDENCE = {
    "nf_unexplained": {"leak": 3.0, "sensor_fault": 0.6, "demand_surge": 0.3, "billing_artifact": -0.5,
                       "supply_interruption": -0.5, "rumor": -1.0},
    "nf_flat": {"leak": -1.5, "demand_surge": -0.3},
    "al_widening": {"leak": 2.0, "sensor_fault": 0.4, "demand_surge": 0.2, "billing_artifact": -1.0, "rumor": -0.8},
    "al_flat": {"leak": -0.7},
    "billing_signature": {"billing_artifact": 4.5, "leak": -1.5, "demand_surge": -0.8, "sensor_fault": 0.3},
    "billing_flag": {"billing_artifact": 1.5},
    # 4.0, not 3.0: at 3.0 a fully confirmed surge only cancelled the prior odds ln(0.80/0.04) = 3.0
    # and could never lead (found by the full-pipeline injection study in scripts/validate.py)
    "demand_rise": {"demand_surge": 4.0, "billing_artifact": -1.0},
    "demand_flat": {"demand_surge": -1.5},
    "cusum_drift": {"leak": 1.0, "sensor_fault": 0.3},
    "iforest_rare": {"leak": 0.5, "billing_artifact": 0.5, "demand_surge": 0.4, "sensor_fault": 0.5},
    "metrics_stale": {"sensor_fault": 0.8},
    "metrics_late": {"sensor_fault": 0.5},
    "pressure_dip": {"leak": 1.5, "supply_interruption": 1.5, "demand_surge": -0.2},
    "pressure_dip_demand": {"demand_surge": 1.0, "leak": 0.8, "supply_interruption": 0.6},
    "pressure_normal": {"supply_interruption": -0.8, "leak": -0.3},
    "feed_stale": {"sensor_fault": 1.0},
    "feed_offline": {"sensor_fault": 1.5},
    "aging_work": {"leak": 0.8, "supply_interruption": 0.3},
    "recent_repair": {"leak": -3.0},          # a confirmed repair: lingering signals lag the fix
    "recent_closure": {"leak": -0.5},
    # per unit of INDEPENDENT report weight (reports role output, reposts already collapsed)
    "reports_supply": {"supply_interruption": 2.5, "rumor": 2.0, "leak": 1.5, "demand_surge": 0.5},
    "reports_leak": {"leak": 2.5, "rumor": 1.5, "supply_interruption": 0.5},
    "reports_billing": {"billing_artifact": 1.5},
    "reports_none": {"rumor": -4.0, "supply_interruption": -1.0},
    "independent_channels": {"rumor": -1.5},
    "viral_repetition": {"rumor": 2.0, "leak": -0.3},
}

# Utility of each next step under each hypothesis (crew-hours saved vs wasted; documented, editable).
UTILITY = {
    "acoustic": {"leak": 10, "sensor_fault": -2, "demand_surge": -3, "supply_interruption": -1, "rumor": -3,
                 "billing_artifact": -3, "normal": -3},
    "verify_reports": {"leak": 4, "supply_interruption": 6, "rumor": 3, "demand_surge": 1, "sensor_fault": 1,
                       "billing_artifact": -1, "normal": -1},
    "artifact_review": {"billing_artifact": 7, "leak": -2, "demand_surge": 0, "sensor_fault": 0,
                        "supply_interruption": -1, "rumor": -1, "normal": -0.5},
    "sensor_check": {"sensor_fault": 6, "leak": 1, "demand_surge": 0, "billing_artifact": 0,
                     "supply_interruption": 0, "rumor": 0, "normal": -0.5},
    "monitor": {"normal": 1.5, "demand_surge": 1.0, "leak": -6, "supply_interruption": -4, "rumor": -1,
                "billing_artifact": -1, "sensor_fault": -1},
}
ACTION_LABEL = {
    "acoustic": "Acoustic leak survey (verify before excavation)",
    "verify_reports": "Call back reporters + spot pressure reading",
    "artifact_review": "Desk review of billing batch / meter reads",
    "sensor_check": "Restore / check the sensor feed",
    "monitor": "Keep monitoring",
}
# Probability that a check comes back positive under each hypothesis (for information gain).
CHECK_POSITIVE = {
    "acoustic": {"leak": 0.85, "default": 0.08},
    "verify_reports": {"leak": 0.7, "supply_interruption": 0.9, "demand_surge": 0.5, "sensor_fault": 0.15,
                       "default": 0.1},
    "artifact_review": {"billing_artifact": 0.9, "default": 0.05},
    "sensor_check": {"sensor_fault": 0.9, "default": 0.1},
}
# fusion next-step keys -> decision-model actions
STEP_ACTION = {"acoustic": "acoustic", "degraded_leak": "acoustic", "verify_reports": "verify_reports",
               "artifact_review": "artifact_review", "degraded_hold": "sensor_check", "monitor": "monitor",
               "monitor_demand": "monitor", "manual": None}
AMBIGUITY_MARGIN = 0.15
MISSPEC = 0.05            # epsilon-contamination with the prior: never claim certainty
# evidence produced by the same instrument / role is correlated -> 1/k discount inside a group
SOURCE = {"nf_unexplained": "meter", "nf_flat": "meter", "al_widening": "meter", "al_flat": "meter",
          "billing_signature": "meter", "demand_rise": "meter", "demand_flat": "meter", "cusum_drift": "meter",
          "iforest_rare": "meter", "billing_flag": "source_flag", "metrics_stale": "freshness",
          "metrics_late": "freshness", "pressure_dip": "pressure", "pressure_dip_demand": "pressure",
          "pressure_normal": "pressure", "feed_stale": "feed", "feed_offline": "feed", "aging_work": "work",
          "recent_repair": "work", "recent_closure": "work", "reports_supply": "reports", "reports_leak": "reports",
          "reports_billing": "reports", "reports_none": "reports", "independent_channels": "reports",
          "viral_repetition": "reports"}


def _H(p):
    return -sum(v * math.log2(v) for v in p.values() if v > 0)


def _posterior(logits):
    m = max(logits.values())
    ex = {h: math.exp(v - m) for h, v in logits.items()}
    z = sum(ex.values())
    return {h: ex[h] / z for h in HYPOTHESES}


def _evidence(T, H, R):
    """[(key, strength, reliability, detail)] from the role outputs."""
    ev = []
    tf = (T or {}).get("features") or {}
    hf = (H or {}).get("features") or {}
    rf = (R or {}).get("features") or {}
    f_T = clip((T or {}).get("confidence", 0) / 0.9)
    f_H = clip((H or {}).get("confidence", 0) / 0.85)
    f_R = clip((R or {}).get("confidence", 0) / 0.8)

    if tf:
        z = tf.get("z_night_flow_adj", tf.get("z_night_flow", 0)) or 0
        if z >= 1.5:
            ev.append(("nf_unexplained", clip((z - 1.5) / 3.5), f_T,
                       f"Overnight flow is {tf['night_flow_pct']:+.0%} above normal, and {tf.get('nf_unexplained_pct', 0):+.0%} "
                       f"of it is not explained by higher water use"))
        elif z < 1.0:
            ev.append(("nf_flat", 1.0, f_T, "Overnight flow is within its normal range"))
        if tf.get("has_inflow", True):
            za = tf.get("z_apparent_loss") or 0
            if (tf.get("apparent_loss_excess") or 0) > 0 and za >= 1.5 and not tf.get("billing_artifact"):
                ev.append(("al_widening", clip((za - 1.5) / 3.5), f_T,
                           f"{tf['apparent_loss_excess']:.0f} kL/day more water goes in than is billed, compared with normal"))
            elif za < 1.0 and not tf.get("billing_artifact"):
                ev.append(("al_flat", 1.0, f_T, "Water sent in and water billed are in their usual balance"))
        if tf.get("billing_artifact"):
            ev.append(("billing_signature", 1.0, f_T,
                       f"Billed use jumped {tf.get('consumption_pct', 0):+.0%} while water sent in stayed flat "
                       f"({tf.get('inflow_pct', 0):+.1%}) - more billed than supplied"))
        if "billing_batch" in (tf.get("flags") or []):
            ev.append(("billing_flag", 1.0, 1.0, "The billing system marked this reading as part of a billing batch"))
        if tf.get("demand_surge"):
            # strength grows with the size of the rise: +5 % (detector threshold) -> 0.5, +10 % or more -> 1.0
            ev.append(("demand_rise", clip((tf.get("consumption_pct") or 0) / 0.10, 0.5, 1.0), f_T,
                       f"Water use {tf['consumption_pct']:+.0%} and water sent in "
                                                f"{tf['inflow_pct']:+.0%} rose together (e.g. heat)"))
        elif (tf.get("consumption_pct") or 0) < 0.02 and not tf.get("billing_artifact"):
            ev.append(("demand_flat", 1.0, f_T, f"Water use is steady ({tf.get('consumption_pct', 0):+.1%})"))
        if tf.get("cusum_alarm") and (tf.get("z_night_flow") or 0) >= 1.5:
            ev.append(("cusum_drift", 1.0, f_T, f"Overnight flow has been creeping up steadily since {(tf.get('drift_onset') or '')[:10]}"))
        r = tf.get("iforest_rarity")
        if r is not None and r >= 0.9:
            ev.append(("iforest_rare", clip((r - 0.9) / 0.1), f_T, f"Today's pattern is more unusual than {r:.0%} of normal days"))
        if tf.get("stale"):
            ev.append(("metrics_stale", 1.0, 1.0, f"Latest meter readings are flagged as {' / '.join(tf['stale'].get('flags', []))}"))
        if tf.get("late_hours"):
            ev.append(("metrics_late", 1.0, 1.0, f"No new meter reading for {tf['late_hours']:.0f} hours"))

    if hf:
        p = hf.get("pressure_score") or 0
        dr = hf.get("demand_ratio")
        if p >= 0.2:
            key = "pressure_dip_demand" if dr is not None and dr > 1.05 else "pressure_dip"
            ev.append((key, clip((p - 0.2) / 0.6), f_H, ("A pressure drop was recorded" if p >= 0.5 else "A small pressure dip was recorded") +
                       (f" while water use was {dr - 1:+.0%} vs normal" if dr is not None else "")))
        elif hf.get("feed_status") == "live" and p < 0.1:
            ev.append(("pressure_normal", 1.0, f_H, "Pressure sensor is live and shows no pressure drop"))
        if hf.get("feed_status") == "stale":
            ev.append(("feed_stale", 1.0, 1.0, "Pressure sensor data is delayed (stale)"))
        elif hf.get("feed_status") == "offline":
            ev.append(("feed_offline", 1.0, 1.0, "Pressure sensor is offline"))
        for w in hf.get("recent_repairs") or []:
            repaired = any(k in (w.get("resolution_code") or "") for k in ("repair", "fixed", "clamp", "replac"))
            ev.append(("recent_repair" if repaired else "recent_closure", 1.0, 1.0,
                       f"Work order {w['wo_id']} was closed {w['hours_ago']:.0f} h ago ({(w.get('resolution_code') or 'no result recorded').replace('_', ' ')})"))
        if (hf.get("wo_score") or 0) >= 0.2:
            ev.append(("aging_work", clip(hf["wo_score"]), f_H,
                       f"Work order still open: {', '.join(hf.get('open_work_orders', []))}"))

    if R is not None:
        cw = rf.get("claim_weights") or {}
        if not rf.get("raw_count"):
            ev.append(("reports_none", 1.0, 1.0, "No citizen has reported a problem here in the last 48 h"))
        else:
            w_sup = cw.get("no_water", 0) + cw.get("low_pressure", 0)
            if w_sup > 0:
                ev.append(("reports_supply", min(w_sup, 3.0), f_R,
                           f"Citizens report no water / low pressure ({rf.get('unique_clusters')} independent "
                           f"source{'s' if rf.get('unique_clusters') != 1 else ''} after merging reposts)"))
            if cw.get("leak"):
                ev.append(("reports_leak", min(cw["leak"], 3.0), f_R, "Citizens report seeing a leak or burst pipe"))
            if cw.get("billing"):
                ev.append(("reports_billing", min(cw["billing"] / 0.5, 1.0), f_R, "Citizens complain about the bill"))
            ns = rf.get("non_social_channels", 0)
            if ns:
                ev.append(("independent_channels", min(ns / 2, 1.0), f_R,
                           f"Reported through {ns} channel{'s' if ns != 1 else ''} other than social media"))
            viral, share = rf.get("viral_ratio", 0) or 0, rf.get("social_share", 0) or 0
            if viral >= 2 and share >= 0.5:
                ev.append(("viral_repetition", clip((viral - 1) / 4) * share, f_R,
                           f"The same post was repeated about {viral:.0f} times; {share:.0%} of the weight is social media only"))
    return ev


def diagnose(T, H, R, policy_step=None):
    ev = _evidence(T, H, R)
    logits = {h: math.log(PRIOR[h]) for h in HYPOTHESES}
    raw = [(key, s, f, detail, {h: s * f * v for h, v in EVIDENCE[key].items()}) for key, s, f, detail in ev]
    # correlated-evidence discount: inside a source group, the k-th strongest push (per hypothesis and
    # direction) counts 1/k
    weight = {}
    groups = {}
    for i, (key, *_rest) in enumerate(raw):
        groups.setdefault(SOURCE.get(key, key), []).append(i)
    for idx in groups.values():
        for h in HYPOTHESES:
            for sign in (1, -1):
                ranked_i = sorted((i for i in idx if sign * raw[i][4].get(h, 0) > 0), key=lambda i: -abs(raw[i][4][h]))
                for k, i in enumerate(ranked_i, 1):
                    weight[(i, h)] = 1.0 / k
    ledger = []
    for i, (key, s, f, detail, contrib) in enumerate(raw):
        eff = {h: round(c * weight.get((i, h), 1.0), 3) for h, c in contrib.items()}
        if all(abs(c) < 0.05 for c in eff.values()):
            continue
        for h, c in eff.items():
            logits[h] += c
        ledger.append({"evidence": key, "source": SOURCE.get(key, key), "detail": detail, "strength": round(s, 2),
                       "reliability": round(f, 2), "nats": {h: c for h, c in eff.items() if abs(c) >= 0.05}})
    post = _posterior(logits)
    post = {h: (1 - MISSPEC) * post[h] + MISSPEC * PRIOR[h] for h in HYPOTHESES}
    ranked = sorted(HYPOTHESES, key=lambda h: -post[h])
    certainty = 1 - _H(post) / math.log2(len(HYPOTHESES))

    hyps = []
    for h in ranked:
        pro = sorted(((e["nats"].get(h, 0), e["detail"]) for e in ledger if e["nats"].get(h, 0) > 0), reverse=True)
        con = sorted(((e["nats"].get(h, 0), e["detail"]) for e in ledger if e["nats"].get(h, 0) < 0))
        hyps.append({"hypothesis": h, "label": LABEL[h], "p": round(post[h], 3),
                     "for": [d for _, d in pro[:2]], "against": [d for _, d in con[:2]]})

    # decision: expected utility of each next step, plus expected information gain of each check
    h0 = _H(post)
    plan = []
    for a, U in UTILITY.items():
        eu = sum(post[h] * U.get(h, 0) for h in HYPOTHESES)
        eig = None
        if a in CHECK_POSITIVE:
            cp = CHECK_POSITIVE[a]
            q = {h: cp.get(h, cp["default"]) for h in HYPOTHESES}
            p_pos = sum(post[h] * q[h] for h in HYPOTHESES)
            eig = h0
            for p_o, like in ((p_pos, q), (1 - p_pos, {h: 1 - q[h] for h in HYPOTHESES})):
                if p_o > 1e-9:
                    eig -= p_o * _H({h: post[h] * like[h] / p_o for h in HYPOTHESES})
        plan.append({"action": a, "label": ACTION_LABEL[a], "expected_utility": round(eu, 2),
                     "info_gain_bits": None if eig is None else round(eig, 3)})
    plan.sort(key=lambda x: -x["expected_utility"])
    best = plan[0]["action"]
    policy_action = STEP_ACTION.get(policy_step) if policy_step else None

    non_normal = [h for h in ranked if h != "normal"]
    a1, a2 = non_normal[0], non_normal[1]
    ambiguous = post[a1] >= 0.25 and post[a2] >= 0.25 and post[a1] - post[a2] < AMBIGUITY_MARGIN
    return {
        "top": ranked[0], "top_label": LABEL[ranked[0]], "top_p": round(post[ranked[0]], 3),
        "posterior": {h: round(post[h], 3) for h in ranked}, "hypotheses": hyps,
        "certainty": round(certainty, 3), "ledger": ledger,
        "ambiguous": ambiguous, "ambiguous_between": [a1, a2] if ambiguous else [],
        "verification_plan": plan, "decision_best": best, "policy_action": policy_action,
        "agrees_with_policy": policy_action is None or policy_action == best,
        "p_problem": round(1 - post["normal"], 3),
    }
