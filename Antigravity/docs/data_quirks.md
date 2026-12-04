# Data_Pack Quirks & Ingest Guardrails

Summary of quirks discovered in `Data_Pack/samples/` and `Data_Pack/scenarios/` prior to building the ingest pipeline.

## 1. Uneven & Short Baseline History (`samples/dma_metrics.csv`)
- 8 DMAs exist in `dma_master.csv`, but `dma_metrics.csv` has only **17 rows**:
  - `DMA-GUL-014`, `DMA-DHN-003`, `DMA-MDP-007`: 4 days (`2025-11-28` to `2025-12-01`).
  - `DMA-JTR-002`, `DMA-UTT-011`, `DMA-BRD-005`, `DMA-MOT-012`, `DMA-MDP-019`: 1 day (`2025-12-01`).
- `DMA-GUL-014` is already ramping across Nov 28–Dec 1 (`night_flow_kl_h`: 18.2 -> 19.1 -> 19.8 -> 21.5; apparent loss: 35 -> 42 -> 55 -> 72), so Nov 28 is its cleanest baseline anchor.
- `DMA-MDP-007` transitions from normal (Nov 28) -> `heat_demand_surge` (Nov 29) -> `physical_leak_onset` (Nov 30–Dec 1).
- `DMA-DHN-003` has a `billing_batch` artifact on Nov 30 (`metered=520.8 > inflow=391.5`, apparent loss `-129.3`, flat `night_flow=12.5`).
- `ground_truth_tag` is for offline validation only and must **never** be fed into production inference.

## 2. Inconsistent Null Encodings & Optional Columns
- `samples/work_orders.csv` encodes null `assignee_role` as the literal string `"null"` (`WO-9100`, `WO-9155`), whereas other CSVs use empty strings `""` (`parent_dma_id`, `ts_end`, `lat`, `lon`, `dma_id_hint`, `duplicate_of`).
- `work_orders.csv` omits optional schema columns (`closed_at`, `resolution_code`, `notes`) that appear later in Scenario E's partial JSON update.

## 3. Pipe-Separated CSV Fields vs JSON Arrays
- `data_quality_flags` is a pipe-separated string in CSV (`ok`, `billing_batch`, `stale|estimated`) but a JSON array in schemas and Scenario C (`["stale", "estimated"]`).
- `landmark_gazetteer.csv` stores `aliases` as pipe-separated multilingual strings (Bangla, English, Banglish, diacritic/hyphen variants). Ambiguous tokens like `"Mirpur"` alone are intentionally excluded and must be flagged for review rather than guessed.

## 4. Citizen Reports: Multilingual / Banglish, Duplicates & Missing Location (`samples/citizen_reports.csv`, Scenario B)
- Banglish text (`RPT-1010`, `RPT-1020`) is tagged `language=en`; pure Bangla (`RPT-1003`) is tagged `language=mixed`.
- `RPT-1003` has missing `lat`/`lon` and `duplicate_of=RPT-1001`.
- Scenario B (`citizen_reports_burst.csv`) has 10 reports in 18 minutes for `DMA-DHN-003`:
  - 4 are explicitly marked `duplicate_of=RPT-B-0001`.
  - 3 (`RPT-B-0005`, `RPT-B-0007`, `RPT-B-0009`) have missing `dma_id_hint` AND missing `lat`/`lon` (must resolve via `landmark` / gazetteer).
  - `RPT-B-0006` (`ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই`) contains a negation ("not waterlogging, no water").

## 5. Partial Geospatial & Sensor Coverage
- `dma_boundaries.geojson` only contains polygons for **2 of 8 DMAs** (`DMA-GUL-014`, `DMA-MDP-007`). The remaining 6 DMAs only have centroids in `dma_master.csv`.
- `pressure_events.csv` only covers 3 DMAs (`DMA-GUL-014`, `DMA-MDP-007`, `DMA-DHN-003`), and `PE-4401` has an open/empty `ts_end`.
- `critical_sites.csv` only covers 4 DMAs.
- Synthetic `zone_code` values (e.g., `GUL` for Mohammadpur Beribadh, `BRD` for Johnson Road) do not map to real neighborhood abbreviations.

## 6. Validation & Self-Test Files (`invalid_ingest.csv`, `holdout_injection.csv`)
- `invalid_ingest.csv` exercises 6 required rejection cases: negative `metered_consumption_kl`, invalid timestamp, unknown `dma_id` (`DMA-XXX-999`), invalid `data_quality_flags` enum (`unknown_flag`), non-numeric `metered_consumption_kl` (`abc`), and empty `dma_id`.
- `holdout_injection.csv` is an abbreviated 5-column test file (`dma_id,ts,night_flow_kl_h,ground_truth_tag,notes_for_team_validation`) missing `metered_consumption_kl`, `inflow_kl`, and `data_quality_flags`.

## 7. Scenario A–E Behavioral Quirks
- **Scenario A (Billing Spike)**: `DMA-JTR-002` `2025-12-02T00:00:00Z` has negative apparent loss (`-150.0 kL`), flat night flow (`14.1`), and `billing_batch` flag. Must not escalate as a leak.
- **Scenario B (Report Flood)**: Mixes a 10-report burst with an **intraday** metric row (`2025-12-01T18:00:00Z`) for `DMA-DHN-003` carrying the same day's normal night flow (`12.4`). Storage must key on full `(dma_id, ts)` without clobbering `00:00:00Z` daily rows.
- **Scenario C (Stale Pressure)**: `pressure_feed_status.json` `dma_metric_overlay` contains **flags only, no metric numbers**. Must keep last known metric values + timestamps, attach `stale`/`estimated` flags, update sensor statuses (`stale`/`offline`), mark global ingest `degraded`, and reduce confidence.
- **Scenario D (Combined Stress)**: `DMA-MDP-007` layers a `heat_demand_surge` (`2025-12-03`: `598/24.3/765`) on top of an **already-active physical leak** (`night_flow=24.3` vs `15.0` baseline). Must NOT suppress the active leak!
- **Scenario E (Case Closure)**: Partial JSON merge into `WO-8831` (preserve `assignee_role` and log audit history) paired with normalizing metrics for `DMA-GUL-014` (`707.0 / 18.9 / 745.0`).
- **Crews (`crews.csv`)**: Night shift spans UTC midnight (`16:00Z`–`02:00Z`; local is UTC+6). Only `CREW-N1` is `available` (`max_jobs_per_shift=2`); `CREW-N2` is `busy`; day crews are `off_shift`.
