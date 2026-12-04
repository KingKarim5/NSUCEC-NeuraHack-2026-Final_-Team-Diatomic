# NeuraHack 2026 — Water Loss & Leak Prioritization Command Platform

Operator-grade Water Loss (NRW) & Leak Prioritization Command Platform built by **Team Diatomic** (FastAPI + SQLite + 4-Role Deterministic Intelligence Pipeline + React/Tailwind/Leaflet Command Center).

## Quick Start

### Option A: One-Command Docker Launch (Recommended)
```bash
docker compose up --build
```
- **Operator UI (Nginx + reverse proxy):** `http://localhost:5173`
- **Backend API & OpenAPI Docs:** `http://localhost:8000/docs`
- **Health Check:** `http://localhost:8000/health`

### Option B: Local Development Launch
```bash
# 1. Install backend dependencies & initialize baseline DB (256 metric rows)
pip install -r backend/requirements.txt
python scripts/replay_scenario.py reset

# 2. Start FastAPI backend
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload

# 3. In a second terminal, start Vite frontend
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` and verify `http://127.0.0.1:8000/health` returns `"status": "ok"`.

## Testing, Data Reset & Load Testing

```bash
# Reset SQLite DB to clean baseline (auto-runs scripts/extend_history.py if needed)
python scripts/replay_scenario.py reset

# Replay any scenario via CLI (a, b, c, d, e, invalid_ingest)
python scripts/replay_scenario.py b --reset-first

# Run full pytest verification suite (Ingest + Intelligence + API)
pytest -v

# Run load test against a running backend
python scripts/load_test.py --api-url http://127.0.0.1:8000 --requests 400 --concurrency 25
```

## Live Demo Runbook

1. **Reset Baseline:** Click **Reset Baseline** in the Top Command Bar. Confirm `SYSTEM OK`, `DMA-MDP-007` and `DMA-GUL-014` ranked #1 and #2 as `physical_leak`, and 2 available night slots on `CREW-N1`.
2. **Scenario B (Report Flood):** Click **Scenario B · Report Flood**. Inspect `DMA-DHN-003`: 11 raw reports deduplicated to 4 clusters, `RPT-B-0006` negation handled cleanly, `pattern_type = report_driven_verification_first`, `REVIEW REQUIRED` badge active, and grounded Bangla alert ready to copy.
3. **Case Workflow & Audit Trail:** Select `DMA-GUL-014` → create a case assigned to `CREW-N1` → click **Acknowledge** → **Close** → expand **View Audit Trail** and click **Download JSON**.
4. **Reset → Scenario C (Stale Pressure):** Click **Scenario C · Stale Pressure**. Confirm top badge flips to `SYSTEM DEGRADED`, `DMA-GUL-014` (`stale`) and `DMA-MDP-007` (`offline`) show `DEGRADED` pills, confidence drops to `low (44%)`, and `last_live_at` + `overlay_applied_at` caveats appear while original metric timestamps remain preserved.
5. **Resilience Simulator (Fallback Mode):** Toggle **Hydraulic** OFF in the Top Command Bar. Confirm Fallback banner activates, `missing_roles` surfaces, and a valid ranked queue continues with `REVIEW REQUIRED`. Toggle **Hydraulic** back ON.
6. **Invalid Ingest Guard:** Click **Test Invalid Ingest**. UI switches to **Observability & Ingest Logs** showing all **6 rejected rows** from `invalid_ingest.csv` with exact schema/FK reasons while baseline data remains uncorrupted.
7. **Operations Map:** Open **Operations Map** tab to view color-coded DMA polygons (`DMA-GUL-014`, `DMA-MDP-007`), 6 DMA centroid markers, and 5 critical-site pins.

## Documentation

- [Architecture & Fusion Policy](docs/architecture.md)
- [Data Note & Extension Methodology](docs/data_note.md)
- [Data Quirks Audit](docs/data_quirks.md)
- [Responsible Design & Safety Boundaries](docs/responsible_design.md)
- [Load Test Report](docs/load_test_report.md)
