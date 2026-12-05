"""Synthetic Draft Quotes shared by the demo endpoint and tests."""

from datetime import timedelta
from decimal import Decimal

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
                            "name": "SS304",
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
                            "name": "Fastener",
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
                        "unit_cost": "6.00",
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


def fixture_guardrail_draft_quotes() -> list[DraftQuote]:
    """Return a passing Draft Quote, four single failures, and a combined failure."""
    scenarios = ("routine", "low-margin", "price-spike", "rush-deadline", "high-value", "multiple")
    drafts = {scenario: fixture_draft_quote() for scenario in scenarios}

    for scenario in ("low-margin", "multiple"):
        processing = drafts[scenario].line_items[0].cost_breakdown[1]
        processing.unit_cost = Decimal("2.88")
        processing.subtotal = Decimal("288.00")

    for scenario in ("price-spike", "multiple"):
        material = drafts[scenario].line_items[0].cost_breakdown[0]
        material.average_price_90d = Decimal("12.00")

    for scenario in ("rush-deadline", "multiple"):
        draft = drafts[scenario]
        draft.line_items[0].extracted.requested_delivery_date.value = draft.rfq_date + timedelta(days=3)

    high_value = drafts["high-value"].line_items[0]
    high_value.extracted.quantity.value = 6500
    high_value.line_total = Decimal("52000.00")
    high_value.reference_quote = None
    high_value.price_source = "cost_plus"
    for item in high_value.cost_breakdown:
        item.quantity *= 65
        item.subtotal *= 65

    for scenario, draft in drafts.items():
        line = draft.line_items[0]
        draft.rfq_id = f"demo-rfq-{scenario}"
        draft.raw_rfq_text = (
            f"{line.extracted.quantity.value} SS304 mounting brackets, 2 mm thick, "
            f"by {line.extracted.requested_delivery_date.value}."
        )
        draft.total_cost = sum((item.subtotal for item in line.cost_breakdown), Decimal(0))
        draft.total_price = line.line_total

    return list(drafts.values())
