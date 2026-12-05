"""Internal ERP demo: `python -m app.demo_cost` (never a Customer response)."""

from pathlib import Path

from dotenv import load_dotenv

from app.cost_agent import CostRequest, cost_rfq


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    request = CostRequest.model_validate({
        "rfq_id": "erp-demo-001",
        "customer": {"name": "Demo Fabrication", "email": "quotes@example.com"},
        "rfq_date": "2026-12-05",
        "raw_rfq_text": "100 SS304 L-brackets, 2mm, by 19 December 2026",
        "line_items": [{
            "description": "SS304 L-bracket",
            "extracted": {
                "material": {"value": "SS304", "confidence": 1},
                "thickness_mm": {"value": 2, "confidence": 1},
                "quantity": {"value": 100, "confidence": 1},
                "requested_delivery_date": {"value": "2026-12-19", "confidence": 1},
            },
        }],
    })
    print(cost_rfq(request).model_dump_json(indent=2))


if __name__ == "__main__":
    main()
