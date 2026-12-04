# Work Summary — Water Loss & Leak Prioritization Command Platform

**Project:** NeuraHack 2026 — Water Loss & Leak Prioritization Command Platform (Team Diatomic)  
**Location:** `Antigravity/`  
**Stack:** Python 3.13, FastAPI, SQLite (WAL mode), Pydantic v2, React 18, Vite, Tailwind CSS, Leaflet, Lucide Icons, Docker + Nginx

---

## 1. What Was Built (End-to-End Overview)

We built a complete, reproducible, operator-ready Water Loss (NRW) & Leak Prioritization Command Platform across six structured engineering phases plus final pre-push & tie-breaker hardening:

1. **Data Exploration, Monorepo Setup & 28-Day Deterministic Baseline (`scripts/extend_history.py`)**
2. **SQLite Schema, Strict Ingest Engine & Scenario Replay A–E (`backend/app/db.py`, `models/schemas.py`, `services/ingest.py`, `services/scenarios.py`)**
3. **4-Role CPU-Only Intelligence Pipeline, Mandatory Fusion Policy, Fallback Ranker & Grounded Bangla Explainer (`backend/app/services/intelligence/`)**
4. **FastAPI REST API, Case Workflow, Immutable Audit Trail, Live Resilience Toggle & Observability (`backend/app/main.py`, `routers/`, `services/runtime.py`)**
5. **Operator Command Center UI with Interactive Leaflet Map & Live Scenario Controls (`frontend/src/`)**
6. **Reproducible Docker Deployment, Load Testing, Judge Documentation & Final Hardening (`docker-compose.yml`, `scripts/load_test.py`, `docs/`)**

---

## 2. How Each Component Was Built

### Phase 1 — Data Pack Extraction, Quirks Audit & History Extension
- Extracted `Data_Pack.zip` into `Antigravity/Data_Pack/` (filtering out `__MACOSX/` and `._*` AppleDouble artifacts) and audited all 10 JSON schemas, 11 sample files, and Scenarios A–E, documenting every anomaly in `docs/data_quirks.md`.
- Built `scripts/extend_history.py` using Python stdlib + SHA-256 per-DMA seeded PRNG (`seed=20260412`) to extend `Data_Pack/samples/dma_metrics.csv` (17 rows) into `backend/data/dma_metrics_extended.csv` (**256 rows**, aligned `2025-10-31T00:00:00Z` to `2025-12-01T00:00:00Z` across all 8 DMAs).
- Kept all 17 original rows verbatim (`is_synthetic_extension=false`), labeled all 239 generated baseline rows (`is_synthetic_extension=true`), enforced physical invariants (`night_flow_kl_h < inflow_kl / 24`, steady positive apparent loss, Dhaka Fri/Sat seasonality), and never read `ground_truth_tag`.

