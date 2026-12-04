# NRW Command - Water Loss & Leak Prioritization Command Platform

**NSUCEC NeuraHack 2026 Final · Team Diatomic**

| | |
|---|---|
| **Live demo** | https://nrw-command.vercel.app (technical console: https://nrw-command.vercel.app/ops) |
| **Architecture diagram** | [`docs/architecture.png`](docs/architecture.png) ([SVG](docs/architecture.svg)) |
| **Synthetic data** | [`synthetic_data/`](https://github.com/KingKarim5/NSUCEC-NeuraHack-2026-Final_-Team-Diatomic/tree/main/synthetic_data) · live: https://nrw-command.vercel.app/api/data/metrics_extended.csv |
| **Data note / responsible design** | [`docs/DATA_NOTE.md`](docs/DATA_NOTE.md) · [`docs/RESPONSIBLE_DESIGN.md`](docs/RESPONSIBLE_DESIGN.md) |
| **Load test / validation** | [`docs/LOADTEST.md`](docs/LOADTEST.md) · [`docs/VALIDATION.md`](docs/VALIDATION.md) |
| **Demo script** | [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) |

A decision-support platform for a city water utility control room. It ingests DMA meter data, pressure
events, work orders and Bangla/English/Banglish citizen reports. Four intelligence roles feed **one fusion
policy**, which ranks what to investigate, takes crew limits into account, says how confident it is,
and goes into a safe degraded mode when feeds are late, missing or contradictory. Every case has a human
owner and an audit trail. **The platform never dispatches a crew, changes a bill or operates a valve
on its own.**

**Our angle: triage, not alarms.** For every DMA the platform keeps a *differential diagnosis*, a
probability over seven explanations (leak, billing artifact, demand surge, sensor fault, supply
interruption, viral rumour, normal), with a ledger of which fact pushed which explanation and by how
much. It also proposes the check that would settle the question at the best expected value. Stale or
offline data automatically counts for less. Citizen reports in Bangla, English and Banglish are read
through a script-independent phonetic view: a TF-IDF and logistic-regression intent model, trained on
the pack's own place names, plus a fuzzy phonetic gazetteer and cross-script repost detection. The
safety policy keeps the last word, and any disagreement is shown to a human.

![architecture](docs/architecture.png)

| Requirement | Where |
|---|---|
| ≥2 ingest source types, schema validation, rejection + logging | `app/ingest.py` · `POST /api/ingest/{entity}` · `rejections` table · `/ops` console |
| Scenario replay A-E (+ B+C) | UI **Scenarios** page (what arrives, expected behaviour, what changed) · `/api/scenarios` · `python -m app.cli scenario B` |
| Extended history, clearly labelled | `app/history.py` → [`synthetic_data/`](synthetic_data/) (`is_generated=1`, `source=synthetic_history_v1`) |
| ≥3 intelligence roles + fusion | `app/roles/temporal.py`, `hydraulic.py`, `reports.py`, `impact.py` → `app/fusion.py` + `app/diagnosis.py` |
| AI/NLP models | `app/nlp/` (phonetic views, TF-IDF + logistic intent model, fuzzy gazetteer, dedup) · IsolationForest + CUSUM + Theil-Sen night-flow regression in `temporal.py` · Bayesian differential diagnosis · Hungarian crew assignment |
| ≥2 risk pattern types with evidence | night-flow uplift, apparent-loss widening, billing artifact, demand surge, pressure drop, report cluster, aging WO, feed degraded |
| Ranked queue with visible factors | UI Command dashboard, Triage, 3D map, "What drives the rank" bars · `GET /api/queue` |
| Confidence / `review_required` / degraded mode | fusion rules P1-P9 (`docs/ARCHITECTURE.md`) + diagnosis certainty |
| Case workflow + audit | `app/cases.py` (roles, optimistic concurrency, 409 on a stale version) · UI case panel + Cases board · `GET /api/audit/export.csv` / `.json` |
| Deploy / observe / load test | `docker-compose.yml` (multi-stage: UI build + API) · Vercel (`vercel.json`) · `/health` `/ready` `/metrics` · Grafana · `scripts/loadtest.py` |
| Data note, responsible design | `docs/DATA_NOTE.md`, `docs/RESPONSIBLE_DESIGN.md` |
| Validation of roles | `scripts/validate.py` → `docs/VALIDATION.md` |
| Demo script (B and C) | `docs/DEMO_SCRIPT.md` |

---

## 1. Run it

### Option A - Docker (recommended, one command)
Prerequisites: Docker Desktop (Windows/macOS) or Docker Engine + Compose v2. The image builds the
React UI in a Node stage and serves it from the Python API, so nothing else is needed.

```bash
cp .env.example .env            # optional: add STADIA_API_KEY for the street basemap
docker compose up --build
# with Prometheus (:9090) + Grafana (:3000, dashboard "NRW Command - operations"):
docker compose --profile observability up --build
```

### Option B - Python, no Docker
Prerequisites: Python 3.10-3.13 (CPU only, no GPU).

```powershell
# Windows PowerShell
powershell -ExecutionPolicy Bypass -File run.ps1
```
```bash
# Linux / macOS
sh run.sh
```
Or manually:
```bash
pip install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..     # Node 20+; builds the operator UI into frontend/dist
uvicorn app.main:app --port 8000
```
UI development with hot reload: run the API as above, then `cd frontend && npm run dev` → http://localhost:5173
(API calls are proxied to :8000).

Open **http://localhost:8000**. The technical console (system status, fault injection, ingest upload,
raw audit) is at **/ops**.

