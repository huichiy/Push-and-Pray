from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_submit_rfq_returns_only_customer_facing_demo_quotation():
    response = client.post(
        "/rfq",
        json={
            "customer_name": "Sample Customer",
            "customer_email": "customer@example.com",
            "message": "Please quote 100 SS304 brackets.",
        },
        headers={"Origin": "http://localhost:3000"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    quotation = response.json()
    assert quotation["rfq_id"].startswith("demo-")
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
        "is_demo": True,
    }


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
