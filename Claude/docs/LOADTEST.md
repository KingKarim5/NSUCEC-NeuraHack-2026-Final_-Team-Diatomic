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
* Environment for the results below: 2 vCPU Intel Xeon 2.1 GHz container, Python 3.13, one uvicorn
  worker, SQLite. **Re-run on the demo machine** with `python scripts/loadtest.py`; results are saved to
  `docs/loadtest_results.json`.

## Results

| Path | Concurrency | Requests | Throughput (req/s) | p50 ms | p95 ms | p99 ms | max ms | Errors |
|---|---|---|---|---|---|---|---|---|
| `/api/queue` | 10 | 1000 | 938.6 | 10.1 | 14.7 | 18.0 | 20.9 | 0 (0.0%) |
| `/api/queue` | 25 | 2000 | 895.0 | 27.2 | 35.9 | 38.7 | 42.6 | 0 (0.0%) |
| `/api/queue` | 50 | 2000 | 819.9 | 56.1 | 89.6 | 160.8 | 183.5 | 0 (0.0%) |
| `/api/dma/DMA-GUL-014` | 25 | 1000 | 462.6 | 49.4 | 101.8 | 133.3 | 191.0 | 0 (0.0%) |
| `/api/queue?fresh=1` (full recompute) | 10 | 200 | 11.3 | 876.0 | 967.9 | 1045.7 | 1065.7 | 0 (0.0%) |
| `/health` | 50 | 2000 | 1861.4 | 25.9 | 36.0 | 38.8 | 41.6 | 0 (0.0%) |

## Reading the numbers
* At a modest concurrency of 10-25 control-room clients, the prioritization API answers in
  **p95 ≤ 36 ms with 0 errors**.
* Latency grows linearly with concurrency because there is one worker and responses are serialised
  as JSON. Throughput stays at about 820-940 req/s.
* A full recompute takes about 90 ms. Recomputes are serialised under a lock (the snapshot is
  consistent), so 10 clients each forcing a recompute see about 0.9 s. In normal operation a recompute
  happens only when data changes, not per request.
* Observability: during the run, `nrw_http_request_duration_seconds` and
  `nrw_http_requests_total{status}` on `/metrics` (or the Grafana panels) show the same latency and
  error picture.

## Bottlenecks and next steps
JSON serialisation of the full queue (about 30 KB) dominates cached reads. To scale: add gzip,
ETag/304 on unchanged snapshots, more uvicorn workers backed by a shared snapshot store (Redis), and
Postgres instead of SQLite.
