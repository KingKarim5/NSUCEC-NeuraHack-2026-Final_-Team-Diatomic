# Validation

`python scripts/validate.py` runs offline on an in-memory copy and never touches the running service. It writes `docs/validation_results.json`.

## 1. Ground-truth tags in the Data_Pack (offline only; never used by ranking)

Each tagged row is replayed with history truncated at that timestamp.

| DMA | Day | Tag | Temporal role predicted | Result |
|---|---|---|---|---|
| DMA-GUL-014 | 2025-12-01 | physical_leak_onset | leak | ✅ |
| DMA-DHN-003 | 2025-11-30 | billing_batch_artifact | billing_artifact | ✅ |
| DMA-MDP-007 | 2025-11-29 | heat_demand_surge | demand | ✅ |
| DMA-MDP-007 | 2025-11-30 | physical_leak_onset | leak+demand | ✅ |
| DMA-MDP-007 | 2025-12-01 | physical_leak_onset | leak+demand | ✅ |

## 2. holdout_injection.csv

Missing fields are completed as described in the data note.

| DMA | Tag | Night flow vs baseline | Predicted | Result |
|---|---|---|---|---|
| DMA-BRD-005 | physical_leak_onset | +68% | leak | ✅ |
| DMA-UTT-011 | ok | -1% | normal | ✅ |

## 3. Synthetic injection study (60 trials per class, random DMA and magnitude)

Leaks: night flow +2% to +40% with matching inflow. Billing artifacts: consumption +20-45%, half of them *without* the `billing_batch` flag, so they must be caught by their signature. Demand surges: consumption and inflow +4-20%. Normal days.

| Class | Precision | Recall |
|---|---|---|
| leak | 1.00 | 0.98 |
| billing_artifact | 1.00 | 1.00 |
| demand | 1.00 | 0.97 |
| normal | 0.95 | 1.00 |

Leak recall by size of night-flow uplift:

| Uplift | n | Recall |
|---|---|---|
| <5% | 6 | 0.83 |
| 5-10% | 7 | 1.0 |
| 10-20% | 19 | 1.0 |
| >20% | 28 | 1.0 |

Confusion matrix (true → predicted):

```
{
 "leak": {
  "leak": 59,
  "billing_artifact": 0,
  "demand": 0,
  "normal": 1,
  "leak+demand": 0
 },
 "billing_artifact": {
  "leak": 0,
  "billing_artifact": 60,
  "demand": 0,
  "normal": 0,
  "leak+demand": 0
 },
 "demand": {
  "leak": 0,
  "billing_artifact": 0,
  "demand": 58,
  "normal": 2,
  "leak+demand": 0
 },
 "normal": {
  "leak": 0,
  "billing_artifact": 0,
  "demand": 0,
  "normal": 60,
  "leak+demand": 0
 }
}
```

**Caveat:** the baselines are low-noise synthetic data (2% night-flow noise), so these figures are optimistic. Real networks are noisier, which would lower recall on small leaks and raise false positives. The small-leak bucket (<5%) is where misses already appear.

## 4. Citizen-report NLP

* Scenario B: **10 reports → 3 independent clusters** (repetition ×3.33). Fusion mode `verification_first`, confidence 0.55, review_required=True.
* Language detection (catches wrong labels): `Mirpur 10 e shower e pani kom` → banglish; `Low pressure near Beribadh WASA line` → en; `বেড়িবাধে পানি আসে না পুরো রাত` → bn; `Dhanmondi road e matro trickle` → banglish
* Ambiguous landmark: "Mirpur e pani nai" resolves to `None`, flagged: ["area word 'mirpur' spans DMA-MDP-007, DMA-MDP-019"]
* Intent: `ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই` → ['no_water'] (negation: "জলাবদ্ধতা না" = *not* waterlogging); `চাপ একদম কম` → ['low_pressure']; `WASA line dry Dhanmondi 27` → ['no_water']

## 5. NLP models on hand-labelled challenge sets (`app/nlp/eval_set.py`)

The challenge sets were written separately from the training templates (different words, word order,
misspellings, code-mixing, negation), and are **never** used for training.

| Check | Before (lexicon / exact gazetteer) | After (ensemble / fuzzy phonetic) |
|---|---|---|
| Intent, exact set match, 38 reports in BN / EN / Banglish | 0.55 | **0.97** |
| Landmark resolution, 15 texts (11 misspelt names, 4 must stay unlocated) | 4/15 | **15/15** (incl. "মিরপুর" not guessed) |
| Dedup: 2 transliterated reposts must merge, 1 independent witness must not | - | **3/3** |
| Model training (822 weak-supervision docs) | - | 0.2-0.3 s, retrained per gazetteer |
| Prediction for the 38 texts | - | 8-18 ms |

