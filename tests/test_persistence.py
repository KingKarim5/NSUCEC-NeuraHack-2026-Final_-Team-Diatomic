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