### Phase 2 — SQLite Schema, Strict Ingest Engine & Scenario Replay
- Designed a 12-table SQLite WAL schema in `backend/app/db.py`: `dma_master`, `dma_metrics` (with `PRIMARY KEY (dma_id, ts)` so Scenario B's intraday `18:00:00Z` check never overwrites `00:00:00Z` daily rows, plus `overlay_applied_at` for Scenario C), `citizen_reports`, `work_orders`, `pressure_events`, `critical_sites`, `crews`, `landmark_gazetteer`, `pressure_feed_status`, `cases`, `case_audit_log`, and `ingest_errors`.
- Implemented strict Pydantic v2 validation models (`backend/app/models/schemas.py`) matching all 10 `Data_Pack/schemas/*.schema.json` specs:
  - Normalizes pipe-separated CSV tokens (`data_quality_flags`, `aliases`) into JSON arrays.
  - Normalizes both empty strings `""` and literal `"null"` (found in `work_orders.csv`) to `None`.
  - Rejects and logs all 6 malformed rows in `Data_Pack/samples/invalid_ingest.csv` into `ingest_errors` + structured logs without crashing.
- Isolated `ground_truth_tag` via `fetch_production_metrics()` whose SQL `SELECT` explicitly excludes it.
- Built `reset_to_baseline()` (auto-running `scripts/extend_history.py` if needed) and `replay_scenario()` (`backend/app/services/scenarios.py` + `scripts/replay_scenario.py`) supporting `reset`, Scenarios `a`–`e`, and `invalid_ingest`.

### Phase 3 — 4-Role Intelligence Pipeline, Fusion Policy, Fallback & Explainer
Built CPU-only, deterministic intelligence modules under `backend/app/services/intelligence/`:
- **Role 1 (`temporal.py`):** Computes 28-day baseline mean/std, rolling z-scores, and 7-day upper CUSUM for night flow and apparent loss. Detects **Scenario A** billing artifacts (`billing_batch` or negative apparent loss with flat night flow → score `0.0`) and **Scenario D** combined stress (`multi_cause_heat_and_leak` when metered consumption surges while night flow stays elevated → preserves leak priority).
- **Role 2 (`hydraulic.py`):** Scores active/ongoing `pressure_events` (`ts_end IS NULL`), open `work_orders` age/SLA urgency (closed WOs contribute zero open stress), and per-DMA sensor health (`live`/`stale`/`offline`, `last_live_at`, `overlay_applied_at`).
- **Role 3 (`reports_nlp.py`):** Maps reports missing `dma_id_hint` using `landmark_gazetteer` multilingual aliases (Bangla, English, Banglish) + fuzzy matching, flags ambiguous bare `"Mirpur"` for review instead of guessing, handles Unicode-safe Bangla/English negation (`RPT-B-0006`: `"জলাবদ্ধতা না পানি নেই"` → `no_water_low_pressure`, not `waterlogging`), and deduplicates via Union-Find (`duplicate_of` + 60-minute text/time similarity).
- **Role 4 (`ranker.py`):** Computes NRW excess loss bands (`kL/day`), critical-site weights (hospitals/clinics/schools), SLA urgency, population factor, and shift crew capacity (`CREW-N1`, `max_jobs_per_shift=2`).
- **Fusion & Fallback (`fusion.py`, `fallback.py`):** Resolves cross-role conflicts explicitly (Scenario B `report_driven_verification_first` with capped confidence & `review_required=True`; Scenario C per-DMA `degraded_mode=True` with `low` confidence & `last_live_at` caveats; Scenario E `post_repair_monitoring`). When any role is disabled or throws an error, re-normalizes surviving role weights, surfaces `missing_roles`, caps confidence, and sets `review_required=True`.
- **Explainability (`explainer.py`):** Produces structured evidence and grounded Bangla operator alerts bound strictly to stored database values (no invented numbers, no theft accusations, no autonomous shutoff commands).

### Phase 4 — FastAPI REST API, Case Workflow & Observability
- Built modular routers in `backend/app/routers/`:
  - `intelligence.py`: `GET /api/queue`, `GET /api/dmas/{dma_id}`, `GET /api/map` (GeoJSON with 2 polygons, 6 centroid markers, 5 critical-site pins), `GET /api/crews`.
  - `cases.py`: `GET /api/cases`, `POST /api/cases`, `PATCH /api/cases/{case_id}` (`open → assigned → acknowledged → escalated / closed`), `GET /api/cases/{case_id}/audit` (plus `?download=true` JSON export).
  - `ops.py`: `POST /api/scenarios/{scenario_id}/replay` (supporting stacked scenarios like `b+c`), `GET /api/ingest/errors`, `POST /api/resilience/toggle-role`.
- Wired `backend/app/main.py` with auto-baseline startup lifespan, CORS for `localhost:5173` / `127.0.0.1:5173`, structured JSON request logging middleware with `redact_pii()` (masks emails and phone numbers), `GET /health`, and `GET /metrics` (request count, error count, p50/p95 latency ms, fusion runs, ingest rejections, degraded DMAs, open cases).

### Phase 5 — Operator Command Center UI (`frontend/`)
- Built a dark-mode React 18 + Vite + Tailwind CSS + Leaflet application:
  - `src/api.js`: Environment-aware API client (`VITE_API_BASE_URL=""` behind Nginx proxy; defaults to `http://127.0.0.1:8000` in local dev).
  - `TopCommandBar.jsx`: System Health badge (`SYSTEM OK` / `SYSTEM DEGRADED`), active scenario pill, live `/metrics` mini-stats, one-click Scenario Replay buttons (Reset, B, C, A, D, E, Test Invalid Ingest), and 4 live Role Resilience toggle buttons.
  - `PriorityQueue.jsx` & `EvidenceDrawer.jsx`: Ranked DMA queue with confidence, `DEGRADED`, and `REVIEW REQUIRED` badges; full DMA detail drawer with 4-role bars, Conflicts & Caveats box, 28-day baseline comparison, Bangla Alert card with one-click Copy, Case creation/transition controls, and expandable Immutable Audit Trail with Download JSON.
  - `OperationsMap.jsx`: Direct Leaflet integration (`leaflet/dist/leaflet.css` + Tailwind `img` override + `invalidateSize()`) rendering DMA polygons, centroid markers, and critical-site pins with click-to-inspect sidebar.
  - `ObservabilityPanel.jsx`: Live `/metrics` KPI cards, per-sensor `pressure_feed_status` table, and Rejected Ingest Errors table.

### Phase 6 — Deployment, Load Testing, Documentation & Final Hardening
- **Docker:** Added `backend/Dockerfile`, multi-stage `frontend/Dockerfile`, `frontend/nginx.conf` (proxying `/api/`, `/health`, `/metrics`), root `docker-compose.yml` (with `/health` healthcheck), and `.dockerignore`.
- **Load Testing:** Implemented `scripts/load_test.py` (`asyncio` + `httpx`) and benchmarked a live Uvicorn worker at 400 requests × 25 concurrency per endpoint (800 total requests, **0 errors**):
  - `GET /api/queue`: **73.79 req/s**, p50 `345.92 ms`, p95 `378.51 ms`, p99 `386.86 ms`.
  - `GET /api/dmas/DMA-GUL-014`: **66.98 req/s**, p50 `382.54 ms`, p95 `414.25 ms`, p99 `422.59 ms`.
- **Documentation:** Authored `README.md` (launch + 7-step Live Demo Runbook), `docs/architecture.md` (with Mermaid diagram), `docs/data_note.md`, `docs/data_quirks.md`, `docs/responsible_design.md`, and `docs/load_test_report.md`.
- **Tie-Breaker & Pre-Push Hardening:**
  - Verified zero hardcoded secrets, zero Windows absolute paths, and 100% Python dependency coverage in `backend/requirements.txt`.
  - Added stacked scenario tracking (`active_scenario: "b+c"`) and verified `reset → b → c` without clobbering either overlay.
  - Added offline `holdout_injection.csv` validation test confirming `DMA-BRD-005` leak detection vs `DMA-UTT-011` negative control without exposing `ground_truth_tag`.
  - Moved the complete project into `Antigravity/` and verified live execution in the browser (`http://localhost:5173/` + `http://127.0.0.1:8000`).

---

## 3. Verification Snapshot

- **Automated Tests (`cd Antigravity && pytest -v`):** **21 passed, 0 failed** (`test_api.py`: 6, `test_ingest_and_scenarios.py`: 7, `test_intelligence.py`: 8).
- **Production Frontend Build (`cd Antigravity/frontend && npm run build`):** Clean Vite production bundle, 0 errors/warnings.
- **Live Browser Check:** Confirmed HTTP 200 across all API endpoints, `SYSTEM OK`, 8 ranked DMAs, zero console/network errors at `http://localhost:5173/`.
