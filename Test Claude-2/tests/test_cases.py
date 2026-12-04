import pytest

from app.cases import CaseError

COORD = {"actor": "Coordinator Rahim", "actor_role": "coordinator"}
LEAD = {"actor": "Lead Karim", "actor_role": "crew_lead"}


def gul_case(engine):
    return engine.cases.open_for("DMA-GUL-014")["case_id"]


def test_case_opened_with_linked_wo(engine):
    c = engine.cases.open_for("DMA-GUL-014")
    assert c["status"] == "new" and c["linked_wo"] == "WO-8831"


def test_full_lifecycle_with_audit(engine):
    cid = gul_case(engine)
    engine.case_action(cid, {"action": "assign", "assigned_to": "CREW-N1", **COORD})
    engine.case_action(cid, {"action": "acknowledge", **LEAD})
    engine.case_action(cid, {"action": "start", **LEAD})
    engine.case_action(cid, {"action": "resolve", "resolution_code": "leak_repaired", "notes": "clamped", **LEAD})
    c = engine.case_action(cid, {"action": "close", **COORD})
    assert c["status"] == "closed" and c["owner"] == "Coordinator Rahim" and c["assigned_to"] == "CREW-N1"
    actions = [a["action"] for a in c["audit"]]
    assert actions[0] == "case_opened" and actions[-5:] == ["assign", "acknowledge", "start", "resolve", "close"]


def test_review_required_blocks_assign_without_confirmation(engine):
    engine.apply_scenario("B")
    cid = engine.cases.open_for("DMA-DHN-003")["case_id"]
    with pytest.raises(CaseError) as e:
        engine.case_action(cid, {"action": "assign", "assigned_to": "CREW-N1", **COORD})
    assert e.value.status == 409
    c = engine.case_action(cid, {"action": "assign", "assigned_to": "CREW-N1", "evidence_reviewed": True, **COORD})
    assert c["status"] == "assigned"


def test_invalid_transition_and_permissions(engine):
    cid = gul_case(engine)
    with pytest.raises(CaseError):
        engine.case_action(cid, {"action": "close", **COORD})               # new -> close not allowed
    with pytest.raises(CaseError) as e:
        engine.case_action(cid, {"action": "assign", "assigned_to": "x", **LEAD})
    assert e.value.status == 403
    with pytest.raises(CaseError):
        engine.case_action(cid, {"action": "escalate", **COORD})            # reason required
    with pytest.raises(CaseError):
        engine.case_action(cid, {"action": "assign", "assigned_to": "CREW-N1", "actor": "", "actor_role": "coordinator"})


def test_escalate_and_false_positive(engine):
    cid = gul_case(engine)
    c = engine.case_action(cid, {"action": "escalate", "reason": "needs zone engineer", **COORD})
    assert c["status"] == "escalated"
    c = engine.case_action(cid, {"action": "mark_false_positive", "resolution_code": "demand_surge",
                                 "actor": "Analyst Nila", "actor_role": "nrw_analyst"})
    assert c["status"] == "false_positive"


def test_no_auto_dispatch(engine):
    for c in engine.cases.list():
        assert c["assigned_to"] is None                                     # system never assigns on its own
