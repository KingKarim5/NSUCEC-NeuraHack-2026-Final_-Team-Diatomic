"""Crew-constrained dispatch *suggestion* (never an automatic dispatch).

Greedy assignment in rank order: each item that needs a crew gets the best available crew
(on shift at as_of, status available, matching crew type, remaining capacity), preferring the
same zone. Items that cannot be served are marked 'waiting - crew limit'.
"""
from .util import parse_ts

CREW_PREFS = {
    "acoustic_survey": ["acoustic_survey"],
    "pressure_survey": ["pressure_survey", "acoustic_survey"],
    "meter_audit": ["meter_audit"],
}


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
    out = []
    for it in items:
        need = it["next_step"].get("crew_type")
        s = {"dma_id": it["dma_id"], "rank": it["rank"], "needs": need, "suggested_crew": None,
             "status": "no crew needed" if not need else None}
        if need and it["priority"] >= 20:
            cands = [c for c in crews if c["crew_type"] in CREW_PREFS.get(need, [need]) and c["remaining"] > 0]
            cands.sort(key=lambda c: (CREW_PREFS.get(need, [need]).index(c["crew_type"]),
                                      c["base_zone_code"] != it["zone_code"]))
            if cands:
                c = cands[0]
                c["remaining"] -= 1
                s["suggested_crew"] = {"crew_id": c["crew_id"], "crew_name": c["crew_name"],
                                       "crew_type": c["crew_type"], "assignee_role": c["assignee_role"]}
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
    return out, summary
