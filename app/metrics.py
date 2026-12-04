"""Minimal Prometheus-compatible metrics registry (no external dependency)."""
import threading
import time

_lock = threading.Lock()


def _key(labels):
    return tuple(sorted(labels.items()))


def _fmt_labels(key):
    if not key:
        return ""
    inner = ",".join(f'{k}="{str(v).replace(chr(34), "")}"' for k, v in key)
    return "{" + inner + "}"


class Counter:
    def __init__(self, name, help_):
        self.name, self.help, self.values = name, help_, {}

    def inc(self, amount=1.0, **labels):
        with _lock:
            k = _key(labels)
            self.values[k] = self.values.get(k, 0.0) + amount

    def render(self):
        out = [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} counter"]
        out += [f"{self.name}{_fmt_labels(k)} {v}" for k, v in self.values.items()]
        return out

    def total(self):
        return sum(self.values.values())


class Gauge(Counter):
    def set(self, value, **labels):
        with _lock:
            self.values[_key(labels)] = float(value)

    def clear(self):
        with _lock:
            self.values.clear()

    def render(self):
        out = [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} gauge"]
        out += [f"{self.name}{_fmt_labels(k)} {v}" for k, v in self.values.items()]
        return out


class Histogram:
    BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

    def __init__(self, name, help_):
        self.name, self.help, self.data = name, help_, {}

    def observe(self, value, **labels):
        with _lock:
            k = _key(labels)
            d = self.data.setdefault(k, {"buckets": [0] * len(self.BUCKETS), "sum": 0.0, "count": 0})
            for i, b in enumerate(self.BUCKETS):
                if value <= b:
                    d["buckets"][i] += 1
            d["sum"] += value
            d["count"] += 1

    def render(self):
        out = [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} histogram"]
        for k, d in self.data.items():
            for b, c in zip(self.BUCKETS, d["buckets"]):
                lk = _fmt_labels(tuple(sorted(dict(k, le=str(b)).items())))
                out.append(f"{self.name}_bucket{lk} {c}")
            lk = _fmt_labels(tuple(sorted(dict(k, le="+Inf").items())))
            out.append(f"{self.name}_bucket{lk} {d['count']}")
            out.append(f"{self.name}_sum{_fmt_labels(k)} {d['sum']}")
            out.append(f"{self.name}_count{_fmt_labels(k)} {d['count']}")
        return out


HTTP_REQUESTS = Counter("nrw_http_requests_total", "HTTP requests by method, route and status")
HTTP_LATENCY = Histogram("nrw_http_request_duration_seconds", "HTTP request latency by route")
INGEST_ROWS = Counter("nrw_ingest_rows_total", "Ingested rows by entity and result")
INGEST_REJECTS = Counter("nrw_ingest_rejections_total", "Rejected rows by entity and reason")
ROLE_RUNS = Counter("nrw_role_runs_total", "Intelligence role runs by role and status")
ROLE_LATENCY = Histogram("nrw_role_duration_seconds", "Intelligence role duration")
ROLE_UP = Gauge("nrw_role_up", "1 if the intelligence role produced output on the last run")
FUSION_RUNS = Counter("nrw_fusion_runs_total", "Fusion runs by mode (normal/fallback)")
QUEUE_REVIEW = Gauge("nrw_queue_review_required", "Queue items flagged review_required")
DMA_PRIORITY = Gauge("nrw_dma_priority", "Fused priority score per DMA")
DMA_CONFIDENCE = Gauge("nrw_dma_confidence", "Fused confidence per DMA")
DMA_DEGRADED = Gauge("nrw_dma_degraded", "1 if DMA is in degraded mode (stale/offline feed)")
CASE_TRANSITIONS = Counter("nrw_case_transitions_total", "Case workflow transitions by action")
DB_ERRORS = Counter("nrw_db_errors_total", "Database errors (after retries)")
CACHE_SERVED = Counter("nrw_cache_served_total", "Responses served from cached snapshot")
SCENARIOS = Counter("nrw_scenarios_applied_total", "Scenario replays applied")

ALL = [HTTP_REQUESTS, HTTP_LATENCY, INGEST_ROWS, INGEST_REJECTS, ROLE_RUNS, ROLE_LATENCY, ROLE_UP,
       FUSION_RUNS, QUEUE_REVIEW, DMA_PRIORITY, DMA_CONFIDENCE, DMA_DEGRADED, CASE_TRANSITIONS,
       DB_ERRORS, CACHE_SERVED, SCENARIOS]

STARTED = time.time()


def render():
    lines = []
    for m in ALL:
        lines += m.render()
    lines.append("# HELP nrw_uptime_seconds Process uptime")
    lines.append("# TYPE nrw_uptime_seconds gauge")
    lines.append(f"nrw_uptime_seconds {time.time() - STARTED:.1f}")
    return "\n".join(lines) + "\n"
