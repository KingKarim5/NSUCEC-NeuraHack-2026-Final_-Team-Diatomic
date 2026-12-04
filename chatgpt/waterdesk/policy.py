"""Explainable, CPU-only decision policy. All times are relative to the replay clock."""
from difflib import SequenceMatcher
from statistics import median
import re
import unicodedata

from ingest import instant

VERSION = "wd-1.0"


def norm(text):
    return " ".join("".join(ch if ch.isalnum() or unicodedata.category(ch).startswith("M")
                            else " " for ch in unicodedata.normalize("NFKC", text or "").casefold()).split())


def report_role(data, now):
    groups = {}
    unmapped = []
    roots = {}
    for raw in sorted(data["citizen_reports"], key=lambda r: r["ts"]):
        if not 0 <= (now - instant(raw["ts"])).total_seconds() <= 6 * 3600:
            continue
        row = raw.copy()
        words = norm((row.get("landmark") or "") + " " + row["text"])
        matches = {g["dma_id"] for g in data["landmark_gazetteer"] if
                   any(" " + norm(alias) + " " in " " + words + " " for alias in g["aliases"].split("|"))}
        hint = row.get("dma_id_hint")
        dma = hint or (next(iter(matches)) if len(matches) == 1 else None)
        if not dma or (matches and hint and matches != {hint}):
            unmapped.append(row["report_id"])
            continue
        row["located_by"] = "DMA hint" if hint else "landmark alias"
        text = norm(row["text"])
        intent = next((name for name, phrases in (
            ("supply interruption", ["no water", "line dry", "পানি নেই", "পানি আসে না"]),
            ("low pressure", ["low pressure", "pani kom", "চাপ খুব কম", "চাপ একদম কম"]))
                       if any(p in text for p in phrases)), None)
        existing = groups.setdefault(dma, [])
        root = roots.get((dma, row.get("duplicate_of")))
        if not root:
            for other in existing:
                if (instant(row["ts"]) - instant(other["ts"])).total_seconds() > 1800:
                    continue
                same_context = row["channel"] == other["channel"] and norm(row.get("landmark")) == norm(other.get("landmark"))
                similar = SequenceMatcher(None, text, norm(other["text"])).ratio() >= .82
                if similar or (same_context and intent and intent == other["intent"]):
                    root = other["cluster"]
                    break
        row.update(intent=intent, cluster=root or row["report_id"])
        roots[(dma, row["report_id"])] = row["cluster"]
        existing.append(row)
    return groups, unmapped


def elapsed_hours(now, ts):
    return (now - instant(ts)).total_seconds() / 3600


