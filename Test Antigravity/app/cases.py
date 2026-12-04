"""Human-owned case workflow with an append-only audit trail.

new -> assigned -> acknowledged -> in_progress -> resolved -> closed
any open state -> escalated (-> assigned again) | false_positive (NRW analyst) -> closed
The system opens cases and suggests next steps, but only a named human can assign a crew.
"""
import json
import re

from . import metrics
from .logging_setup import log
from .util import now_iso

OPEN_STATES = {"new", "assigned", "acknowledged", "in_progress", "escalated"}
ALL_STATES = OPEN_STATES | {"resolved", "closed", "false_positive"}
TRANSITIONS = {
    "assign": ({"new", "escalated", "assigned", "acknowledged"}, "assigned"),
    "acknowledge": ({"assigned"}, "acknowledged"),
    "start": ({"assigned", "acknowledged"}, "in_progress"),
    "escalate": ({"new", "assigned", "acknowledged", "in_progress"}, "escalated"),
    "resolve": ({"assigned", "acknowledged", "in_progress", "escalated"}, "resolved"),
    "mark_false_positive": (OPEN_STATES, "false_positive"),
    "close": ({"resolved", "false_positive"}, "closed"),
    "reopen": ({"resolved", "closed", "false_positive"}, "new"),
    "note": (ALL_STATES, None),
}
ROLE_ACTIONS = {
    "coordinator": set(TRANSITIONS),
    "crew_lead": {"acknowledge", "start", "resolve", "escalate", "note"},
    "nrw_analyst": {"mark_false_positive", "note", "escalate"},
}
_ACTOR = re.compile(r"^[\w .\-@]{2,60}$", re.UNICODE)


class CaseError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