### Option C - Vercel (how the live demo is hosted)
`vercel.json` builds `frontend/dist` for the CDN and serves the API from one Python function
(`api/index.py`, SQLite under `/tmp`, built from the Data_Pack when an instance starts). Requests can land
on different instances, so `api/index.py` sets `SCENARIO_SYNC=1`: the UI sends the scenarios it has applied
(`X-Scenario-State`), and whichever instance answers rebuilds that state from the data files. Scenarios
therefore stay until *Back to normal baseline* is pressed. Case actions are still kept per instance.
```bash
vercel link
vercel env add STADIA_API_KEY production
vercel deploy --prod
```

### How the Data_Pack is loaded
On first start (empty database), and every time **Back to normal baseline** is pressed (UI, `/ops`,
`python -m app.cli reset` or `POST /api/admin/reset`), the platform reads the CSV files from disk again:
1. loads `Data_Pack/samples/` in dependency order (dma_master → gazetteer → critical_sites → crews →
   dma_metrics → citizen_reports → work_orders → pressure_events), validating every row against
   `Data_Pack/schemas/`;
2. generates the labelled 42-day synthetic baseline history (`docs/DATA_NOTE.md`);
3. runs `samples/invalid_ingest.csv` through the same validator. All 6 rows are rejected and logged
   (UI → *Ingest & Scenarios* → *Rejected rows*).

Swap in another Data_Pack by setting `DATA_PACK_DIR`. Docker mounts `./Data_Pack` read-only.

**Editing the data locally.** The CSV/JSON files are the source of truth and can be edited:
* files in `Data_Pack/scenarios/<scenario>/` are read fresh every time that scenario is run;
* files in `Data_Pack/samples/` are loaded when the database is rebuilt, so press **Back to normal
  baseline** after editing them.

Data is kept across restarts (`RESET_ON_START=0`, the default): applied scenarios, cases and uploads stay
until someone presses the reset button. Set `RESET_ON_START=1` to rebuild from the Data_Pack on every start.

### Running on a different data pack
Nothing in the code refers to a specific DMA, crew, work order or date, so a new pack with the same
schemas needs no code change:
```bash
# replace ./Data_Pack (Docker picks it up on restart), or point at another folder:
DATA_PACK_DIR=/path/to/New_Data_Pack uvicorn app.main:app --port 8000
```
* Only `samples/dma_master.csv` and `samples/dma_metrics.csv` are required. Missing optional files are
  listed under `bootstrap.missing_optional_files` in `GET /api/status`.
* Every `scenarios/scenario_<letter>_<name>/` folder becomes a replayable scenario. Files inside are
  recognised by name, then by CSV header against the schemas, and JSON files by their keys.
* Long real histories are used as they are (no synthetic padding once a DMA has 31 clean days). A DMA
  without `inflow_kl` is analysed on night flow, and late, stale or missing data lowers confidence.
* See *Generalisation* in `docs/ARCHITECTURE.md`. `tests/test_generalisation.py` proves it on a
  generated pack.

### Confirm health
```bash
curl http://localhost:8000/health     # liveness  -> {"status":"ok"}
curl http://localhost:8000/ready      # readiness -> db, every role up/down, ingest status, degraded DMAs
curl http://localhost:8000/metrics    # Prometheus metrics
python -m app.cli health
```

### Replay scenarios
UI → **Scenarios**: one card per scenario (what data arrives, what the system should do, which areas),
*Run scenario*, a *What changed* table, and *Back to normal baseline*. A run adds its data on top of what
is live, and scenarios add up across runs; nothing reverts until *Back to normal baseline* is pressed.
A banner on every page shows which scenarios are active. Or:
```bash
python -m app.cli scenario B
python -m app.cli scenario C
python -m app.cli scenario BC        # B then C on the same baseline
python -m app.cli reset
curl -X POST http://localhost:8000/api/scenarios/C/apply
```
Arbitrary files can be ingested with `python -m app.cli ingest dma_metrics my.csv`, by
`POST /api/ingest/{entity}` (CSV body, or JSON for `pressure_feed_status` / `work_order_update`), or
through the UI upload form.

