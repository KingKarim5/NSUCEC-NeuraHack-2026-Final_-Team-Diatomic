# System Architecture — Water Loss & Leak Prioritization Command Platform

## End-to-End Architecture

```mermaid
flowchart LR
    DP["Data_Pack (Samples & Scenarios A-E)"] --> ING["Strict Ingest Engine (Pydantic v2 + FK Checks)"]
    EXT["scripts/extend_history.py (28d Baseline)"] --> ING
    ING -->|Valid Rows| DB[("SQLite WAL DB (12 Tables)")]
    ING -->|Rejected Rows| ERR["ingest_errors + Structured Logs"]

    DB -->|fetch_production_metrics (no ground_truth_tag)| R1["Role 1: Temporal / NRW (Z-score + CUSUM)"]
    DB --> R2["Role 2: Hydraulic Stress & Feed Health"]
    DB --> R3["Role 3: Citizen Reports NLP (Gazetteer + Dedup + Negation)"]
    DB --> R4["Role 4: Impact Ranker (NRW Band, Critical Sites, SLA, Crews)"]

    R1 --> FUS["Mandatory Fusion Policy & Fallback Orchestrator"]
    R2 --> FUS
    R3 --> FUS
    R4 --> FUS

    FUS --> EXP["Explainability & Grounded Bangla Alert"]
    EXP --> API["FastAPI REST API (/api/queue, /dmas, /map, /cases, /scenarios, /resilience)"]
    DB --> API
    API --> UI["Operator Command Center (React + Tailwind + Leaflet)"]
    API --> OBS["Observability (/health, /metrics, Audit Trail)"]
```

## 4 Intelligence Roles (CPU-Only, Deterministic)

1. **Role 1 — Temporal / NRW Anomaly (`backend/app/services/intelligence/temporal.py`):**
   - Builds each DMA's 28-day baseline mean/std for `night_flow_kl_h`, `apparent_loss = inflow_kl - metered_consumption_kl`, and `metered_consumption_kl` strictly via `fetch_production_metrics()` (never reading `ground_truth_tag`).
   - Computes rolling z-scores and 7-day one-sided upper CUSUM drift.
   - Detects **billing artifacts** (`billing_batch` flag or negative apparent loss with flat night flow -> `billing_artifact`, score `0.0`).
   - Detects **combined stress** (`multi_cause_heat_and_leak` when metered consumption surges while night flow/loss are simultaneously elevated -> preserves full physical leak score).
2. **Role 2 — Hydraulic / Operational Stress (`backend/app/services/intelligence/hydraulic.py`):**
   - Scores active/ongoing `pressure_events` (`ts_end IS NULL` receives extra weight) and open `work_orders` age/SLA urgency (closed WOs contribute zero open stress).
   - Reads `pressure_feed_status` (`live`, `stale`, `offline`, `last_live_at`, `global_ingest_status`) and metric `data_quality_flags` (`stale`, `estimated`) + `overlay_applied_at`.
3. **Role 3 — Citizen Reports NLP & Clustering (`backend/app/services/intelligence/reports_nlp.py`):**
   - Maps reports missing `dma_id_hint` via `landmark_gazetteer` Bangla/English/Banglish aliases + fuzzy matching; flags ambiguous locations (e.g., bare `"Mirpur"`) for review rather than guessing.
   - Handles Unicode-safe Bangla/English negation (e.g., `RPT-B-0006`: `"জলাবদ্ধতা না পানি নেই"` -> `no_water_low_pressure`, not `waterlogging`).
   - Deduplicates via Union-Find using `duplicate_of` + 60-minute text/time similarity, emitting `raw_report_count`, `deduped_cluster_count`, `duplicate_ratio`, and `report_flood` vs `multi_source_cluster`.
4. **Role 4 — Impact Ranker (`backend/app/services/intelligence/ranker.py`):**
   - Computes excess NRW loss band (`kL/day`), critical site proximity weights (hospitals, clinics, schools), SLA urgency, population factor, and live crew capacity (`CREW-N1`, `max_jobs_per_shift=2`).

## Mandatory Fusion Policy & Degraded / Fallback Behavior

- **Scenario A (Billing Spike):** Classified as `billing_batch_artifact`; leak dispatch suppressed (`fusion_score <= 0.12`).
- **Scenario B (Report Flood + Flat Metrics):** Classified as `report_driven_verification_first`; confidence capped at `<= 0.48` (`medium`), `review_required=True`, explicit conflict noted between burst reports and flat night flow.
- **Scenario C (Stale / Offline Pressure Feed):** Per-DMA `degraded_mode=True` (`DMA-GUL-014` stale, `DMA-MDP-007` offline), confidence capped at `<= 0.44` (`low`), `last_live_at` and `overlay_applied_at` surfaced, high-certainty wording forbidden, while `DMA-DHN-003` stays `live`.
- **Scenario D (Combined Stress):** Preserves Rank #1 physical leak priority on `DMA-MDP-007` with `multi_cause_heat_and_leak` explanation.
- **Scenario E (Case Closure):** Partial JSON merge into `WO-8831` preserves `assignee_role`, writes `case_audit_log`, and normalizes `DMA-GUL-014` to `post_repair_monitoring`.
- **Fallback Mode (`fallback.py`):** Any role disabled via `POST /api/resilience/toggle-role` or raising an exception is caught cleanly; surviving role weights re-normalize, `missing_roles` is surfaced, `review_required=True`, and confidence is capped.
