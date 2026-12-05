from unittest.mock import AsyncMock, Mock

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app, get_core_model
from app.sales_agent import SalesAgent, SalesExtractionError

CONTACT = {"customer_name": "Example Fabrication", "customer_email": "orders@example.com"}
BROWSER = "a" * 64
COMPLETE = "100 SS304 mounting brackets, 2 mm thick, by 19 December 2030."
MISSING_THICKNESS = "100 SS304 mounting brackets, by 19 December 2030."


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CONVERSATION_DB_PATH", str(tmp_path / "rfqs.sqlite3"))
    monkeypatch.setenv("REVIEWER_ACCESS_TOKEN", "reviewer-test-token")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with TestClient(app) as client:
        yield client


def start(client, message, *, browser=BROWSER, contact=CONTACT):
    response = client.post("/conversation", json={**contact, "message": message, "browser_key": browser})
    assert response.status_code == 200
    return response.json()


def status_path(reply):
    return "/conversation/" + reply["status_url"].split("#rfq=", 1)[1]


def test_core_outage_quotes_conversation_in_safe_mode(client, monkeypatch, caplog):
    monkeypatch.setenv("SIMULATE_MODEL_429", "core")
    reply = start(client, COMPLETE)
    assert reply["status"] == "quoted"
    assert reply["quotation"]["total_price"] == "800.00"
    assert "Running in Safe Mode" in caplog.text
    assert client.get(status_path(reply)).json() == reply


@pytest.mark.parametrize("failure", ["all", "sales", "erp"])
def test_unavailable_conversation_parks_and_resumes(client, monkeypatch, failure):
    with monkeypatch.context() as outage:
        if failure == "all":
            outage.setenv("SIMULATE_MODEL_429", "all")
            extract = AsyncMock(side_effect=AssertionError("unexpected Sales call"))
            outage.setattr(SalesAgent, "extract", extract)
        elif failure == "sales":
            extract = AsyncMock(side_effect=SalesExtractionError("unavailable"))
            outage.setattr(SalesAgent, "extract", extract)
            outage.setattr("app.sales_agent_adapter.asyncio.sleep", AsyncMock())
        else:
            outage.setenv("SIMULATE_MODEL_429", "core")
            outage.setenv("ERP_DATABASE_URL", "unused")
            outage.setattr("app.erp_cost_agent.cost_rfq", Mock(side_effect=psycopg.OperationalError()))
        reply = start(client, COMPLETE)
        assert reply["status"] == "parked"
        assert "saved" in reply["message"]
        path = status_path(reply)
        assert client.get(path).json() == reply
        if failure != "erp":
            assert extract.await_count == (0 if failure == "all" else 3)
            assert reply["extraction"] is None

    monkeypatch.setenv("SIMULATE_MODEL_429", "core")
    resumed = client.post(path + "/clarify", json={"message": "Retry"}).json()
    assert resumed["status"] == "quoted"
    assert resumed["status_url"] == reply["status_url"]
    assert resumed["quotation"]["total_price"] == "800.00"


def test_sales_outage_during_clarification_keeps_pending_question(client, monkeypatch):
    reply = start(client, MISSING_THICKNESS)
    path = status_path(reply)
    monkeypatch.setenv("SIMULATE_MODEL_429", "all")
    parked = client.post(path + "/clarify", json={"message": "2 mm"}).json()
    assert parked["status"] == "parked"
    assert parked["message"] == reply["message"]
    assert client.get(path).json() == parked
    monkeypatch.setenv("SIMULATE_MODEL_429", "core")
    assert client.post(path + "/clarify", json={"message": "2 mm"}).json()["status"] == "quoted"


@pytest.mark.parametrize(("message", "status"), [
    ("Hi, can I order a pizza?", "off_topic"),
    ("Who won yesterday?", "off_topic"),
    ("Can you fabricate 30 plastic injection molded brackets?", "declined"),
    ("Please quote 20 printed circuit boards.", "declined"),
    ("Please quote a titanium hinge.", "clarification"),
])
def test_routes_off_topic_messages_and_clearly_outside_requests(client, message, status):
    reply = start(client, message)
    assert reply["status"] == status
    if status != "clarification":
        assert reply["extraction"] is None
        assert reply["status_url"] is None
        assert "sheet-metal" in reply["message"]


def test_greeting_fields_are_required_to_submit(client):
    response = client.post("/conversation", json={"message": COMPLETE})
    assert response.status_code == 422
    assert {item["loc"][-1] for item in response.json()["detail"]} == {"customer_name", "customer_email"}


