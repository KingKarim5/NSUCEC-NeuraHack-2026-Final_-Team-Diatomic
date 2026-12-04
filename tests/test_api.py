"""HTTP contract tests through the real ASGI app (what the UI and the load test call)."""
import pytest
from starlette.testclient import TestClient

from app import config, faults


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    config.DB_PATH = ":memory:"
    config.LOG_DIR = tmp_path_factory.mktemp("logs")
    from app.main import app
    with TestClient(app) as c:          # runs the lifespan -> bootstrap from Data_Pack
        yield c
    faults.clear()


def test_health_ready_metrics(client):
    assert client.get("/health").json()["status"] == "ok"
    rd = client.get("/ready").json()
    assert rd["checks"]["db"] == "ok" and set(rd["checks"]["roles"]) >= {"temporal", "hydraulic", "reports",
                                                                         "impact", "fusion"}
    m = client.get("/metrics").text
    assert "nrw_http_requests_total" in m and "nrw_dma_confidence" in m


def test_queue_contract(client):
    r = client.get("/api/queue")
    assert r.status_code == 200 and r.headers["X-Policy-Version"].startswith("fusion-policy")
    q = r.json()
    it = q["items"][0]
    for k in ("rank", "dma_id", "priority", "confidence", "confidence_label", "review_required", "mode", "factors",
              "next_step", "dispatch", "card", "alert_bn", "policy_trace", "last_live_at", "metrics_observed_at",
              "late_hours"):
        assert k in it, k
    assert "role_outputs" not in it                      # queue stays light; detail endpoint has evidence
    d = client.get(f"/api/dma/{it['dma_id']}").json()
    assert d["item"]["role_outputs"]["temporal"]["features"] and d["series"]


def test_scenarios_listed_and_replayed(client):
    ids = [s["id"] for s in client.get("/api/scenarios").json()]
    assert ids[:5] == ["A", "B", "C", "D", "E"]
    r = client.post("/api/scenarios/BC/apply").json()
    assert [x["scenario"] for x in r] == ["B", "C"]
    q = client.get("/api/queue").json()
    modes = {i["dma_id"]: i["mode"] for i in q["items"]}
    assert modes["DMA-DHN-003"] == "verification_first" and modes["DMA-GUL-014"] == "degraded"
    client.post("/api/admin/reset")


def test_invalid_ingest_via_api(client):
    body = open(config.DATA_PACK_DIR / "samples" / "invalid_ingest.csv", encoding="utf-8").read()
    r = client.post("/api/ingest/dma_metrics?source=test", content=body.encode()).json()
    assert r["accepted"] == 0 and r["rejected"] == 6
    rej = client.get("/api/ingest/rejections").json()
    assert len(rej) >= 6 and all(x["reasons"] for x in rej)


def test_case_requires_named_actor_and_review(client):
    q = client.get("/api/queue").json()
    case_id = next(i["case"]["case_id"] for i in q["items"] if i["case"] and i["review_required"])
    r = client.post(f"/api/cases/{case_id}/actions", json={"action": "assign", "assigned_to": "CREW-N1"})
    assert r.status_code == 400                           # no actor
    r = client.post(f"/api/cases/{case_id}/actions",
                    json={"action": "assign", "actor": "Coordinator Rahim", "assigned_to": "CREW-N1"})
    assert r.status_code == 409                           # review required -> evidence_reviewed needed
    r = client.post(f"/api/cases/{case_id}/actions", json={"action": "assign", "actor": "Coordinator Rahim",
                                                           "assigned_to": "CREW-N1", "evidence_reviewed": True})
    assert r.status_code == 200 and r.json()["status"] == "assigned" and r.json()["owner"] == "Coordinator Rahim"
    assert client.get("/api/audit/export.csv").text.count(case_id) >= 2


def test_cross_origin_write_rejected(client):
    r = client.post("/api/admin/reset", headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/admin/faults", json={"name": "reports", "on": False},
                    headers={"Origin": "http://testserver"})
    assert r.status_code == 200
