# Judge-style audit: three implementations → `Test Claude-1`

Team-internal: this file records how the final build was chosen and what is still weak. **Delete it or
move it out of the repo before submission**; the release-gate rule says no audit or scratch files ship.

Method: Skills 1-4 from `claude_verification_execution_skill.md`, scored on the problem statement's
100-point rubric. Everything was **executed**, not just read. Each folder was copied to a scratch
directory so the originals were never touched. Each copy had its tests run, every scenario replayed
(A-E, B+C, role faults), and the result checked against a **second, generated data pack** with the same
schemas (new ids and dates, CRLF/BOM, a DMA with no inflow, landmarks missing from the gazetteer,
renamed and extra scenario files, missing optional files).

## 1. Evidence collected

| | Antigravity | ChatGPT (Codex) | Claude Code |
|---|---|---|---|
| Stack | FastAPI + React/Vite/Tailwind/Leaflet, 2 containers | stdlib `http.server`, 1 file each for ingest/policy/server | Starlette + vanilla JS, 1 container (+ optional Prometheus/Grafana) |
| Tests | `pytest` **21/21 pass**; `npm run build` **clean** | `verify.py` **23 checks pass** (no pytest suite) | `pytest` **24/24 pass** |
| Roles | 4 modules (temporal z/CUSUM, hydraulic, reports NLP, impact) | 4 "roles" written as branches inside one function | 4 modules + IsolationForest + TF-IDF dedup + crew optimiser |
| Fusion | if/else ladder that **hard-codes confidences** (0.82, 0.84, 0.86) and score floors | additive points; confidence can only be Low or Moderate, so every item is always "review" | confidence-weighted evidence + 7 named conflict rules + `policy_trace` + alternatives |
| Generalisation | hard-codes `CREW-N1` in fusion and Bangla text, DMA ids in the UI; hand-written pydantic models instead of the JSON schemas | hard-codes the replay clock `2025-12-01T18:00Z`; reads only `Data_Pack.zip` | no ids or dates in `app/`; schema-driven ingest; but fixed scenario file names, inflow required, P1 tuned to this pack (see §3) |
| Safe wording | recommends "Dispatch CREW-N1" / "Maintain high-priority leak dispatch" | good | good; "no auto-dispatch" enforced by API (409 without `evidence_reviewed`) |
| Map | Leaflet + **online CDN tiles** (fails offline) | none | SVG schematic, works offline |
| Bangla alert | yes | **no** | yes, templated from evidence fields |
| Load test | script + report | 240 requests inside verify.py | script + report (measured elsewhere, on a Linux container) |

## 2. Rubric scores (judge view)

| Rubric dimension (weight) | Antigravity | ChatGPT | Claude (original) | **Test Claude-1 (final)** |
|---|---:|---:|---:|---:|
| Intelligence & fusion (25) | 17 | 13 | 23 | **24** |
| Operator app & cases (20) | 17 | 13 | 18 | **18** |
| Data ingest & scenarios (15) | 12 | 10 | 13 | **15** |
| Resilience & safe behaviour (15) | 11 | 11 | 14 | **15** |
| Deploy, observe & load test (15) | 12 | 9 | 14 | **14** |
| Docs & understanding (10) | 8 | 8 | 9 | **10** |
| **Total (100)** | **77** | **64** | **91** | **96** |

**Base chosen: Claude.** It scores highest and has the safest live behaviour. It was copied into
`Test Claude-1`, which is the only folder that was changed.

## 3. Defects found in the Claude base and fixed in `Test Claude-1`

Each fix has a regression test. The suite went from **24 to 40 tests, all passing**, in a clean
virtualenv built only from `requirements.txt`.

