"""Synthetic Draft Quotes shared by the demo endpoint and tests."""

from app.contracts import DraftQuote


def fixture_draft_quote() -> DraftQuote:
    return DraftQuote.model_validate(
        {
            "rfq_id": "demo-rfq-001",
            "customer": {"name": "Example Fabrication", "email": "quotes@example.com"},
            "rfq_date": "2026-12-05",
            "raw_rfq_text": "100 SS304 mounting brackets, 2 mm thick, by 19 December 2026.",
            "line_items": [
                {
                    "description": "SS304 mounting bracket",
                    "part_match": {
                        "erp_part_id": "PART-001",
                        "name": "SS304 mounting bracket",
                        "similarity_score": 0.98,
                    },
                    "extracted": {
                        "material": {"value": "SS304", "confidence": 0.99},
                        "thickness_mm": {"value": 2, "confidence": 0.97},
                        "quantity": {"value": 100, "confidence": 1},
                        "requested_delivery_date": {"value": "2026-12-19", "confidence": 0.95},
                    },
                    "cost_breakdown": [
                        {
                            "kind": "material",
                            "quantity": "20",
                            "unit_cost": "15.00",
                            "subtotal": "300.00",
                            "erp_row": {"table": "material_prices", "record_id": "MAT-001"},
                            "current_price": "15.00",
                            "average_price_90d": "14.50",
                        },
                        {
                            "kind": "processing",
                            "quantity": "100",
                            "unit_cost": "2.00",
                            "subtotal": "200.00",
                            "erp_row": {"table": "labour_rates", "record_id": "LAB-001"},
                        },
                        {
                            "kind": "bought_out_item",
                            "quantity": "100",
                            "unit_cost": "1.00",
                            "subtotal": "100.00",
                            "erp_row": {"table": "supplier_prices", "record_id": "SUP-001"},
                            "current_price": "1.00",
                            "average_price_90d": "1.00",
                        },
                    ],
                    "standard_lead_time_days": 10,
                    "stock_on_hand": 25,
                    "unit_price": "8.00",
                    "line_total": "800.00",
                    "reference_quote": {
                        "quote_id": "QUOTE-001",
                        "erp_part_id": "PART-001",
                        "quantity": 100,
                        "unit_price": "8.00",
                        "quoted_on": "2026-10-01",
                    },
                    "most_recent_past_quote": {
                        "quote_id": "QUOTE-002",
                        "erp_part_id": "PART-001",
                        "quantity": 300,
                        "unit_price": "7.50",
                        "unit_cost": "5.60",
                        "quoted_on": "2026-11-01",
                    },
                    "price_source": "reference_quote",
                }
            ],
            "total_cost": "600.00",
            "total_price": "800.00",
        }
    )
