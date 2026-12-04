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
  CTX --> T & HY & R & I
  T & HY & R & I --> F[Fusion policy P1-P8]
  F -->|fusion down| FB[Fallback rule ranker]
  F --> D[Crew-capacity dispatch suggestion]
  D --> X[EN card + Bangla alert]
  X --> Q[Ranked queue snapshot]
  Q --> UI[Operator UI: queue, map, evidence, cases]
  UI -->|assign/ack/escalate/close| C[Cases + audit]
  C --> DB
  Q --> M[/metrics, /ready, JSON logs, event log/]
  M --> P[Prometheus/Grafana]
```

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
5. **Dispatch** suggests crews under the shift and capacity limits in `crews.csv`. These are
   suggestions only.
6. **Explanations** (an English card and a Bangla alert) are templates filled only from role output
   fields. Nothing is generated freely and no reading is invented.
7. **Cases** are opened for DMAs that need attention (priority ≥30 or a risk pattern). Humans own
   every transition after that. The result is cached as an in-memory snapshot and also persisted, and
   it is recomputed only when data changes. That is why reads are fast under load.

## Intelligence roles

| Role | Inputs | Technique | Output used by fusion |
|---|---|---|---|
| **R1 Temporal / NRW anomaly** (`roles/temporal.py`) | dma_metrics (+ flag overlays) | Robust z (median/MAD) against the DMA's **own** 28-day baseline, ending 3 days before the latest reading so a slow onset doesn't contaminate it. One-sided CUSUM on night flow (drift and onset date). 7-day slope. **IsolationForest** trained on all DMAs' baseline feature vectors gives a rarity percentile. Rule classifiers: night-flow uplift, apparent-loss widening, **billing artifact** (consumption up, inflow flat, apparent loss negative), **demand surge** (consumption and inflow up together). **Freshness:** latest reading more than 36 h behind the platform clock = late. **No inflow** (optional in the schema): night flow and consumption only, apparent loss reported as unavailable. | leak score, confidence (baseline length, quality flags, stale overlay or stale CSV flag, lateness, missing inflow), NRW band in kL/day (apparent-loss excess and night-flow excess ×24) |
| **R2 Hydraulic / stress** (`roles/hydraulic.py`) | pressure_events, sensor status, work_orders, metrics | Severity weight plus depth below a 200 kPa service target, with exponential recency decay. Pressure vs demand: a dip with normal demand gets +0.1; a dip during a surge is scaled ×0.7. WO age and SLA urgency, weighted by type. Feed status sets confidence (live 0.85 / stale 0.40 / offline 0.25 / none 0.50) and **freezes** pressure inputs at `last_live_at`. | stress score, pressure sub-score, feed status, frozen_at |
| **R3 Citizen reports** (`roles/reports.py`) | citizen_reports, gazetteer, polygons | Unicode NFC; Bangla digits normalised; chandrabindu stripped (বেড়িবাঁধ = বেড়িবাধ). Script and **Banglish** detection fixes wrong language labels. BN/EN/Banglish intent lexicon (no water, low pressure, leak, waterlogging, quality, vague) with **negation** ("জলাবদ্ধতা না" = not waterlogging, "no leak"). Location from hint, then gazetteer alias, **DMA names from dma_master**, and **landmarks learned from hinted reports** (only when every hinted report agrees on one DMA) (Bangla aliases allow suffixes such as বেড়িবাধে), then lat/lon polygon or nearest centroid within 1 km. **Area words that span several DMAs (for example "Mirpur") are flagged, not guessed.** Dedup: explicit `duplicate_of`, plus **char 2-4-gram TF-IDF cosine ≥0.6** within 2 h, plus collapsing social reposts of the same claim in the same DMA within 45 min. | corroboration score = Σ over clusters of channel credibility (social 0.5, other channels 1.0) × intent weight × recency; confidence capped at 0.5 when weight is >60% social |
| **R4 Impact ranker** (`roles/impact.py`) | critical_sites, dma_master, metrics, work_orders | Multi-criteria score: 0.35 critical sites (hospital 1.0 / clinic 0.8 / school 0.6, ×1.5 within 400 m of a report or the centroid) + 0.20 population + 0.30 excess loss volume + 0.15 SLA urgency | impact score |

## Fusion policy (`app/fusion.py`, `fusion-policy-1.4.0`)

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
| **Fallback** | fusion unavailable, or all evidence roles down | transparent rules: 50·night-flow % + 25·open leak WO + 25·reports; confidence 0.3; every item needs manual review |

Every item carries a `policy_trace` that lists exactly which rules fired, and an `alternatives` table
(leak, billing artifact, demand surge, sensor fault, viral posts, supply interruption) with the support
for each.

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
* Weights are hand-set and documented. `scripts/validate.py` checks detector behaviour. With real
  labelled outcomes, the fusion weights could be fitted (for example logistic regression on
  investigated cases).
