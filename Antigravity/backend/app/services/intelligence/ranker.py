"""Role 4: Impact Ranker (NRW loss band, critical sites, SLA urgency, crew capacity)."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from typing import Any

SITE_WEIGHTS = {
    "hospital": 0.45,
    "clinic": 0.30,
    "school": 0.25,
    "other": 0.10,
}

OPEN_WO_STATUSES = {"open", "assigned", "in_progress", "escalated"}


def _nrw_loss_band(excess_kl_day: float) -> str:
    if excess_kl_day >= 120.0:
        return ">120 kL/day (Critical)"
    if excess_kl_day >= 50.0:
        return "50-120 kL/day (High)"
    if excess_kl_day >= 15.0:
        return "15-50 kL/day (Moderate)"
    return "0-15 kL/day (Normal)"


def get_crew_capacity(conn: sqlite3.Connection) -> dict[str, Any]:
    """Summarize available vs busy/off-shift crew capacity from crews table."""
    crews = [dict(r) for r in conn.execute("SELECT * FROM crews ORDER BY crew_id").fetchall()]
    available = [c for c in crews if c["status"] == "available"]
    total_slots = sum(int(c["max_jobs_per_shift"] or 1) for c in available)
    return {
        "available_crews": [
            {
                "crew_id": c["crew_id"],
                "crew_name": c["crew_name"],
                "crew_type": c["crew_type"],
                "shift": c["shift"],
                "assignee_role": c["assignee_role"],
                "max_jobs_per_shift": c["max_jobs_per_shift"],
                "base_zone_code": c["base_zone_code"],
            }
            for c in available
        ],
        "total_available_crews": len(available),
        "total_available_slots": total_slots,
        "all_crews_count": len(crews),
    }


def run_impact_role(
    conn: sqlite3.Connection,
    temporal_outputs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute operational impact score per DMA (NRW loss, critical sites, SLA, population, crew capacity)."""
    dmas = [dict(r) for r in conn.execute("SELECT * FROM dma_master ORDER BY dma_id").fetchall()]
    max_pop = max((d["population_est"] or 1) for d in dmas) if dmas else 1

    sites_by_dma: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM critical_sites ORDER BY site_id").fetchall():
        sites_by_dma[r["dma_id"]].append(dict(r))

    wo_by_dma: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM work_orders").fetchall():
        wo_by_dma[r["dma_id"]].append(dict(r))

    crew_cap = get_crew_capacity(conn)
    results: dict[str, dict[str, Any]] = {}

    for dma in dmas:
        dma_id = dma["dma_id"]
        sites = sites_by_dma.get(dma_id, [])
        open_wos = [w for w in wo_by_dma.get(dma_id, []) if w["status"] in OPEN_WO_STATUSES]

        # Excess NRW loss from temporal role if available
        excess_loss = 0.0
        if temporal_outputs and dma_id in temporal_outputs:
            excess_loss = float(temporal_outputs[dma_id]["deltas"]["excess_loss_kl_day"])

        nrw_score = min(1.0, excess_loss / 140.0)
        site_score = min(1.0, sum(SITE_WEIGHTS.get(s["site_type"], 0.1) for s in sites))

        min_sla = min(
            (w["sla_hours_remaining"] for w in open_wos if w["sla_hours_remaining"] is not None),
            default=None,
        )
        if min_sla is None:
            sla_score = 0.0
        elif min_sla <= 24:
            sla_score = 1.0
        elif min_sla <= 48:
            sla_score = 0.75
        elif min_sla <= 72:
            sla_score = 0.45
        else:
            sla_score = 0.20

        pop_score = min(1.0, (dma["population_est"] or 0) / max_pop)

        impact_score = round(
            min(1.0, 0.52 * nrw_score + 0.22 * site_score + 0.16 * sla_score + 0.10 * pop_score),
            4,
        )

        results[dma_id] = {
            "dma_id": dma_id,
            "role": "impact",
            "impact_score": impact_score,
            "nrw_loss_kl_day": round(excess_loss, 1),
            "nrw_loss_band": _nrw_loss_band(excess_loss),
            "critical_sites": [
                {"site_id": s["site_id"], "name": s["name"], "site_type": s["site_type"]}
                for s in sites
            ],
            "critical_site_count": len(sites),
            "min_open_sla_hours": min_sla,
            "population_est": dma["population_est"],
            "crew_capacity": crew_cap,
        }

    return results
