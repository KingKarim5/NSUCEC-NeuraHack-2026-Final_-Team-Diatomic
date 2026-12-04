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
5. NLP models on the hand-labelled challenge sets (app/nlp/eval_set.py - never used for training):
   intent lexicon vs TF-IDF/logistic ensemble, exact vs fuzzy-phonetic gazetteer, cross-script
   dedup, training time and prediction latency.
6. Differential diagnosis: leading hypothesis per scenario, and an injection study through the
   FULL pipeline (all roles + diagnosis) on DMAs whose baseline diagnosis is 'normal' -> top-1
   accuracy, Brier score and a reliability table (is "70 %" right about 70 % of the time?).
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


def nlp_models(e):
    import time
    from app.nlp import intent as intent_model
    from app.nlp.dedup import cluster
    from app.nlp.eval_set import DEDUP_PAIRS, INTENT_CHALLENGE, LANDMARK_CHALLENGE
    from app.nlp.geo import FuzzyGazetteer
    from app.nlp.text import skeleton
    from datetime import datetime, timezone
    norm = reports.normalise
    lm = e.db.query("SELECT * FROM landmarks")
    dmas = {d["dma_id"]: d for d in e.db.query("SELECT * FROM dma")}
    gaz = reports.Gazetteer(lm, dmas)
    intent_model._cache.clear()
    t0 = time.perf_counter()
    model = intent_model.get_model([x[0] for x in gaz.entries], norm)
    train_s = time.perf_counter() - t0
    texts = [t for t, _ in INTENT_CHALLENGE]
    gold = [y for _, y in INTENT_CHALLENGE]
    t0 = time.perf_counter()
    probs = model.predict_proba(texts)
    pred_ms = (time.perf_counter() - t0) * 1000
    lex, ens, rows = [], [], []
    for t, g, p in zip(texts, gold, probs):
        li, ln = reports.detect_intents_detail(norm(t))
        ei, _, method = intent_model.combine(li, ln, p)
        lex.append(set(li) - {"unknown"})
        ens.append(set(ei) - {"unknown"})
        if ens[-1] != g:
            rows.append({"text": t, "gold": sorted(g), "predicted": sorted(ens[-1]),
                         "p": {k: round(v, 3) for k, v in p.items() if v >= 0.2}})
    labels = sorted({l for g in gold for l in g} | {l for x in ens for l in x})

    def f1(pred):
        out = {}
        for l in labels:
            tp = sum(l in a and l in b for a, b in zip(pred, gold))
            fp = sum(l in a and l not in b for a, b in zip(pred, gold))
            fn = sum(l not in a and l in b for a, b in zip(pred, gold))
            out[l] = round(2 * tp / max(1, 2 * tp + fp + fn), 2)
        return out
    fz = FuzzyGazetteer(gaz.entries, gaz.ambiguous)
    lm_exact = sum(gaz.match(norm(t))[0] == want for t, want in LANDMARK_CHALLENGE)
    lm_fuzzy = sum(fz.match(norm(t))[0] == want for t, want in LANDMARK_CHALLENGE)
    t0d = datetime(2025, 12, 1, 17, tzinfo=timezone.utc)
    dd = []
    for a, b, same in DEDUP_PAIRS:
        reps = []
        for k, (txt, ch) in enumerate(zip((a, b), ("social", "social") if same else ("app", "call_center"))):
            n = norm(txt)
            li = reports.detect_intents_detail(n)[0]
            reps.append({"report_id": f"R{k}", "_t": t0d + timedelta(minutes=5 * k), "_norm": n, "_skel": skeleton(n),
                         "channel": ch, "dma": "X", "intent": li[0], "intents": li, "duplicate_of": None})
        dd.append((len(cluster(reps)[0]) == 1) == same)
    n = len(gold)
    return {"intent_challenge_n": n,
            "intent_exact_match_lexicon": round(sum(a == b for a, b in zip(lex, gold)) / n, 3),
            "intent_exact_match_ensemble": round(sum(a == b for a, b in zip(ens, gold)) / n, 3),
            "intent_f1_lexicon": f1(lex), "intent_f1_ensemble": f1(ens), "intent_errors": rows,
            "landmark_challenge_n": len(LANDMARK_CHALLENGE), "landmark_exact_gazetteer": lm_exact,
            "landmark_fuzzy_gazetteer": lm_fuzzy, "dedup_pairs_correct": f"{sum(dd)}/{len(dd)}",
            "model_train_s": round(train_s, 3), "model_predict_ms_for_challenge_set": round(pred_ms, 1),
            "training_docs": model.n_train}


