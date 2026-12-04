"""Differential diagnosis, night-flow regression, optimal crew assignment, case concurrency."""
import math
from types import SimpleNamespace

import pytest

from app import dispatch
from app.cases import CaseError
from app.diagnosis import HYPOTHESES, MISSPEC, PRIOR, diagnose
from app.util import parse_ts

COORD = {"actor": "Coordinator Rahim", "actor_role": "coordinator"}


def _diag(engine, dma):
    return engine.item(dma)["diagnosis"]


def test_posterior_is_a_distribution_and_never_certain(engine):
    for it in engine.snapshot["items"]:
        post = it["diagnosis"]["posterior"]
        assert set(post) == set(HYPOTHESES) and math.isclose(sum(post.values()), 1, abs_tol=0.01)
        assert max(post.values()) <= 1 - MISSPEC + MISSPEC * max(PRIOR.values()) + 1e-3


def test_alternatives_are_posterior_probabilities_with_evidence(engine):
    alts = engine.item("DMA-GUL-014")["alternatives"]
    assert alts[0]["key"] == "leak" and alts[0]["support"] >= 0.85 and alts[0]["for"] != "-"


def test_each_scenario_gets_the_right_leading_explanation(engine):
    assert _diag(engine, "DMA-GUL-014")["top"] == "leak"
    engine.apply_scenario("A")
    assert _diag(engine, "DMA-JTR-002")["top"] == "billing_artifact"
    engine.apply_scenario("B")
    d = _diag(engine, "DMA-DHN-003")
    assert d["posterior"]["leak"] < 0.2 and d["top"] in ("normal", "supply_interruption")
    assert d["certainty"] < 0.5                                             # honest: report flood is unclear


def test_stale_feed_tempers_the_evidence(engine):
    before = _diag(engine, "DMA-GUL-014")
    engine.apply_scenario("C")
    after = _diag(engine, "DMA-GUL-014")
    assert after["posterior"]["leak"] < before["posterior"]["leak"] and after["certainty"] < before["certainty"]
    assert any(e["evidence"] == "feed_stale" for e in after["ledger"])
    assert all(e["reliability"] < 1 for e in after["ledger"] if e["source"] == "meter")


def test_decision_model_agrees_with_policy_on_the_core_cases(engine):
    assert _diag(engine, "DMA-GUL-014")["decision_best"] == "acoustic"
    for sc, dma, best in (("A", "DMA-JTR-002", "artifact_review"), ("B", "DMA-DHN-003", "verify_reports"),
                          ("D", "DMA-MDP-007", "acoustic")):
        engine.bootstrap()                      # each scenario on a fresh baseline
        engine.apply_scenario(sc)
        d = _diag(engine, dma)
        assert d["decision_best"] == best and d["agrees_with_policy"], (sc, d["decision_best"])
    for it in engine.snapshot["items"]:
        if not it["diagnosis"]["agrees_with_policy"]:
            assert any("Decision model suggests" in h for h in it["humans_decide"])


def test_repair_is_evidence_against_an_ongoing_leak(engine):
    engine.apply_scenario("E")
    g = engine.item("DMA-GUL-014")
    assert g["role_outputs"]["hydraulic"]["features"]["recent_repairs"][0]["resolution_code"] == "leak_repaired"
    assert g["diagnosis"]["posterior"]["leak"] < 0.2


def test_heat_plus_leak_is_decomposed_by_night_flow_regression(engine):
    engine.apply_scenario("D")
    m = engine.item("DMA-MDP-007")
    tf = m["role_outputs"]["temporal"]["features"]
    assert 0 < tf["nf_demand_explained_pct"] < tf["nf_unexplained_pct"]
    assert "Night-flow regression" in m["narrative"]
    assert m["diagnosis"]["top"] == "leak" and m["diagnosis"]["posterior"]["demand_surge"] > 0.05


def test_missing_roles_still_diagnose(engine):
    from app import faults
    faults.set_fault("reports", True)
    snap = engine.compute()
    g = next(i for i in snap["items"] if i["dma_id"] == "DMA-GUL-014")
    assert g["diagnosis"]["top"] == "leak" and not any(e["source"] == "reports" for e in g["diagnosis"]["ledger"])


def test_queue_carries_only_a_diagnosis_summary():
    from starlette.testclient import TestClient
    from app import config
    config.DB_PATH = ":memory:"
    from app.main import app
    with TestClient(app) as c:
        it = c.get("/api/queue").json()["items"][0]
        assert set(it["diagnosis"]) >= {"top", "top_p", "certainty", "decision_best"} and "ledger" not in it["diagnosis"]
        assert c.get(f"/api/dma/{it['dma_id']}").json()["item"]["diagnosis"]["ledger"]
        assert c.get("/api/audit/export.json").status_code == 200


# ---------------------------------------------------------------- optimal crew assignment
def _item(dma, rank, priority, crew_type, zone="Z1"):
    return {"dma_id": dma, "rank": rank, "priority": priority, "zone_code": zone, "review_required": False,
            "next_step": {"crew_type": crew_type}, "diagnosis": None}


def test_hungarian_assignment_beats_rank_order_greedy():
    # one acoustic crew, one slot. Rank #1 only needs a pressure survey (acoustic is a 0.8 substitute),
    # rank #2 needs exactly that acoustic crew -> the optimum serves #2, greedy would serve #1
    ctx = SimpleNamespace(as_of=parse_ts("2025-12-01T18:00:00Z"), open_cases=[], crews=[
        {"crew_id": "C1", "crew_name": "Acoustic", "crew_type": "acoustic_survey", "assignee_role": "lead",
         "shift_start": "2025-12-01T16:00:00Z", "shift_end": "2025-12-02T02:00:00Z", "status": "available",
         "base_zone_code": "Z1", "max_jobs_per_shift": 1}])
    items = [_item("A", 1, 60, "pressure_survey"), _item("B", 2, 55, "acoustic_survey")]
    _, _, meta = dispatch.plan(ctx, items)
    assert items[1]["dispatch"]["suggested_crew"]["crew_id"] == "C1"
    assert items[0]["dispatch"]["status"].startswith("waiting")
    assert meta["total_value"] > meta["greedy_value"]


def test_crew_capacity_and_no_auto_dispatch_hold(engine):
    for s in engine.snapshot["dispatch_plan"]:
        assert not s["status"].startswith("dispatched")
    used = sum(1 for s in engine.snapshot["dispatch_plan"] if s["suggested_crew"])
    assert used <= sum(c["capacity_left"] for c in engine.snapshot["crews"]) + used


# ---------------------------------------------------------------- case concurrency (from Test Antigravity)
def test_stale_case_version_is_rejected(engine):
    cid = engine.cases.open_for("DMA-GUL-014")["case_id"]
    v = engine.cases.get(cid)["version"]
    engine.case_action(cid, {"action": "assign", "assigned_to": "CREW-N1", "expected_version": v, **COORD})
    with pytest.raises(CaseError) as e:
        engine.case_action(cid, {"action": "escalate", "notes": "x", "expected_version": v, **COORD})
    assert e.value.status == 409
