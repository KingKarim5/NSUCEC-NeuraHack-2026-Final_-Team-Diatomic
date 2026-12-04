"""Fallback Ranker & Pipeline Orchestrator: resiliently executes Roles 1-4 and fuses outputs."""

from __future__ import annotations

import logging
import sqlite3
from typing import Any, Callable

from .fusion import fuse_dma_signals
from .hydraulic import run_hydraulic_role
from .ranker import run_impact_role
from .reports_nlp import run_reports_nlp_role
from .temporal import run_temporal_role

logger = logging.getLogger("water_loss.intelligence")

VALID_ROLES = ("temporal", "hydraulic", "reports_nlp", "impact")


def run_intelligence_pipeline(
    conn: sqlite3.Connection,
    *,
    disabled_roles: set[str] | None = None,
    role_overrides: dict[str, Callable[..., dict[str, dict[str, Any]]]] | None = None,
) -> dict[str, Any]:
    """Run all 4 intelligence roles with graceful fallback if any role is disabled or raises an error."""
    disabled = {r.strip().lower() for r in (disabled_roles or set())}
    unknown = disabled - set(VALID_ROLES)
    if unknown:
        raise ValueError(f"Unknown role(s) in disabled_roles: {sorted(unknown)}")

    overrides = role_overrides or {}
    missing_roles: list[str] = []
    role_errors: dict[str, str] = {}

    temporal_out: dict[str, dict[str, Any]] | None = None
    hydraulic_out: dict[str, dict[str, Any]] | None = None
    reports_out: dict[str, dict[str, Any]] | None = None
    impact_out: dict[str, dict[str, Any]] | None = None

    # Role 1: Temporal
    if "temporal" in disabled:
        missing_roles.append("temporal")
    else:
        try:
            fn = overrides.get("temporal", run_temporal_role)
            temporal_out = fn(conn)
        except Exception as exc:
            logger.exception("Temporal role failed; falling back without it.")
            missing_roles.append("temporal")
            role_errors["temporal"] = str(exc)

    # Role 2: Hydraulic
    if "hydraulic" in disabled:
        missing_roles.append("hydraulic")
    else:
        try:
            fn = overrides.get("hydraulic", run_hydraulic_role)
            hydraulic_out = fn(conn)
        except Exception as exc:
            logger.exception("Hydraulic role failed; falling back without it.")
            missing_roles.append("hydraulic")
            role_errors["hydraulic"] = str(exc)

    # Role 3: Citizen Reports NLP
    if "reports_nlp" in disabled:
        missing_roles.append("reports_nlp")
    else:
        try:
            fn = overrides.get("reports_nlp", run_reports_nlp_role)
            reports_out = fn(conn)
        except Exception as exc:
            logger.exception("Reports NLP role failed; falling back without it.")
            missing_roles.append("reports_nlp")
            role_errors["reports_nlp"] = str(exc)

    # Role 4: Impact Ranker
    if "impact" in disabled:
        missing_roles.append("impact")
    else:
        try:
            fn = overrides.get("impact", run_impact_role)
            impact_out = fn(conn, temporal_out)
        except Exception as exc:
            logger.exception("Impact role failed; falling back without it.")
            missing_roles.append("impact")
            role_errors["impact"] = str(exc)

    return fuse_dma_signals(
        conn,
        temporal_by_dma=temporal_out,
        hydraulic_by_dma=hydraulic_out,
        reports_by_dma=reports_out,
        impact_by_dma=impact_out,
        missing_roles=sorted(missing_roles),
        role_errors=role_errors,
    )
