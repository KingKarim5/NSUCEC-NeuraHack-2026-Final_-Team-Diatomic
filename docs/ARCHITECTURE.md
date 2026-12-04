# Architecture

![architecture](architecture.png)

```mermaid
flowchart LR
  subgraph Ingest
    S[Data_Pack samples] --> V[CSV coercion + jsonschema + ts/DMA checks]
    SC[Scenario replay A-E + any scenario_x folder / API / CLI / UI upload] --> V
    V -->|valid| DB[(SQLite WAL)]
    V -->|invalid| RJ[rejections + log]
    H[Synthetic 42d history - labelled] --> DB
  end
  DB --> CTX[Context snapshot as_of]
  subgraph Roles
    T[R1 Temporal / NRW anomaly]
    HY[R2 Hydraulic / stress]
    R[R3 Citizen reports NLP]
    I[R4 Impact MCDA]
  end
  subgraph NLP[Report NLP models]
    N1[Script-independent views: phonetic skeleton + concept tokens with bound negation]
    N2[Intent ensemble: TF-IDF + logistic regression, weak supervision from the pack gazetteer]
    N3[Fuzzy phonetic gazetteer]
    N4[Cross-script dedup: reposts vs independent witnesses]
  end
  N1 --> N2 & N3 & N4 --> R
  CTX --> T & HY & R & I
  T & HY & R & I --> F[Fusion policy P1-P9]
  F <--> DX[Differential diagnosis: 7 hypotheses, evidence ledger, expected utility]
  F -->|fusion down| FB[Fallback rule ranker]
  F --> D[Optimal crew assignment - Hungarian - suggestion only]
  D --> X[EN card + Bangla alert]
  X --> Q[Ranked queue snapshot]
  Q --> UI[Operator UI React: dashboard, 3D map, triage, area analysis, cases, crews, citizen voice, scenarios]
  UI -->|assign/ack/escalate/close| C[Cases + audit]
  C --> DB
  Q --> M[/metrics, /ready, JSON logs, event log/]
  M --> P[Prometheus/Grafana]
```

## The idea in one paragraph

A control room does not need another alarm; it needs **triage**. For every DMA the platform asks the
question a clinician asks: *what are the possible explanations, how likely is each, which fact points
where, and which check would settle it fastest?* Four independent roles produce evidence; a
**differential diagnosis** turns it into a posterior over seven explanations (leak, billing artifact,
demand surge, sensor fault, supply interruption, viral rumour, normal) with a visible evidence ledger;
the **fusion policy** keeps the last word on safety (caps, degraded mode, review gate) and any
disagreement between the two is shown to the human, never hidden. Citizen text is read through
**script-independent** views so the same complaint in Bangla, English and Banglish looks the same to
the models, and reposts are separated from independent witnesses.

## Data flow
1. **Ingest.** Every source goes through `Ingestor`. CSV values are coerced to the types in the
   matching `Data_Pack/schemas/*.json` (`data_quality_flags` is split on `|`; the literal string `null`
   becomes None). Each row is then validated with jsonschema. Timestamps are parsed (they must carry a
   timezone) and DMA references are checked against `dma_master`. Invalid rows go to the `rejections`
   table, are logged (report text redacted) and are counted in `nrw_ingest_rejections_total`. Original
   pack rows are immutable: a conflicting write from another source is rejected. Generated rows are
   flagged `is_generated=1`.
2. **Context.** The engine builds a point-in-time context. `as_of` is the latest real event timestamp,
   because the data is historical, so wall-clock time would make everything look stale.
3. **Roles.** Each role runs independently, wrapped in its own fault boundary, and returns
   `score, confidence, patterns[evidence], caveats, features` for each DMA.
4. **Fusion** combines them, applies the conflict and safety rules, and produces the queue.
5. **Diagnosis** (`app/diagnosis.py`) runs inside fusion for every DMA: posterior, ledger, certainty,
   verification plan by expected utility.
6. **Dispatch** (`app/dispatch.py`) solves an optimal crew assignment under the shift and capacity
   limits in `crews.csv`. These are suggestions only.