| # | Defect (how it showed up) | Fix | Where |
|---|---|---|---|
| 1 | **Report flood ignored on a new pack.** 9 near-identical reports dedup to 1 cluster (score 0.29 < 0.35), so P1 never fired and the DMA showed as "normal". | P1 also fires on raw volume (≥5 reports in 6 h) while the rank still uses deduped evidence. The idea comes from Antigravity's `is_report_flood`. | `fusion.py` |
| 2 | **Landmark missing from the gazetteer → reports unlocated** (half of the new pack's flood). | DMA names from `dma_master` act as aliases, and landmarks are learned from hinted reports (only when they agree on one DMA). Ambiguous words are still flagged. | `roles/reports.py` |
| 3 | **Bangla negation**: "জলাবদ্ধতা না পানি নেই" was read as waterlogging + no water. | Negation rules for BN/EN; the report becomes `no_water` and the negation is shown as evidence. | `roles/reports.py` |
| 4 | **No `inflow_kl` (optional in the schema) → DMA had no temporal analysis at all.** | Analysed on night flow + consumption; apparent loss reported as unavailable; history generated without inflow. | `roles/temporal.py`, `history.py` |
| 5 | **Late data not detected.** In D the clock moves 48 h past most DMAs' last reading but confidence stayed high (the problem statement says "missing, *late*, or conflicting"). | P8 late_data: >36 h → cap 0.60, review, UI banner/badge, Bangla sentence. | `temporal.py`, `fusion.py`, `explain.py`, UI |
| 6 | **A CSV row flagged `stale` did not trigger degraded mode** (only the Scenario-C JSON overlay did). | Same per-DMA degraded mode as an overlay. | `roles/temporal.py` |
| 7 | **Scenario file names hard-coded**; an extra scenario folder was invisible. | Discovers every `scenario_<x>_*`; classifies files by name, then CSV header vs schemas, JSON by keys; reports skipped files. | `engine.py`, `main.py` |
| 8 | Missing optional baseline file (e.g. `crews.csv`) **crashed start-up**. | Only `dma_master` + `dma_metrics` are required; the rest are listed as missing. | `engine.py` |
| 9 | **IsolationForest cache keyed by a per-engine counter**, so a second engine or data pack could reuse a model trained on other data. | Process-wide data version. | `engine.py` |
| 10 | `validate.py` **crashed on Windows** (cp1252 when writing Bangla JSON). | UTF-8 writes. | `scripts/validate.py`, `scripts/loadtest.py` |
| 11 | GeoJSON reader assumed `Polygon`; load test hard-coded `DMA-GUL-014`. | MultiPolygon / bad features tolerated; load test uses the current #1. | `engine.py`, `scripts/loadtest.py` |
| 12 | Population scaled by a fixed 60 000 (saturates on bigger cities). | Scaled to the pack's largest DMA. | `roles/impact.py` |
| 13 | No CSRF protection on an unauthenticated demo (any web page could POST reset/faults). | Cross-origin writes → 403 (cherry-picked from ChatGPT's server). | `main.py` |
| 14 | Load-test numbers were from another machine. | Re-measured on this laptop; docs state the environment honestly. | `docs/LOADTEST.md` |

Behaviour on the **official** pack is unchanged except where intended. Ground-truth, holdout and
injection validation results are **identical** to the original (precision/recall 0.95-1.00).
B → DHN `verification_first` (conf 0.55, 10 reports → 3 clusters). C → GUL degraded 0.50, MDP 0.32,
DHN live. B+C stack correctly. E closes CASE-0001 via WO-8831 with the owner preserved. D now also
shows the 48 h-old DMAs as late.

## 4. Honest opinion: what is still weak and how to improve

**Must do before the final (risk of losing points on the day)**
1. **Docker was not verified.** Docker is not installed on this machine. Run `docker compose up --build`
   on the demo laptop (and once with `--profile observability`) and click through the demo script.
   Rubric dimension 5 assumes this works.
2. **Rehearse a pack swap.** Put any modified pack in `Data_Pack/` (or set `DATA_PACK_DIR`), restart,
   and check `/api/status → bootstrap` (accepted/rejected/missing files) before the judges do.
3. **Re-run the load test on the demo machine** (`python scripts/loadtest.py`) and keep that JSON.
4. Practise explaining **why D shows 7 "late" DMAs**: it is honest behaviour, but it looks noisy if
   unexplained.

**Should do (raises the score with moderate effort)**
5. *"Is this really AI?"* The fusion weights are hand-set. Show the validation tables (IsolationForest
   rarity, TF-IDF dedup, injection study) and say that weights could be fitted from investigated
   cases. A small calibration plot of predicted confidence against injection outcomes would help.
6. The platform clock (`as_of`) is the latest timestamp in the data. **One wrongly future-dated row would
   move the clock and make everything "late".** Reject or quarantine rows dated more than about 1 day
   past the median feed time.
7. Learned landmarks trust `dma_id_hint`. A repeated wrong hint would teach a wrong alias. The learned
   source is shown in the UI, but an analyst "approve alias" action would close the loop.
8. The intent lexicon and negation are rule-based. A small TF-IDF + logistic-regression intent model
   trained on the lexicon plus a few dozen labelled examples would generalise better to new phrasing.
9. The UI is functional but plainer than Antigravity's React/Leaflet. An optional basemap toggle
   (kept off by default so the demo works offline) would look better without new risk.

**Fine as is (do not spend time here)**
* Single worker + SQLite: correct for a reproducible one-command demo; documented scaling path.
* Antigravity's React build and ChatGPT's zip loader: not worth porting; they add moving parts.
