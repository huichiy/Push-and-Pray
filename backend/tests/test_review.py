from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.review import ReviewDecision, ReviewStore
from app.review_api import get_review_store

client = TestClient(app)
RFQ = "demo-rfq-low-margin"


def report():
    client.get("/escalations")
    return client.get(f"/escalations/{RFQ}").json()


def fixture_escalation(store):
    return next(entry for entry in store.all() if entry.rfq_id == RFQ)


@pytest.mark.parametrize("action,prices,total,status", [
    ("approve", None, "800.00", "approved"),
    ("edit", ["9.25"], "925.00", "approved"),
    ("reject", None, None, "rejected"),
])
def test_decision_status_audit_and_restart(action, prices, total, status):
    before = report()
    payload = {"action": action, "reviewer": "Kai Shen", "note": "Internal margin review"}
    if prices is not None:
        payload["unit_prices"] = prices
    response = client.post(f"/escalations/{RFQ}/decision", json=payload)
    assert response.status_code == 200
    after = response.json()
    log = after["decisions"][0]
    assert log["before_price"] == "800.00"
    assert log["after_price"] == total
    assert log["reviewer"] == "Kai Shen"
    assert log["note"] == payload["note"]
    assert log["decided_at"]
    public = client.get(before["status_path"])
    assert public.json()["status"] == status
    for private in ("total_cost", "margin", "failed_rules", "reviewer"):
        assert f'"{private}":' not in public.text
    assert "Internal margin review" not in public.text
    if total:
        quote = public.json()["quotation"]
        assert quote["total_price"] == total
        assert quote["line_items"][0]["line_total"] == total
    else:
        assert public.json()["quotation"] is None
    reopened = ReviewStore(get_review_store().path)
    assert reopened.customer_status(before["status_path"].split("/")[-1]) == public.json()
    assert client.post(f"/escalations/{RFQ}/decision", json=payload).status_code == 409
    assert len(client.get(f"/escalations/{RFQ}").json()["decisions"]) == 1
    assert next(entry for entry in client.get("/escalations").json() if entry["rfq_id"] == RFQ)["status"] == status


@pytest.mark.parametrize("prices", [[], ["1", "2"], ["-1"], ["0"], ["NaN"], ["Infinity"], ["9.001"]])
def test_invalid_edits_do_not_publish_or_log(prices):
    before = report()
    response = client.post(f"/escalations/{RFQ}/decision", json={"action": "edit", "reviewer": "Reviewer", "unit_prices": prices})
    assert response.status_code == 422
    assert client.get(before["status_path"]).json() == {"status": "pending", "quotation": None}
    assert client.get(f"/escalations/{RFQ}").json()["decisions"] == []


def test_unmatched_or_inconsistent_draft_cannot_be_approved():
    report()
    store = get_review_store()
    original = fixture_escalation(store)
    draft = original.model_copy(deep=True)
    draft.rfq_id = "unmatched"
    draft.draft_quote.line_items[0].part_match = None
    store.register(draft)
    assert client.post("/escalations/unmatched/decision", json={"action": "approve", "reviewer": "R"}).status_code == 422
    draft.rfq_id = "inconsistent"
    draft.draft_quote.line_items[0].part_match = original.draft_quote.line_items[0].part_match
    draft.draft_quote.total_price = Decimal("1")
    store.register(draft)
    assert client.post("/escalations/inconsistent/decision", json={"action": "approve", "reviewer": "R"}).status_code == 422


def test_concurrent_decisions_commit_only_once():
    report()
    store = get_review_store()
    def decide(_):
        try:
            store.decide(RFQ, ReviewDecision(action="approve", reviewer="R"))
            return "saved"
        except FileExistsError:
            return "conflict"
    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(decide, range(2))) == ["conflict", "saved"]