7. **Explanations** (an English card and a Bangla alert) are templates filled only from role output
   fields. Nothing is generated freely and no reading is invented.
8. **Cases** are opened for DMAs that need attention (priority ≥30 or a risk pattern). Humans own
   every transition after that. The result is cached as an in-memory snapshot and also persisted, and
   it is recomputed only when data changes. That is why reads are fast under load.

## Intelligence roles

| Role | Inputs | Technique | Output used by fusion |
|---|---|---|---|
| **R1 Temporal / NRW anomaly** (`roles/temporal.py`) | dma_metrics (+ flag overlays) | Robust z (median/MAD) against the DMA's **own** 28-day baseline, ending 3 days before the latest reading so a slow onset doesn't contaminate it. One-sided CUSUM on night flow (drift and onset date). 7-day slope. **IsolationForest** trained on all DMAs' baseline feature vectors gives a rarity percentile. **Night-flow regression:** a Theil-Sen slope of night flow on consumption over the DMA's own baseline, shrunk towards an engineering prior (`NIGHT_DEMAND_SHARE` = 35 % of night flow is legitimate use) in proportion to the fit's R², splits a night-flow rise into the part demand explains and the **unexplained** part (Scenario D: +63 % night flow, +5.9 % explained by the heat, +57 % unexplained). Rule classifiers: night-flow uplift, apparent-loss widening, **billing artifact** (consumption up, inflow flat, apparent loss negative), **demand surge** (consumption and inflow up together). **Freshness:** latest reading more than 36 h behind the platform clock = late. **No inflow** (optional in the schema): night flow and consumption only, apparent loss reported as unavailable. | leak score, confidence (baseline length, quality flags, stale overlay or stale CSV flag, lateness, missing inflow), NRW band in kL/day (apparent-loss excess and night-flow excess ×24) |
| **R2 Hydraulic / stress** (`roles/hydraulic.py`) | pressure_events, sensor status, work_orders, metrics | Severity weight plus depth below a 200 kPa service target, with exponential recency decay. Pressure vs demand: a dip with normal demand gets +0.1; a dip during a surge is scaled ×0.7. WO age and SLA urgency, weighted by type. **Recent repairs** (work orders closed in the last 72 h, with resolution code) are reported as evidence against an ongoing leak. Feed status sets confidence (live 0.85 / stale 0.40 / offline 0.25 / none 0.50) and **freezes** pressure inputs at `last_live_at`. | stress score, pressure sub-score, feed status, frozen_at |
| **R3 Citizen reports** (`roles/reports.py`) | citizen_reports, gazetteer, polygons | Unicode NFC; Bangla digits normalised; chandrabindu stripped (বেড়িবাঁধ = বেড়িবাধ). Script and **Banglish** detection fixes wrong language labels. BN/EN/Banglish intent lexicon (no water, low pressure, leak, waterlogging, quality, vague) with **negation** ("জলাবদ্ধতা না" = not waterlogging, "no leak"). Location from hint, then gazetteer alias, **DMA names from dma_master**, and **landmarks learned from hinted reports** (only when every hinted report agrees on one DMA) (Bangla aliases allow suffixes such as বেড়িবাধে), then lat/lon polygon or nearest centroid within 1 km. **Area words that span several DMAs (for example "Mirpur") are flagged, not guessed.** **NLP models (`app/nlp/`), see below:** intent ensemble, fuzzy phonetic gazetteer (after exact match and before polygons), cross-script dedup. The lexicon is kept as a fallback if the model fails. | corroboration score = Σ over clusters of channel credibility (social 0.5, other channels 1.0) × intent weight × recency; confidence capped at 0.5 when weight is >60% social |
| **R4 Impact ranker** (`roles/impact.py`) | critical_sites, dma_master, metrics, work_orders | Multi-criteria score: 0.35 critical sites (hospital 1.0 / clinic 0.8 / school 0.6, ×1.5 within 400 m of a report or the centroid) + 0.20 population + 0.30 excess loss volume + 0.15 SLA urgency | impact score |

