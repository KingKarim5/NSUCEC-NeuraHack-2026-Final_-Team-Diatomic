"""Case workflow and immutable audit trail endpoints."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..db import get_connection
from ..services.runtime import runtime_state

router = APIRouter(prefix="/api/cases", tags=["cases"])

CaseStatus = Literal["open", "assigned", "acknowledged", "in_progress", "escalated", "closed"]

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "open": {"open", "assigned", "acknowledged", "in_progress", "escalated", "closed"},
    "assigned": {"assigned", "acknowledged", "in_progress", "escalated", "closed"},
    "acknowledged": {"acknowledged", "in_progress", "escalated", "closed"},
    "in_progress": {"in_progress", "escalated", "closed"},
    "escalated": {"escalated", "assigned", "acknowledged", "in_progress", "closed"},
    "closed": {"closed"},
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class CaseCreateRequest(BaseModel):
    dma_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1, max_length=200)
    owner: str | None = None
    assigned_crew_id: str | None = None
    recommended_action: str | None = None
    notes: str | None = None
    actor: str = Field(default="operator", min_length=1)


class CasePatchRequest(BaseModel):
    status: CaseStatus | None = None
    owner: str | None = None
    assigned_crew_id: str | None = None
    resolution_code: str | None = None
    notes: str | None = None
    actor: str = Field(default="operator", min_length=1)


@router.get("")
def list_cases() -> dict[str, Any]:
    """List all operational cases with status, owner, assigned crew, DMA ID, and timestamps."""
    conn = get_connection(runtime_state.db_path)
    try:
        rows = [
            dict(r)
            for r in conn.execute("SELECT * FROM cases ORDER BY updated_at DESC, case_id ASC").fetchall()
        ]
        return {"total": len(rows), "cases": rows}
    finally:
        conn.close()


@router.post("", status_code=201)
def create_case(payload: CaseCreateRequest) -> dict[str, Any]:
    """Create a new case for a DMA and record a 'created' entry in case_audit_log."""
    conn = get_connection(runtime_state.db_path)
    try:
        dma = conn.execute(
            "SELECT dma_id FROM dma_master WHERE dma_id = ?", (payload.dma_id,)
        ).fetchone()
        if dma is None:
            raise HTTPException(status_code=404, detail=f"DMA '{payload.dma_id}' not found")

        assignee_role = None
        if payload.assigned_crew_id is not None:
            crew = conn.execute(
                "SELECT crew_id, assignee_role FROM crews WHERE crew_id = ?",
                (payload.assigned_crew_id,),
            ).fetchone()
            if crew is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Crew '{payload.assigned_crew_id}' not found",
                )
            assignee_role = crew["assignee_role"]

        now = _utc_now()
        case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"
        initial_status = "assigned" if payload.assigned_crew_id else "open"

        conn.execute(
            """
            INSERT INTO cases (
                case_id, dma_id, wo_id, status, title, owner, assigned_crew_id,
                assignee_role, recommended_action, opened_at, updated_at, notes
            ) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_id,
                payload.dma_id,
                initial_status,
                payload.title,
                payload.owner,
                payload.assigned_crew_id,
                assignee_role,
                payload.recommended_action,
                now,
                now,
                payload.notes,
            ),
        )

        created_row = dict(
            conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
        )

        conn.execute(
            """
            INSERT INTO case_audit_log (
                case_id, wo_id, dma_id, action, actor, old_status, new_status,
                before_json, after_json, notes, created_at
            ) VALUES (?, NULL, ?, 'created', ?, NULL, ?, NULL, ?, ?, ?)
            """,
            (
                case_id,
                payload.dma_id,
                payload.actor,
                initial_status,
                json.dumps(created_row, ensure_ascii=False),
                payload.notes,
                now,
            ),
        )
        conn.commit()
        return {"case": created_row}
    finally:
        conn.close()


@router.patch("/{case_id}")
def update_case(case_id: str, payload: CasePatchRequest) -> dict[str, Any]:
    """Transition case status, update owner/crew/notes, and append an immutable audit entry."""
    conn = get_connection(runtime_state.db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM cases WHERE case_id = ?", (case_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found")

        before = dict(existing)
        old_status = before["status"]
        new_status = payload.status or old_status

        allowed = ALLOWED_TRANSITIONS.get(old_status, set())
        if new_status not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status transition '{old_status}' -> '{new_status}'",
            )

        new_crew_id = (
            payload.assigned_crew_id
            if payload.assigned_crew_id is not None
            else before["assigned_crew_id"]
        )
        new_assignee_role = before["assignee_role"]
        if payload.assigned_crew_id is not None:
            crew = conn.execute(
                "SELECT crew_id, assignee_role FROM crews WHERE crew_id = ?",
                (payload.assigned_crew_id,),
            ).fetchone()
            if crew is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Crew '{payload.assigned_crew_id}' not found",
                )
            new_assignee_role = crew["assignee_role"]

        now = _utc_now()
        new_owner = payload.owner if payload.owner is not None else before["owner"]
        new_resolution = (
            payload.resolution_code
            if payload.resolution_code is not None
            else before["resolution_code"]
        )
        new_notes = payload.notes if payload.notes is not None else before["notes"]
        new_closed_at = now if (new_status == "closed" and before["closed_at"] is None) else before["closed_at"]

        conn.execute(
            """
            UPDATE cases
            SET status = ?, owner = ?, assigned_crew_id = ?, assignee_role = ?,
                resolution_code = ?, notes = ?, closed_at = ?, updated_at = ?
            WHERE case_id = ?
            """,
            (
                new_status,
                new_owner,
                new_crew_id,
                new_assignee_role,
                new_resolution,
                new_notes,
                new_closed_at,
                now,
                case_id,
            ),
        )

        after = dict(
            conn.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
        )

        conn.execute(
            """
            INSERT INTO case_audit_log (
                case_id, wo_id, dma_id, action, actor, old_status, new_status,
                before_json, after_json, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_id,
                before["wo_id"],
                before["dma_id"],
                f"status_{new_status}" if new_status != old_status else "updated",
                payload.actor,
                old_status,
                new_status,
                json.dumps(before, ensure_ascii=False),
                json.dumps(after, ensure_ascii=False),
                payload.notes,
                now,
            ),
        )
        conn.commit()
        return {"case": after}
    finally:
        conn.close()


@router.get("/{case_id}/audit")
def get_case_audit(
    case_id: str,
    download: bool = Query(default=False, description="Set true to return JSON attachment header."),
) -> Any:
    """Return the chronological immutable audit trail for a case (optionally as downloadable JSON)."""
    conn = get_connection(runtime_state.db_path)
    try:
        case_row = conn.execute(
            "SELECT case_id, dma_id, status FROM cases WHERE case_id = ?", (case_id,)
        ).fetchone()
        if case_row is None:
            raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found")

        rows = conn.execute(
            """
            SELECT audit_id, case_id, wo_id, dma_id, action, actor,
                   old_status, new_status, notes, created_at AS ts
            FROM case_audit_log
            WHERE case_id = ?
            ORDER BY audit_id ASC
            """,
            (case_id,),
        ).fetchall()

        payload = {
            "case_id": case_id,
            "dma_id": case_row["dma_id"],
            "current_status": case_row["status"],
            "entry_count": len(rows),
            "audit_trail": [dict(r) for r in rows],
        }
        if download:
            return JSONResponse(
                content=payload,
                headers={
                    "Content-Disposition": f'attachment; filename="{case_id}_audit.json"'
                },
            )
        return payload
    finally:
        conn.close()
