from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_escalations_include_each_fixture_failure_and_the_passing_rules():
    response = client.get("/escalations")

    assert response.status_code == 200
    escalations = {entry["rfq_id"]: entry for entry in response.json()}
    assert {
        rfq_id: [rule["rule_id"] for rule in entry["failed_rules"]]
        for rfq_id, entry in escalations.items()
    } == {
        "demo-rfq-low-margin": ["PR-02"],
        "demo-rfq-price-spike": ["PR-03"],
        "demo-rfq-rush-deadline": ["PR-05"],
        "demo-rfq-high-value": ["PR-06"],
        "demo-rfq-multiple": ["PR-02", "PR-03", "PR-05"],
    }
    multiple = escalations["demo-rfq-multiple"]
    assert multiple["status"] == "pending"
    assert multiple["draft_quote"]["rfq_id"] == multiple["rfq_id"]
    assert [rule["rule_id"] for rule in multiple["passed_rules"]] == ["PR-06"]
    assert multiple["failed_rules"][1]["reason"] == "SS304 +25% vs 90-day average"


def test_escalations_allow_get_from_the_next_js_origin():
    response = client.options(
        "/escalations",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
