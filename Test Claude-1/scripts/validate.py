"""Offline validation of the intelligence roles (never touches the running service).

  python scripts/validate.py            -> prints a report and writes docs/validation_results.json

1. Ground-truth tags in Data_Pack (offline only - never used by ranking): replay each tagged row
   with history truncated at that time and check the temporal role's classification.
2. holdout_injection.csv: BRD-005 leak onset (positive) and UTT-011 (negative control). Missing
   fields are supplied as documented: consumption = last real value, inflow = last inflow +
   (night-flow excess x 24 h).
3. Synthetic injection study: random leak onsets / billing artifacts / demand surges / normal days
   on every DMA, with random magnitudes -> per-class precision / recall of the pattern detectors.
4. Report NLP: dedup ratio on Scenario B, language-label corrections, ambiguous-landmark flagging.
"""
import json
import logging
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.engine import Engine  # noqa: E402
from app.roles import reports, temporal  # noqa: E402
from app.util import iso, parse_ts  # noqa: E402
from datetime import timedelta  # noqa: E402


def classify(o):
    f = o["features"]
    if f.get("billing_artifact"):
        return "billing_artifact"
    leak = f.get("nf_uplift") or f.get("al_widening")
    if leak and f.get("demand_surge"):
        return "leak+demand"
    if leak:
        return "leak"
    if f.get("demand_surge"):
        return "demand"
    return "normal"


EXPECT = {"physical_leak_onset": {"leak", "leak+demand"}, "billing_batch_artifact": {"billing_artifact"},
          "heat_demand_surge": {"demand", "leak+demand"}}


def ground_truth(e):
    out = []
    rows = e.db.query("SELECT * FROM metrics WHERE ground_truth_tag IS NOT NULL AND ground_truth_tag != ''")
    for r in rows:
        ctx = e.build_context()
        ctx.metrics = {d: [m for m in ms if m["ts"] <= r["ts"]] for d, ms in ctx.metrics.items()}
        ctx.flag_overlays = {}
        ctx.data_version = f"gt-{r['dma_id']}-{r['ts']}"
        o = temporal.run(ctx)[r["dma_id"]]
        got = classify(o)
        out.append({"dma_id": r["dma_id"], "ts": r["ts"], "tag": r["ground_truth_tag"], "predicted": got,
                    "correct": got in EXPECT.get(r["ground_truth_tag"], {got}),
                    "nf_pct": o["features"]["night_flow_pct"], "score": o["score"]})
    return out


def holdout(e):
    import csv
    res = []
    rows = list(csv.DictReader(open(ROOT / "Data_Pack" / "samples" / "holdout_injection.csv", encoding="utf-8")))
    for h in rows:
        last = e.db.one("SELECT * FROM metrics WHERE dma_id=? AND is_generated=0 ORDER BY ts DESC", (h["dma_id"],))
        nf = float(h["night_flow_kl_h"])
        inflow = last["inflow_kl"] + max(0.0, nf - last["night_flow_kl_h"]) * 24
        e.db.upsert("metrics", {"dma_id": h["dma_id"], "ts": h["ts"], "metered_consumption_kl": last["metered_consumption_kl"],
                                "night_flow_kl_h": nf, "inflow_kl": round(inflow, 1), "flags": "ok", "ground_truth_tag": None,
                                "source": "holdout_injection(validation)", "is_generated": 1, "ingested_at": None},
                    ["dma_id", "ts"])
        ctx = e.build_context()
        ctx.data_version = "holdout"
        o = temporal.run(ctx)[h["dma_id"]]
        got = classify(o)
        expected_leak = h["ground_truth_tag"] == "physical_leak_onset"
        res.append({"dma_id": h["dma_id"], "tag": h["ground_truth_tag"], "predicted": got, "score": o["score"],
                    "nf_pct": o["features"]["night_flow_pct"],
                    "correct": (got in ("leak", "leak+demand")) == expected_leak})
        e.db.execute("DELETE FROM metrics WHERE dma_id=? AND ts=?", (h["dma_id"], h["ts"]))
    return res