def test_parks_and_resumes_the_same_clarification_without_escalating(client):
    reply = start(client, MISSING_THICKNESS)
    assert reply["status"] == "clarification"
    assert "thickness in mm" in reply["message"]
    path = status_path(reply)
    assert client.post(path + "/park").status_code == 204

    with TestClient(app) as returning_customer:
        parked = returning_customer.get(path)
        assert parked.json()["status"] == "parked"
        assert parked.json()["message"] == reply["message"]
        assert parked.headers["cache-control"] == "no-store"
        response = returning_customer.post(path + "/clarify", json={"message": "2.5"})

    assert response.json()["status"] == "received"
    fields = response.json()["extraction"]["line_items"][0]["extracted"]
    assert fields["thickness_mm"] == {"value": 2.5, "confidence": 1}
    assert fields["quantity"]["value"] == 100
    assert client.post(path + "/park").status_code == 204
    assert client.get(path).json()["status"] == "received"
    assert client.get("/conversation/review/escalations", headers={
        "Authorization": "Bearer reviewer-test-token",
    }).json() == []


def test_history_is_scoped_to_both_browser_and_email_and_requires_confirmation(client):
    assert start(client, COMPLETE)["status"] == "received"
    same_email_other_browser = start(client, MISSING_THICKNESS, browser="b" * 64)
    same_browser_other_email = start(
        client, MISSING_THICKNESS, contact={**CONTACT, "customer_email": "different@example.com"},
    )
    for reply in (same_email_other_browser, same_browser_other_email):
        assert "previously" not in reply["message"]

    reply = start(client, MISSING_THICKNESS)
    assert "previously 2.0" in reply["message"]
    assert reply["extraction"]["line_items"][0]["extracted"]["thickness_mm"]["value"] is None
    result = client.post(status_path(reply) + "/clarify", json={"message": "Yes."}).json()
    assert result["status"] == "received"
    assert result["extraction"]["line_items"][0]["extracted"]["thickness_mm"]["value"] == 2


def test_low_confidence_triggers_clarification(client, monkeypatch):
    real_extract = SalesAgent.extract

    async def uncertain_extract(self, rfq, feedback=None):
        extraction = await real_extract(self, rfq, feedback)
        extraction.line_items[0].extracted.thickness_mm.confidence = 0.5
        return extraction

    monkeypatch.setattr(SalesAgent, "extract", uncertain_extract)
    reply = start(client, COMPLETE)
    assert reply["status"] == "clarification"
    assert "thickness in mm" in reply["message"]


def test_incomplete_reply_creates_one_private_escalation_and_safe_holding_reply(client):
    reply = start(client, MISSING_THICKNESS)
    path = status_path(reply)
    escalated = client.post(path + "/clarify", json={"message": "I don't know"}).json()
    assert escalated["status_url"].startswith("/status/")
    assert escalated == {
        "status": "escalated",
        "message": "Thanks. Our team will review your RFQ. Use the status link to check for updates.",
        "status_url": escalated["status_url"],
        "extraction": None,
    }
    assert client.get(path).json() == escalated
    assert client.get(escalated["status_url"]).json() == {"status": "pending", "quotation": None}
    assert client.post(path + "/clarify", json={"message": "2 mm"}).json() == escalated
    assert client.get("/conversation/" + "x" * 43).status_code == 404

    endpoint = "/conversation/review/escalations"
    assert client.get(endpoint).status_code == 404
    assert client.get(endpoint, headers={"Authorization": "Bearer incorrect"}).status_code == 404
    review = client.get(endpoint, headers={"Authorization": "Bearer reviewer-test-token"})
    assert review.status_code == 200
    assert len(review.json()) == 1
    assert review.json()[0]["failed_rules"][0]["rule_id"] == "PR-04"
    assert review.json()[0]["draft_quote"]["customer"]["email"] == CONTACT["customer_email"]


def test_stale_deadline_is_not_suggested(client):
    assert start(client, COMPLETE.replace("2030", "2020"))["status"] == "received"
    reply = start(client, "100 SS304 mounting brackets, 2 mm thick.")
    assert reply["status"] == "clarification"
    assert "requested delivery date" in reply["message"]
    assert "2020" not in reply["message"]


def test_completed_clarification_uses_the_core_agent_and_can_quote(client, monkeypatch, scripted_model):
    reply = start(client, MISSING_THICKNESS)
    path = status_path(reply)
    model = scripted_model()
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: model)
    result = client.post(path + "/clarify", json={"message": "2 mm"})

    model.assert_complete()
    assert result.status_code == 200
    body = result.json()
    assert body["status"] == "quoted"
    assert body["quotation"]["total_price"] == "800.00"
    assert body["extraction"]["line_items"][0]["extracted"]["thickness_mm"]["value"] == 2
    assert client.get(path).json() == body


def test_live_core_escalation_returns_a_reviewer_status_link_without_internal_data(
    client, monkeypatch, judgement, scripted_model,
):
    judgement["checks"][0]["passed"] = False
    model = scripted_model()
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: model)
    reply = start(client, COMPLETE)

    model.assert_complete()
    assert reply["status"] == "escalated"
    assert set(reply) == {"status", "message", "status_url", "extraction"}
    assert reply["extraction"] is None
    assert reply["status_url"].startswith("/status/")
    assert client.get(reply["status_url"]).json() == {"status": "pending", "quotation": None}
    from app.review_api import get_review_store
    reports = get_review_store().all()
    assert len(reports) == 1
    assert reports[0].failed_rules[0].rule_id == "PR-01"
