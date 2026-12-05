from contextlib import nullcontext
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import psycopg
import pytest
from agents.testing import ScriptedModel
from fastapi.testclient import TestClient
from openai import OpenAIError

from app.erp import PostgresERP
from app.fixtures import fixture_draft_quote
from app.main import app, get_core_model
from app.sales_agent import SalesAgent, SalesExtraction, SalesExtractionError, SalesLineItem

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


@pytest.fixture
def use_model(monkeypatch):
    monkeypatch.delenv("ERP_DATABASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    def inject(model):
        monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: model)

    return inject


def test_submit_rfq_returns_only_customer_facing_quotation(rfq, scripted_model, use_model):
    use_model(scripted_model())
    response = client.post(
        "/rfq",
        json=rfq.model_dump(),
        headers={"Origin": "http://localhost:3000"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    quotation = response.json()
    assert str(UUID(quotation["rfq_id"])) == quotation["rfq_id"]
    assert quotation == {
        "rfq_id": quotation["rfq_id"],
        "customer": {"name": "Sample Customer", "email": "customer@example.com"},
        "line_items": [
            {
                "part_name": "SS304 mounting bracket",
                "quantity": 100,
                "unit_price": "8.00",
                "line_total": "800.00",
            }
        ],
        "total_price": "800.00",
        "currency": "RM",
        "is_demo": False,
    }


def test_escalation_returns_holding_reply_and_appears_after_fixtures(
    rfq, judgement, scripted_model, use_model, monkeypatch
):
    monkeypatch.setattr("app.main.received_escalations", [])
    before = client.get("/escalations").json()
    judgement["checks"][0]["passed"] = False
    use_model(scripted_model())
    response = client.post("/rfq", json=rfq.model_dump())
    assert response.status_code == 202
    reply = response.json()
    assert set(reply) == {"rfq_id", "status", "message", "status_path"}
    assert client.get(reply["status_path"]).json() == {"status": "pending", "quotation": None}
    assert reply["status"] == "escalated"
    assert reply["message"]
    entries = client.get("/escalations").json()
    assert entries[:-1] == before
    assert entries[-1]["rfq_id"] == reply["rfq_id"]
    assert [r["rule_id"] for r in entries[-1]["failed_rules"]] == ["PR-01"]


def test_model_unavailable_returns_503(rfq, use_model):
    use_model(ScriptedModel([OpenAIError("unavailable")]))
    response = client.post("/rfq", json=rfq.model_dump())
    assert response.status_code == 503
    assert response.json()["detail"]


@pytest.mark.parametrize("configured", [False, True], ids=["stub", "real"])
def test_sales_provider_failure_only_affects_configured_rfq(
    rfq, scripted_model, use_model, monkeypatch, configured
):
    use_model(scripted_model())
    if configured:
        monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    extract = AsyncMock(side_effect=SalesExtractionError("Sales provider unavailable"))
    monkeypatch.setattr(SalesAgent, "extract", extract)

    response = client.post("/rfq", json=rfq.model_dump())
    if configured:
        extract.assert_awaited_once_with(rfq, None)
        assert response.status_code == 503
        assert response.json() == {"detail": "We couldn't complete your RFQ review. Please try again."}
    else:
        extract.assert_not_awaited()
        assert response.status_code == 200


def test_missing_description_reaches_review_with_no_erp_match(
    rfq, judgement, scripted_model, use_model, monkeypatch
):
    next(c for c in judgement["checks"] if c["rule_id"] == "PR-01")["passed"] = False
    use_model(scripted_model())
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setenv("ERP_DATABASE_URL", "postgresql://erp.invalid/quotes")
    monkeypatch.setattr("app.main.received_escalations", [])
    fields = fixture_draft_quote().line_items[0].extracted
    line = SalesLineItem(description=None, description_confidence=0, extracted=fields)
    monkeypatch.setattr(SalesAgent, "extract", AsyncMock(return_value=SalesExtraction(line_items=[line])))
    connection = Mock()
    open_erp = Mock(return_value=nullcontext(PostgresERP(connection)))
    monkeypatch.setattr("app.cost_agent.open_erp", open_erp)

    response = client.post("/rfq", json=rfq.model_dump())
    assert response.status_code == 202
    entry = next(item for item in client.get("/escalations").json() if item["rfq_id"] == response.json()["rfq_id"])
    assert entry["rfq_id"] == response.json()["rfq_id"]
    assert "PR-01" in [c["rule_id"] for c in entry["failed_rules"]]
    item = entry["draft_quote"]["line_items"][0]
    assert item["part_match"] is None
    assert item["extracted"] == fields.model_dump(mode="json")
    open_erp.assert_called_once_with("postgresql://erp.invalid/quotes")
    connection.execute.assert_not_called()


@pytest.mark.parametrize("configured", [False, True], ids=["stub", "erp"])
def test_rfq_uses_erp_only_when_configured(rfq, scripted_model, use_model, monkeypatch, configured):
    use_model(scripted_model())
    if configured:
        monkeypatch.setenv("ERP_DATABASE_URL", "postgresql://erp.invalid/quotes")
    cost = Mock(side_effect=psycopg.OperationalError("ERP connection failed"))
    monkeypatch.setattr("app.erp_cost_agent.cost_rfq", cost)

    response = client.post("/rfq", json=rfq.model_dump())
    if configured:
        cost.assert_called_once()
        assert response.status_code == 503
        assert response.json() == {"detail": "We couldn't complete your RFQ review. Please try again."}
    else:
        cost.assert_not_called()
        assert response.status_code == 200
        assert response.json()["total_price"] == "800.00"


def test_submit_rfq_rejects_a_blank_message():
    response = client.post(
        "/rfq",
        json={
            "customer_name": "Sample Customer",
            "customer_email": "customer@example.com",
            "message": "  ",
        },
    )

    assert response.status_code == 422
