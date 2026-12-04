# Load Test Report

## Methodology

- **Tool:** `scripts/load_test.py` (`asyncio` + `httpx.AsyncClient` with keep-alive connection pooling).
- **Target Server:** Single-worker FastAPI + Uvicorn (`uvicorn backend.app.main:app --host 127.0.0.1 --port 8011`) backed by SQLite in WAL mode (`256` metric rows across 8 DMAs; full 4-role fusion computed live per request).
- **Workload:** 1 warm-up request followed by **400 requests** at **25 concurrent workers** per endpoint (800 total measured requests).
- **Environment:** Windows (Python 3.13.3, CPU-only).

## Measured Results

| Endpoint | Requests | Concurrency | Elapsed (s) | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Errors | Error Rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET /api/queue` | 400 | 25 | 5.421 | **73.79** | 345.92 | 378.51 | 386.86 | 389.28 | 0 | 0.0% |
| `GET /api/dmas/DMA-GUL-014` | 400 | 25 | 5.972 | **66.98** | 382.54 | 414.25 | 422.59 | 430.63 | 0 | 0.0% |

## Observations

- **Zero failures (`0 / 800` errors)** under 25-way concurrent load on SQLite WAL mode.
- **Tight tail latency:** `p99` stayed under **387 ms** for full 8-DMA queue fusion and under **423 ms** for full DMA detail + 32-day history + fusion breakdown on a single Uvicorn worker.
- **Headroom:** Adding short-TTL response caching (invalidated on scenario replay / case write) or running multiple Uvicorn workers would scale throughput linearly for city-wide operator deployments.
