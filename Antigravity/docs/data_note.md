# Data Note — Baseline Extension, Quirks Handling & Limitations

## 1. Deterministic 28-Day History Extension (`scripts/extend_history.py`)

- **Input:** `Data_Pack/samples/dma_metrics.csv` (17 rows across 8 DMAs; 3 DMAs have 4 days, 5 DMAs have only 1 day). Never modified in place.
- **Output:** `backend/data/dma_metrics_extended.csv` (**256 rows** across 8 DMAs, aligned `2025-10-31T00:00:00Z` .. `2025-12-01T00:00:00Z`: **17 untouched original rows** + **239 synthetic baseline rows**).
- **Provenance Flag:** Every row carries `is_synthetic_extension` (`false` for verbatim original rows, `true` for generated baseline rows).
- **Determinism:** Uses SHA-256 per-DMA seeded PRNG (`seed=20260412`) with Python stdlib only, guaranteeing byte-for-byte identical output across platforms (SHA-256 `eee1f11f61192341...`).
- **Physical Invariants Enforced:** Non-negative metrics, positive steady apparent loss, mild Dhaka weekend (Fri/Sat) seasonality, and `night_flow_kl_h < inflow_kl / 24.0` on every row.

## 2. Strict Isolation of `ground_truth_tag`

- `ground_truth_tag` is stored in SQLite solely for offline validation and is **never** read by `scripts/extend_history.py` or any production intelligence role.
- All production code queries metrics exclusively through `fetch_production_metrics()` in `backend/app/services/ingest.py`, whose SQL `SELECT` explicitly excludes `ground_truth_tag`.
- Verified by unit tests in `backend/tests/test_ingest_and_scenarios.py`, `test_intelligence.py`, and `test_api.py`.

## 3. Data Quirks Handled by the Ingest Pipeline

| Quirk Observed (`docs/data_quirks.md`) | Handling in `backend/app/services/ingest.py` & `models/schemas.py` |
| --- | --- |
| Literal `"null"` in `work_orders.csv` (`assignee_role`) vs `""` elsewhere | `normalize_nullable()` maps both `""` and case-insensitive `"null"` to `None`. |
| Pipe-separated CSV `data_quality_flags` & `aliases` vs JSON arrays | `parse_pipe_list()` normalizes into validated JSON arrays stored in SQLite. |
| Intraday metric overlay in Scenario B (`2025-12-01T18:00:00Z`) | `dma_metrics` uses `PRIMARY KEY (dma_id, ts)` so intraday rows never clobber `00:00:00Z` daily rows. |
| Flag-only overlay in Scenario C (`pressure_feed_status.json`) | Updates `data_quality_flags` and `overlay_applied_at` on the latest row while preserving original values and `ts`. |
| Partial JSON patch in Scenario E (`work_order_update.json`) | Merges only supplied fields into `WO-8831`, preserving `assignee_role` and appending a `case_audit_log` entry. |
| 6 malformed rows in `invalid_ingest.csv` | Rejected cleanly by Pydantic v2 + FK checks, logged to `ingest_errors` + structured logs without crashing. |
| Multilingual / Banglish reports & Bangla negation (`RPT-B-0006`) | Gazetteer alias + fuzzy matching, ambiguity guard for bare `"Mirpur"`, Unicode-safe negation rules. |

## 4. Honest Limitations

- **Synthetic Data & Baseline:** All `Data_Pack` records and the 28-day history extension are synthetic; real utility deployments require calibrated historical SCADA/AMI archives.
- **Partial Polygon Coverage:** `Data_Pack/samples/dma_boundaries.geojson` includes polygons for only **2 of 8 DMAs** (`DMA-GUL-014`, `DMA-MDP-007`); the remaining 6 DMAs render as centroid circle markers on the Operations Map.
- **Partial Sensor Coverage:** Only 3 of 8 DMAs have pressure sensors listed in `pressure_events.csv` / `pressure_feed_status`; other DMAs are labeled `no_sensor`.
- **`holdout_injection.csv`:** Contains only 5 columns (`dma_id,ts,night_flow_kl_h,ground_truth_tag,notes_for_team_validation`) and is treated strictly as an offline validation fixture, not a full schema-compliant ingest file.
