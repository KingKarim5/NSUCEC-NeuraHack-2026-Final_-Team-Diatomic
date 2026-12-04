"""Runtime state, resilience toggles, observability metrics, and PII redaction."""

from __future__ import annotations

import re
import threading
from collections import deque
from pathlib import Path
from typing import Any

from ..config import DB_PATH

POLICY_VERSION = "1.0.0"

# Map API role names to internal intelligence role identifiers
ROLE_API_TO_INTERNAL = {
    "temporal": "temporal",
    "hydraulic": "hydraulic",
    "reports_nlp": "reports_nlp",
    "ranker": "impact",
    "impact": "impact",
}

ROLE_INTERNAL_TO_API = {
    "temporal": "temporal",
    "hydraulic": "hydraulic",
    "reports_nlp": "reports_nlp",
    "impact": "ranker",
}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?8801[3-9]\d{8}|01[3-9]\d{8}|\+?\d{1,3}[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4})(?!\d)")


def redact_pii(text: str) -> str:
    """Redact emails and phone numbers from structured logs."""
    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    return redacted


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 3)
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    val = sorted_vals[f] + (k - f) * (sorted_vals[c] - sorted_vals[f])
    return round(val, 3)


class RuntimeState:
    """Thread-safe in-memory state for active scenario, disabled roles, and request metrics."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self.db_path: Path = db_path or DB_PATH
        self.policy_version: str = POLICY_VERSION
        self.active_scenario: str = "baseline"
        self.applied_scenarios: list[str] = []
        self._disabled_internal_roles: set[str] = set()
        self.total_requests: int = 0
        self.error_count: int = 0
        self.fusion_runs: int = 0
        self._latencies_ms: deque[float] = deque(maxlen=2000)

    def reset_state(self, db_path: Path | None = None) -> None:
        with self._lock:
            if db_path is not None:
                self.db_path = db_path
            self.active_scenario = "baseline"
            self.applied_scenarios.clear()
            self._disabled_internal_roles.clear()

    def set_active_scenario(self, scenario: str, *, reset_first: bool = False) -> None:
        with self._lock:
            if scenario == "reset":
                self.applied_scenarios.clear()
                self.active_scenario = "baseline"
                return
            if reset_first:
                self.applied_scenarios = [scenario]
            elif scenario not in self.applied_scenarios:
                self.applied_scenarios.append(scenario)
            self.active_scenario = "+".join(self.applied_scenarios) if self.applied_scenarios else "baseline"

    def toggle_role(self, role: str, enabled: bool) -> list[str]:
        key = role.strip().lower()
        if key not in ROLE_API_TO_INTERNAL:
            raise ValueError(
                f"Invalid role '{role}'. Expected one of: temporal, hydraulic, reports_nlp, ranker."
            )
        internal = ROLE_API_TO_INTERNAL[key]
        with self._lock:
            if enabled:
                self._disabled_internal_roles.discard(internal)
            else:
                self._disabled_internal_roles.add(internal)
            return sorted(ROLE_INTERNAL_TO_API[r] for r in self._disabled_internal_roles)

    def get_disabled_internal_roles(self) -> set[str]:
        with self._lock:
            return set(self._disabled_internal_roles)

    def get_disabled_api_roles(self) -> list[str]:
        with self._lock:
            return sorted(ROLE_INTERNAL_TO_API[r] for r in self._disabled_internal_roles)

    def record_request(self, status_code: int, latency_ms: float) -> None:
        with self._lock:
            self.total_requests += 1
            if status_code >= 400:
                self.error_count += 1
            self._latencies_ms.append(latency_ms)

    def record_fusion_run(self) -> None:
        with self._lock:
            self.fusion_runs += 1

    def metrics_snapshot(self) -> dict[str, Any]:
        with self._lock:
            lats = sorted(self._latencies_ms)
            return {
                "total_requests": self.total_requests,
                "error_count": self.error_count,
                "p50_latency_ms": _percentile(lats, 50.0),
                "p95_latency_ms": _percentile(lats, 95.0),
                "fusion_runs": self.fusion_runs,
                "active_scenario": self.active_scenario,
                "disabled_roles": sorted(ROLE_INTERNAL_TO_API[r] for r in self._disabled_internal_roles),
            }


runtime_state = RuntimeState()
