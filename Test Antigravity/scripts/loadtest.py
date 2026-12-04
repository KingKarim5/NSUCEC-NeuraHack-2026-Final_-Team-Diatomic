"""Load test (stdlib only - no extra installs).

Examples
  python scripts/loadtest.py                                   # default suite, writes docs/loadtest_results.json
  python scripts/loadtest.py --path /api/queue --concurrency 25 --requests 2000
  python scripts/loadtest.py --path "/api/queue?fresh=1" --concurrency 10 --requests 200

Reports throughput, latency percentiles (p50/p90/p95/p99/max) and error rate.
"""
import argparse
import json
import statistics
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


def run(url, concurrency, total, timeout=30):
    lat, errors, codes = [], 0, {}
    lock = threading.Lock()
    counter = {"n": 0}

    def worker():
        nonlocal errors
        while True:
            with lock:
                if counter["n"] >= total:
                    return
                counter["n"] += 1
            t = time.perf_counter()
            try:
                with urllib.request.urlopen(url, timeout=timeout) as r:
                    r.read()
                    code = r.status
            except urllib.error.HTTPError as e:
                code = e.code
            except Exception:
                code = "conn_error"
            dt = (time.perf_counter() - t) * 1000
            with lock:
                lat.append(dt)
                codes[code] = codes.get(code, 0) + 1
                if code != 200:
                    errors += 1

    # warm-up
    for _ in range(3):
        try:
            urllib.request.urlopen(url, timeout=timeout).read()
        except Exception:
            pass
    t0 = time.perf_counter()
    threads = [threading.Thread(target=worker) for _ in range(concurrency)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    wall = time.perf_counter() - t0
    lat.sort()

    def p(q):
        return round(lat[min(len(lat) - 1, int(q * len(lat)))], 1) if lat else None

    return {"url": url, "concurrency": concurrency, "requests": len(lat), "duration_s": round(wall, 2),
            "throughput_rps": round(len(lat) / wall, 1), "errors": errors,
            "error_rate": round(errors / max(1, len(lat)), 4), "status_codes": {str(k): v for k, v in codes.items()},
            "latency_ms": {"mean": round(statistics.mean(lat), 1) if lat else None, "p50": p(0.50), "p90": p(0.90),
                           "p95": p(0.95), "p99": p(0.99), "max": round(lat[-1], 1) if lat else None}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--path")
    ap.add_argument("--concurrency", type=int, default=20)
    ap.add_argument("--requests", type=int, default=1000)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "docs" / "loadtest_results.json"))
    a = ap.parse_args()
    if a.path:
        suite = [(a.path, a.concurrency, a.requests)]
    else:
        top_dma = None
        try:
            with urllib.request.urlopen(a.base + "/api/queue", timeout=15) as resp:
                qdata = json.loads(resp.read().decode("utf-8"))
                items = qdata.get("items") or []
                if items:
                    top_dma = items[0]["dma_id"]
        except Exception:
            pass
        suite = [("/api/queue", 10, 1000), ("/api/queue", 25, 2000), ("/api/queue", 50, 2000)]
        if top_dma:
            suite.append((f"/api/dma/{top_dma}", 25, 1000))
        suite += [("/api/queue?fresh=1", 10, 200), ("/health", 50, 2000)]
    results = []
    for path, c, n in suite:
        r = run(a.base + path, c, n)
        results.append(r)
        L = r["latency_ms"]
        print(f"{path:28} c={c:<3} n={r['requests']:<5} rps={r['throughput_rps']:<7} p50={L['p50']}ms "
              f"p95={L['p95']}ms p99={L['p99']}ms max={L['max']}ms errors={r['errors']} ({r['error_rate']:.2%})")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                       "results": results}, indent=2))
    print(f"saved {a.out}")


if __name__ == "__main__":
    main()
