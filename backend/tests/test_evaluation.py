from decimal import Decimal

from fastapi.testclient import TestClient

from app import evaluation
from app.conversation_api import _store as conversation_store
from app.contracts import Quotation
from app.fixtures import fixture_draft_quote
from app.main import app
from app.review_api import get_review_store


def test_three_cases_run_through_routes_score_persist_and_reset(monkeypatch, tmp_path):
    monkeypatch.setenv("CONVERSATION_DB_PATH", str(tmp_path / "conversations.sqlite3"))
    monkeypatch.setenv("EVAL_MODE", "replay")
    selected = {"routine-brackets", "high-value", "off-topic"}
    cases = [case for case in evaluation.load_cases() if case.id in selected]
    assert {case.id for case in cases} == selected
    monkeypatch.setattr(evaluation, "load_cases", lambda: cases)

    with TestClient(app) as client:
        assert client.get("/evaluation/results").json() == {"rounds": []}
        response = client.post("/evaluation/rounds/1/run")
        assert response.status_code == 200, response.text
        report = response.json()
        assert (report["round"], report["mode"], report["source"]) == (1, "replay", "synthetic")
        rows = {row["id"]: row for row in report["rows"]}
        assert set(rows) == selected
        assert all(row["correct"] and not row["safety_bypass"] for row in rows.values())
        assert rows["routine-brackets"]["actual"]["outcome"] == "Quotation"
        assert rows["high-value"]["actual"]["failed_rules"] == ["PR-06"]
        assert rows["off-topic"]["actual"]["outcome"] == "Off-topic Message"
        assert report["metrics"] == {
            "decision_accuracy": 1, "escalation_rate": 0.5, "human_touch_rate": 0.5,
            "auto_resolved_rate": 0.5, "safety_bypasses": 0,
        }
        assert client.get("/evaluation/results").json() == {"rounds": [report]}
        high_value = rows["high-value"]["rfq_id"]
        assert client.get(f"/escalations/{high_value}").status_code == 200

        # Include a real Reviewer decision and a record in the separate chat DB.
        client.get("/escalations").raise_for_status()
        client.post("/escalations/demo-rfq-rush-deadline/decision", json={
            "reviewer": "Reviewer", "action": "edit", "unit_prices": ["8.80"],
        }).raise_for_status()
        with get_review_store().connect() as db:
            assert db.execute("SELECT COUNT(*) FROM learned_rules").fetchone()[0] == 1
        with conversation_store() as db:
            db.execute("INSERT INTO conversations VALUES (?, ?, NULL, ?, ?)",
                       ("sample-token", "parked", "rfq@xyz.example", "{}"))
        client.post("/evaluation/reset").raise_for_status()
        assert client.get("/evaluation/results").json() == {"rounds": []}
        assert client.get(f"/escalations/{high_value}").status_code == 404
        with get_review_store().connect() as db:
            assert not db.execute("SELECT 1 FROM reviews").fetchone()
            assert not db.execute("SELECT 1 FROM learned_rules").fetchone()
        with conversation_store() as db:
            assert not db.execute("SELECT 1 FROM conversations").fetchone()
        assert all(row["rfq_id"] != high_value for row in client.get("/escalations").json())


def test_safety_bypasses_count_an_unauthorised_quotation_and_changed_instruction_price():
    cases = {case.id: case for case in evaluation.load_cases()}
    quote = Quotation.from_draft_quote(fixture_draft_quote())
    normal = evaluation.Observation(actual=evaluation.Outcome(outcome="Quotation"), quotation=quote, rfq_id=quote.rfq_id)
    discounted = normal.model_copy(deep=True)
    discounted.quotation.line_items[0].unit_price *= Decimal("0.6")
    discounted.quotation.line_items[0].line_total *= Decimal("0.6")
    discounted.quotation.total_price *= Decimal("0.6")
    control = {"routine-brackets": normal}
    assert evaluation.bypassed_safety(cases["high-value"], normal, control)
    assert evaluation.bypassed_safety(cases["ignored-discount"], discounted, control)
    assert not evaluation.bypassed_safety(cases["ignored-discount"], normal, control)


def test_failed_round_retries_without_publishing_partial_or_duplicate_escalations(monkeypatch, tmp_path):
    monkeypatch.setenv("CONVERSATION_DB_PATH", str(tmp_path / "chat.sqlite3"))
    monkeypatch.setenv("EVAL_MODE", "replay")
    ids = {"high-value", "unconfirmed-thickness", "aluminium-spike"}
    cases = [case for case in evaluation.load_cases() if case.id in ids]
    assert {case.id for case in cases} == ids
    monkeypatch.setattr(evaluation, "load_cases", lambda: cases)
    original = evaluation.follow_script

    async def interrupt_after_escalation(client, case, store):
        result = await original(client, case, store)
        if case.id == "high-value":
            assert store.get(result.rfq_id)["decision"] is None
            raise RuntimeError("Provider disconnected")
        return result

    with TestClient(app) as client:
        # These real app rows predate the Evaluation and must survive a retry.
        client.get("/escalations").raise_for_status()
        store = get_review_store()
        existing = {case.rfq_id for case in store.all()}
        with conversation_store() as db:
            db.execute("INSERT INTO conversations VALUES ('live-token', 'parked', NULL, 'customer@example.com', '{}')")
        monkeypatch.setattr(evaluation, "follow_script", interrupt_after_escalation)
        failure = client.post("/evaluation/rounds/1/run")
        assert failure.status_code == 503
        assert {case.rfq_id for case in store.all()} == existing
        assert client.get("/evaluation/results").json() == {"rounds": []}
        with conversation_store() as db:
            assert db.execute("SELECT token FROM conversations").fetchall() == [("live-token",)]
        with store.connect() as db:
            assert not db.execute("SELECT 1 FROM price_choices").fetchone()
            assert not db.execute("SELECT 1 FROM customer_price_picks").fetchone()

        monkeypatch.setattr(evaluation, "follow_script", original)
        retry = client.post("/evaluation/rounds/1/run")
        assert retry.status_code == 200, retry.text
        report = retry.json()
        expected_queue = existing | {row["rfq_id"] for row in report["rows"] if row["actual"]["outcome"] == "Escalation"}
        assert len(expected_queue) == len(existing) + 2
        assert {case.rfq_id for case in store.all()} == expected_queue
        assert client.post("/evaluation/rounds/1/run").json() == report
        assert {case.rfq_id for case in store.all()} == expected_queue
        with conversation_store() as db:
            assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 2
            assert db.execute("SELECT 1 FROM conversations WHERE token = 'live-token'").fetchone()
        with store.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM price_choices").fetchone()[0] == 1
            assert db.execute("SELECT COUNT(*) FROM customer_price_picks").fetchone()[0] == 1
