# Data note

## Sources used
All data is the synthetic NeuraHack `Data_Pack/`. No real customer data or PII is used, and no
external data (weather, OSM) is used.

| File | Use |
|---|---|
| `samples/dma_master.csv` | 8 DMAs, the reference list for every DMA check |
| `samples/dma_metrics.csv` | 17 daily rows (4 days for GUL-014 / DHN-003 / MDP-007, 1 day for the rest) |
| `samples/citizen_reports.csv` | 5 reports (BN, EN, Banglish) |
| `samples/work_orders.csv`, `pressure_events.csv`, `critical_sites.csv`, `crews.csv`, `landmark_gazetteer.csv` | as named |
| `samples/dma_boundaries.geojson` | polygons for 2 DMAs (map + point-in-polygon for reports) |
| `samples/invalid_ingest.csv` | run through the validator at start-up; all 6 rows rejected and logged |
| `samples/holdout_injection.csv` | offline validation only (`scripts/validate.py`) |
| `scenarios/A-E` | replayed through the same ingest path (API / CLI / UI) |

## Extended history (required by section 12)
**Generator:** `app/history.py` (`synthetic_history_v1`, seed `HISTORY_SEED=2026`, `HISTORY_DAYS=42`).

For each DMA, 42 daily rows are generated **before** its first real observation (336 rows in total).
They are anchored on that first real, unflagged row:

* `metered_consumption_kl = anchor × weekly × (1 + N(0, 1.2%))`, where weekly is −3% on Friday and
  Saturday (the Bangladesh weekend)
