"""Scenario replay, ingest error inspection, and live resilience toggle endpoints."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from ..db import get_connection
from ..services.runtime import runtime_state
from ..services.scenarios import SUPPORTED_ACTIONS, replay_scenario

router = APIRouter(prefix="/api", tags=["operations"])


class ToggleRoleRequest(BaseModel):
    role: Literal["hydraulic", "temporal", "reports_nlp", "ranker", "impact"]
    enabled: bool


@router.post("/scenarios/{scenario_id}/replay")
def trigger_scenario_replay(
    scenario_id: str,
    reset_first: bool = Query(default=False, description="Reset DB to baseline before replaying."),
) -> dict[str, Any]:
    """Trigger reset, Scenarios A-E, or invalid_ingest against the active SQLite DB."""
    key = scenario_id.strip().lower()
    if key not in SUPPORTED_ACTIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scenario_id '{scenario_id}'. Expected one of: {', '.join(SUPPORTED_ACTIONS)}.",
        )

    result = replay_scenario(
        key,
        db_path=runtime_state.db_path,
        reset_first=reset_first,
    )
    if key == "reset":
        runtime_state.reset_state()
    elif key != "invalid_ingest":
        runtime_state.set_active_scenario(key, reset_first=reset_first)

    return {
        "active_scenario": runtime_state.active_scenario,
        "applied_scenarios": list(runtime_state.applied_scenarios),
        "result": result,
    }


@router.get("/ingest/errors")
def get_ingest_errors(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    """Return rejected rows logged in ingest_errors."""
    conn = get_connection(runtime_state.db_path)
    try:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT error_id, source_file, row_number, entity_type, reason, raw_payload, created_at
                FROM ingest_errors
                ORDER BY error_id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        ]
        total = conn.execute("SELECT COUNT(*) FROM ingest_errors").fetchone()[0]
        return {
            "total": total,
            "errors": rows,
        }
    finally:
        conn.close()


@router.post("/resilience/toggle-role")
def toggle_intelligence_role(payload: ToggleRoleRequest) -> dict[str, Any]:
    """Enable or disable an intelligence role live to test fallback fusion behavior."""
    try:
        disabled = runtime_state.toggle_role(payload.role, payload.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "role": payload.role,
        "enabled": payload.enabled,
        "disabled_roles": disabled,
        "fallback_active": len(disabled) > 0,
    }