### Tests, validation, load test
```bash
pytest -q                          # 70 tests: ingest, scenarios A-E, B+C, resilience, case workflow,
                                   #   HTTP contract, a *different* generated data pack (generalisation),
                                   #   NLP models (challenge sets) and the differential diagnosis
python scripts/validate.py         # offline validation of roles, NLP models and diagnosis (~1 min)
                                   #   -> docs/validation_results.json
python scripts/loadtest.py         # needs the server running -> docs/loadtest_results.json
```

## 2. Configuration (environment variables, no secrets in code)
| Variable | Default | Meaning |
|---|---|---|
| `ADMIN_TOKEN` | empty | When set, `/api/admin/*` and scenario replay require header `X-Admin-Token` |
| `RESET_ON_START` | `0` | `0`: keep data and applied scenarios across restarts (only the reset button rebuilds). `1`: rebuild from the Data_Pack on every start |
| `DATA_PACK_DIR` | `./Data_Pack` | Data pack location |
| `DB_PATH` | `./data/nrw.db` | SQLite file |
| `LOG_LEVEL` | `INFO` | JSON logs to stdout + `logs/app.log` |
| `HISTORY_SEED`, `HISTORY_DAYS` | `2026`, `42` | Synthetic history generator |
| `STADIA_API_KEY` | empty | Stadia Maps key for the basemap (served to the browser at runtime via `/api/config`) |
| `MAP_STYLE`, `MAP_STYLE_LIGHT` | `alidade_smooth_dark`, `alidade_smooth` | Basemap styles for dark / light mode |

Copy `.env.example` to `.env` to override these settings in Docker Compose.

## 3. API
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/queue` (`?fresh=1` forces recompute) | Ranked queue, factors, confidence, review flags, dispatch suggestions, crews, policy/model versions |
| GET | `/api/dma/{dma_id}` | Full evidence: every role output, metric series, report clusters (with NLP detail), **differential diagnosis + evidence ledger**, case + audit, EN card, Bangla alert. UI deep link: `/#/area/<id>` |
| GET | `/api/map` | DMA centroids/polygons with rank, critical sites, geo-located reports |
| GET/POST | `/api/cases`, `/api/cases/{id}`, `/api/cases/{id}/actions` | Case workflow (`assign`, `acknowledge`, `start`, `escalate`, `resolve`, `mark_false_positive`, `close`, `reopen`, `note`) |
| GET | `/api/audit`, `/api/audit/export.csv`, `/api/audit/export.json` | Audit trail (cases + work orders) |
| POST | `/api/ingest/{entity}` | Ingest a CSV/JSON file |
| GET | `/api/ingest/rejections` | Rejected rows with reasons (PII-redacted) |
| GET/POST | `/api/scenarios`, `/api/scenarios/{A..E or BC}/apply` | Scenario replay (list includes the areas and data each scenario carries) |
| GET | `/api/overview`, `/api/config` | Dashboard summary per area; UI runtime config (basemap) |
| GET | `/api/data/metrics_extended.csv` | Extended metrics history: pack rows + labelled synthetic rows |
| POST | `/api/admin/reset`, `/api/admin/faults` | Reset; fault injection for the resilience demo |
| GET | `/health`, `/ready`, `/metrics`, `/api/status`, `/api/events` | Observability |

Every response carries `X-Policy-Version` and `X-Response-Ms` headers.

## 4. Project layout
```
app/
  main.py          Starlette API, middleware (metrics, latency), serves the built UI
  engine.py        orchestration: context -> roles -> fusion -> dispatch -> explanations -> cases -> snapshot
  ingest.py        schema-driven CSV/JSON ingest, rejection logging, WO merge
  history.py       labelled synthetic baseline generator
  roles/           temporal.py · hydraulic.py · reports.py · impact.py
  nlp/             text.py (phonetic skeleton, concept tokens) · intent.py (TF-IDF + logistic) ·
                   geo.py (fuzzy gazetteer) · dedup.py · eval_set.py (evaluation only)
  diagnosis.py     differential diagnosis: posterior, evidence ledger, expected-utility next step
  fusion.py        fusion policy (P1-P9) + fallback ranker
  dispatch.py      optimal crew assignment (Hungarian), suggestions only
  explain.py       EN priority card + Bangla alert, templated from evidence fields
  cases.py         case state machine + audit
  db.py faults.py metrics.py logging_setup.py config.py util.py cli.py
  static/          technical console at /ops (vanilla JS, works offline)
frontend/          operator UI: React 19 + Vite + Tailwind 4 + MapLibre (Stadia basemap)
  src/pages/       Command · Area · Lists (map, triage, cases, crews, citizen voice) · Scenarios
api/index.py       Vercel entry point (same app)
synthetic_data/    exported extended history (pack + labelled synthetic rows)
scripts/           loadtest.py · validate.py · export_synthetic.py
tests/             pytest suite
deploy/            prometheus.yml · grafana provisioning + dashboard
docs/              ARCHITECTURE · DATA_NOTE · RESPONSIBLE_DESIGN · LOADTEST · VALIDATION · DEMO_SCRIPT
```