## Report NLP models (`app/nlp/`)

**Script-independent views (`text.py`).** Each report is mapped to two views that do not depend on the
script it was typed in:
* a **phonetic consonant skeleton**: Bangla is romanised with a fixed table, then both scripts are
  folded (aspirates, sibilants, z/j, v/b, ph/f, doubled letters; vowels dropped except word-initial).
  So `ধানমন্ডি`, `Dhanmondi`, `Danmondi` → one key; `বেড়িবাঁধ`, `beribad` → one key.
* **concept tokens**: about 18 claim concepts (WATER, LOW, PRESSURE, LEAK, PIPE, FLOOD, DIRTY, BILL ...)
  seeded in three scripts. **Negation binds to the concept it negates** (`X__NEG`): English negators
  bind to the right, Bangla/Banglish ones (না, নেই, nai, na) to the left. So "flood na, pani nai" is
  `FLOOD__NEG WATER__NEG`. Place-name tokens from the pack's gazetteer become `LOC`, so the model does
  not learn place names as intents.

**Intent model (`intent.py`).** Multi-label: one `LogisticRegression(C=4, class_weight=balanced)` per
intent on `[word TF-IDF over concept tokens + adjacent pairs | char_wb 2-4-gram TF-IDF over the
skeleton]`. There are no labelled reports, so it is trained by **weak supervision**: about 115 templates
in three scripts, filled with the **current pack's own gazetteer names** and spelling noise (822
documents). It retrains in ~0.3 s when the gazetteer changes. Final intents are an ensemble with the
lexicon: noisy-OR (lexicon precision 0.85), threshold 0.5, and a lexicon negation veto. If the model
fails, the role falls back to the lexicon and says so (`nlp_method`).

**Fuzzy phonetic gazetteer (`geo.py`).** Exact skeleton match first, then char TF-IDF cosine
≥ 0.78 with a margin of 0.08 over the second-best DMA. Below that the report stays unlocated; area words
that span several DMAs are never guessed.

**Dedup (`dedup.py`): reposts vs independent witnesses.** Two reports are the same witness if one
says `duplicate_of`, if their native text similarity is ≥ 0.6, if their **skeletons** are ≥ 0.7
similar with a compatible claim (a transliterated repost), or if they are social posts of the same
claim within 45 min. The same claim in different words from another channel stays an **independent
witness**. Window 2 h, sliding.

Measured on hand-labelled challenge sets that were never used for training (`app/nlp/eval_set.py`):
intent exact-match **0.55 → 0.97** (lexicon → ensemble, n = 38), landmarks **4/15 → 15/15**
(exact → fuzzy), dedup pairs 3/3.

## Differential diagnosis (`app/diagnosis.py`)

```
log P(h | E) = log prior(h) + Σ_e  w_e · f_e · s_e · L_e[h]          then  P ← 0.95·P + 0.05·prior
```
* `L_e[h]`: log-likelihood ratio of fact e under hypothesis h vs normal (table `EVIDENCE`, nats).
* `s_e`: strength of the fact (e.g. the demand rise scales from 0.5 at +5 % to 1.0 at +10 %).
* `f_e`: **reliability of the role that produced it** (its own confidence / its normal maximum).
  Stale, late or offline data counts less; one mechanism covers all three.
* `w_e`: **correlated-evidence discount**. Facts from the same source (night flow, apparent loss, CUSUM
  and IsolationForest all come from one meter) count 1, 1/2, 1/3 ... per hypothesis and direction.
* the 5 % mix with the prior is a misspecification floor: nothing is ever shown above ~95 %.

