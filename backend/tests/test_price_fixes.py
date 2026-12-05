import asyncio
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from agents.testing import ScriptedModel
from fastapi.testclient import TestClient
from openai import OpenAIError

from app.contracts import Escalation, Quotation
from app.core_agent import resolve_price_fix, run_core_agent
from app.fixtures import fixture_draft_quote
from app.guardrails import check_guardrails
from app.main import app, get_core_model
from app.price_fixes import PriceFixProposal, price_history_check, propose_price_fix
from app.review import ReviewStore
from app.stub_agents import StubCostAgent, StubSalesAgent


@pytest.fixture
def spike():
    draft = fixture_draft_quote()
    line = draft.line_items[0]
    line.reference_quote.unit_cost = Decimal("6.00")
    material = line.cost_breakdown[0]
    material.unit_cost = material.current_price = Decimal("16.50")
    material.average_price_90d = Decimal("12.00")
    material.subtotal = material.quantity * material.unit_cost
    draft.total_cost = Decimal("630.00")
    return draft


def proposal_for(draft):
    checks = check_guardrails(draft)
    return PriceFixProposal(original=Escalation(
        rfq_id=draft.rfq_id, draft_quote=draft,
        failed_rules=[c for c in checks if not c.passed],
        passed_rules=[c for c in checks if c.passed], created_at=datetime.now(UTC),
    ), candidate=propose_price_fix(draft))


def test_spike_evidence_is_preserved_and_resolution_requires_original(spike):
    candidate = propose_price_fix(spike)
    assert candidate.total_price == Decimal("840.00")
    assert candidate.line_items[0].cost_breakdown == spike.line_items[0].cost_breakdown
    assert not next(c for c in check_guardrails(candidate) if c.rule_id == "PR-03").passed
    assert all(c.passed for c in check_guardrails(candidate, price_fix_original=spike))
    candidate.line_items[0].unit_price = Decimal("0.01")
    assert not next(c for c in check_guardrails(candidate, price_fix_original=spike) if c.rule_id == "PR-03").passed


def test_cap_rounds_down_and_first_draft_is_fallback(spike):
    line = spike.line_items[0]
    line.reference_quote = None
    line.unit_price = Decimal("7.31")
    line.line_total = spike.total_price = Decimal("731.00")
    candidate = propose_price_fix(spike)
    assert candidate.line_items[0].unit_price == Decimal("8.40")
    assert candidate.line_items[0].unit_price <= line.unit_price * Decimal("1.15")
    line.unit_price = Decimal("5.00")
    assert propose_price_fix(spike) is None


def test_fractional_bom_quantities_use_cost_agent_rounding(spike):
    material = spike.line_items[0].cost_breakdown[0]
    material.quantity = Decimal("20.001")
    material.subtotal = Decimal("330.02")
    spike.total_cost = Decimal("630.02")
    assert propose_price_fix(spike) is not None
    material.subtotal = Decimal("330.00")
    assert propose_price_fix(spike) is None


@pytest.mark.parametrize("cost, expected", [("6.00", True), (None, False), ("5.00", False)])
def test_recorded_costs_must_explain_price_change(spike, cost, expected):
    spike.line_items[0].reference_quote.unit_cost = Decimal(cost) if cost else None
    assert price_history_check(propose_price_fix(spike)).passed is expected


def test_core_offers_instead_of_issuing_or_escalating(rfq, spike, scripted_model):
    cost = AsyncMock(spec=StubCostAgent)
    cost.build_draft_quote.return_value = spike
    result = asyncio.run(run_core_agent(rfq, sales_agent=StubSalesAgent(), cost_agent=cost, model=scripted_model()))
    assert result.outcome == "price_choice"
    assert result.decision.original.draft_quote.total_price == Decimal("800.00")


def test_acceptance_rechecks_all_rules_and_decline_records_reason(spike, scripted_model):
    proposal = proposal_for(spike)
    model = scripted_model(calls=())
    accepted = asyncio.run(resolve_price_fix(proposal, accept=True, model=model))
    model.assert_complete()
    assert isinstance(accepted, Quotation)
    assert accepted.total_price == Decimal("840.00")
    declined = asyncio.run(resolve_price_fix(proposal, accept=False))
    assert isinstance(declined, Escalation)
    assert "declined" in declined.fix_attempts[0].outcome
    assert declined.draft_quote.total_price == Decimal("800.00")