* `apparent_loss = anchor_loss × (1 + N(0, 6%))`, so `inflow_kl = consumption + apparent_loss`
* `night_flow_kl_h = anchor_nf × (1 + N(0, 2%))`, capped below `inflow/24` (the pack's invariant)

**Labelling.** Every generated row has `source='synthetic_history_v1'`, `is_generated=1`,
`data_quality_flags=ok` and no ground-truth tag. Original pack rows are never modified: a write to an
existing `(dma_id, ts)` from another source is rejected. The UI chart shows generated points hollow and
pack rows solid. The temporal role adds a caveat ("baseline is N% synthetic history") and reduces
confidence slightly when more than half of its baseline is generated.

**Rules that keep the generator honest on a different data pack.**
* A DMA that already has **31 or more clean real days** (a full 28-day window plus the 3-day guard)
  gets **no** synthetic rows. Real history always wins.
* A DMA whose feed has **no `inflow_kl`** (the field is optional in the schema) gets night-flow and
  consumption history only. Inflow stays NULL and is never invented, and apparent loss is reported as
  unavailable for that DMA.
* A DMA with no clean real reading gets nothing, and the temporal role says "no baseline".
* The random draws happen in a fixed order, so a given `HISTORY_SEED` always reproduces the same rows.

**Why it is anchored on the first real day.** A slow leak (GUL-014 rises over 4 days) must not leak
into its own baseline. For the same reason the baseline window ends 3 days before the latest reading.

## Assumptions
* Timestamps are UTC. `as_of` (simulation now) is the latest real event in the data; the UI also
  shows BST (UTC+6).
* **Freshness.** Metrics are daily. A DMA whose latest reading is more than **36 h** older than `as_of`
  has missed its next daily reading. It is marked *late*: confidence is capped at 0.60, it is flagged
  for review, and the original observation time is shown (fusion rule P8). In Scenario D the clock
  moves to 2025-12-03, so every DMA except MDP-007 is honestly shown as late.
* Daily rows describe the day starting at `ts`. An intraday overlay (B at 18:00Z) is a point-in-time
  check that carries that day's night flow.
* **Scenario C:** flag-only overlays are stored in `metric_flags`. The last known readings keep their
  original observation timestamps, and the overlay `ts` records when the flags apply. Sensor status
  and `last_live_at` come from the file. Pressure inputs are frozen at `last_live_at`.
* **Scenario E:** `work_order_update.json` is merged into WO-8831 by `wo_id`. Untouched fields,
  including `assignee_role`, are preserved, and the status, closure time, resolution code and notes are
  written to the audit trail. The linked case is closed in the audit (owner preserved). The normalise
  row is a new observation, and the queue is refreshed.
* **Holdout:** the partial rows are completed for the test with consumption = last real value and
  inflow = last inflow + night-flow excess × 24 h. This assumes a constant leak all day.
* Pressure service target is 200 kPa (assumed; synthetic values range from 128 to 155).
* Channel credibility: app, call centre and ward booth 1.0; social 0.5.
* `ground_truth_tag` is **never** used by ranking or by the diagnosis. It is read only by `scripts/validate.py`.
* **Night-flow regression prior.** `NIGHT_DEMAND_SHARE = 0.35`: about a third of minimum night flow is
  assumed to be legitimate, demand-driven use (night-time consumption, storage tanks filling). The
  DMA's own Theil-Sen slope replaces this prior in proportion to the fit's R², so a DMA with a long,
  clean history speaks for itself.
* **Intent model training data (weak supervision).** No labelled citizen reports exist, so the intent
  model is trained on about 115 hand-written templates in Bangla, English and Banglish, filled with
  the **current pack's** gazetteer names and spelling noise (822 documents, seed 2026). No report
  from the Data_Pack is used for training. The evaluation sets in `app/nlp/eval_set.py` are written
  separately and never trained on.
* **Diagnosis priors and likelihood ratios** (`app/diagnosis.py`) are engineering judgement, documented
  in `docs/ARCHITECTURE.md`; they are not fitted to this pack. Recent repairs are read from work orders
  closed in the last 72 h.

## Data quirks handled in ingest
| Quirk | Handling |
|---|---|
| `data_quality_flags` is a string in CSV but an array in the schema | split on `|`, validated against the enum |
| literal `null` for `assignee_role` | coerced to None |
| `duplicate_of` set on only some duplicates | TF-IDF similarity, cross-script skeleton similarity (a Bangla post reposted in Banglish) and social-repost collapse |
| misspelt or transliterated place names ("Danmondi", "jatrabary", "pallobi") | fuzzy phonetic gazetteer (cosine ≥ 0.78 with a 0.08 margin), shown as `fuzzy gazetteer` on the report |
| wrong language labels (Banglish labelled `en`, pure Bangla labelled `mixed`) | script + Banglish detector; correction shown in the UI |
| missing lat/lon or `dma_id_hint` | gazetteer alias match, then DMA names from `dma_master`, then landmarks learned from hinted reports (only when they agree on one DMA), then polygon / nearest centroid |
| Bangla / English negation ("জলাবদ্ধতা না পানি নেই" = *not* waterlogging, no water) | negated leak / waterlogging / quality words are dropped from the intent; the report is read as a supply problem and the negation is shown as evidence |
| a metrics row that arrives already flagged `stale` | same per-DMA degraded mode as a Scenario-C overlay |
| `inflow_kl` empty | analysed on night flow + consumption; apparent loss marked unavailable |
| CSV with BOM, CRLF, reordered or extra columns | handled (unknown columns are ignored; header order does not matter) |
| ambiguous place ("Mirpur" alone spans MDP-007 and MDP-019) | left unresolved and flagged for review, never guessed |
| flag-only overlay (C) | flags stored separately; values kept |
| billing_batch makes apparent loss negative | classified as an artifact, not a leak |
| invalid rows | rejected with reasons, logged and counted |

## Limitations
* The baselines are mostly synthetic, so detection thresholds are tuned on low-noise data. Real
  networks are noisier, so false-positive rates in production would be higher than in
  `docs/VALIDATION.md`.
* Only 2 of 8 DMAs have polygons. The map shows the rest at their centroids.
* The NRW band is a rough range from two estimators (apparent-loss excess and night-flow excess ×24),
  not a hydraulic model.
* The intent model is trained on templates, not real reports. It generalises across spelling and
  script (0.97 exact match on 38 unseen reports), but new dialect words outside its concept seeds are
  only partly covered through the character n-grams. Confirmed reports from closed cases would be the
  natural training data. Negation binds to the nearest claim concept within 3 tokens; double negatives
  and sarcasm are not understood.
* The diagnosis is under-confident by design (a 0.57 top probability was right 88 % of the time in the
  injection study). Its likelihood ratios are not fitted; one was corrected after validation.
* Landmarks learned from hinted reports trust the hint. A wrong `dma_id_hint` repeated on several
  reports would teach a wrong alias; the learned source is shown on every report so an analyst can see it.
* No rainfall or temperature data. The demand surge is inferred from consumption and inflow moving
  together.
