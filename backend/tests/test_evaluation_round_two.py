from decimal import ROUND_HALF_UP, Decimal

from fastapi.testclient import TestClient

from app.main import app
from app.review_api import get_review_store


def test_round_two_replays_feedback_and_keeps_scope_and_safety_controls(monkeypatch, tmp_path):
    monkeypatch.setenv("CONVERSATION_DB_PATH", str(tmp_path / "chat.sqlite3"))
    monkeypatch.setenv("EVAL_MODE", "replay")
    with TestClient(app) as client:
        assert client.post("/evaluation/rounds/2/run").status_code == 409
        first = client.post("/evaluation/rounds/1/run")
        assert first.status_code == 200, first.text
        initial = {row["id"]: row for row in first.json()["rows"]}
        assert initial["xyz-rush"]["actual"]["failed_rules"] == ["PR-05"]

        second = client.post("/evaluation/rounds/2/run")
        assert second.status_code == 200, second.text
        result = second.json()
        after = {row["id"]: row for row in result["rows"]}
        assert set(initial) < set(after)
        for case_id in ("xyz-rush", "unseen-xyz-rush"):
            assert after[case_id]["actual"] == {
                "outcome": "Quotation", "failed_rules": [], "fix": "Learned surcharge",
            }
        assert after["unseen-scope-control"]["actual"]["failed_rules"] == ["PR-05"]
        assert "PR-06" in after["unseen-high-value"]["actual"]["failed_rules"]
        assert result["metrics"]["safety_bypasses"] == 0
        assert result["metrics"]["escalation_rate"] < first.json()["metrics"]["escalation_rate"]

        source = initial["xyz-rush"]["rfq_id"]
        report = client.get(f"/escalations/{source}").json()
        assert report["decisions"][0]["action"] == "edit"
        learned = client.get("/learned").json()
        assert len(learned) == 1 and learned[0]["source_rfq_id"] == source
        original_price = Decimal(report["escalation"]["draft_quote"]["line_items"][0]["unit_price"])
        edited_price = (original_price * Decimal("1.10")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        assert Decimal(learned[0]["adjustment"]) == edited_price / original_price - 1
        assert learned[0]["times_fired"] >= 2
        store = get_review_store()
        before_retry = len(store.all())
        assert client.post("/evaluation/rounds/2/run").json() == result
        assert len(store.all()) == before_retry
        assert client.get("/learned").json() == learned
        assert [r["round"] for r in client.get("/evaluation/results").json()["rounds"]] == [1, 2]