@pytest.mark.parametrize("rule_id", ["PR-01", "PR-04", "PR-07"])
def test_new_failed_judgement_blocks_accepted_price(spike, judgement, scripted_model, rule_id):
    next(c for c in judgement["checks"] if c["rule_id"] == rule_id)["passed"] = False
    result = asyncio.run(resolve_price_fix(proposal_for(spike), accept=True, model=scripted_model(calls=())))
    assert isinstance(result, Escalation)
    assert rule_id in [c.rule_id for c in result.failed_rules]
    assert len(result.fix_attempts) == 1


def test_reprice_can_trigger_high_value(spike, scripted_model):
    line = spike.line_items[0]
    line.extracted.quantity.value *= 60
    line.line_total *= 60
    for row in line.cost_breakdown:
        row.quantity *= 60
        row.subtotal *= 60
    spike.total_cost *= 60
    spike.total_price *= 60
    result = asyncio.run(resolve_price_fix(proposal_for(spike), accept=True, model=scripted_model(calls=())))
    assert isinstance(result, Escalation)
    assert result.draft_quote.total_price == Decimal("50400.00")
    assert [c.rule_id for c in result.failed_rules] == ["PR-06"]


def test_repeat_bracket_low_margin_and_spike_resolve_at_cap(spike, scripted_model):
    material = spike.line_items[0].cost_breakdown[0]
    material.unit_cost = material.current_price = Decimal("20.00")
    material.subtotal = Decimal("400.00")
    spike.total_cost = Decimal("700.00")
    proposal = proposal_for(spike)
    assert {c.rule_id for c in proposal.original.failed_rules} == {"PR-02", "PR-03"}
    result = asyncio.run(resolve_price_fix(proposal, accept=True, model=scripted_model(calls=())))
    assert isinstance(result, Quotation)
    assert result.line_items[0].unit_price == Decimal("9.20")


def test_concurrent_choices_have_one_winner(spike):
    from concurrent.futures import ThreadPoolExecutor
    from app.review_api import get_review_store
    store = get_review_store()
    proposal = proposal_for(spike)
    token = store.register_price_choice(proposal)
    def finish(_):
        try:
            store.finish_price_choice(token, proposal.original, action="decline")
            return True
        except FileExistsError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(finish, range(2))) == [False, True]
    assert len(store.all()) == 1


def test_api_choice_is_private_durable_and_single_use(rfq, spike, scripted_model, monkeypatch):
    monkeypatch.delenv("ERP_DATABASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(StubCostAgent, "build_draft_quote", AsyncMock(return_value=spike))
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model())
    client = TestClient(app)
    response = client.post("/rfq", json=rfq.model_dump())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "price_choice"
    assert "total_cost" not in response.text and "PR-03" not in response.text
    from app.review_api import get_review_store
    monkeypatch.setattr("app.review_api._store", ReviewStore(get_review_store().path))
    path = body["decision_path"]
    assert client.post(path, json={"action": "accept", "unit_price": "0.01"}).status_code == 422
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: ScriptedModel([OpenAIError("offline")]))
    assert client.post(path, json={"action": "accept"}).status_code == 503
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model(calls=()))
    assert client.post(path, json={"action": "accept"}).json()["total_price"] == "840.00"
    assert client.post(path, json={"action": "decline"}).status_code == 409
    assert client.post("/rfq/price-choices/unknown", json={"action": "accept"}).status_code == 404


def test_decline_api_has_status_and_internal_reason(spike):
    from app.review_api import get_review_store
    store = get_review_store()
    token = store.register_price_choice(proposal_for(spike))
    client = TestClient(app)
    response = client.post(f"/rfq/price-choices/{token}", json={"action": "decline"})
    assert response.status_code == 202
    assert client.get(response.json()["status_path"]).json()["status"] == "pending"
    assert "declined" in store.all()[0].fix_attempts[0].outcome