Per-intent F1 (ensemble): see `intent_f1_ensemble` in `docs/validation_results.json`. The one miss is
kept on purpose rather than tuned away: "pani ashe kintu chap ekdom nai" (*water comes but no pressure*)
scores low_pressure 0.499, just under the 0.5 threshold. It is reported as "vague / unknown", which
gives it a small weight rather than a wrong intent.

## 6. Differential diagnosis per scenario (each on a fresh baseline)

| Scenario | DMA | Leading hypothesis | P | Certainty | Decision model | Policy step | Acceptable |
|---|---|---|---|---|---|---|---|
| base | DMA-GUL-014 | leak | 0.94 | 0.85 | acoustic | acoustic | ✅ |
| A billing | DMA-JTR-002 | billing artifact | 0.80 | 0.69 | artifact review | artifact review | ✅ |
| B report flood | DMA-DHN-003 | normal (supply interruption 2nd) | 0.43 | 0.34 | verify reports | verify reports | ✅ (leak < 0.2) |
| C offline feed | DMA-GUL-014 | leak (tempered) | 0.69 | 0.50 | acoustic | degraded leak check | ✅ |
| D heat + leak | DMA-MDP-007 | leak (demand surge 2nd) | 0.46 | 0.43 | acoustic | acoustic | ✅ |
| E after repair | DMA-GUL-014 | normal | 0.63 | 0.37 | verify reports | monitor | ✅ (disagreement shown) |

Certainty falls exactly where the problem statement says confidence should fall: the report flood (B),
the stale feed (C) and the mixed cause (D).

## 7. Diagnosis injection study through the full pipeline (25 trials per class)

Each trial overwrites the latest metrics row of a DMA whose baseline diagnosis is `normal` (same
timestamp, so the clock and feed ages do not move), runs **all four roles + fusion + diagnosis**, and
restores the row.

| Injected | Top-1 accuracy | Notes |
|---|---|---|
| normal day | 1.00 | |
| leak (night flow +5 % to +40 %) | 1.00 | |
| billing artifact (half without the flag) | 1.00 | |
| demand surge (+6 % to +20 %) | 0.80 | 1.00 for rises ≥ 10 %, 0.50 for 6-10 % (called normal: within seasonal noise) |

* Multi-class **Brier score 0.20** (a prior-only forecaster scores 1.18).
* Reliability: when the top hypothesis is shown at 0.50-0.70 (mean 0.57) it is right 88 % of the time;
  at 0.70-0.85, 100 %; at ≥ 0.85, 100 %. The model is **under-confident, by design** (correlated-evidence
  discount and the 5 % misspecification floor). For triage that is the safe direction.
* This study found a real calibration bug: with `demand_rise` at 3.0 nats a fully confirmed surge only
  cancelled the prior odds ln(0.80/0.04) = 3.0 and demand accuracy was **0.00**. The ratio was raised
  to 4.0 and made proportional to the size of the rise. No scenario's rank, priority, confidence, mode,
  review flag, step or dispatch changed.
* Caveat: the same synthetic, low-noise baselines as section 3; real data will be harder.

## 8. Generalisation to a different data pack (`tests/test_generalisation.py`)

The judged pack may differ from the starter pack. The test suite builds a second pack with the same
schemas but new DMA ids, zones, dates and scales, CRLF + BOM + reordered and extra columns, a DMA with no
`inflow_kl`, a metrics row already flagged `stale`, a report landmark missing from the gazetteer,
renamed scenario files, an extra `scenario_f_*` folder and missing optional files. It checks:

| Check | Expected | Result |
|---|---|---|
| ingest of the reformatted metrics CSV | 30 accepted, 0 rejected | ✅ |
| invalid rows (no timezone, unknown DMA, bad flag) | 3 rejected, logged | ✅ |
| leak DMA ranked #1 with acoustic verification step | yes | ✅ |
| DMA without inflow | analysed on night flow; apparent loss `None`; caveat shown | ✅ |
| row arriving flagged `stale` | per-DMA degraded mode, confidence ≤0.50 | ✅ |
| report flood located through the DMA name (no gazetteer alias), renamed files | `verification_first`, confidence ≤0.55, not #1 | ✅ |
| offline sensor feed | degraded, confidence ≤0.40, `last_live_at` surfaced | ✅ |
| extra scenario folder | discovered and applied; README skipped and reported | ✅ |
| crews.csv and critical_sites.csv missing | start-up continues, files listed as missing, no crew suggested | ✅ |
| every snapshot JSON-safe (no NaN) | yes | ✅ |

`tests/test_api.py` exercises the same platform through HTTP (health, ready, metrics, queue contract,
scenario BC replay, invalid ingest through the API, human-review gate on case assignment, cross-origin
write rejection). Total: **70 tests, all passing** (`pytest -q`, about 45 s), including
`tests/test_nlp.py` (18) and `tests/test_diagnosis.py` (12).