EXPECT_TOP = {"normal": "normal", "leak": "leak", "billing_artifact": "billing_artifact", "demand": "demand_surge"}


def diagnosis_scenarios(e):
    cases = [("base", "DMA-GUL-014", {"leak"}), ("A", "DMA-JTR-002", {"billing_artifact"}),
             ("B", "DMA-DHN-003", {"normal", "supply_interruption", "rumor"}), ("C", "DMA-GUL-014", {"leak"}),
             ("D", "DMA-MDP-007", {"leak"}), ("E", "DMA-GUL-014", {"normal"})]
    out = []
    for sc, dma, ok in cases:
        e.bootstrap()
        if sc != "base":
            e.apply_scenario(sc)
        it = e.item(dma)
        d = it["diagnosis"]
        out.append({"scenario": sc, "dma_id": dma, "top": d["top"], "top_p": round(d["top_p"], 2),
                    "runner_up": d["hypotheses"][1]["hypothesis"] if len(d["hypotheses"]) > 1 else None,
                    "certainty": round(d["certainty"], 2), "decision_best": d["decision_best"],
                    "policy_step": it["next_step"]["key"], "agrees_with_policy": d["agrees_with_policy"],
                    "acceptable": sorted(ok), "correct": d["top"] in ok})
    e.bootstrap()
    return out


