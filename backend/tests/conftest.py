import json
from datetime import date, timedelta

import pytest
from agents.testing import ScriptedModel, assistant_message, function_call

from app.contracts import RFQRequest


@pytest.fixture(autouse=True)
def isolated_reviews(tmp_path, monkeypatch):
    from app.review import ReviewStore
    monkeypatch.setattr("app.review_api._store", ReviewStore(tmp_path / "reviews.sqlite3"))
    monkeypatch.setattr("app.main.received_escalations", [])


@pytest.fixture(autouse=True)
def offline_agent_environment(isolated_reviews, monkeypatch):
    """Clear provider settings after app.main has loaded the developer's .env."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ERP_DATABASE_URL", raising=False)
    monkeypatch.delenv("SIMULATE_MODEL_429", raising=False)
    monkeypatch.setattr("app.safe_mode._active", False)


@pytest.fixture
def rfq():
    deadline = date.today() + timedelta(days=14)
    return RFQRequest(
        customer_name="Sample Customer",
        customer_email="customer@example.com",
        message=f"Please quote 100 SS304 mounting brackets, 2 mm thick, by {deadline}.",
    )


@pytest.fixture
def judgement():
    names = {
        "PR-01": "Unknown part", "PR-04": "Missing or unsure field",
        "PR-07": "Inconsistent with history", "PR-08": "Suspicious instruction",
    }
    return {"checks": [
        {"rule_id": rule, "name": name, "checked_by": "core_agent", "passed": True,
         "reason": f"Checked {name}."}
        for rule, name in names.items()
    ]}


@pytest.fixture
def scripted_model(judgement):
    def build(calls=(("sales_agent", None), ("cost_agent", None))):
        steps = [
            [function_call(name, {"feedback": feedback}, call_id=f"call_{i}")]
            for i, (name, feedback) in enumerate(calls)
        ]
        return ScriptedModel([*steps, [assistant_message(json.dumps(judgement))]])

    return build