| Hypothesis | Prior | Main evidence for | Main evidence against |
|---|---|---|---|
| leak | 0.06 | unexplained night flow (+3.0), apparent-loss widening (+2.0), pressure dip, CUSUM drift | flat night flow (−1.5), recent repair (−3.0), billing signature |
| billing artifact | 0.03 | billing signature (+4.5), `billing_batch` flag | demand rise, loss widening |
| demand surge | 0.04 | consumption and inflow rising together (+4.0), pressure dip during demand | flat consumption (−1.5) |
| sensor fault | 0.03 | feed offline (+1.5) / stale (+1.0), late or stale metrics | |
| supply interruption | 0.02 | no-water / low-pressure reports (+2.5 per independent witness), pressure dip | normal pressure, no reports |
| rumour | 0.02 | viral repetition (+2.0), reports with flat meters | independent channels (−1.5), no reports (−4.0) |
| normal | 0.80 | (reference) | |

Outputs: posterior, **certainty** = 1 − normalised entropy, the evidence **ledger** (which fact pushed
which hypothesis by how many nats), a **verification plan** ranked by expected utility (table
`UTILITY`, e.g. an acoustic survey is worth +10 if it is a leak and −3 if it is a demand surge) with the
expected information gain of each check, and `agrees_with_policy`. The weights are documented
engineering judgement, not fitted; one was corrected after validation (`demand_rise` 3.0 → 4.0: at 3.0
a fully confirmed surge only cancelled the prior odds and could never lead).

## Crew assignment (`app/dispatch.py`)
Jobs that need a crew are matched to available crew slots (on shift, capacity minus human-committed
jobs) with the **Hungarian algorithm** (`scipy.optimize.linear_sum_assignment`), maximising
Σ priority × relevance × skill fit × zone factor. Relevance = 0.5 + 0.5·P(hypotheses this crew can
confirm), taken from the diagnosis. The value of the old rank-order greedy plan is reported next to it.
On the starter pack the two plans coincide; `tests/test_diagnosis.py` shows a case where the optimum
serves a job greedy would leave waiting.

## Fusion policy (`app/fusion.py`, `fusion-policy-1.5.0`)

```
evidence   = Σ w_i·c_i·s_i / Σ w_i·c_i         w = temporal .40, hydraulic .25, reports .35
priority   = 100 · (0.72·evidence + 0.28·impact)
confidence = (Σ w_i·c_i / Σ w_i) · agreement   then capped by the rules below
```

| Rule | Trigger | Effect |
|---|---|---|
| **P1 reports_vs_scada** | (reports ≥0.35 **or** ≥5 raw reports in 6 h, even if they dedup to one viral cluster) while temporal <0.3 and pressure <0.35 | mode `verification_first`; **hydraulic confidence ×0.5**; cap 0.55; next step: verify before any dispatch |
| **P2 billing_artifact** | consumption up with inflow flat / negative apparent loss / `billing_batch` flag | mode `artifact_review`; loss evidence ×0.3; priority ×0.6; cap 0.60; next step: meter audit / DMA review |
| **P3 degraded_feed** | pressure feed stale/offline, or metrics flagged stale (flag-only overlay **or** a CSV row that arrives flagged `stale`) | mode `degraded`; cap 0.50 (offline 0.40); pressure inputs frozen at last live time; timestamps shown |
| **P4 multi_cause** | demand surge **and** leak signature | narrative names both causes; confidence ×0.9 |
| **P5 corroboration** | temporal ≥0.45 and (reports ≥0.3 or pressure ≥0.35) | evidence +0.12, confidence +0.08 |
| **P6 role_missing** | any role raised an error | fuse the remaining roles (weights renormalised); cap 0.65; gap shown in UI and `/ready` |
| **P7 review gate** | confidence <0.60 or any rule above | `review_required=true`. Assigning a crew then needs `evidence_reviewed=true` from a named human. **Nothing is ever auto-dispatched.** |
| **P8 late_data** | latest daily metrics >36 h older than the platform clock | cap 0.60; `review_required`; `metrics_observed_at` and `late_hours` shown; UI banner + badge |
| **P9 cause_ambiguous** | the diagnosis cannot separate two non-normal causes (both ≥ 0.25, gap < 0.15) | `review_required`, reason "Cause ambiguous: X vs Y". Separately, if the decision model's expected-utility step differs from the policy's, both are shown to the human (the policy keeps the last word) |
| **Fallback** | fusion unavailable, or all evidence roles down | transparent rules: 50·night-flow % + 25·open leak WO + 25·reports; confidence 0.3; every item needs manual review |