class Cases:
    def __init__(self, db):
        self.db = db

    def _audit(self, case_id, action, actor, actor_role, frm, to, details, sim_ts):
        self.db.execute(
            "INSERT INTO audit(ts,sim_ts,entity_type,entity_id,action,actor,actor_role,from_status,to_status,details)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (now_iso(), sim_ts, "case", case_id, action, actor, actor_role, frm, to,
             json.dumps(details, ensure_ascii=False, default=str)))

    def get(self, case_id):
        c = self.db.one("SELECT * FROM cases WHERE case_id=?", (case_id,))
        if not c:
            raise CaseError("case not found", 404)
        c["audit"] = self.audit_for(case_id)
        c["version"] = len(c["audit"])
        return c

    def audit_for(self, case_id):
        rows = self.db.query("SELECT * FROM audit WHERE entity_type='case' AND entity_id=? ORDER BY id", (case_id,))
        for r in rows:
            r["details"] = json.loads(r["details"] or "{}")
        return rows

    def list(self, status=None):
        if status == "open":
            q = "SELECT * FROM cases WHERE status IN (%s) ORDER BY priority_at_open DESC" % \
                ",".join("?" * len(OPEN_STATES))
            return self.db.query(q, tuple(OPEN_STATES))
        return self.db.query("SELECT * FROM cases ORDER BY updated_at DESC")

    def open_for(self, dma):
        q = "SELECT * FROM cases WHERE dma_id=? AND status IN (%s)" % ",".join("?" * len(OPEN_STATES))
        return self.db.one(q, (dma, *OPEN_STATES))

    def ensure(self, items, work_orders, sim_ts):
        """Open a case for every DMA that needs attention; refresh suggestions on open cases."""
        n = self.db.one("SELECT COUNT(*) n FROM cases")["n"]
        for it in items:
            needs = it["priority"] >= 30 or any(p["type"] not in ("feed_degraded", "demand_surge")
                                                for p in it["patterns"])
            cur = self.open_for(it["dma_id"])
            if cur:
                if cur["next_step"] != it["next_step"]["action"] or bool(cur["review_required"]) != it["review_required"]:
                    self.db.execute("UPDATE cases SET next_step=?, review_required=?, updated_at=? WHERE case_id=?",
                                    (it["next_step"]["action"], int(it["review_required"]), now_iso(), cur["case_id"]))
                    self._audit(cur["case_id"], "system_refresh", "system:fusion", "system", cur["status"],
                                cur["status"], {"next_step": it["next_step"]["action"],
                                                "review_required": it["review_required"],
                                                "confidence": it["confidence"], "mode": it["mode"]}, sim_ts)
                continue
            if not needs or it.get("fallback"):
                continue
            # A case closed recently (e.g. leak repaired) is not auto-reopened on residual signals;
            # it needs strong new evidence (or a human can open one manually).
            recent = self.db.one("SELECT case_id FROM cases WHERE dma_id=? AND status IN ('closed','resolved',"
                                 "'false_positive') ORDER BY updated_at DESC", (it["dma_id"],))
            if recent and it["priority"] < 50:
                continue
            n += 1
            case_id = f"CASE-{n:04d}"
            wo = next((w for w in work_orders if w["dma_id"] == it["dma_id"] and w["status"] != "closed"
                       and w["type"] == "suspected_leak"), None) or \
                next((w for w in work_orders if w["dma_id"] == it["dma_id"] and w["status"] != "closed"), None)
            ts = now_iso()
            self.db.execute(
                "INSERT INTO cases(case_id,dma_id,status,owner,assigned_to,next_step,priority_at_open,review_required,"
                "linked_wo,created_at,updated_at,sim_created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (case_id, it["dma_id"], "new", None, None, it["next_step"]["action"], it["priority"],
                 int(it["review_required"]), wo["wo_id"] if wo else None, ts, ts, sim_ts))
            self._audit(case_id, "case_opened", "system:fusion", "system", None, "new",
                        {"priority": it["priority"], "confidence": it["confidence"], "mode": it["mode"],
                         "headline": it["headline"], "linked_wo": wo["wo_id"] if wo else None,
                         "wo_owner_role": wo["assignee_role"] if wo else None}, sim_ts)
            log("cases", "case opened", case_id=case_id, dma_id=it["dma_id"], priority=it["priority"])

    def act(self, case_id, body, item, sim_ts):
        action = body.get("action")
        actor = (body.get("actor") or "").strip()
        role = body.get("actor_role") or "coordinator"
        if action not in TRANSITIONS:
            raise CaseError(f"unknown action '{action}'")
        if not _ACTOR.match(actor):
            raise CaseError("actor (2-60 chars) is required - every action is attributed to a named person")
        if role not in ROLE_ACTIONS:
            raise CaseError(f"unknown actor_role '{role}'")
        if action not in ROLE_ACTIONS[role]:
            raise CaseError(f"role '{role}' may not '{action}'", 403)
        c = self.get(case_id)
        expected_ver = body.get("expected_version")
        if expected_ver is not None and c["version"] != expected_ver:
            raise CaseError("case was modified by another operator (stale version); reload and retry", 409)
        expected_ts = body.get("expected_updated_at")
        if expected_ts and c.get("updated_at") != expected_ts:
            raise CaseError("case was modified by another operator (stale version); reload and retry", 409)
        allowed, to = TRANSITIONS[action]
        if c["status"] not in allowed:
            raise CaseError(f"cannot '{action}' a case in status '{c['status']}'", 409)
        to = to or c["status"]
        details = {k: v for k, v in body.items()
                   if k not in ("action", "actor", "actor_role", "expected_version", "expected_updated_at")
                   and v not in (None, "")}
        for k, v in details.items():
            if isinstance(v, str) and len(v) > 500:
                raise CaseError(f"{k} too long")
        sets = {"status": to, "updated_at": now_iso()}
        if action == "assign":
            if not body.get("assigned_to"):
                raise CaseError("assigned_to (crew id or person) is required")
            if (item or {}).get("review_required") or c["review_required"]:
                if not body.get("evidence_reviewed"):
                    raise CaseError("Human review required: confirm you reviewed the evidence "
                                    "(evidence_reviewed=true) before assigning", 409)
            sets["owner"] = body.get("owner") or actor
            sets["assigned_to"] = body["assigned_to"]
            details["snapshot"] = {"priority": (item or {}).get("priority"),
                                   "confidence": (item or {}).get("confidence"), "mode": (item or {}).get("mode")}
        if action == "escalate" and not body.get("reason"):
            raise CaseError("reason is required to escalate")
        if action in ("resolve", "mark_false_positive"):
            if not body.get("resolution_code"):
                raise CaseError("resolution_code is required")
            sets["resolution_code"] = body["resolution_code"]
            if body.get("notes"):
                sets["notes"] = body["notes"]
        if body.get("next_step"):
            sets["next_step"] = body["next_step"]
        cols = ",".join(f"{k}=?" for k in sets)
        self.db.execute(f"UPDATE cases SET {cols} WHERE case_id=?", (*sets.values(), case_id))
        self._audit(case_id, action, actor, role, c["status"], to, details, sim_ts)
        metrics.CASE_TRANSITIONS.inc(action=action)
        log("cases", "case transition", case_id=case_id, action=action, actor_role=role,
            from_status=c["status"], to_status=to)
        return self.get(case_id)

    def sync_work_order(self, wo, sim_ts):
        """Scenario E: field system closed the WO -> close the linked case, keep the owner."""
        c = self.db.one("SELECT * FROM cases WHERE linked_wo=? ORDER BY created_at DESC", (wo["wo_id"],))
        if not c or c["status"] not in OPEN_STATES | {"resolved"} or wo["status"] != "closed":
            return None
        self.db.execute("UPDATE cases SET status='closed', resolution_code=?, notes=?, updated_at=? WHERE case_id=?",
                        (wo.get("resolution_code"), wo.get("notes"), now_iso(), c["case_id"]))
        self._audit(c["case_id"], "close_via_work_order", f"feed:work_order_update", "field_system", c["status"],
                    "closed", {"wo_id": wo["wo_id"], "closed_at": wo.get("closed_at"),
                               "resolution_code": wo.get("resolution_code"), "notes": wo.get("notes"),
                               "owner_preserved": c["owner"], "assigned_to_preserved": c["assigned_to"],
                               "wo_assignee_role_preserved": wo.get("assignee_role")}, sim_ts)
        metrics.CASE_TRANSITIONS.inc(action="close_via_work_order")
        log("cases", "case closed via work order", case_id=c["case_id"], wo_id=wo["wo_id"])
        return c["case_id"]
