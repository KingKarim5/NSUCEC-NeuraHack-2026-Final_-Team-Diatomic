# NRW Command - Water Loss & Leak Prioritization Command Platform

**NSUCEC NeuraHack 2026 Final · Team Diatomic**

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
| ≥2 ingest source types, schema validation, rejection + logging | `app/ingest.py` · UI *Ingest & Scenarios* · `rejections` table |
| ≥3 intelligence roles + fusion | `app/roles/temporal.py`, `hydraulic.py`, `reports.py`, `impact.py` → `app/fusion.py` + `app/diagnosis.py` |
| AI/NLP models | `app/nlp/` (phonetic views, TF-IDF + logistic intent model, fuzzy gazetteer, dedup) · IsolationForest + CUSUM + Theil-Sen night-flow regression in `temporal.py` · Bayesian differential diagnosis · Hungarian crew assignment |
| ≥2 risk pattern types with evidence | night-flow uplift, apparent-loss widening, billing artifact, demand surge, pressure drop, report cluster, aging WO, feed degraded |
| Ranked queue with visible factors | UI queue (T/H/R/I factor bars) · `GET /api/queue` |
| Confidence / `review_required` / degraded mode | fusion rules P1-P9 (`docs/ARCHITECTURE.md`) + diagnosis certainty |
| Case workflow + audit | `app/cases.py` (optimistic concurrency, 409 on a stale version) · UI case panel · `GET /api/audit/export.csv` / `.json` |
| Deploy / observe / load test | `docker-compose.yml` · `/health` `/ready` `/metrics` · `scripts/loadtest.py` · `docs/LOADTEST.md` |
| Data note, responsible design | `docs/DATA_NOTE.md`, `docs/RESPONSIBLE_DESIGN.md` |
| Validation of roles | `scripts/validate.py` → `docs/VALIDATION.md` |
| Demo script (B and C) | `docs/DEMO_SCRIPT.md` |

---

## 1. Run it

### Option A - Docker (recommended, one command)
Prerequisites: Docker Desktop (Windows/macOS) or Docker Engine + Compose v2.

```bash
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
Or manually: `pip install -r requirements.txt` then `uvicorn app.main:app --port 8000`.

Open **http://localhost:8000**.

### How the Data_Pack is loaded
On start-up (`RESET_ON_START=1`, the default) the platform:
1. loads `Data_Pack/samples/` in dependency order (dma_master → gazetteer → critical_sites → crews →
   dma_metrics → citizen_reports → work_orders → pressure_events), validating every row against
   `Data_Pack/schemas/`;
2. generates the labelled 42-day synthetic baseline history (`docs/DATA_NOTE.md`);
3. runs `samples/invalid_ingest.csv` through the same validator. All 6 rows are rejected and logged
   (UI → *Ingest & Scenarios* → *Rejected rows*).

Swap in another Data_Pack by setting `DATA_PACK_DIR`. Docker mounts `./Data_Pack` read-only.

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
UI → **Ingest & Scenarios** → *Apply* (A-E), *Replay B + C together*, *Reset to baseline*. Or:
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
| `RESET_ON_START` | `1` | Rebuild DB from the Data_Pack on start (reproducible demo) |
| `DATA_PACK_DIR` | `./Data_Pack` | Data pack location |
| `DB_PATH` | `./data/nrw.db` | SQLite file |
| `LOG_LEVEL` | `INFO` | JSON logs to stdout + `logs/app.log` |
| `HISTORY_SEED`, `HISTORY_DAYS` | `2026`, `42` | Synthetic history generator |

Copy `.env.example` to `.env` to override these settings in Docker Compose.

## 3. API
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/queue` (`?fresh=1` forces recompute) | Ranked queue, factors, confidence, review flags, dispatch suggestions, crews, policy/model versions |
| GET | `/api/dma/{dma_id}` | Full evidence: every role output, metric series, report clusters (with NLP detail), **differential diagnosis + evidence ledger**, case + audit, EN card, Bangla alert. The UI deep link is `/?dma=<id>` |
| GET | `/api/map` | DMA centroids/polygons with rank, critical sites, geo-located reports |
| GET/POST | `/api/cases`, `/api/cases/{id}`, `/api/cases/{id}/actions` | Case workflow (`assign`, `acknowledge`, `start`, `escalate`, `resolve`, `mark_false_positive`, `close`, `reopen`, `note`) |
| GET | `/api/audit`, `/api/audit/export.csv`, `/api/audit/export.json` | Audit trail (cases + work orders) |
| POST | `/api/ingest/{entity}` | Ingest a CSV/JSON file |
| GET | `/api/ingest/rejections` | Rejected rows with reasons (PII-redacted) |
| GET/POST | `/api/scenarios`, `/api/scenarios/{A..E or BC}/apply` | Scenario replay |
| POST | `/api/admin/reset`, `/api/admin/faults` | Reset; fault injection for the resilience demo |
| GET | `/health`, `/ready`, `/metrics`, `/api/status`, `/api/events` | Observability |

Every response carries `X-Policy-Version` and `X-Response-Ms` headers.

## 4. Project layout
```
app/
  main.py          Starlette API, middleware (metrics, latency), static UI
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
  static/          operator UI (vanilla JS, no CDN, works offline)
scripts/           loadtest.py · validate.py
tests/             pytest suite
deploy/            prometheus.yml · grafana provisioning + dashboard
docs/              ARCHITECTURE · DATA_NOTE · RESPONSIBLE_DESIGN · LOADTEST · VALIDATION · DEMO_SCRIPT
```
