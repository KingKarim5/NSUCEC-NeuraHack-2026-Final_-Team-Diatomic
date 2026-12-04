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
| `/api/queue` | 10 | 1000 | 411.9 | 23.1 | 40.6 | 63.1 | 96.7 | 0 (0.0%) |
| `/api/queue` | 25 | 2000 | 567.9 | 40.1 | 68.5 | 99.3 | 126.6 | 0 (0.0%) |
| `/api/queue` | 50 | 2000 | 524.0 | 76.9 | 178.9 | 208.1 | 214.0 | 0 (0.0%) |
| `/api/dma/DMA-GUL-014` | 25 | 1000 | 267.9 | 81.6 | 184.3 | 273.9 | 428.5 | 0 (0.0%) |
| `/api/queue?fresh=1` (full recompute) | 10 | 200 | 6.0 | 1649.9 | 1859.1 | 1937.0 | 1947.1 | 0 (0.0%) |
| `/health` | 50 | 2000 | 967.8 | 45.5 | 65.6 | 142.4 | 150.6 | 0 (0.0%) |

## Reading the numbers
* At a modest concurrency of 10-25 control-room clients, the prioritization API answers with
  **p95 under 70 ms and 0 errors** (about 400-570 req/s on one worker).
* At 50 concurrent clients p95 rises to about 180 ms, still with 0 errors: there is one worker, so
  requests queue rather than fail.
* One full recompute (all four roles, fusion, dispatch, explanations) takes about 115-165 ms on this
  machine. Recomputes are serialised under a lock so every snapshot is consistent; 10 clients that each
  force a recompute therefore see about 1.6-1.9 s. In normal operation a recompute happens only when
  data changes, not per request.
* An earlier run of the same script on a 2 vCPU Linux container gave higher throughput for cached
  reads (about 820-940 req/s), most likely because the load client and the server shared this
  laptop. The shape (0 errors, linear latency growth with concurrency) is the same.
* Observability: during the run, `nrw_http_request_duration_seconds` and
  `nrw_http_requests_total{status}` on `/metrics` (or the Grafana panels) show the same latency and
  error picture.

## Bottlenecks and next steps
JSON serialisation of the full queue (about 30 KB) dominates cached reads. To scale: add gzip,
ETag/304 on unchanged snapshots, more uvicorn workers backed by a shared snapshot store (Redis), and
Postgres instead of SQLite.
