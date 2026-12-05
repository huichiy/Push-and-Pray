from uuid import UUID

import pytest
from agents.testing import ScriptedModel
from fastapi.testclient import TestClient
from openai import OpenAIError

from app.main import app, get_core_model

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
    assert set(reply) == {"rfq_id", "status", "message"}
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
