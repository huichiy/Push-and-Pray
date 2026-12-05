from contextlib import nullcontext
from datetime import date
from unittest.mock import AsyncMock, Mock, call
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import core_agent
from app.erp import PostgresERP
from app.fixtures import fixture_draft_quote
from app.main import app, get_core_model
from app.review import ReviewStore
from app.review_api import get_review_store
from app.sales_agent import SalesAgent, SalesExtraction, SalesExtractionError, SalesLineItem
from app.sales_agent_adapter import RealSalesAgent

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


@pytest.fixture
def use_model(monkeypatch):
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


def test_escalation_returns_holding_reply_and_is_listed_with_fixtures(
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
    entries = {e["rfq_id"]: e for e in client.get("/escalations").json()}
    submitted = entries.pop(reply["rfq_id"])
    assert entries == {e["rfq_id"]: e for e in before}
    assert [r["rule_id"] for r in submitted["failed_rules"]] == ["PR-01"]


def test_core_simulation_without_key_uses_stub_sales_and_checks_history(rfq, monkeypatch):
    monkeypatch.setenv("SIMULATE_MODEL_429", "core")
    draft = fixture_draft_quote()
    draft.line_items[0].reference_quote.unit_cost = None
    monkeypatch.setattr("app.stub_agents.fixture_draft_quote", lambda: draft)
    extract = AsyncMock(side_effect=AssertionError("unexpected Sales provider call"))
    monkeypatch.setattr(SalesAgent, "extract", extract)
    response = client.post("/rfq", json=rfq.model_dump())
    assert response.status_code == 202
    assert response.json()["status"] == "escalated"
    rfq_id = response.json()["rfq_id"]
    entry = client.get(f"/escalations/{rfq_id}").json()["escalation"]
    assert [(c["rule_id"], c["checked_by"]) for c in entry["failed_rules"]] == [("PR-07", "code")]
    extract.assert_not_awaited()


def test_core_simulation_quotes_routine_demo_rfq(rfq, monkeypatch):
    monkeypatch.setenv("SIMULATE_MODEL_429", "core")
    judgement_checks = core_agent._judgement_checks
    judgements = []

    async def check_on_demo_date(run, model, notices):
        run.rfq_date = date(2026, 12, 5)
        result = await judgement_checks(run, model, notices)
        judgements.append(result)
        return result

    monkeypatch.setattr(core_agent, "_judgement_checks", check_on_demo_date)
    rfq.message = "Please quote 100 SS304 brackets, 2 mm, delivery 19 Dec 2026."
    response = client.post("/rfq", json=rfq.model_dump())
    assert response.status_code == 200
    assert response.json()["currency"] == "RM"
    assert response.json()["total_price"] == "800.00"
    [(checks, safe_mode)] = judgements
    assert safe_mode is True
    history = next(check for check in checks if check.rule_id == "PR-07")
    assert history.passed and history.checked_by == "code"


def test_invalid_judgement_still_returns_503(rfq, use_model, scripted_model, judgement):
    judgement["checks"].pop()
    use_model(scripted_model())
    response = client.post("/rfq", json=rfq.model_dump())
    assert response.status_code == 503
    assert response.json()["detail"]


def assert_parked(response, rfq):
    assert response.status_code == 202
    reply = response.json()
    assert reply["status"] == "parked" and reply["message"]
    status = {"status": "parked", "quotation": None}
    assert client.get(reply["status_path"]).json() == status
    token = reply["status_path"].split("/")[-1]
    assert token != reply["rfq_id"]
    reopened = ReviewStore(get_review_store().path)
    assert reopened.customer_status(token) == status
    with reopened.connect() as db:
        row = db.execute("SELECT * FROM parked_rfqs WHERE rfq_id=?", (reply["rfq_id"],)).fetchone()
    assert type(rfq).model_validate_json(row["request"]) == rfq
    assert row["reason"] and row["created_at"]
    assert reply["rfq_id"] not in [e["rfq_id"] for e in client.get("/escalations").json()]


def test_all_models_simulated_unavailable_parks_without_provider_calls(rfq, monkeypatch):
    monkeypatch.setenv("SIMULATE_MODEL_429", "all")
    extract = AsyncMock(side_effect=AssertionError("unexpected provider call"))
    monkeypatch.setattr(SalesAgent, "extract", extract)
    response = client.post("/rfq", json=rfq.model_dump())
    assert_parked(response, rfq)
    extract.assert_not_awaited()


@pytest.mark.parametrize("configured", [False, True], ids=["stub", "real"])
def test_sales_provider_failure_only_affects_configured_rfq(
    rfq, scripted_model, use_model, monkeypatch, configured
):
    use_model(scripted_model())
    if configured:
        monkeypatch.setenv("OPENAI_API_KEY", "test-only")
        monkeypatch.setattr("app.main.RealSalesAgent", lambda: RealSalesAgent(retry_delays=(0, 0)))
    extract = AsyncMock(side_effect=SalesExtractionError("Sales provider unavailable"))
    monkeypatch.setattr(SalesAgent, "extract", extract)

    response = client.post("/rfq", json=rfq.model_dump())
    if configured:
        assert extract.await_args_list == [call(rfq, None)] * 3
        assert_parked(response, rfq)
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
    rfq_id = response.json()["rfq_id"]
    entry = next(e for e in client.get("/escalations").json() if e["rfq_id"] == rfq_id)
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
        assert_parked(response, rfq)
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