def test_unknown_status_and_uncited_evidence_are_not_accessible():
    report()
    assert client.get(f"/status/{RFQ}").status_code == 404
    assert client.get("/escalations/missing").status_code == 404
    assert client.get(f"/escalations/{RFQ}/evidence", params={"table": "erp.customers", "record_id": "CUST-001"}).status_code == 404
    response = client.get(f"/escalations/{RFQ}/evidence", params={"table": "material_prices", "record_id": "MAT-001"})
    assert response.status_code == 200
    assert response.json()["source"] == "synthetic fixture snapshot"
    assert response.json()["rows"][0]["unit_cost"] == "15.00"


def test_suggested_fix_is_only_a_proposal():
    data = report()
    prices = data["suggested_fix"]["unit_prices"]
    assert Decimal(prices[0]) * 100 >= Decimal("688") / Decimal("0.85")
    assert client.get(data["status_path"]).json()["status"] == "pending"


def test_live_core_escalation_can_be_reviewed(rfq, judgement, scripted_model, monkeypatch):
    from app.main import get_core_model
    judgement["checks"][0]["passed"] = False
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model())
    response = client.post("/rfq", json=rfq.model_dump())
    assert response.status_code == 202
    reply = response.json()
    response = client.post(f"/escalations/{reply['rfq_id']}/decision", json={"action": "approve", "reviewer": "R"})
    assert response.status_code == 200
    assert client.get(reply["status_path"]).json()["quotation"]["rfq_id"] == reply["rfq_id"]


def test_multiple_line_edit_recalculates_every_line():
    report()
    store = get_review_store()
    escalation = fixture_escalation(store).model_copy(deep=True)
    escalation.rfq_id = "multiple-lines"
    second = escalation.draft_quote.line_items[0].model_copy(deep=True)
    second.extracted.quantity.value = 3
    escalation.draft_quote.line_items.append(second)
    token = store.register(escalation)
    response = client.post("/escalations/multiple-lines/decision", json={"action": "edit", "reviewer": "R", "unit_prices": ["9.25", "3.33"]})
    assert response.status_code == 200
    quotation = client.get(f"/status/{token}").json()["quotation"]
    assert [line["line_total"] for line in quotation["line_items"]] == ["925.00", "9.99"]
    assert quotation["total_price"] == "934.99"


def test_real_erp_evidence_and_history_are_limited_to_cited_rows(monkeypatch):
    from contextlib import contextmanager
    from datetime import date
    from unittest.mock import Mock
    from app.contracts import ERPRowReference

    report()
    store = get_review_store()
    escalation = fixture_escalation(store).model_copy(deep=True)
    escalation.rfq_id = "real-evidence"
    cost = escalation.draft_quote.line_items[0].cost_breakdown[0]
    cost.erp_row = ERPRowReference(table="erp.component_prices", record_id="PRICE-current")
    cost.price_history_erp_rows = [ERPRowReference(table="erp.component_prices", record_id="PRICE-past")]
    store.register(escalation)
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {"data": {"id": "PRICE-current", "unit_cost": "15.00"}}
    connection.execute.return_value.fetchall.return_value = [{"id": "PRICE-past", "component_id": "SS304", "effective_on": date(2026, 12, 1), "unit_cost": Decimal("12.00")}]

    @contextmanager
    def fake_erp(dsn):
        yield Mock(connection=connection)

    monkeypatch.setenv("ERP_DATABASE_URL", "test-only")
    monkeypatch.setattr("app.review_api.open_erp", fake_erp)
    response = client.get("/escalations/real-evidence/evidence", params={"table": "erp.component_prices", "record_id": "PRICE-current"})
    assert response.status_code == 200
    assert response.json()["row"]["unit_cost"] == "15.00"
    assert connection.execute.call_args.args[1] == ("PRICE-current",)
    response = client.get("/escalations/real-evidence/material-history")
    assert response.status_code == 200
    assert response.json()[0]["price"] == "12.00"
    assert connection.execute.call_args.args[1] == (["PRICE-current", "PRICE-past"],)
    assert client.get("/escalations/real-evidence/material-history?line_index=-1").status_code == 404
    monkeypatch.delenv("ERP_DATABASE_URL")
    assert client.get("/escalations/real-evidence/material-history").status_code == 503