def injection_study(e, trials=60, seed=11):
    rng = np.random.default_rng(seed)
    classes = ["leak", "billing_artifact", "demand", "normal"]
    conf = {c: {k: 0 for k in classes + ["leak+demand"]} for c in classes}
    buckets = {"<5%": [0, 0], "5-10%": [0, 0], "10-20%": [0, 0], ">20%": [0, 0]}
    dmas = [d["dma_id"] for d in e.db.query("SELECT dma_id FROM dma")]
    for t in range(trials):
        for cls in classes:
            dma = dmas[rng.integers(len(dmas))]
            base = e.db.query("SELECT * FROM metrics WHERE dma_id=? AND flags='ok' ORDER BY ts", (dma,))
            last = base[-1]
            ts = iso(parse_ts(last["ts"]) + timedelta(days=1 + t % 3))
            cons, inflow, nf = last["metered_consumption_kl"], last["inflow_kl"], last["night_flow_kl_h"]
            # use the DMA's typical values (median of real/generated rows) to avoid compounding injected anomalies
            cons = float(np.median([r["metered_consumption_kl"] for r in base[-20:]]))
            loss = float(np.median([r["inflow_kl"] - r["metered_consumption_kl"] for r in base[-20:]]))
            nf = float(np.median([r["night_flow_kl_h"] for r in base[-20:]]))
            inflow = cons + loss
            flags = "ok"
            if cls == "leak":
                up = rng.uniform(0.02, 0.40)   # includes subtle leaks below detection thresholds
                nf2 = nf * (1 + up)
                inflow = inflow + (nf2 - nf) * 24 * rng.uniform(0.6, 1.0)
                nf = nf2
            elif cls == "billing_artifact":
                cons = cons * rng.uniform(1.2, 1.45)
                flags = "billing_batch" if rng.random() < 0.5 else "ok"   # half unflagged: must be caught by signature
            elif cls == "demand":
                k = rng.uniform(1.04, 1.2)
                inflow, cons = inflow + cons * (k - 1), cons * k
            e.db.upsert("metrics", {"dma_id": dma, "ts": ts, "metered_consumption_kl": round(cons, 1),
                                    "night_flow_kl_h": round(nf, 2), "inflow_kl": round(inflow, 1), "flags": flags,
                                    "ground_truth_tag": None, "source": "validation_injection", "is_generated": 1,
                                    "ingested_at": None}, ["dma_id", "ts"])
            ctx = e.build_context()
            ctx.data_version = "inj"
            got = classify(temporal.run(ctx)[dma])
            conf[cls][got] += 1
            if cls == "leak":
                b = "<5%" if up < 0.05 else "5-10%" if up < 0.10 else "10-20%" if up < 0.20 else ">20%"
                buckets[b][1] += 1
                buckets[b][0] += got in ("leak", "leak+demand")
            e.db.execute("DELETE FROM metrics WHERE source='validation_injection'")
    summary = {}
    for c in classes:
        tp = conf[c][c] + (conf[c]["leak+demand"] if c in ("leak", "demand") else 0)
        fn = trials - tp
        fp = sum(conf[o][c] for o in classes if o != c)
        summary[c] = {"recall": round(tp / trials, 3), "precision": round(tp / max(1, tp + fp), 3), "tp": tp, "fn": fn, "fp": fp}
    by_size = {b: {"n": n, "recall": round(d / n, 2) if n else None} for b, (d, n) in buckets.items()}
    return {"trials_per_class": trials, "confusion": conf, "per_class": summary, "leak_recall_by_uplift": by_size}


def nlp_checks(e):
    e.apply_scenario("B")
    it = e.item("DMA-DHN-003")
    rf = it["role_outputs"]["reports"]["features"]
    gaz = reports.Gazetteer(e.db.query("SELECT * FROM landmarks"), None)
    amb = gaz.match(reports.normalise("Mirpur e pani nai"))
    return {"scenario_b_raw_reports": rf["raw_count"], "scenario_b_independent_clusters": rf["unique_clusters"],
            "dedup_ratio": rf["viral_ratio"], "fusion_mode": it["mode"], "confidence": it["confidence"],
            "review_required": it["review_required"],
            "language_detection": {t: reports.detect_language(t) for t in
                                   ["Mirpur 10 e shower e pani kom", "Low pressure near Beribadh WASA line",
                                    "বেড়িবাধে পানি আসে না পুরো রাত", "Dhanmondi road e matro trickle"]},
            "ambiguous_mirpur": {"resolved_dma": amb[0], "flag": amb[2]},
            "intent": {t: reports.detect_intents(reports.normalise(t)) for t in
                       ["ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই", "চাপ একদম কম", "WASA line dry Dhanmondi 27"]}}


def main():
    logging.disable(logging.WARNING)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    e = Engine(":memory:")
    e.bootstrap()
    res = {"ground_truth": ground_truth(e), "holdout": holdout(e), "injection": injection_study(e)}
    res["nlp"] = nlp_checks(e)
    print("== Ground-truth tags (offline only)")
    for r in res["ground_truth"]:
        print(f"  {r['dma_id']} {r['ts'][:10]} tag={r['tag']:24} predicted={r['predicted']:16} {'OK' if r['correct'] else 'MISS'}")
    print("== Holdout injection")
    for r in res["holdout"]:
        print(f"  {r['dma_id']} tag={r['tag']:20} predicted={r['predicted']:10} nf={r['nf_pct']:+.0%} {'OK' if r['correct'] else 'MISS'}")
    print("== Injection study", res["injection"]["trials_per_class"], "trials/class")
    for c, s in res["injection"]["per_class"].items():
        print(f"  {c:17} precision={s['precision']:.2f} recall={s['recall']:.2f}")
    print("  leak recall by night-flow uplift:", res["injection"]["leak_recall_by_uplift"])
    print("  confusion (true -> predicted):", res["injection"]["confusion"])
    print("== NLP", json.dumps(res["nlp"], ensure_ascii=False, indent=1))
    out = ROOT / "docs" / "validation_results.json"
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print("saved", out)


if __name__ == "__main__":
    main()
