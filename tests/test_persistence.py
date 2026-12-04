"""Scenario data stays until someone resets: it survives a restart and further runs, and only
bootstrap(reset=True) (the reset button) returns to the Data_Pack baseline, re-reading the files."""
from app import config
from app.engine import Engine


def _mode(engine, dma):
    return engine.item(dma)["mode"]


def test_default_keeps_data_across_restarts():
    assert config.RESET_ON_START is False


def test_scenario_survives_restart_and_reset_restores_baseline(tmp_path):
    db = str(tmp_path / "nrw.db")
    e = Engine(db)
    e.bootstrap()
    base_mode = _mode(e, "DMA-JTR-002")
    e.apply_scenario("A")
    assert _mode(e, "DMA-JTR-002") == "artifact_review"

    # restart without reset: the scenario is still applied
    e2 = Engine(db)
    e2.bootstrap(reset=False)
    e2.compute()
    assert e2.applied == ["A"]
    assert _mode(e2, "DMA-JTR-002") == "artifact_review"

    # a second scenario adds to the first instead of replacing it
    e2.apply_scenario("B")
    assert e2.applied == ["A", "B"]
    assert _mode(e2, "DMA-JTR-002") == "artifact_review"
    assert _mode(e2, "DMA-DHN-003") == "verification_first"

    # only the reset returns to the baseline
    e2.bootstrap(reset=True)
    assert e2.applied == []
    assert _mode(e2, "DMA-JTR-002") == base_mode


def test_sync_rebuilds_state_from_any_starting_point(engine):
    """Stateless instances (Vercel): the state the browser asks for is rebuilt from the data files."""
    assert engine.sync_scenarios(["A", "B"]) is True
    assert engine.applied == ["A", "B"]
    assert _mode(engine, "DMA-JTR-002") == "artifact_review"
    assert _mode(engine, "DMA-DHN-003") == "verification_first"
    assert engine.sync_scenarios(["A", "B"]) is False          # already there: nothing recomputed
    engine.sync_scenarios(["B"])                                # not a prefix: reset, then replay B
    assert engine.applied == ["B"] and _mode(engine, "DMA-JTR-002") != "artifact_review"
    engine.sync_scenarios(["B", "Z"])                           # unknown ids are ignored
    assert engine.applied == ["B"]
    engine.sync_scenarios([])
    assert engine.applied == []


def test_http_scenario_state_header(monkeypatch, tmp_path):
    from starlette.testclient import TestClient
    config.DB_PATH = ":memory:"
    config.LOG_DIR = tmp_path
    from app.main import app
    monkeypatch.setattr(config, "SCENARIO_SYNC", True)
    with TestClient(app) as c:
        r = c.get("/api/scenarios", headers={"X-Scenario-State": "-"})
        assert r.headers["X-Scenario-State"] == "-"
        r = c.post("/api/scenarios/A/apply", headers={"X-Scenario-State": "-"})
        assert r.status_code == 200 and r.headers["X-Scenario-State"] == "A"
        # another instance's view of the same browser: asking for "A" keeps A applied
        r = c.get("/api/scenarios", headers={"X-Scenario-State": "A"})
        assert [s["id"] for s in r.json() if s["applied"]] == ["A"]
        r = c.post("/api/admin/reset", headers={"X-Scenario-State": "A"})
        assert r.headers["X-Scenario-State"] == "-"
        assert not [s for s in c.get("/api/scenarios").json() if s["applied"]]
    monkeypatch.setattr(config, "SCENARIO_SYNC", False)
    with TestClient(app) as c:                                  # sync off (one instance): header ignored
        r = c.get("/api/scenarios", headers={"X-Scenario-State": "A"})
        assert "X-Scenario-State" not in r.headers
        assert not [s for s in r.json() if s["applied"]]
