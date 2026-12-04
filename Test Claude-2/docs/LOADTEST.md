# Load test

## Method
* Tool: `scripts/loadtest.py` (Python stdlib, thread pool; closed-loop clients with no think time).
* Path tested: the **prioritization API** `GET /api/queue`, which the dashboard polls. Also tested:
  the evidence drill-down `GET /api/dma/{id}`, the worst-case forced recompute
  `GET /api/queue?fresh=1` (runs all four roles, fusion, dispatch and explanations on every call), and
  `/health`.
* State: after replaying scenarios B and C, so the queue includes degraded and verification-first
  items.
* Three warm-up requests, then N requests at concurrency C. Reported: throughput, p50/p90/p95/p99/max
  latency, and errors (any non-200 status or connection error).
* Environment for the results below (measured 2026-12-04): Windows 11 laptop, 12 logical
  CPUs, Python 3.12, **one uvicorn worker**, SQLite on local disk, client and server on the same machine.
  **Re-run on the demo machine** with `python scripts/loadtest.py`; results are saved to
  `docs/loadtest_results.json`. The drill-down path uses whichever DMA is ranked #1, so the script also
  works on another data pack.

## Results

| Path | Concurrency | Requests | Throughput (req/s) | p50 ms | p95 ms | p99 ms | max ms | Errors |
|---|---|---|---|---|---|---|---|---|
| `/api/queue` | 10 | 1000 | 563.9 | 14.3 | 38.0 | 69.1 | 102.7 | 0 (0.0%) |
| `/api/queue` | 25 | 2000 | 632.1 | 35.0 | 69.7 | 88.1 | 101.3 | 0 (0.0%) |
| `/api/queue` | 50 | 2000 | 561.0 | 68.6 | 187.8 | 216.4 | 222.6 | 0 (0.0%) |
| `/api/dma/DMA-GUL-014` | 25 | 1000 | 187.9 | 114.9 | 277.6 | 369.8 | 429.0 | 0 (0.0%) |
| `/api/queue?fresh=1` (full recompute) | 10 | 200 | 5.2 | 1858.0 | 2194.2 | 2310.7 | 2427.8 | 0 (0.0%) |
| `/health` | 50 | 2000 | 379.6 | 128.0 | 219.2 | 254.7 | 265.3 | 0 (0.0%) |

Build 1.2.0 (NLP models, differential diagnosis, Hungarian dispatch). The previous build's table
(1.1) is in git history.

### What the new models cost
* **Queue reads got faster** (410 → 564 req/s at c=10, 568 → 632 at c=25): the queue JSON is now
  serialised once per snapshot and cached, and the light queue carries a diagnosis *summary*, not the
  ledger. In a side-by-side run on the same machine at the same time, the new build served 466 req/s
  vs 281 for the old one at c=10-25.
* **The drill-down got heavier** (268 → 188 req/s, p95 184 → 278 ms): `/api/dma/{id}` now returns
  the full evidence ledger, the hypothesis table and the NLP detail for every report member.
* **One full recompute** went from about 115-165 ms to about 150-190 ms. The intent model is trained
  once per gazetteer (0.2-0.3 s, cached) and predicting a batch of reports takes about 10 ms; the
  diagnosis and the assignment take well under 1 ms per DMA.
* `/health` was measured at 968 req/s before and 380 req/s here. It does no work, so this shows how
  noisy this shared laptop is (background load, both client and server on one machine), not a
  regression. Treat single-digit-percent differences between runs as noise.

## Reading the numbers
* At a modest concurrency of 10-25 control-room clients, the prioritization API answers with
  **p95 under 70 ms and 0 errors** (about 560-630 req/s on one worker).
* At 50 concurrent clients p95 rises to about 190 ms, still with 0 errors: there is one worker, so
  requests queue rather than fail.
* One full recompute (all four roles, NLP models, fusion, diagnosis, dispatch, explanations) takes
  about 150-190 ms on this machine. Recomputes are serialised under a lock so every snapshot is
  consistent; 10 clients that each force a recompute therefore see about 1.9-2.2 s. In normal operation a recompute happens only when
  data changes, not per request.
* An earlier run of the same script on a 2 vCPU Linux container gave higher throughput for cached
  reads (about 820-940 req/s), most likely because the load client and the server shared this
  laptop. The shape (0 errors, linear latency growth with concurrency) is the same.
* Observability: during the run, `nrw_http_request_duration_seconds` and
  `nrw_http_requests_total{status}` on `/metrics` (or the Grafana panels) show the same latency and
  error picture.

## Bottlenecks and next steps
JSON serialisation of the drill-down (full ledger) and the HTTP stack dominate reads; the queue body
itself is already pre-serialised per snapshot. To scale: add gzip,
ETag/304 on unchanged snapshots, more uvicorn workers backed by a shared snapshot store (Redis), and
Postgres instead of SQLite.