@pytest.mark.parametrize("action", ["accept", "decline"])
def test_conversation_can_resume_a_price_choice_and_see_its_result(rfq, spike, scripted_model, monkeypatch, tmp_path, action):
    monkeypatch.setenv("CONVERSATION_DB_PATH", str(tmp_path / "conversation.sqlite3"))
    monkeypatch.setattr(StubCostAgent, "build_draft_quote", AsyncMock(return_value=spike))
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model())
    with TestClient(app) as client:
        reply = client.post("/conversation", json=rfq.model_dump()).json()
        assert reply["status"] == "price_choice"
        path = "/conversation/" + reply["status_url"].split("#rfq=", 1)[1]
        offered = reply["price_choice"]
        assert client.get(path).json()["price_choice"] == offered
        monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model(calls=()))
        result = client.post(offered["decision_path"], json={"action": action})
        resumed = client.get(path).json()
        if action == "accept":
            assert result.status_code == 200
            assert resumed["status"] == "quoted"
            assert resumed["quotation"]["total_price"] == "840.00"
        else:
            assert result.status_code == 202
            assert resumed["status"] == "escalated"
            assert resumed["status_url"] == result.json()["status_path"]
            assert client.get(resumed["status_url"]).json() == {"status": "pending", "quotation": None}
        assert "price_choice" not in resumed


def test_returning_customer_sees_their_latest_choice_first(rfq, spike, scripted_model, monkeypatch, tmp_path):
    from app.review_api import get_review_store

    monkeypatch.setenv("CONVERSATION_DB_PATH", str(tmp_path / "conversation.sqlite3"))

    async def price_spike(self, *, rfq_id, customer, **kwargs):
        return spike.model_copy(update={"rfq_id": rfq_id, "customer": customer})

    monkeypatch.setattr(StubCostAgent, "build_draft_quote", price_spike)
    contact = rfq.model_dump()

    with TestClient(app) as client:
        def start(**overrides):
            monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model())
            response = client.post("/conversation", json={**contact, **overrides})
            assert response.status_code == 200
            return response.json()

        first = start(browser_key="a" * 64)["price_choice"]
        assert first["actions"] == ["accept", "decline"]
        assert client.post(first["decision_path"], json={"action": "decline"}).status_code == 202
        assert client.post(first["decision_path"], json={"action": "accept"}).status_code == 409

        monkeypatch.setattr("app.review_api._store", ReviewStore(get_review_store().path))
        returning = start(customer_email=rfq.customer_email.upper(), browser_key="b" * 64)
        offer = returning["price_choice"]
        assert offer["actions"] == ["decline", "accept"]
        assert "Last time you asked our team to review" in returning["message"]
        assert offer["proposed_quotation"]["total_price"] == first["proposed_quotation"]["total_price"]

        path = "/conversation/" + returning["status_url"].split("#rfq=", 1)[1]
        assert client.get(path).json()["price_choice"] == offer
        other = start(customer_email="other@example.com", browser_key="b" * 64)["price_choice"]
        assert other["actions"] == ["accept", "decline"]
        assert "Last time" not in other["message"]

        monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model(calls=()))
        assert client.post(offer["decision_path"], json={"action": "accept"}).status_code == 200
        latest = start()["price_choice"]
        assert latest["actions"] == ["accept", "decline"]
        assert "Last time you chose the revised price" in latest["message"]

        direct = client.post("/rfq", json=contact).json()
        assert direct["actions"] == latest["actions"]
        assert direct["message"] == latest["message"]


def test_price_choice_history_survives_upgrading_an_existing_store(spike, tmp_path):
    path = tmp_path / "legacy.sqlite3"
    proposal = proposal_for(spike)
    declined = asyncio.run(resolve_price_fix(proposal, accept=False))
    accepted = Quotation.from_draft_quote(proposal.candidate)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE price_choices (token TEXT PRIMARY KEY, proposal TEXT NOT NULL, decision TEXT)")
        db.executemany("INSERT INTO price_choices VALUES (?, ?, ?)", [
            ("accepted", proposal.model_dump_json(), accepted.model_dump_json()),
            ("declined", proposal.model_dump_json(), declined.model_dump_json()),
            ("pending", proposal.model_dump_json(), None),
        ])

    store = ReviewStore(path)
    assert store.price_choice_reply(proposal, "pending").actions == ("decline", "accept")
    assert store.price_choice_result("accepted") == accepted
    assert store.price_choice_result("declined") == declined
    assert store.price_choice("pending") == proposal
