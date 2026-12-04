"""Role 2 - Hydraulic / stress.

Hybrid rules over:
  * pressure events (severity, depth below a 200 kPa service target, recency decay)
  * pressure vs demand: a pressure dip with *normal* demand points at loss; a dip during a
    demand surge is at least partly explained by demand
  * open work-order age and SLA remaining (stress already known to the utility)
  * sensor feed status (live / stale / offline) -> hydraulic confidence; when stale/offline
    the pressure inputs are frozen at the sensor's last live time.
"""
import math
from datetime import timedelta

import numpy as np

from ..util import clip, fmt_dur, hours_between, parse_ts

SERVICE_KPA = 200.0
SEV_W = {"low": 0.3, "medium": 0.6, "high": 1.0}
WO_TYPE_W = {"suspected_leak": 1.0, "pressure_survey": 0.7, "meter_audit": 0.3, "illegal_connection_review": 0.2}
OPEN = ("open", "assigned", "in_progress", "escalated")
# Weights (documented in docs/ARCHITECTURE.md; sensitivity checked in scripts/validate.py)
W_PRESSURE, W_WO = 0.6, 0.4
RECENT_CLOSURE_H = 72


def run(ctx):
    out = {}
    for dma in ctx.dmas:
        out[dma] = _assess(ctx, dma)
    return out


def _demand_ratio(ctx, dma):
    rows = [r for r in ctx.metrics.get(dma, []) if r["metered_consumption_kl"] is not None]
    if len(rows) < 4:
        return None
    rows.sort(key=lambda r: r["ts"])
    latest = rows[-1]
    t = parse_ts(latest["ts"])
    prior = [r["metered_consumption_kl"] for r in rows
             if t - timedelta(days=10) <= parse_ts(r["ts"]) < t - timedelta(days=1) and r["flags"] == "ok"]
    if not prior or "billing_batch" in latest["flags"]:
        return None
    return latest["metered_consumption_kl"] / float(np.median(prior))


def _assess(ctx, dma):
    as_of = ctx.as_of
    evidence, caveats, patterns = [], [], []
    sensors = [s for s in ctx.sensors if s["dma_id"] == dma]
    feed = "none"
    freeze_at = as_of
    last_live = None
    if sensors:
        order = {"offline": 3, "stale": 2, "live": 1}
        worst = max(sensors, key=lambda s: order.get(s["feed_status"], 0))
        feed = worst["feed_status"]
        last_live = worst.get("last_live_at")
        if feed in ("stale", "offline") and worst["last_live_at"]:
            freeze_at = parse_ts(worst["last_live_at"])
            lag = hours_between(freeze_at, as_of)
            caveats.append(f"Pressure feed {feed} ({worst['sensor_id']}); last live {worst['last_live_at']} "
                           f"({fmt_dur(lag)} ago) - hydraulic inputs frozen at that time")
            patterns.append({"type": "feed_degraded", "label": f"Pressure feed {feed}", "evidence": caveats[-1:]})

    # pressure component, evaluated at freeze time when the feed is degraded
    p_score, p_events = 0.0, []
    for e in ctx.pressure_events:
        if e["dma_id"] != dma:
            continue
        start = parse_ts(e["ts_start"])
        if start > freeze_at:
            continue
        end = parse_ts(e["ts_end"]) if e["ts_end"] else None
        active = end is None or end >= freeze_at
        since_end_h = 0.0 if active else hours_between(end, freeze_at)
        if since_end_h > 48:
            continue
        decay = math.exp(-since_end_h / 12.0)
        deficit = clip((SERVICE_KPA - (e["pressure_kpa"] or SERVICE_KPA)) / 100.0)
        s = (0.6 * SEV_W.get(e["severity"], 0.3) + 0.4 * deficit) * decay
        p_events.append((s, e, active))
        p_score = max(p_score, s)
    for s, e, active in sorted(p_events, key=lambda x: -x[0]):
        evidence.append(f"Pressure event {e['event_id']}: {e['severity']} severity, {e['pressure_kpa']:.0f} kPa "
                        f"(target {SERVICE_KPA:.0f}), " + ("ongoing" if active else f"ended {e['ts_end']}"))

    dr = _demand_ratio(ctx, dma)
    if p_score > 0.25 and dr is not None:
        if dr > 1.05:
            evidence.append(f"Pressure dip coincides with demand {dr - 1:+.0%} - partly explained by demand")
            p_score *= 0.7
        else:
            evidence.append(f"Pressure dip with normal demand ({dr - 1:+.1%}) - not explained by consumption")
            p_score = clip(p_score + 0.1)
    if p_score > 0.35:
        patterns.append({"type": "pressure_drop", "label": "Pressure drop", "evidence": evidence[:2]})

    # work-order stress
    wo_score, wos = 0.0, []
    for w in ctx.work_orders:
        if w["dma_id"] != dma or w["status"] not in OPEN:
            continue
        age_d = hours_between(parse_ts(w["opened_at"]), as_of) / 24
        sla = w["sla_hours_remaining"]
        urgency = 0.3 if sla is None else clip(1 - sla / 72.0)
        s = (0.5 * clip(age_d / 14) + 0.5 * urgency) * WO_TYPE_W.get(w["type"], 0.3)
        wo_score = max(wo_score, s)
        wos.append(w["wo_id"])
        evidence.append(f"{w['wo_id']} ({w['type']}, {w['status']}) open {age_d:.0f}d; SLA "
                        f"{'n/a' if sla is None else f'{sla:.0f}h'} remaining; owner role "
                        f"{w['assignee_role'] or 'UNASSIGNED'}")
        if age_d >= 7 and w["type"] == "suspected_leak":
            patterns.append({"type": "aging_work_order", "label": "Aging leak work order",
                             "evidence": [evidence[-1]]})

    # work closed recently (scenario E): the utility already acted; residual signals may lag the fix
    recent = []
    for w in ctx.work_orders:
        if w["dma_id"] != dma or w["status"] != "closed" or not w.get("closed_at"):
            continue
        ago = hours_between(parse_ts(w["closed_at"]), as_of)
        if 0 <= ago <= RECENT_CLOSURE_H:
            recent.append({"wo_id": w["wo_id"], "type": w["type"], "closed_at": w["closed_at"],
                           "resolution_code": w.get("resolution_code"), "hours_ago": round(ago, 1)})
            evidence.append(f"{w['wo_id']} ({w['type']}) closed {fmt_dur(ago)} ago - resolution "
                            f"{w.get('resolution_code') or 'n/a'}; remaining signals may lag the repair")

    score = clip(W_PRESSURE * p_score + W_WO * wo_score)
    conf = {"live": 0.85, "stale": 0.4, "offline": 0.25, "none": 0.5}[feed]
    if feed == "none":
        caveats.append("No pressure sensor coverage for this DMA")
    if not p_events and feed != "none":
        evidence.append("No pressure events in the last 48h")
    return {"role": "hydraulic", "score": round(score, 3), "confidence": conf, "patterns": patterns,
            "evidence": evidence, "caveats": caveats,
            "features": {"pressure_score": round(p_score, 3), "wo_score": round(wo_score, 3),
                         "feed_status": feed, "last_live_at": last_live, "frozen_at": None if feed in ("live", "none") else
                         freeze_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "demand_ratio": None if dr is None else round(dr, 3), "open_work_orders": wos,
                         "recent_repairs": recent}}