def diagnosis_injection(e, trials=25, seed=7):
    """Overwrite each chosen DMA's latest row (same timestamp, so as_of and feed ages do not move),
    run the whole pipeline, restore the row."""
    rng = np.random.default_rng(seed)
    e.bootstrap()
    base = e.queue(fresh=True)[0]
    calm = [it["dma_id"] for it in base["items"] if it["diagnosis"]["top"] == "normal"]
    classes = list(EXPECT_TOP)
    conf = {c: {} for c in classes}
    brier, rel = [], []
    leak_size = {"<10%": [0, 0], ">=10%": [0, 0]}
    demand_size = {"<10%": [0, 0], ">=10%": [0, 0]}
    for t in range(trials):
        for cls in classes:
            dma = calm[rng.integers(len(calm))]
            ok_rows = e.db.query("SELECT * FROM metrics WHERE dma_id=? AND flags='ok' ORDER BY ts", (dma,))[-20:]
            last = e.db.one("SELECT * FROM metrics WHERE dma_id=? ORDER BY ts DESC", (dma,))
            cons = float(np.median([r["metered_consumption_kl"] for r in ok_rows]))
            loss = float(np.median([r["inflow_kl"] - r["metered_consumption_kl"] for r in ok_rows]))
            nf = float(np.median([r["night_flow_kl_h"] for r in ok_rows]))
            inflow, flags = cons + loss, "ok"
            if cls == "leak":
                up = rng.uniform(0.05, 0.40)
                nf2 = nf * (1 + up)
                inflow += (nf2 - nf) * 24 * rng.uniform(0.6, 1.0)
                nf = nf2
                leak_size["<10%" if up < 0.10 else ">=10%"][1] += 1
            elif cls == "billing_artifact":
                cons *= rng.uniform(1.2, 1.45)
                flags = "billing_batch" if rng.random() < 0.5 else "ok"
            elif cls == "demand":
                k = rng.uniform(1.06, 1.2)
                inflow, cons = inflow + cons * (k - 1), cons * k
                demand_size["<10%" if k < 1.10 else ">=10%"][1] += 1
            e.db.upsert("metrics", dict(last, metered_consumption_kl=round(cons, 1), night_flow_kl_h=round(nf, 2),
                                        inflow_kl=round(inflow, 1), flags=flags, source="validation_injection"),
                        ["dma_id", "ts"])
            d = next(i for i in e.queue(fresh=True)[0]["items"] if i["dma_id"] == dma)["diagnosis"]
            e.db.upsert("metrics", dict(last), ["dma_id", "ts"])
            want = EXPECT_TOP[cls]
            conf[cls][d["top"]] = conf[cls].get(d["top"], 0) + 1
            post = d["posterior"]
            brier.append(sum((post[h] - (h == want)) ** 2 for h in post))
            rel.append((d["top_p"], d["top"] == want))
            if cls == "leak":
                leak_size["<10%" if up < 0.10 else ">=10%"][0] += d["top"] == "leak"
            if cls == "demand":
                demand_size["<10%" if k < 1.10 else ">=10%"][0] += d["top"] == "demand_surge"
    e.queue(fresh=True)
    acc = {c: round(conf[c].get(EXPECT_TOP[c], 0) / trials, 2) for c in classes}
    bins = []
    for lo, hi in ((0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 1.01)):
        sel = [ok for p, ok in rel if lo <= p < hi]
        ps = [p for p, _ in rel if lo <= p < hi]
        if sel:
            bins.append({"top_p": f"{lo:.2f}-{min(hi, 1):.2f}", "n": len(sel), "mean_top_p": round(float(np.mean(ps)), 2),
                         "accuracy": round(sum(sel) / len(sel), 2)})
    return {"trials_per_class": trials, "control_dmas": calm, "top1_accuracy": acc,
            "top1_accuracy_overall": round(float(np.mean(list(acc.values()))), 3),
            "brier_multiclass": round(float(np.mean(brier)), 3), "brier_prior_only": round(
                float(np.mean([sum((p - (h == EXPECT_TOP[c])) ** 2 for h, p in __import__("app.diagnosis", fromlist=["PRIOR"]).PRIOR.items())
                               for c in classes])), 3),
            "reliability": bins, "confusion": conf,
            "leak_top1_by_uplift": {k: {"n": n, "acc": round(a / n, 2) if n else None} for k, (a, n) in leak_size.items()},
            "demand_top1_by_rise": {k: {"n": n, "acc": round(a / n, 2) if n else None} for k, (a, n) in demand_size.items()}}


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
    e.bootstrap()
    res["nlp_models"] = nlp_models(e)
    res["diagnosis_scenarios"] = diagnosis_scenarios(e)
    res["diagnosis_injection"] = diagnosis_injection(e)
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
    m = res["nlp_models"]
    print(f"== NLP models (challenge sets, never trained on)")
    print(f"  intent exact-match: lexicon {m['intent_exact_match_lexicon']:.2f} -> ensemble "
          f"{m['intent_exact_match_ensemble']:.2f} (n={m['intent_challenge_n']})")
    print(f"  landmarks resolved: exact {m['landmark_exact_gazetteer']}/{m['landmark_challenge_n']} -> fuzzy "
          f"{m['landmark_fuzzy_gazetteer']}/{m['landmark_challenge_n']};  dedup pairs {m['dedup_pairs_correct']}")
    print(f"  train {m['model_train_s']}s, predict {m['model_predict_ms_for_challenge_set']} ms; errors: {m['intent_errors']}")
    print("== Diagnosis per scenario")
    for r in res["diagnosis_scenarios"]:
        print(f"  {r['scenario']:4} {r['dma_id']} top={r['top']:19} p={r['top_p']:.2f} cert={r['certainty']:.2f} "
              f"decision={r['decision_best']:15} policy={r['policy_step']:15} {'OK' if r['correct'] else 'MISS'}")
    di = res["diagnosis_injection"]
    print("== Diagnosis injection (full pipeline)", di["trials_per_class"], "trials/class")
    print("  top-1 accuracy:", di["top1_accuracy"], "overall", di["top1_accuracy_overall"])
    print("  Brier:", di["brier_multiclass"], "(prior only:", di["brier_prior_only"], ")")
    print("  reliability:", di["reliability"])
    print("  leak by uplift:", di["leak_top1_by_uplift"], " demand by rise:", di["demand_top1_by_rise"])
    print("  confusion:", di["confusion"])
    out = ROOT / "docs" / "validation_results.json"
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print("saved", out)


if __name__ == "__main__":
    main()
