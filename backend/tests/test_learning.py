from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_core_model
from app.review_api import get_review_store
from app.stub_agents import StubCostAgent


@pytest.fixture
def rush(monkeypatch, scripted_model):
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model())
    deadline = date.today() + timedelta(days=3)
    return {"customer_name": "XYZ", "customer_email": "rfq@xyz.example",
            "message": f"Please quote 100 SS304 mounting brackets, 2 mm thick, by {deadline}."}


client = TestClient(app)


def reviewer_edit(rfq, price):
    reply = client.post("/rfq", json=rfq)
    assert reply.status_code == 202, reply.text
    rfq_id = reply.json()["rfq_id"]
    decision = client.post(f"/escalations/{rfq_id}/decision", json={
        "action": "edit", "reviewer": "Aida", "unit_prices": [price],
    })
    assert decision.status_code == 200, decision.text
    return rfq_id


@pytest.mark.parametrize(("action", "unit_price"), [("accept", "8.80"), ("standard", "8.00")])
def test_reviewer_edit_offers_scoped_rush_and_standard_delivery(
    rush, monkeypatch, scripted_model, action, unit_price,
):
    source = reviewer_edit(rush, "8.80")
    store = get_review_store()
    assert [rule.rule_id for rule in store.all()[0].failed_rules] == ["PR-05"]
    response = client.post("/rfq", json=rush)
    assert response.status_code == 200, response.text
    offer = response.json()
    assert offer["status"] == "price_choice"
    assert {"accept", "standard"} <= set(offer["actions"])
    assert "10%" in offer["message"] and "standard" in offer["message"].lower()
    assert "PR-05" not in response.text
    with store.connect() as db:
        saved = db.execute("SELECT * FROM learned_rules").fetchone()
    assert Decimal(saved["adjustment"]) == Decimal("0.10")
    assert saved["times_fired"] == 1
    model = scripted_model(calls=())
    monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: model)
    answer = client.post(offer["decision_path"], json={"action": action})
    assert answer.status_code == 200, answer.text
    model.assert_complete()
    assert Decimal(answer.json()["line_items"][0]["unit_price"]) == Decimal(unit_price)
    assert [e.rfq_id for e in store.all()] == [source]


def test_customer_and_erp_part_family_bound_the_learned_rule(rush, monkeypatch):
    reviewer_edit(rush, "8.80")
    other = client.post("/rfq", json={**rush, "customer_email": "rfq@abc.example"})
    assert other.status_code == 202
    original = StubCostAgent.build_draft_quote

    async def matched_plate(self, **kwargs):
        draft = await original(self, **kwargs)
        draft.line_items[0].part_match.name = "SS304 mounting plate"
        draft.line_items[0].part_match.erp_part_id = "PLATE-002"
        return draft

    monkeypatch.setattr(StubCostAgent, "build_draft_quote", matched_plate)
    assert client.post("/rfq", json=rush).status_code == 202
    with get_review_store().connect() as db:
        assert db.execute("SELECT times_fired FROM learned_rules").fetchone()[0] == 0


def test_mixed_safety_escalation_never_teaches_a_learned_rule(rush):
    expensive = {**rush, "message": rush["message"].replace("100 SS304", "6500 SS304")}
    reviewer_edit(expensive, "8.80")
    store = get_review_store()
    assert {rule.rule_id for rule in store.all()[0].failed_rules} == {"PR-05", "PR-06"}
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM learned_rules").fetchone()[0] == 0


def test_rush_surcharge_that_crosses_high_value_limit_needs_reviewer(rush, monkeypatch, scripted_model):
    reviewer_edit(rush, "8.80")
    larger = {**rush, "message": rush["message"].replace("100 SS304", "6000 SS304")}
    result = client.post("/rfq", json=larger)
    if result.status_code == 200:
        # Some Fix Attempts can detect the new failure before offering the choice.
        monkeypatch.setitem(app.dependency_overrides, get_core_model, lambda: scripted_model(calls=()))
        result = client.post(result.json()["decision_path"], json={"action": "accept"})
    assert result.status_code == 202
    escalation = next(e for e in get_review_store().all() if e.rfq_id == result.json()["rfq_id"])
    assert "PR-06" in {r.rule_id for r in escalation.failed_rules}


def test_learned_adjustment_over_price_cap_records_failed_fix_attempt(rush):
    reviewer_edit(rush, "9.60")
    response = client.post("/rfq", json=rush)
    assert response.status_code == 202
    escalation = next(e for e in get_review_store().all() if e.rfq_id == response.json()["rfq_id"])
    assert [r.rule_id for r in escalation.failed_rules] == ["PR-05"]
    assert any("cap" in (a.description + a.outcome).lower() for a in escalation.fix_attempts)


def test_learned_panel_undo_preserves_audit_and_next_rush_escalates(rush):
    source = reviewer_edit(rush, "8.80")
    assert client.post("/rfq", json=rush).json()["status"] == "price_choice"
    listed = client.get("/learned")
    assert listed.status_code == 200
    rule, = listed.json()
    assert (rule["customer_name"], rule["customer_email"], rule["rule_id"], rule["part_family"]) == (
        "XYZ", rush["customer_email"], "PR-05", "bracket",
    )
    assert Decimal(rule["adjustment"]) == Decimal("0.10")
    assert (rule["source_rfq_id"], rule["source_decision"], rule["times_fired"]) == (source, "edit", 1)
    assert rule["created_at"] and rule["undone_at"] is None
    path = f"/learned/{rule['id']}/undo"
    undone = client.post(path)
    assert undone.status_code == 200 and undone.json()["undone_at"]
    assert client.post(path).json() == undone.json()
    assert client.get("/learned").json() == []
    next_rfq = client.post("/rfq", json=rush)
    assert next_rfq.status_code == 202
    report = client.get(f"/escalations/{next_rfq.json()['rfq_id']}").json()
    assert [rule["rule_id"] for rule in report["escalation"]["failed_rules"]] == ["PR-05"]
    assert client.post("/learned/-1/undo").status_code == 404
