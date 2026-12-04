"""Role 4 - Impact ranker (multi-criteria decision analysis).

impact = 0.35*critical_sites + 0.20*population + 0.30*loss_volume + 0.15*SLA_urgency
  critical_sites: hospital 1.0, clinic 0.8, school 0.6 in the DMA, +50% if within 400 m of
                  a report location (located by the reports role's NLP) (saturating)
  population:     population_est / max(60 000, largest DMA in the pack)  (scale-free across data packs)
  loss_volume:    excess apparent loss vs the DMA's own 10-day median, /100 kL (saturating)
  SLA_urgency:    1 - min(sla_hours_remaining)/72 over open work orders
"""
import math
from datetime import timedelta

import numpy as np

from ..util import clip, haversine_m, parse_ts

SITE_W = {"hospital": 1.0, "clinic": 0.8, "school": 0.6, "other": 0.3}
OPEN = ("open", "assigned", "in_progress", "escalated")


def run(ctx):
    # report coordinates grouped by the DMA the reports role RESOLVED (hint, landmark, fuzzy
    # gazetteer...), not only by dma_id_hint - many reports carry no hint (idea from Test Antigravity)
    resolved = getattr(ctx, "resolved_report_dmas", None) or {}
    report_pts = {}
    for r in ctx.reports:
        dma_key = resolved.get(r["report_id"]) or r.get("dma_id_hint")
        if r.get("lat") is not None and dma_key:
            report_pts.setdefault(dma_key, []).append((r["lat"], r["lon"]))
    pop_scale = max([60000] + [(d.get("population_est") or 0) for d in ctx.dma_info.values()])
    out = {}
    for dma in ctx.dmas:
        info = ctx.dma_info[dma]
        ev = []
        sites = [s for s in ctx.sites if s["dma_id"] == dma]
        w_sites, near = 0.0, []
        for s in sites:
            w = SITE_W.get(s["site_type"], 0.3)
            pts = report_pts.get(dma, []) + [(info["centroid_lat"], info["centroid_lon"])]
            dmin = min(haversine_m(s["lat"], s["lon"], a, b) for a, b in pts)
            if dmin <= 400:
                w *= 1.5
                near.append(f"{s['site_type']} '{s['name']}' within {dmin:.0f} m")
            w_sites += w
        site_score = clip(1 - math.exp(-w_sites / 1.2))
        if sites:
            ev.append(f"Critical sites: {', '.join(s['site_type'] + ' ' + s['site_id'] for s in sites)}")
        ev += near
        pop = info.get("population_est") or 0
        pop_score = clip(pop / pop_scale)
        ev.append(f"Population served ~{pop:,}")

        rows = sorted([r for r in ctx.metrics.get(dma, []) if r["inflow_kl"] is not None], key=lambda r: r["ts"])
        excess = 0.0
        if len(rows) >= 4 and "billing_batch" not in rows[-1]["flags"]:
            t = parse_ts(rows[-1]["ts"])
            prior = [r["inflow_kl"] - r["metered_consumption_kl"] for r in rows
                     if t - timedelta(days=13) <= parse_ts(r["ts"]) < t - timedelta(days=3) and r["flags"] == "ok"]
            if prior:
                excess = max(0.0, rows[-1]["inflow_kl"] - rows[-1]["metered_consumption_kl"] - float(np.median(prior)))
        loss_score = clip(1 - math.exp(-excess / 100))
        if excess > 0:
            ev.append(f"Excess apparent loss ~{excess:.0f} kL/day vs own 10-day median")

        slas = [w["sla_hours_remaining"] for w in ctx.work_orders
                if w["dma_id"] == dma and w["status"] in OPEN and w["sla_hours_remaining"] is not None]
        sla_score = clip(1 - min(slas) / 72) if slas else 0.0
        if slas:
            ev.append(f"Tightest open SLA: {min(slas):.0f}h remaining")

        score = 0.35 * site_score + 0.20 * pop_score + 0.30 * loss_score + 0.15 * sla_score
        out[dma] = {"role": "impact", "score": round(clip(score), 3), "confidence": 0.8, "patterns": [],
                    "evidence": ev, "caveats": [],
                    "features": {"critical_sites": [dict(s) for s in sites], "near_sites": near,
                                 "site_score": round(site_score, 3), "population": pop,
                                 "pop_score": round(pop_score, 3), "excess_loss_kl_day": round(excess, 1),
                                 "loss_score": round(loss_score, 3), "sla_score": round(sla_score, 3)}}
    return out
