from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.evaluation_replay import evaluation_session
from app.main import app, get_core_model
from app.stub_agents import StubCostAgent, StubSalesAgent


def test_live_model_and_tool_outputs_replay_offline(tmp_path, scripted_model, monkeypatch):
    client = TestClient(app)
    rfq = {
        "customer_name": "XYZ", "customer_email": "sales@xyz.example",
        "message": "Please quote 100 SS304 mounting brackets, 2mm, by 2026-12-20.",
    }
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model())
    with evaluation_session("repeat-order", 1, "live", directory=tmp_path) as live:
        first = client.post("/rfq", json=rfq)
        assert first.status_code == 200, first.text
        assert len(live.outputs["models"]) == 3
        assert len(live.outputs["sales"]) == len(live.outputs["cost"]) == 1

    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: None)
    monkeypatch.setattr(StubCostAgent, "build_draft_quote", AsyncMock(side_effect=AssertionError("live ERP")))
    monkeypatch.setattr(StubSalesAgent, "extract", AsyncMock(side_effect=AssertionError("live extraction")))
    with evaluation_session("repeat-order", 1, "replay", directory=tmp_path) as replay:
        repeated = client.post("/rfq", json=rfq)
        assert replay.source == "live"
    assert repeated.status_code == 200, repeated.text
    first_quote, repeated_quote = first.json(), repeated.json()
    assert first_quote.pop("rfq_id") != repeated_quote.pop("rfq_id")
    assert first_quote == repeated_quote