def district_row(dma, data, cases, reports, fallback):
    key = dma["dma_id"]
    now = instant(data["as_of"])

    def local(table):
        return [r for r in data[table] if r["dma_id"] == key]

    metrics = sorted(local("dma_metrics"), key=lambda r: r["ts"])
    history = [r for r in metrics if r.get("generated")]
    actual = [r for r in metrics if not r.get("generated") and instant(r["ts"]) <= now]
    current = actual[-1] if actual else {}
    base_night = median(r["night_flow_kl_h"] for r in history) if history else None
    base_use = median(r["metered_consumption_kl"] for r in history) if history else None
    base_gap = median(r["inflow_kl"] - r["metered_consumption_kl"] for r in history) if history else None
    night, metered, inflow = (current.get(k) for k in ("night_flow_kl_h", "metered_consumption_kl", "inflow_kl"))
    uplift = 100 * (night / base_night - 1) if night is not None and base_night else None
    demand = 100 * (metered / base_use - 1) if metered is not None and base_use else None
    gap = inflow - metered if inflow is not None and metered is not None else None
    excess = gap - base_gap if gap is not None and base_gap is not None else None
    overlay = next(iter(local("flags")), {})
    flags = sorted(set(current.get("data_quality_flags", [])) | set(overlay.get("data_quality_flags", [])))
    event = max(local("pressure_events"), key=lambda r: r["ts_start"], default={})
    sensor = next(iter(local("sensors")), {})
    last_live = sensor.get("last_live_at") or event.get("ts_end") or event.get("ts_start")
    feed = sensor.get("feed_status") or event.get("feed_status", "missing")
    if feed == "live" and (not last_live or elapsed_hours(now, last_live) > 6):
        feed = "aged"
    event_active = bool(event and not event.get("ts_end") and elapsed_hours(now, event["ts_start"]) <= 6 and feed == "live")
    reasons = []
    if not current or gap is None or uplift is None:
        reasons.append("Metric or baseline missing")
    if current and elapsed_hours(now, current["ts"]) >= 36:
        reasons.append("Daily metrics at least 36 hours old")
    if set(flags) & {"stale", "estimated", "interpolated"}:
        reasons.append("Metric quality flags: " + ", ".join(flags))
    if feed != "live":
        reasons.append("Pressure feed " + feed)
    if fallback:
        reasons.append("Temporal role unavailable; manual fallback")
    own = [c for c in cases if c["dma_id"] == key]
    active = [c for c in own if c["status"] != "closed"]
    sites = local("critical_sites")
    clusters = len({r["cluster"] for r in reports})
    billing = "billing_batch" in flags or (gap is not None and gap < 0)
    strong = not fallback and not billing and (uplift or 0) >= 10 and (excess or 0) >= 10
    abnormal_flow = not fallback and not billing and (uplift or 0) >= 10
    conflict = bool(reports and not abnormal_flow and not event_active)
    if conflict:
        reasons.append("Citizen reports lack current hydraulic corroboration")
    if billing:
        reasons.append("Billing artifact requires interval reconciliation")
    survey = "acoustic_survey" if strong else "meter_audit" if billing else "pressure_survey"
    available = [r for r in data["crews"] if r["status"] == "available" and
                 instant(r["shift_start"]) <= now < instant(r["shift_end"])]
    matched = [r for r in available if r["crew_type"] == survey]
    if fallback:
        pattern, action = "Manual review", "Review source readings and open work."
    elif billing:
        pattern, action = "Billing-cycle anomaly", "Ask the NRW analyst to reconcile billing and inflow intervals."
    elif conflict:
        pattern, action = "Report-led verification", "Verify service with independent callers and request a pressure reading."
    elif strong:
        pattern = "Demand rise + suspected loss" if (demand or 0) >= 15 else "Suspected physical loss"
        action = "Review access and request an acoustic survey."
    elif abnormal_flow:
        pattern, action = "Night-flow anomaly", "Check the inflow meter and repeat the night-flow reading."
    elif event_active or reports:
        pattern, action = "Pressure investigation", "Cross-check complaints with a field pressure reading."
    elif active:
        pattern, action = "Open work review", "Follow up with the case owner and verify outstanding work."
    elif own:
        pattern, action = "Post-closure monitoring", "Monitor the next daily reading for recurrence."
    else:
        pattern, action = "Routine monitoring", "Review when new observations arrive."
    if reasons and strong:
        action = "Obtain a fresh pressure reading before considering an acoustic survey."
    remaining = [c["sla_hours_remaining"] - elapsed_hours(now, "2025-12-01T18:00:00Z")
                 for c in active if c.get("sla_hours_remaining") is not None]
    sla = min(remaining, default=None)
    signal = bool(active or strong or abnormal_flow or reports or event_active or billing)
    temporal = 0 if fallback else 16 if billing else min(30, round(max(0, uplift or 0) * 1.25))
    hydraulic = (min(20, round(max(0, excess or 0) / 2)) if not billing else 0) + (7 if event_active else 0)
    report_points = min(15, clusters * 4)
    factors = {"Night-flow / billing": temporal, "Balance / pressure": hydraulic,
               "Report clusters": report_points, "Work urgency": (max(2, round(14 - max(0, sla) / 12)) if sla is not None else 0),
               "Critical sites": min(8, 4 * len(sites)) if signal else 0,
               "Crew fit": 4 if strong and matched and not reasons else 0}
    if fallback:
        factors["Balance / pressure"] = 7 if event_active else 0
    # The supplied reference is generated. Even corroborated observations warrant a field check.
    confidence = "Low" if reasons else "Moderate"
    return dict(dma, pattern=pattern, action=action, factors=factors, score=sum(factors.values()),
                confidence=confidence, review_required=bool(reasons) or confidence != "High",
                caveats=reasons, feed=feed, event=event, sensor=sensor, last_live=last_live,
                overlay=overlay, flags=flags, current=current, baseline=base_night,
                baseline_gap=base_gap, baseline_use=base_use, uplift=uplift, gap=gap, demand=demand,
                reports=reports, clusters=clusters, sites=sites, cases=own, sla=sla,
                crews=[r["crew_name"] for r in matched], active_signal=signal,
                history=[{"ts":r["ts"], "value":r["night_flow_kl_h"], "generated":bool(r.get("generated")),
                          "source":r["source"]} for r in history+actual])


def queue(data, cases, fallback=False):
    reports, unmapped = report_role(data, instant(data["as_of"]))
    rows = [district_row(d, data, cases, reports.get(d["dma_id"], []), fallback) for d in data["dma_master"]]
    rows.sort(key=lambda r: (-r["score"], r["dma_id"]))
    return {"rows": rows, "unmapped": unmapped, "policy": VERSION, "as_of": data["as_of"],
            "scenario": data["scenario"], "fallback": fallback, "crews": data["crews"]}

