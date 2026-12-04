"""Asyncio + httpx load test CLI for the Water Loss Command Platform API.

Benchmarks GET /api/queue and GET /api/dmas/DMA-GUL-014 at configurable concurrency
and prints JSON + human-readable latency (p50/p95/p99), throughput (req/s), and error stats.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from typing import Any

import httpx


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    return round(sorted_vals[f] + (k - f) * (sorted_vals[c] - sorted_vals[f]), 2)


async def benchmark_endpoint(
    base_url: str,
    path: str,
    total_requests: int,
    concurrency: int,
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}{path}"
    sem = asyncio.Semaphore(concurrency)
    latencies_ms: list[float] = []
    errors = 0

    limits = httpx.Limits(max_connections=concurrency + 10, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(limits=limits, timeout=15.0) as client:
        # Warm-up request
        await client.get(url)

        async def _one() -> None:
            nonlocal errors
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.get(url)
                    if resp.status_code != 200:
                        errors += 1
                except Exception:
                    errors += 1
                finally:
                    latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        t_start = time.perf_counter()
        await asyncio.gather(*(_one() for _ in range(total_requests)))
        elapsed_s = time.perf_counter() - t_start

    latencies_ms.sort()
    rps = round(total_requests / max(elapsed_s, 1e-6), 2)
    err_rate = round((errors / total_requests) * 100.0, 3) if total_requests else 0.0

    return {
        "endpoint": path,
        "total_requests": total_requests,
        "concurrency": concurrency,
        "elapsed_seconds": round(elapsed_s, 3),
        "throughput_rps": rps,
        "p50_ms": _percentile(latencies_ms, 50.0),
        "p95_ms": _percentile(latencies_ms, 95.0),
        "p99_ms": _percentile(latencies_ms, 99.0),
        "max_ms": round(latencies_ms[-1], 2) if latencies_ms else 0.0,
        "error_count": errors,
        "error_rate_pct": err_rate,
    }


async def _run_all(base_url: str, requests: int, concurrency: int) -> list[dict[str, Any]]:
    endpoints = ["/api/queue", "/api/dmas/DMA-GUL-014"]
    results = []
    for ep in endpoints:
        results.append(await benchmark_endpoint(base_url, ep, requests, concurrency))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Load test the Water Loss Command Platform API.")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000", help="Target FastAPI base URL.")
    parser.add_argument("--requests", type=int, default=400, help="Total requests per endpoint.")
    parser.add_argument("--concurrency", type=int, default=25, help="Concurrent async workers.")
    args = parser.parse_args()

    results = asyncio.run(_run_all(args.api_url, args.requests, args.concurrency))
    print(json.dumps({"api_url": args.api_url, "results": results}, indent=2))


if __name__ == "__main__":
    main()