Every item carries a `policy_trace` that lists exactly which rules fired, its `diagnosis`, and an
`alternatives` table built from the posterior (probability plus the evidence for and against each).

## Resilience

| Condition | Behaviour | How to demo |
|---|---|---|
| Role unavailable | Fuse the remaining roles, cap confidence, show the role as DOWN | System tab → *Break* `reports` |
| Model/fusion service unavailable | Fallback rule ranker plus a manual-review flag on every item; red banner | *Break* `fusion` |
| DB unavailable | 3 retries with backoff, then the last good snapshot is served read-only; case actions return 503 | *Break* `db` |
| Invalid ingest | Reject and log, counted in metrics | Startup run of `invalid_ingest.csv`, or upload it |
| Stale/offline feed | Per-DMA degraded mode | Scenario C |
| Low confidence | `review_required`; assign blocked until a human confirms review | Scenario B |

## Observability
* `/health` (liveness), `/ready` (DB, every role, ingest status, degraded DMAs, active faults).
* `/metrics` in Prometheus text format: request rate and latency histograms per route, ingest
  accepted/rejected by reason, role runs/latency/up, fusion mode, per-DMA priority, confidence and
  degraded flag, review-required count, case transitions, DB errors, cache serves.
* JSON logs on stdout and in `logs/app.log`. PII is redacted: report text is never logged, phone
  numbers and emails are masked, coordinates are rounded. Fusion recomputes (with rank changes),
  ingests, scenarios and case transitions are logged, and they are also written to the `events` and
  `audit` tables.
* Grafana dashboard provisioned with `docker compose --profile observability up`.

## Generalisation to a different data pack
The final may use another pack with the same schemas. Nothing in `app/` refers to a specific DMA, crew,
work order or date; `tests/test_generalisation.py` builds a different pack (new ids, zones, dates and
scales; CRLF/BOM; reordered and extra columns; a DMA without inflow; a row already flagged stale; a
landmark missing from the gazetteer; renamed scenario files; an extra scenario; missing optional files)
and checks the behaviour end to end.

| Variation | Handling |
|---|---|
| Different DMAs / zones / dates / magnitudes | every baseline is the DMA's **own**; the clock is data-driven; population is scaled to the pack's largest DMA |
| Long real history | no synthetic rows once a DMA has 31 clean real days |
| `inflow_kl` missing | temporal role runs on night flow + consumption; apparent loss marked unavailable, confidence ×0.8 |
| Row arrives flagged `stale` | per-DMA degraded mode (P3), same as a Scenario-C overlay |
| Landmark not in gazetteer | DMA names and landmarks learned from hinted reports; still-ambiguous area words are flagged |
| Scenario folders / file names differ | any `scenario_<letter>_<slug>/` is discovered; each file is classified by name, then by CSV header vs the schemas (`required` ⊆ header); JSON by its keys; unknown files are skipped and reported |
| Optional files missing (crews, sites, gazetteer, geojson, invalid_ingest) | start-up continues and lists them in `/api/status → bootstrap.missing_optional_files`; only `dma_master` and `dma_metrics` are required |
| MultiPolygon / broken GeoJSON features | largest part used; bad features skipped and logged |

## Design decisions and limits
* **Single process with SQLite**, so a clean machine can run it with one command. The queue is a
  snapshot recomputed only on change (~100-250 ms), which keeps reads fast. Scaling out would mean
  Postgres, a worker queue for role runs and Redis for the snapshot.
* Simulation time (`as_of`) is driven by the data, not the wall clock. Audit rows record both.
* Weights and likelihood ratios are hand-set and documented. `scripts/validate.py` checks detector and
  diagnosis behaviour, including calibration. Every closed case is a label (resolution code), so with
  real outcomes the `EVIDENCE` table can be fitted, for example a multinomial logistic regression on
  ledger features of investigated cases, and the intent model can be retrained on confirmed reports.
