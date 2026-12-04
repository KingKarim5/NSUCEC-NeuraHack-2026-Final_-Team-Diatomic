"""Crew-constrained dispatch *suggestion* (never an automatic dispatch).

Optimal assignment (Hungarian algorithm, scipy.optimize.linear_sum_assignment) of the jobs that
need a crew to the crew slots available now:

  slots   every crew that is on shift at as_of and 'available' contributes max_jobs_per_shift slots,
          minus jobs humans already committed to it (open cases assigned to that crew)
  value   priority/100 x relevance x skill_fit x zone_factor
            relevance = 0.5 + 0.5 * P(hypotheses this crew type can confirm)   (diagnosis posterior)
            skill_fit = 1.0 for the preferred crew type, 0.8 for an acceptable substitute
            zone_factor = 1.0 same zone, 0.9 otherwise (travel)
  result  the assignment that maximises the total value; jobs left without a slot are marked
          'waiting - crew limit'. The greedy rank-order plan is computed too and its value reported,
          so the coordinator can see what optimisation changed (usually nothing on small packs).

Every suggestion still needs a coordinator's approval; review_required items say so explicitly.
"""
import numpy as np
from scipy.optimize import linear_sum_assignment

from .util import parse_ts

CREW_PREFS = {
    "acoustic_survey": ["acoustic_survey"],
    "pressure_survey": ["pressure_survey", "acoustic_survey"],
    "meter_audit": ["meter_audit"],
}
SUBSTITUTE_FIT = 0.8
OTHER_ZONE = 0.9
MIN_PRIORITY = 20
# which hypotheses each crew type can confirm or rule out (relevance of sending it)
CONFIRMS = {"acoustic_survey": ("leak",),
            "pressure_survey": ("leak", "supply_interruption", "rumor"),
            "meter_audit": ("billing_artifact",)}


def _relevance(it, need):
    post = (it.get("diagnosis") or {}).get("posterior")
    if not post:
        return 1.0
    return 0.5 + 0.5 * sum(post.get(h, 0) for h in CONFIRMS.get(need, ()))


def _value(it, need, crew):
    prefs = CREW_PREFS.get(need, [need])
    if crew["crew_type"] not in prefs:
        return None
    fit = 1.0 if prefs.index(crew["crew_type"]) == 0 else SUBSTITUTE_FIT
    zone = 1.0 if crew["base_zone_code"] == it["zone_code"] else OTHER_ZONE
    return it["priority"] / 100 * _relevance(it, need) * fit * zone


def _greedy_value(jobs, crews):
    """Value of the old rank-order greedy plan on the same jobs/slots (reported for comparison)."""
    left = {c["crew_id"]: c["remaining"] for c in crews}
    total = 0.0
    for it in jobs:
        need = it["next_step"]["crew_type"]
        cands = [c for c in crews if left[c["crew_id"]] > 0 and _value(it, need, c) is not None]
        cands.sort(key=lambda c: (CREW_PREFS.get(need, [need]).index(c["crew_type"]), c["base_zone_code"] != it["zone_code"]))
        if cands:
            left[cands[0]["crew_id"]] -= 1
            total += _value(it, need, cands[0])
    return total


def plan(ctx, items):
    crews = []
    for c in ctx.crews:
        on_shift = parse_ts(c["shift_start"]) <= ctx.as_of <= parse_ts(c["shift_end"])
        crews.append(dict(c, on_shift=on_shift, remaining=(c["max_jobs_per_shift"] or 1)
                          if (on_shift and c["status"] == "available") else 0))
    # jobs already committed by humans (open cases assigned to a crew) consume capacity
    for case in ctx.open_cases:
        for c in crews:
            if case.get("assigned_to") == c["crew_id"] and c["remaining"] > 0:
                c["remaining"] -= 1

    jobs = [it for it in items if it["next_step"].get("crew_type") and it["priority"] >= MIN_PRIORITY]
    slots = [c for c in crews for _ in range(max(c["remaining"], 0))]
    assigned = {}
    total = 0.0
    if jobs and slots:
        V = np.full((len(jobs), len(slots)), -1.0)
        for i, it in enumerate(jobs):
            for j, c in enumerate(slots):
                v = _value(it, it["next_step"]["crew_type"], c)
                if v is not None:
                    V[i, j] = v - 1e-6 * it["rank"]          # tie-break towards the higher-ranked job
        rows, cols = linear_sum_assignment(-V)
        for i, j in zip(rows, cols):
            if V[i, j] > 0:
                assigned[jobs[i]["dma_id"]] = (slots[j], float(V[i, j]))
                total += float(V[i, j])
    for c in crews:
        c["remaining"] -= sum(1 for s, _ in assigned.values() if s["crew_id"] == c["crew_id"])

    out = []
    for it in items:
        need = it["next_step"].get("crew_type")
        s = {"dma_id": it["dma_id"], "rank": it["rank"], "needs": need, "suggested_crew": None,
             "status": "no crew needed" if not need else None, "assignment_value": None}
        if need and it["priority"] >= MIN_PRIORITY:
            if it["dma_id"] in assigned:
                c, v = assigned[it["dma_id"]]
                s["suggested_crew"] = {"crew_id": c["crew_id"], "crew_name": c["crew_name"],
                                       "crew_type": c["crew_type"], "assignee_role": c["assignee_role"]}
                s["assignment_value"] = round(v, 3)
                s["status"] = ("suggested - human review required before assigning" if it["review_required"]
                               else "suggested - awaiting coordinator approval")
            else:
                s["status"] = "waiting - no matching crew on shift (crew limit)"
        elif need:
            s["status"] = "below dispatch threshold"
        it["dispatch"] = s
        out.append(s)
    summary = [{"crew_id": c["crew_id"], "crew_name": c["crew_name"], "crew_type": c["crew_type"],
                "status": c["status"], "on_shift": c["on_shift"], "capacity_left": c["remaining"],
                "shift": f"{c['shift_start']} -> {c['shift_end']}"} for c in crews]
    meta = {"method": "optimal assignment (Hungarian)", "jobs": len(jobs), "slots": len(slots),
            "assigned": len(assigned), "total_value": round(total, 3),
            "greedy_value": round(_greedy_value(sorted(jobs, key=lambda x: x["rank"]),
                                                [dict(c, remaining=c["remaining"] + sum(
                                                    1 for s, _ in assigned.values() if s["crew_id"] == c["crew_id"]))
                                                 for c in crews]), 3)}
    return out, summary, meta
